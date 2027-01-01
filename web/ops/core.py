"""Op registry and the single funnel every operation passes through.

An *op* is one thing GPRO can do (list materials, save a part, generate
G-code...). Every op is declared exactly once, with the same shape:

    @op(
        name='get_part',
        description='Get one part with all of its jobs and their operations.',
        kind=OpKind.READ,
        input=PartRef,
        output=Part,
    )
    def get_part(params: PartRef, ctx: OpContext):
        return require(PartService.get(params.part_id), 'Part')

Two funnels enforce the standards:

- ``op()`` is the only way to register an op. It rejects definitions that
  don't meet the tool-definition standard (naming, description, typed and
  documented input, typed output).
- ``run_op()`` is the only way to execute an op. Every caller (web UI, HTTP
  API, MCP) goes through it, so the allow-list check, input validation,
  error reporting and output shaping happen in one place.

This module has no Flask or MCP imports: transports are thin adapters on top.
"""
from dataclasses import dataclass, field
from enum import Enum
import re
from typing import Any, Callable, Dict, List, Optional, Type

from pydantic import BaseModel, ConfigDict, ValidationError

from web.ops.mcp_allowlist import MCP_ALLOWED_OPS
from web.services.errors import ConflictError, DeniedError, InvalidError, NotFoundError, ServiceError

# Who is calling. Set by the transport adapter, never by the caller.
SOURCE_WEB = 'web'
SOURCE_MCP = 'mcp'
SOURCE_HELPER = 'helper'     # the program on a lab computer that talks to the 3D printers

# The only ops the helper may run, and nobody else may: they say what the printers are doing
HELPER_OPS = frozenset({'enroll_print_helper', 'check_in_print_helper', 'get_print_run_file',
                        'get_print_helper_program'})

_NAME_PATTERN = re.compile(r'^[a-z]+(_[a-z]+)+$')
_MIN_DESCRIPTION_LENGTH = 15


class OpKind(str, Enum):
    """What an op does to the world. Documents risk and drives transport hints."""
    READ = 'read'                # no side effects
    WRITE = 'write'              # creates or changes data
    DESTRUCTIVE = 'destructive'  # deletes data
    OUTPUT = 'output'            # produces G-code for the machine


# --- Shapes ---

class OpInput(BaseModel):
    """Base for every op input. Unknown fields are rejected, not ignored."""
    model_config = ConfigDict(extra='forbid')


class OpOutput(BaseModel):
    """Base for every op output. Can be built straight from ORM objects."""
    model_config = ConfigDict(from_attributes=True)


class NoInput(OpInput):
    """Input for ops that take no parameters."""


class FileOutput(OpOutput):
    """A binary file result. Transports deliver it as a download/attachment."""
    filename: str
    mimetype: str
    content: bytes


@dataclass(frozen=True)
class OpContext:
    """Per-call context handed to every handler."""
    source: str                    # SOURCE_WEB or SOURCE_MCP
    actor: Optional[str] = None    # attribution label, e.g. "Claude (laptop 3)"
    person: Optional[str] = None   # the signed-in user's name, also when Claude acts for them
    user_id: Optional[str] = None  # the signed-in user's id on fpro.team, if there is one
    mentor: bool = False           # whether that user is a mentor
    # Their pass from fpro.team, when Claude calls. In the browser it is in the session. Never show or log it
    ticket: Optional[str] = field(default=None, repr=False)


# --- Errors ---

class OpError(Exception):
    """Base for expected, user-facing op failures."""
    code = 'failed'
    http_status = 400

    def __init__(self, message: str, details: Optional[Any] = None):
        super().__init__(message)
        self.message = message
        self.details = details

    def to_dict(self) -> Dict[str, Any]:
        result = {'code': self.code, 'message': self.message}
        if self.details is not None:
            result['details'] = self.details
        return result


class OpInvalid(OpError):
    """The input, or the state it refers to, is not valid for this op."""
    code = 'invalid_input'


class OpNotFound(OpError):
    """The op, or a record it refers to, does not exist."""
    code = 'not_found'
    http_status = 404


class OpDenied(OpError):
    """The caller's source is not allowed to run this op."""
    code = 'denied'
    http_status = 403


class OpConflict(OpError):
    """The op can't run because of the current state of other data."""
    code = 'conflict'
    http_status = 409


# What each failure reported by a service becomes
_SERVICE_ERRORS = {
    NotFoundError: OpNotFound,
    InvalidError: OpInvalid,
    ConflictError: OpConflict,
    DeniedError: OpDenied,
}


def require(record: Any, label: str) -> Any:
    """Return ``record``, or raise OpNotFound if a service returned nothing."""
    if record is None:
        raise OpNotFound(f'{label} not found')
    return record


# --- Definition ---

@dataclass(frozen=True)
class Op:
    """One registered operation."""
    name: str
    description: str
    kind: OpKind
    input_model: Type[OpInput]
    output_model: Type[OpOutput]
    handler: Callable[[Any, OpContext], Any]
    mentor_only: bool = False  # only a mentor may run it

    def tool_definition(self) -> Dict[str, Any]:
        """This op in MCP tool-definition shape."""
        return {
            'name': self.name,
            'description': self.description,
            'inputSchema': self.input_model.model_json_schema(),
            'outputSchema': self.output_model.model_json_schema(),
            'annotations': {
                'kind': self.kind.value,
                'readOnlyHint': self.kind is OpKind.READ,
                'destructiveHint': self.kind is OpKind.DESTRUCTIVE,
                'mentorOnly': self.mentor_only,
            },
        }


_REGISTRY: Dict[str, Op] = {}


def op(*, name: str, description: str, kind: OpKind,
       input: Type[OpInput], output: Type[OpOutput], mentor_only: bool = False):
    """Register a handler as an op. The only way to add one.

    ``mentor_only`` ops are refused unless the caller is a signed-in mentor.

    Raises ValueError at import time if the definition doesn't meet the
    standard, so a malformed op can never be exposed.
    """
    def register(handler: Callable[[Any, OpContext], Any]):
        definition = Op(
            name=name,
            description=' '.join(description.split()),
            kind=kind,
            input_model=input,
            output_model=output,
            handler=handler,
            mentor_only=mentor_only,
        )
        _check_standards(definition)
        _REGISTRY[name] = definition
        return handler
    return register


def _check_standards(definition: Op) -> None:
    """Enforce the tool-definition standard on one op."""
    name = definition.name

    def fail(problem: str):
        raise ValueError(f"Op '{name}': {problem}")

    if not _NAME_PATTERN.match(name):
        fail('name must be snake_case verb_noun, e.g. "get_part"')
    if name in _REGISTRY:
        fail('is already registered')
    if len(definition.description) < _MIN_DESCRIPTION_LENGTH:
        fail('needs a real description (it is what an AI reads to pick a tool)')
    if not isinstance(definition.kind, OpKind):
        fail('kind must be an OpKind')
    if not _is_model(definition.input_model, OpInput):
        fail('input must be an OpInput subclass')
    if not _is_model(definition.output_model, OpOutput):
        fail('output must be an OpOutput subclass')
    for field_name, field in definition.input_model.model_fields.items():
        if not field.description:
            fail(f'input field "{field_name}" needs a description')


def _is_model(candidate: Any, base: type) -> bool:
    return isinstance(candidate, type) and issubclass(candidate, base)


# --- Lookup and policy ---

def all_ops() -> List[Op]:
    """Every registered op, sorted by name."""
    return [_REGISTRY[name] for name in sorted(_REGISTRY)]


def get_op(name: str) -> Op:
    """Look up one op, or raise OpNotFound."""
    definition = _REGISTRY.get(name)
    if definition is None:
        raise OpNotFound(f"Unknown op '{name}'")
    return definition


def is_allowed(name: str, source: str) -> bool:
    """Whether ``source`` may run the op. Default deny.

    The web UI can run everything but the print helper's ops, which only the helper
    can run. MCP can run only what the allow list names. Any other source can run nothing.
    """
    if source == SOURCE_HELPER or name in HELPER_OPS:
        return source == SOURCE_HELPER and name in HELPER_OPS
    if source == SOURCE_WEB:
        return True
    if source == SOURCE_MCP:
        return name in MCP_ALLOWED_OPS
    return False


def tool_definitions(source: str) -> List[Dict[str, Any]]:
    """Tool definitions for every op ``source`` may run.

    ``tool_definitions(SOURCE_MCP)`` is exactly the MCP tool list.
    """
    return [o.tool_definition() for o in all_ops() if is_allowed(o.name, source)]


# --- Execution ---

def run_op(name: str, raw_input: Optional[Dict[str, Any]], ctx: OpContext) -> OpOutput:
    """Run an op. The only way to execute one.

    Steps, in order: look up, check the allow list, check for a mentor if the
    op needs one, validate input, call the handler, shape the output. Raises OpError subclasses for expected failures,
    including the ones a service reports (``web/services/errors.py``).
    """
    definition = get_op(name)

    if not is_allowed(name, ctx.source):
        raise OpDenied(f"Op '{name}' is not available via {ctx.source}")
    if definition.mentor_only and not ctx.mentor:
        raise OpDenied('Only a mentor can do that')

    try:
        params = definition.input_model.model_validate(raw_input or {})
    except ValidationError as e:
        raise OpInvalid(_summarize(e), details=_error_details(e)) from e

    try:
        result = definition.handler(params, ctx)
    except ServiceError as e:
        raise _SERVICE_ERRORS.get(type(e), OpError)(e.message) from e
    return definition.output_model.model_validate(result)


def _error_details(error: ValidationError) -> List[Dict[str, str]]:
    return [
        {'field': '.'.join(str(part) for part in item['loc']), 'message': item['msg']}
        for item in error.errors()
    ]


def _summarize(error: ValidationError) -> str:
    return '; '.join(
        f"{item['field']}: {item['message']}" if item['field'] else item['message']
        for item in _error_details(error)
    )

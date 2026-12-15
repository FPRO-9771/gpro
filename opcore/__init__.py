"""What an op is: the one definition, shared by the site and the machine agent.

An *op* is one thing that can be done (list materials, save a part, jog the
machine...). Every op is declared exactly once, with the same shape:

    @op(
        name='get_part',
        description='Get one part with all of its jobs and their operations.',
        kind=OpKind.READ,
        input=PartRef,
        output=Part,
    )
    def get_part(params: PartRef, ctx: OpContext):
        return require(PartService.get(params.part_id), 'Part')

Ops live in a ``Registry``. There are two: the site's (``web/ops/core.py``) and
the machine agent's (``machine/server/ops.py``). Each registry is two funnels:

- ``Registry.op()`` is the only way to register an op. It rejects definitions
  that don't meet the tool-definition standard (naming, description, typed and
  documented input, typed output).
- ``Registry.run_op()`` is the only way to execute an op. Every caller goes
  through it, so the check on who is calling, input validation, error
  reporting and output shaping happen in one place.

What differs between registries is given to each when it is made: who may run
an op, and which of its own errors become which op error.

Imports: pydantic and the standard library only. Nothing of GPRO's data, of
Flask, of MCP or of the machine.
"""
from dataclasses import dataclass
from enum import Enum
import re
from typing import Any, Callable, Dict, List, Optional, Type

from pydantic import BaseModel, ConfigDict, ValidationError

_NAME_PATTERN = re.compile(r'^[a-z]+(_[a-z]+)+$')
_MIN_DESCRIPTION_LENGTH = 15


class OpKind(str, Enum):
    """What an op does to the world. Documents risk and drives transport hints."""
    READ = 'read'                # no side effects
    WRITE = 'write'              # creates or changes data
    DESTRUCTIVE = 'destructive'  # deletes data
    OUTPUT = 'output'            # produces G-code for the machine
    MACHINE = 'machine'          # acts on the CNC machine itself. Never for AI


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
    source: str                    # who is calling; set by the transport, never the caller
    actor: Optional[str] = None    # attribution label, e.g. "Claude (laptop 3)"
    user_id: Optional[int] = None  # the signed-in user, if there is one
    mentor: bool = False           # whether that user is a mentor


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
    mentor_only: bool = False  # only a mentor may run it (managing users)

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


# May this source run this op.
Allowed = Callable[[Op, str], bool]
# The op error an exception raised by a handler becomes, or None to let it through.
Translate = Callable[[Exception], Optional[OpError]]


class Registry:
    """A set of ops, and the funnel every call to one of them passes through."""

    def __init__(self, allowed: Allowed, translate: Optional[Translate] = None):
        """``allowed`` says who may run what: default deny is its job.
        ``translate`` turns the registry's own expected failures into op errors."""
        self._ops: Dict[str, Op] = {}
        self._allowed = allowed
        self._translate = translate or (lambda error: None)

    # --- Registration ---

    def op(self, *, name: str, description: str, kind: OpKind,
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
            self._check_standards(definition)
            self._ops[name] = definition
            return handler
        return register

    def _check_standards(self, definition: Op) -> None:
        """Enforce the tool-definition standard on one op."""
        name = definition.name

        def fail(problem: str):
            raise ValueError(f"Op '{name}': {problem}")

        if not _NAME_PATTERN.match(name):
            fail('name must be snake_case verb_noun, e.g. "get_part"')
        if name in self._ops:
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

    # --- Lookup and policy ---

    def all_ops(self) -> List[Op]:
        """Every registered op, sorted by name."""
        return [self._ops[name] for name in sorted(self._ops)]

    def get_op(self, name: str) -> Op:
        """Look up one op, or raise OpNotFound."""
        definition = self._ops.get(name)
        if definition is None:
            raise OpNotFound(f"Unknown op '{name}'")
        return definition

    def is_allowed(self, name: str, source: str) -> bool:
        """Whether ``source`` may run the op. An op that does not exist: no."""
        definition = self._ops.get(name)
        return definition is not None and self._allowed(definition, source)

    def tool_definitions(self, source: str) -> List[Dict[str, Any]]:
        """Tool definitions for every op ``source`` may run."""
        return [o.tool_definition() for o in self.all_ops() if self._allowed(o, source)]

    # --- Execution ---

    def run_op(self, name: str, raw_input: Optional[Dict[str, Any]],
               ctx: OpContext) -> OpOutput:
        """Run an op. The only way to execute one.

        Steps, in order: look up, check who is calling, check for a mentor if
        the op needs one, validate input, call the handler, shape the output.
        Raises OpError subclasses for expected failures, including the ones
        the registry translates.
        """
        definition = self.get_op(name)

        if not self._allowed(definition, ctx.source):
            raise OpDenied(f"Op '{name}' is not available via {ctx.source}")
        if definition.mentor_only and not ctx.mentor:
            raise OpDenied('Only a mentor can do that')

        try:
            params = definition.input_model.model_validate(raw_input or {})
        except ValidationError as e:
            raise OpInvalid(_summarize(e), details=_error_details(e)) from e

        try:
            result = definition.handler(params, ctx)
        except OpError:
            raise
        except Exception as e:
            translated = self._translate(e)
            if translated is None:
                raise
            raise translated from e
        return definition.output_model.model_validate(result)


def _is_model(candidate: Any, base: type) -> bool:
    return isinstance(candidate, type) and issubclass(candidate, base)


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

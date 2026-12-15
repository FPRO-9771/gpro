"""The site's op registry and the single funnel every operation passes through.

What an op is, and the funnel itself, are defined once in ``opcore`` (shared
with the machine agent). This module is the site's registry: its policy on who
may run what, and how the failures its services report become op errors.

    @op(
        name='get_part',
        description='Get one part with all of its jobs and their operations.',
        kind=OpKind.READ,
        input=PartRef,
        output=Part,
    )
    def get_part(params: PartRef, ctx: OpContext):
        return require(PartService.get(params.part_id), 'Part')

- ``op()`` is the only way to register an op here.
- ``run_op()`` is the only way to execute one. Every caller (web UI, HTTP
  API, MCP) goes through it, so the allow-list check, input validation,
  error reporting and output shaping happen in one place.

This module has no Flask or MCP imports: transports are thin adapters on top.
"""
from typing import Optional

from opcore import (  # noqa: F401  (re-exported: op modules import them from here)
    FileOutput, NoInput, Op, OpConflict, OpContext, OpDenied, OpError, OpInput,
    OpInvalid, OpKind, OpNotFound, OpOutput, Registry, require,
)
from web.ops.machine_key_ops import MACHINE_KEY_OPS
from web.ops.mcp_allowlist import MCP_ALLOWED_OPS
from web.services.errors import ConflictError, InvalidError, NotFoundError, ServiceError

# Who is calling. Set by the transport adapter, never by the caller.
SOURCE_WEB = 'web'
SOURCE_MCP = 'mcp'
SOURCE_MACHINE_KEY = 'machine_key'   # the machine agent, with the machine key and no user

# What each failure reported by a service becomes
_SERVICE_ERRORS = {
    NotFoundError: OpNotFound,
    InvalidError: OpInvalid,
    ConflictError: OpConflict,
}


def _allowed(definition: Op, source: str) -> bool:
    """Whether ``source`` may run the op. Default deny.

    The machine key runs only the ops that are the agent's to call, and nobody
    else runs those. Beyond them: the web UI can run everything. MCP can run
    only what the allow list names, and never an op that acts on the machine,
    whatever the list says. Any other source can run nothing.
    """
    if definition.name in MACHINE_KEY_OPS or source == SOURCE_MACHINE_KEY:
        return definition.name in MACHINE_KEY_OPS and source == SOURCE_MACHINE_KEY
    if source == SOURCE_WEB:
        return True
    if source == SOURCE_MCP:
        return definition.kind is not OpKind.MACHINE and definition.name in MCP_ALLOWED_OPS
    return False


def _translate(error: Exception) -> Optional[OpError]:
    if isinstance(error, ServiceError):
        return _SERVICE_ERRORS.get(type(error), OpError)(error.message)
    return None


REGISTRY = Registry(allowed=_allowed, translate=_translate)

op = REGISTRY.op
all_ops = REGISTRY.all_ops
get_op = REGISTRY.get_op
is_allowed = REGISTRY.is_allowed
tool_definitions = REGISTRY.tool_definitions
run_op = REGISTRY.run_op

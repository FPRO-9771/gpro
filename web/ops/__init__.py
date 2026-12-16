"""GPRO ops: every action the app can perform, declared once.

See ``web/ops/core.py`` for the funnel and ``web/ops/mcp_allowlist.py`` for
what AI may do. Importing this package registers all ops.
"""
from web.ops.core import (  # noqa: F401
    SOURCE_MACHINE_KEY, SOURCE_MCP, SOURCE_WEB,
    FileOutput, Op, OpConflict, OpContext, OpDenied, OpError, OpInvalid,
    OpKind, OpNotFound,
    all_ops, get_op, is_allowed, run_op, tool_definitions,
)

# Op modules register themselves on import.
from web.ops import gcode, jobs, library, machine, parts, settings, users, work_zero  # noqa: F401,E402

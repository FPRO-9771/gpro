"""GPRO ops: every action the app can perform, declared once.

See ``web/ops/core.py`` for the funnel and ``web/ops/mcp_allowlist.py`` for
what AI may do. Importing this package registers all ops.
"""
from web.ops.core import (  # noqa: F401
    HELPER_OPS, SOURCE_HELPER, SOURCE_MCP, SOURCE_WEB,
    FileOutput, Op, OpConflict, OpContext, OpDenied, OpError, OpInvalid,
    OpKind, OpNotFound,
    all_ops, get_op, is_allowed, run_op, tool_definitions,
)

# Op modules register themselves on import.
from web.ops import (  # noqa: F401,E402
    build_list, documents, gcode, guides, jobs, library, onshape, onshape_export, onshape_usage, parts, print_runs, printers,
    printing, settings)

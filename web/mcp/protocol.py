"""The Model Context Protocol, as much of it as a server offering only tools needs.

One JSON-RPC message in, one out, nothing kept between calls: `handle()` returns
the reply, or None for a message that expects none (a notification).

The tool list is generated from the op registry: `tool_definitions(SOURCE_MCP)`
is what is offered, and a call is `run_op()` as the signed-in user. Adding a
tool is adding an op's name to web/ops/mcp_allowlist.py.
"""
import time
from collections import defaultdict, deque

from web.mcp.render import compact_schema, render
from web.ops import SOURCE_MCP, FileOutput, OpContext, OpError, run_op, tool_definitions
from web.services.onshape_usage import CLAUDE_FOR

PROTOCOL_VERSIONS = ('2025-11-25', '2025-06-18', '2025-03-26')   # newest first
SERVER_INFO = {'name': 'gpro', 'title': 'GPRO', 'version': '1.0.0'}
# What Claude is told when it connects. Some apps cut this at 2,048 characters, so
# it stays under that (tests/mcp) with what matters most first.
INSTRUCTIONS = """\
GPRO holds the parts FPRO Robotics cuts on its CNC router. A part is one piece of stock, sheet or tube. Its jobs run in order, each with one tool: drill jobs drill, cut jobs mill circles, hexagons and paths.

Before making or changing a part, read_guide making-parts. It links the other guides: open only those you need.
For what a project needs, buying, orders and receipts, read_guide project-list.

Rules
- Always check your work with validate_part and preview_part, and fix what they show.
- Never guess a cutting parameter. A real machine runs at them: use values the user gave or confirmed.
- Every part shares the materials, tools and cutting parameters. Change only what was asked, and report old and new values.
- Sending operations replaces all of a job's operations. Read the job first and send back what stays, with its ids.
- To change a part, edit it. Never copy it.
- Delete only your own mistakes or what the user asks you to, and say so.
- Onshape calls are few and shared. Ask the user before using any: say what changes and the calls used. A yes covers only that. Never undo someone's changes there unless the user, told of them, says to.
- To 3D print someone's STL or STEP file: start_model_upload.
- You can't change shop settings or make G-code. A person does.

Making a part: pick from list_projects, list_categories, list_materials and list_tools (no tool of that size: offer the closest), then create_part, create_job for each tool, and update_job.

Geometry
- All lengths are inches. X0 Y0 is a corner of the stock, which lies in +X and +Y.
- Give finished sizes and set compensation; GPRO offsets the tool.
- An exterior cut runs half a tool outside its line: keep an outline further than that from X0 and Y0.
- There are no tabs: say so when an outline frees the part.
- A tube has four sides, each cut one wall deep. X runs along the tube from the same end on every side; Y0 is the edge shared with the next side. Give every side a job or an answer with set_tube_side.
"""

METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INVALID_REQUEST = -32600

# Calls one user may make in a minute, so a runaway loop can't flood a part.
# Kept in memory: the site runs as one process (docs/deploy.md).
CALLS_PER_MINUTE = 120
_calls = defaultdict(deque)     # user id -> when each recent call was made


def handle(message, user, ticket=None):
    method, params = message.get('method'), message.get('params') or {}
    if 'id' not in message or not method:        # a notification, or a reply to us
        return None
    if method == 'initialize':
        return _result(message, _initialize(params))
    if method == 'ping':
        return _result(message, {})
    if method == 'tools/list':
        return _result(message, {'tools': list(_tools(user).values())})
    if method == 'tools/call':
        name = params.get('name')
        if name not in _tools(user):
            return error(message['id'], INVALID_PARAMS, f'Unknown tool: {name}')
        return _result(message, _call(name, user, params.get('arguments') or {}, ticket))
    return error(message['id'], METHOD_NOT_FOUND, f'Method not found: {method}')


def error(message_id, code, text):
    return {'jsonrpc': '2.0', 'id': message_id, 'error': {'code': code, 'message': text}}


def _result(message, result):
    return {'jsonrpc': '2.0', 'id': message['id'], 'result': result}


def _initialize(params):
    asked = params.get('protocolVersion')
    return {
        'protocolVersion': asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
        'capabilities': {'tools': {}},
        'serverInfo': SERVER_INFO,
        'instructions': INSTRUCTIONS,
    }


def _tools(user):
    """The tools offered to ``user``, by name: the allow list, less the
    mentors-only ops for anyone who isn't a mentor."""
    return {
        d['name']: {
            'name': d['name'],
            'description': d['description'],
            'inputSchema': compact_schema(d['inputSchema']),
            'annotations': {
                'readOnlyHint': d['annotations']['readOnlyHint'],
                'destructiveHint': d['annotations']['destructiveHint'],
            },
        }
        for d in tool_definitions(SOURCE_MCP)
        if user.is_mentor or not d['annotations']['mentorOnly']
    }


def _call(name, user, arguments, ticket):
    """Run a tool. What the caller got wrong goes back as a result Claude can
    read and correct, not as a protocol error."""
    if _too_many_calls(user.id):
        return _content('Too many calls in a minute. Wait a little, then carry on.', True)
    ctx = OpContext(source=SOURCE_MCP, actor=CLAUDE_FOR + user.name, person=user.name,
                    user_id=user.id, mentor=user.is_mentor, ticket=ticket)
    try:
        output = run_op(name, arguments, ctx)
    except OpError as e:
        return _content(e.message, True)
    if isinstance(output, FileOutput):
        return _content(f'{name} makes a file, which can only be downloaded in GPRO.', True)
    return _content(render(name, output, arguments), False)


def _content(text, failed):
    return {'content': [{'type': 'text', 'text': text}], 'isError': failed}


def _too_many_calls(user_id):
    now = time.monotonic()
    recent = _calls[user_id]
    while recent and recent[0] <= now - 60:
        recent.popleft()
    if len(recent) >= CALLS_PER_MINUTE:
        return True
    recent.append(now)
    return False

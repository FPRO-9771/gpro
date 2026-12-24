"""The Model Context Protocol, as much of it as a server offering only tools needs.

One JSON-RPC message in, one out, nothing kept between calls: `handle()` returns
the reply, or None for a message that expects none (a notification).

The tool list is generated from the op registry: `tool_definitions(SOURCE_MCP)`
is what is offered, and a call is `run_op()` as the signed-in user. Adding a
tool is adding an op's name to web/ops/mcp_allowlist.py.
"""
import json
import time
from collections import defaultdict, deque

from web.ops import SOURCE_MCP, FileOutput, OpContext, OpError, run_op, tool_definitions

PROTOCOL_VERSIONS = ('2025-11-25', '2025-06-18', '2025-03-26')   # newest first
SERVER_INFO = {'name': 'gpro', 'title': 'GPRO', 'version': '1.0.0'}
INSTRUCTIONS = (
    'GPRO holds the parts FPRO Robotics cuts on its CNC router and writes the G-code for them. '
    'A part is one piece of stock (a plate or a length of tube) with a material. A part has '
    'jobs, run in order; a job is one tool and one G-code program: a drill job holds drilled '
    'holes, a cut job holds circles, hexagons and paths milled with an end mill. Anything that '
    'needs another tool is another job. '
    'Everything is in inches. X0 Y0 is a corner of the stock, and the stock lies in +X and '
    '+Y from it. Hexagons are point-up and sized across the flats. For holes '
    'and outlines set compensation (interior for a hole, exterior to keep the piece) and give '
    'the finished size: GPRO offsets the tool. '
    'Sheet stock has no set size, so its outline in a drawing is the whole machine bed. '
    'A tube has four sides, each cut by itself, one wall deep, then the tube is rolled to the '
    'next. A job says which side it is on, 1 to 4 (1 and 3 are the wide sides). On every '
    'side X runs along the tube from the same end and Y across that side, and Y0 is the edge '
    'it shares with the next side. Decide every side: put jobs on it, or use set_tube_side to '
    "say it has no cuts or is the same as the opposite side (that side's cuts mirrored in Y, "
    'as for holes in line through the tube). A drawing of a tube shows the four sides one '
    'above another. '
    'An exterior outline is cut half a tool diameter outside its line, so an outline drawn '
    'on X0 or Y0 sends the tool to negative coordinates, which validation may allow: put the '
    'part in from the origin by more than that unless the user wants it on the corner, and '
    'say where you put it. A path is cut in the order of its points. Nothing holds a piece '
    'that is cut free (there are no tabs): say so when an outline frees the part. '
    'If the library has no tool of the size asked for, say so and offer the closest; file a '
    'part under a category from list_categories unless the user names a new one. '
    'To design a part: list_materials and list_tools to pick real ones, create_part, '
    'create_job for each tool, then update_job or save_part_jobs with the operations. Then '
    'check your own work every time: validate_part for errors and warnings, and preview_part '
    'for the drawing (an SVG; every shape carries the id of its job, operation and point), '
    'and fix what they show before telling the user it is done. '
    'Sending operations replaces all of a job\'s operations, so read the job first and send '
    'back what should stay, with its ids. '
    'Materials, tools and cutting parameters are one library shared by the whole team, and a '
    'change to it changes every part that uses it: change only what the user asked for, read '
    'the current values first, and tell the user the old and new values. Cutting parameters '
    'are speeds and feeds a real machine will run, so never guess one: use a value the user '
    'gave or confirmed. '
    'You cannot delete anything, change the machine or shop settings, or produce G-code: a '
    'person does those in GPRO, and a person runs the machine.'
)

METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INVALID_REQUEST = -32600

# Calls one user may make in a minute, so a runaway loop can't flood a part.
# Kept in memory: the site runs as one process (docs/deploy.md).
CALLS_PER_MINUTE = 120
_calls = defaultdict(deque)     # user id -> when each recent call was made


def handle(message, user):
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
        return _result(message, _call(name, user, params.get('arguments') or {}))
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
            'inputSchema': d['inputSchema'],
            'annotations': {
                'readOnlyHint': d['annotations']['readOnlyHint'],
                'destructiveHint': d['annotations']['destructiveHint'],
            },
        }
        for d in tool_definitions(SOURCE_MCP)
        if user.is_mentor or not d['annotations']['mentorOnly']
    }


def _call(name, user, arguments):
    """Run a tool. What the caller got wrong goes back as a result Claude can
    read and correct, not as a protocol error."""
    if _too_many_calls(user.id):
        return _content('Too many calls in a minute. Wait a little, then carry on.', True)
    ctx = OpContext(source=SOURCE_MCP, actor=f'Claude for {user.name}',
                    user_id=user.id, mentor=user.is_mentor)
    try:
        output = run_op(name, arguments, ctx)
    except OpError as e:
        return _content(e.message, True)
    if isinstance(output, FileOutput):
        return _content(f'{name} makes a file, which can only be downloaded in GPRO.', True)
    return _content(json.dumps(output.model_dump(mode='json'), separators=(',', ':')), False)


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

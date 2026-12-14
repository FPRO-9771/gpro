# Tool Types
TOOL_TYPE_DRILL = 'drill'
TOOL_TYPE_END_MILL_1FLUTE = 'end_mill_1flute'
TOOL_TYPE_END_MILL_2FLUTE = 'end_mill_2flute'

VALID_TOOL_TYPES = [TOOL_TYPE_DRILL, TOOL_TYPE_END_MILL_1FLUTE, TOOL_TYPE_END_MILL_2FLUTE]

# Cutting parameters: what a material stores for each tool type and tool size.
# This is the one definition of those fields. Forms, ops and both materials
# screens read it, so adding a parameter or a tool type is a change here only.
CUTTING_PARAMS = {
    'spindle_speed': {'label': 'Spindle Speed', 'unit': 'RPM', 'integer': True},
    'feed_rate': {'label': 'Feed Rate', 'unit': 'in/min', 'integer': False},
    'plunge_rate': {'label': 'Plunge Rate', 'unit': 'in/min', 'integer': False},
    'pecking_depth': {'label': 'Pecking Depth', 'unit': 'in', 'integer': False},
    'pass_depth': {'label': 'Pass Depth', 'unit': 'in', 'integer': False},
}

_FEEDS_AND_SPEEDS = ['spindle_speed', 'feed_rate', 'plunge_rate']

# Per tool type: its label, its cutting parameters in column order, which one
# is the depth taken per step, and what a step is called.
TOOL_TYPE_INFO = {
    TOOL_TYPE_DRILL: {
        'label': 'Drill Bits',
        'params': _FEEDS_AND_SPEEDS + ['pecking_depth'],
        'depth_param': 'pecking_depth',
        'step': 'peck',
    },
    TOOL_TYPE_END_MILL_1FLUTE: {
        'label': 'Single Flute End Mills',
        'params': _FEEDS_AND_SPEEDS + ['pass_depth'],
        'depth_param': 'pass_depth',
        'step': 'pass',
    },
    TOOL_TYPE_END_MILL_2FLUTE: {
        'label': 'Double Flute End Mills',
        'params': _FEEDS_AND_SPEEDS + ['pass_depth'],
        'depth_param': 'pass_depth',
        'step': 'pass',
    },
}

# Job Types
JOB_TYPE_DRILL = 'drill'
JOB_TYPE_CUT = 'cut'

VALID_JOB_TYPES = [JOB_TYPE_DRILL, JOB_TYPE_CUT]

# Which operation types a job of each type may hold, in the order they are run
OPERATION_TYPES_BY_JOB_TYPE = {
    JOB_TYPE_DRILL: ('drill',),
    JOB_TYPE_CUT: ('circle', 'hexagon', 'line'),
}

# Material Forms
MATERIAL_FORM_SHEET = 'sheet'
MATERIAL_FORM_TUBE = 'tube'

VALID_MATERIAL_FORMS = [MATERIAL_FORM_SHEET, MATERIAL_FORM_TUBE]

# Operation Types
OP_TYPE_SINGLE = 'single'
OP_TYPE_PATTERN_LINEAR = 'pattern_linear'
OP_TYPE_PATTERN_GRID = 'pattern_grid'

VALID_OPERATION_TYPES = [OP_TYPE_SINGLE, OP_TYPE_PATTERN_LINEAR, OP_TYPE_PATTERN_GRID]

# Line Types (for line cuts)
LINE_TYPE_START = 'start'
LINE_TYPE_STRAIGHT = 'straight'
LINE_TYPE_ARC = 'arc'

VALID_LINE_TYPES = [LINE_TYPE_START, LINE_TYPE_STRAIGHT, LINE_TYPE_ARC]

# G-code dialects: how one program is written down for a controller. The moves
# are the same in each (see docs/architecture/README-GCODE.md, "Dialects").
DIALECT_MACH3 = 'mach3'      # main.nc and numbered subroutine files, called with M98
DIALECT_GRBLHAL = 'grblhal'  # one program, every loop written out

VALID_DIALECTS = [DIALECT_MACH3, DIALECT_GRBLHAL]

# Machine controllers (MachineSettings.controller_type) and the dialect each takes
CONTROLLERS = {
    'mach3': {'label': 'Mach3', 'dialect': DIALECT_MACH3},
    'mach4': {'label': 'Mach4', 'dialect': DIALECT_MACH3},
    'grblhal': {'label': 'grblHAL', 'dialect': DIALECT_GRBLHAL},
    'grbl': {'label': 'GRBL', 'dialect': DIALECT_GRBLHAL},
    'linuxcnc': {'label': 'LinuxCNC', 'dialect': DIALECT_MACH3},
}


def dialect_for_controller(controller_type) -> str:
    """The dialect written for a controller. One not listed gets Mach3's."""
    return CONTROLLERS.get(controller_type or '', {}).get('dialect', DIALECT_MACH3)

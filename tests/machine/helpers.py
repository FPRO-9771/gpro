"""Shared by the machine tests: a status made by hand, and small programs."""
from datetime import datetime, timezone

from machine import rules
from machine.contract import (
    Activity, Axis, AxisKind, BoardInfo, Capabilities, InputKind, MachineInput,
    MachineKind, MachineStatus, Program, Spindle, State,
)

DIALECT = 'grblhal'


def program(gcode: str, name: str = 'test', dialect: str = DIALECT) -> Program:
    return Program(name=name, gcode=gcode, dialect=dialect)


# A few seconds of cutting: spindle on, down, a square, up, spindle off.
SQUARE = program('\n'.join([
    'G20 G90',
    'M3 S10000',
    'G0 X0.5 Y0.5',
    'G1 Z-0.1 F20',
    'G1 X1.5 F60',
    'G1 Y1.5',
    'G1 X0.5',
    'G1 Y0.5',
    'G0 Z0.2',
    'M5',
    'M30',
]), name='square')

# Long enough to interrupt: many slow moves.
LONG = program('\n'.join(
    ['G20 G90', 'M3 S10000'] + [f'G1 X{1 + i % 2} F30' for i in range(40)] + ['M5', 'M30']
), name='long')


def make_status(policy: rules.Policy = rules.Policy(), **changes) -> MachineStatus:
    """A status built by hand, with ``status.actions`` filled in by the rules.

    Starts as a still, connected, never-homed machine like ours. ``estop=True``
    presses the E-stop; ``capabilities`` takes a dict of changes.
    """
    capabilities = Capabilities(
        can_home=True, homes_one_axis_at_a_time=True, has_probe=False,
        has_overrides=True, can_check_program=True, dialect=DIALECT,
        travel={'x': 22.0, 'y': 32.0, 'z': 5.5, 'a': None},
        table={'x': [0.0, 22.0], 'y': [0.0, 32.0], 'z': [-5.5, 0.0]},
        spindle_range=[6000, 24000], careful_speed=30.0,
        top_speed={'x': 200.0, 'y': 200.0, 'z': 100.0, 'a': 3600.0}, held_jog_step=0.25,
    ).model_copy(update=changes.pop('capabilities', {}))
    estop = changes.pop('estop', False)
    names = ['x', 'y', 'z', 'a']
    fields = dict(
        state=State.READY, activity=Activity.NONE,
        axes=[Axis(name=n, kind=AxisKind.ROTARY if n == 'a' else AxisKind.LINEAR)
              for n in names],
        position={n: 0.0 for n in names}, machine_position={n: 0.0 for n in names},
        homed=False, position_trusted=False, work_zero_set={n: False for n in names},
        inputs=[MachineInput(name='X/Z limit', kind=InputKind.LIMIT, active=False),
                MachineInput(name='E-stop', kind=InputKind.ESTOP, active=estop)],
        spindle=Spindle(on=False, rpm=0), feed=0.0, capabilities=capabilities,
        board=BoardInfo(identity='by hand', kind=MachineKind.FAKE),
        as_of=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    fields.update(changes)
    status = MachineStatus(**fields)
    return status.model_copy(update={'actions': rules.availability(status, policy)})

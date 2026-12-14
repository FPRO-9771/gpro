"""The checks before a cut, as the agent makes them.

Above the line. The checks themselves are GPRO's one list
(``src/utils/program_checks.py``), the same list the site runs before a job
can be downloaded. Here the program is read from where the machine stands,
and the list is run with the numbers the machine knows: its spindle's range,
its top speed, and, once it has been homed, where work zero is on the table.

Every ``Machine`` calls ``checked`` when it is asked to run a program, so the
checks are made by the machine itself and cannot be got wrong, or left out, by
whoever built the program. ``machine/rules.py`` then refuses a program with a
fault, like any other refusal.
"""
from typing import List

from machine.contract import MachineStatus, Program
from src.utils.gcode_reader import ProgramPath, read_program
from src.utils.program_checks import ProgramLimits, check_program

LINEAR = 'xyz'


def read(program: Program, status: MachineStatus) -> ProgramPath:
    """The program's path, starting from where the machine is now."""
    start = tuple(status.position.get(axis, 0.0) for axis in LINEAR)
    return read_program(program.gcode, program.dialect, start=start)


def limits_of(status: MachineStatus) -> ProgramLimits:
    """The numbers this machine holds a program to. What it does not know (how
    thick the stock is, the shop's rapid clearance) the site has checked already."""
    capabilities = status.capabilities
    table = work_zero = None
    # Machine positions mean something only once the machine has been homed
    if status.homed and status.position_trusted:
        table = {axis: tuple(edges) for axis, edges in capabilities.table.items()
                 if edges and axis in LINEAR}
        work_zero = {axis: status.machine_position[axis] - status.position[axis]
                     for axis in table}
    top_speeds = [value for axis, value in capabilities.top_speed.items() if axis in LINEAR]
    return ProgramLimits(
        spindle_range=tuple(capabilities.spindle_range) if capabilities.spindle_range else None,
        max_feed=max(top_speeds) if top_speeds else None,
        max_height=capabilities.travel.get('z'),
        table=table,
        work_zero=work_zero,
    )


def checked(program: Program, status: MachineStatus) -> Program:
    """The program with its faults filled in by this machine, whatever it came with."""
    issues = check_program(read(program, status), limits_of(status))
    return program.model_copy(update={'faults': [
        issue.message if issue.line == 0 else str(issue) for issue in issues]})


def describe(program: Program, status: MachineStatus) -> List[str]:
    """What running a program is about to do, for a person to check by eye."""
    path = read(program, status)
    extent = path.extent()
    if extent is None:
        return ['The program makes no moves']
    lowest, highest = extent
    top_speed = max(value for axis, value in status.capabilities.top_speed.items()
                    if axis in LINEAR)
    return [
        'From work zero the tool will reach:',
        f"  X {lowest[0]:.3f} to {highest[0]:.3f}   Y {lowest[1]:.3f} to {highest[1]:.3f}   "
        f"Z {lowest[2]:.3f} to {highest[2]:.3f} (inches)",
        f'  About {path.seconds(top_speed) / 60:.1f} minutes, {path.line_count} lines',
    ]

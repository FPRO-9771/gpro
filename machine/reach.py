"""How far a program reaches: the space it covers and the time it takes.

Above the line. A machine works this out for itself when it is handed a
program, with GPRO's G-code reader (``src/utils/gcode_reader.py``), so the
table check in ``machine/rules.py`` cannot be got wrong by whoever built the
program. The command line uses the same to say what a run is about to do.
"""
from typing import Dict, List, Optional

from machine.contract import MachineStatus, Program
from src.utils.gcode_reader import ProgramPath, read_program

LINEAR = 'xyz'


def read(program: Program, status: MachineStatus) -> ProgramPath:
    """The program's path, starting from where the machine is now."""
    start = tuple(status.position.get(axis, 0.0) for axis in LINEAR)
    return read_program(program.gcode, program.dialect, start=start)


def reach_of(path: ProgramPath) -> Optional[Dict[str, List[float]]]:
    """Per axis, the lowest and highest work position a path reaches. None if it does not move."""
    extent = path.extent()
    if extent is None:
        return None
    lowest, highest = extent
    return {axis: [lowest[index], highest[index]] for index, axis in enumerate(LINEAR)}


def with_reach(program: Program, status: MachineStatus) -> Program:
    """The program with its reach worked out here, whatever it came with."""
    return program.model_copy(update={'reach': reach_of(read(program, status))})


def describe(program: Program, status: MachineStatus) -> List[str]:
    """What running a program is about to do, for a person to check by eye."""
    path = read(program, status)
    reach = reach_of(path)
    if reach is None:
        return ['The program makes no moves']
    top_speed = max(value for axis, value in status.capabilities.top_speed.items()
                    if axis in LINEAR)
    minutes = path.seconds(top_speed) / 60
    return [
        'From work zero the tool will reach:',
        f"  X {reach['x'][0]:.3f} to {reach['x'][1]:.3f}   "
        f"Y {reach['y'][0]:.3f} to {reach['y'][1]:.3f}   "
        f"Z {reach['z'][0]:.3f} to {reach['z'][1]:.3f} (inches)",
        f'  About {minutes:.1f} minutes, {path.line_count} lines',
    ]

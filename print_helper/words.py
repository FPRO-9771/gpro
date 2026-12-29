"""What a Bambu printer says, in plain words. It says it in numbers."""
from typing import Dict, List, Optional

OUTSIDE_SPOOL = 254

_STEPS = {
    0: 'Printing', 1: 'Leveling the bed', 2: 'Heating the bed', 3: 'Checking its motion', 4: 'Changing filament',
    7: 'Heating the nozzle', 8: 'Calibrating', 9: 'Scanning the bed', 13: 'Finding its position',
    14: 'Cleaning the nozzle', 16: 'Paused by a person', 22: 'Unloading filament',
    24: 'Loading filament',
}

# The few steps a print goes through, for GPRO to tick off. Seen on an A1: 2, 13, 24, 4, 3, 14, 13,
# then 0 with the first layer
_STAGES = {
    'warm': (2, 7, 13), 'load': (4, 22, 24), 'clean': (1, 3, 8, 9, 14),
}

# Only those seen for real, or that Bambu's own pages explain. Any other shows its code
_ERRORS = {
    '1200-8014': 'The printer can\'t tell which filament is in its print head. Do what its screen '
                 'says, then press Resume there.',
}


def step(state: Dict) -> Optional[str]:
    return _STEPS.get(state.get('stg_cur'))


def stage(state: Dict) -> Optional[str]:
    """Which of the steps to tick off it is on: warm, load, clean or print. None if it isn't clear."""
    if (state.get('layer_num') or 0) >= 1:
        return 'print'      # it may load and clean again between layers
    return next((name for name, steps in _STAGES.items() if state.get('stg_cur') in steps), None)


def _parts(number: int) -> str:
    return f'{number >> 16:04X}-{number & 0xFFFF:04X}'


def problem(state: Dict) -> Optional[str]:
    """Why the printer has stopped, or None if nothing is wrong."""
    error = state.get('print_error') or 0
    if not error:
        return None
    for warning in state.get('hms') or []:
        code = f'{_parts(warning.get("attr", 0))}-{_parts(warning.get("code", 0))}'
        # 1200-1x00-0002-0002: the motor of slot x + 1 can't turn
        if code.startswith('1200-1') and code.endswith('00-0002-0002') and code[6] in '0123':
            return (f'The filament in slot {int(code[6]) + 1} is tangled or stuck. Free it, then do what '
                    "the printer's screen says.")
        # 1200-2x00-0002-0006: slot x + 1 feeds, but the nozzle isn't putting it out
        if code.startswith('1200-2') and code.endswith('00-0002-0006') and code[6] in '0123':
            return (f'The filament in slot {int(code[6]) + 1} is not coming out of the nozzle properly. It may '
                    "be clogged. Do what the printer's screen says.")
    code = _parts(error)
    return _ERRORS.get(code) or f"The printer has stopped (code {code}). Its screen says what to do."


def _color(value: Optional[str]) -> Optional[str]:
    """RRGGBBAA to RRGGBB. Clear means it doesn't know."""
    value = (value or '').upper()
    return value[:6] if len(value) == 8 and value[6:] != '00' else None


def spools(state: Dict) -> List[Dict]:
    """The filament in the printer: what is on its AMS, or else the spool outside."""
    found = []
    units = (state.get('ams') or {}).get('ams') or []
    for unit in units:
        for tray in unit.get('tray') or []:
            if tray.get('tray_type') is None:       # an empty slot
                continue
            number = int(unit['id']) * 4 + int(tray['id'])
            found.append(_spool(number, f'Slot {number + 1}', tray))
    if not units:
        found.append(_spool(OUTSIDE_SPOOL, 'The spool on the printer', state.get('vt_tray') or {}))
    return found


def _spool(number: int, where: str, tray: Dict) -> Dict:
    kind = tray.get('tray_sub_brands') or tray.get('tray_type')
    return {'id': number, 'name': f'{where}: {kind}'[:60] if kind else where,
            'type': tray.get('tray_type') or None, 'color': _color(tray.get('tray_color'))}

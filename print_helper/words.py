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

_RESUME = "Then press Resume on the printer's screen."
_MENTOR = 'Ask a mentor to look at it.'
_NOZZLE = f'The nozzle is hot: ask a mentor to clean it. {_RESUME}'
_CARD = 'Ask a mentor to check the memory card in the printer. Then send it again.'
_OFF_NOW = 'Switch the printer off at the back NOW, and get a mentor. Don\'t turn it on again.'

# What is wrong, and what to do, for the codes someone in the lab could meet. In our own words, from
# Bambu Studio's list for the A1. Any other shows its code, and GPRO links to Bambu's help
_ERRORS = {
    '0300-4006': ('The nozzle is clogged.', _NOZZLE),
    '0300-4008': ('It could not change the filament.', f'See that the spool turns freely and its tube is pushed in. {_RESUME}'),
    '0300-8000': ('It paused, and doesn\'t say why.', 'If the print looks fine, press Resume on the printer\'s screen.'),
    '0300-8001': ('Someone paused it.', 'Press Resume on the printer\'s screen to carry on.'),
    '0300-8003': ('The print has come loose and is making spaghetti.', 'Press Stop on the printer, clear the bed when it is cool, and print it again.'),
    '0300-8004': ('It has run out of filament.', f'Put in a new spool of the same kind. {_RESUME}'),
    '0300-8005': ('The front cover of the print head has come off.', f'Put the cover back on: it is held by magnets. {_RESUME}'),
    '0300-8006': ('It can\'t see the plate on the bed.', f'Put the plate on straight, with all four corners lined up. {_RESUME}'),
    '0300-8007': ('It lost power in the middle of the print.', 'If the part is still stuck to the bed, press Resume on its screen. If not, press Stop and print it again.'),
    '0300-8008': ('The nozzle can\'t stay at the right temperature.', f'Don\'t touch the nozzle: it may be hot. {_MENTOR} Its rubber cover may be loose or missing.'),
    '0300-8009': ('The bed can\'t stay at the right temperature.', _MENTOR),
    '0300-800C': ('Something is stopping the print head or bed from moving.', f'Look for anything in the way, and take it out. {_RESUME}'),
    '0300-800D': ('The filament is not coming out properly.', f'See that the spool turns freely. If it does, the nozzle may be clogged. {_MENTOR}'),
    '0300-800E': ('It can\'t find the print file.', _CARD),
    '0300-8010': ('A fan in the print head isn\'t working properly.', _MENTOR),
    '0300-8014': ('There is filament stuck on the nozzle, or the plate isn\'t on properly.', f'Put the plate on straight. {_NOZZLE}'),
    '0300-8016': ('The nozzle is clogged.', _NOZZLE),
    '0300-8017': ('There is something on the bed.', f'Clear the bed. {_RESUME}'),
    '0300-8019': ('It can\'t find the plate on the bed.', f'Put the plate on straight, with nothing under it. {_RESUME}'),
    '0300-806E': ('The nozzle is overheating.', _OFF_NOW),
    '0300-806F': ('The bed is overheating.', _OFF_NOW),
    '0500-400C': ('It has no memory card.', _CARD),
    '0500-4015': ('Its memory card is full.', _CARD),
    '0500-8013': ('It can\'t find the print file.', _CARD),
    '0500-C010': ('It can\'t read its memory card.', _CARD),
    '1200-8014': ('It can\'t tell which filament is in its print head.', f'Ask a mentor to clear the print head. {_RESUME}'),
}
_URGENT = ('0300-806E', '0300-806F')


def step(state: Dict) -> Optional[str]:
    return _STEPS.get(state.get('stg_cur'))


def stage(state: Dict) -> Optional[str]:
    """Which of the steps to tick off it is on: warm, load, clean or print. None if it isn't clear."""
    if (state.get('layer_num') or 0) >= 1:
        return 'print'      # it may load and clean again between layers
    return next((name for name, steps in _STAGES.items() if state.get('stg_cur') in steps), None)


def _parts(number: int) -> str:
    return f'{number >> 16:04X}-{number & 0xFFFF:04X}'


def problem(state: Dict) -> Dict:
    """
    Why the printer has stopped, for GPRO to show. Empty if nothing is wrong.

    Returns:
        'problem', what is wrong; 'fix', what to do; Bambu's 'code'; and 'urgent', if it is dangerous
    """
    error = state.get('print_error') or 0
    if not error:
        return {}
    code = _parts(error)
    what, fix = _ERRORS.get(code) or (
        'The printer has stopped.', "Its own screen says what to do. If you aren't sure, ask a mentor.")
    for warning in state.get('hms') or []:
        said = f'{_parts(warning.get("attr", 0))}-{_parts(warning.get("code", 0))}'
        if said[6] not in '0123':
            continue
        slot = int(said[6]) + 1
        if said.startswith('1200-1') and said.endswith('00-0002-0002'):     # that slot's motor can't turn
            what = f'The filament in slot {slot} is tangled or stuck.'
            fix = f'Untangle the spool so that it turns freely, and push its tube in at both ends. {_RESUME}'
            break
        if said.startswith('1200-2') and said.endswith('00-0002-0006'):     # it feeds, but nothing comes out
            what = f'The filament in slot {slot} is not coming out of the nozzle properly.'
            fix = f'See that the spool turns freely. If it does, the nozzle may be clogged. {_MENTOR}'
            break
    return {'problem': what, 'fix': fix, 'code': code, 'urgent': code in _URGENT}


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

"""What to change in Onshape so that a part already there matches GPRO again.

What was sent last is kept (the link's ``sent``), so finding what has changed
costs no calls. It is plain JSON:

    features   the features as sent, in order, each with the id Onshape gave it
    keys       for each sketch, which cut in GPRO each of its entities is
    origin     the point of the GPRO part that is at 0,0 in Onshape
    next       a number for the next new entity, so that none is used twice

**Entities keep their ids.** A mate in an assembly holds on to an entity's id.
If a hole's id came to mean a different hole, the mate would move to that hole,
and Onshape would still call it OK (tried 26 December 2026). So a new drawing
is matched to the old one, entity by entity, and an id that is no longer used
is never given to anything else: the mate then shows an error, as it should.
"""
import math
import re
from collections import Counter
from typing import Dict, List, NamedTuple, Optional, Tuple

INCH = 0.0254
CLOSE = 0.0001 * INCH        # metres: this near is the same place
SAME_ANGLE = 1e-6

_CHECKED = ('operationType', 'endBound', 'depth', 'oppositeDirection', 'startOffset',
            'startOffsetDistance', 'startOffsetOppositeDirection', 'defaultScope')
_SKETCH = 'BTMSketch-151'
_ETCHED = 'pockets or etching changed'


class Change(NamedTuple):
    """One call to make: 'replace' or 'delete' the feature ``id``, or 'add' one."""
    action: str
    name: str
    feature: Optional[Dict] = None
    id: Optional[str] = None


class Update(NamedTuple):
    changes: List[Change]
    said: List[str]         # What is different, in words for people
    sent: Dict              # What ``sent`` will be. Features to be added have no id yet
    disturbed: int          # Entities that are new or in a new place


# --- Reading a feature, whether we wrote it or Onshape gave it back ---

def _shape(entity: Dict) -> Tuple:
    """(kind, numbers in metres, angles) of a sketch entity."""
    g = entity['geometry']
    if 'radius' in g:
        if entity['btType'] == 'BTMSketchCurve-4':
            return 'circle', (g['xCenter'], g['yCenter'], g['radius']), ()
        ends = [(g['xCenter'] + g['radius'] * math.cos(t), g['yCenter'] + g['radius'] * math.sin(t))
                for t in (entity['startParam'], entity['endParam'])]
        return 'arc', (g['xCenter'], g['yCenter'], *ends[0], *ends[1]), ()
    if 'pntX' in g:
        ends = [(g['pntX'] + t * g['dirX'], g['pntY'] + t * g['dirY'])
                for t in (entity['startParam'], entity['endParam'])]
        return 'line', (*ends[0], *ends[1]), ()
    return g['btType'], (), ()      # Something a person drew


def _values(feature: Dict) -> Dict:
    """The settings of an extrude that say what it makes."""
    found = {p['parameterId']: p.get('expression') if 'expression' in p else p.get('value')
             for p in feature.get('parameters', [])}
    # A box that isn't ticked may be left out or be false
    return {name: found.get(name) or None for name in _CHECKED}


def _near(one: Tuple, other: Tuple) -> bool:
    return len(one) == len(other) and all(abs(a - b) < CLOSE for a, b in zip(one, other))


def same(one: Dict, other: Dict) -> bool:
    """Whether two versions of a feature make the same thing, with the same ids."""
    if one['name'] != other['name'] or bool(one.get('suppressed')) != bool(other.get('suppressed')):
        return False
    if one['btType'] != _SKETCH:
        return _values(one) == _values(other)
    # Dimensions someone has added would be lost if it were replaced
    if len(one.get('constraints') or []) != len(other.get('constraints') or []):
        return False
    a, b = ({e['entityId']: _shape(e) for e in feature['entities']} for feature in (one, other))
    return a.keys() == b.keys() and all(a[k][0] == b[k][0] and _near(a[k][1], b[k][1]) for k in a)


# --- Keeping entities' ids ---

def _places(entity: Dict) -> Tuple:
    """Where it is, without a circle's size: a hole that is drilled bigger is the same hole."""
    kind, numbers, _ = _shape(entity)
    return kind, numbers[:2] if kind == 'circle' else numbers


def _moved(place: Tuple, dx: float) -> Tuple:
    kind, numbers = place
    return kind, tuple(n + dx if i % 2 == 0 else n for i, n in enumerate(numbers))


def _grid(place: Tuple) -> Tuple:
    return place[0], round(place[1][0] / CLOSE / 4), round(place[1][1] / CLOSE / 4)


def _match(old: List[Dict], new: List[Dict], dx: float = 0.0) -> Dict[int, str]:
    """{position in new: id} of entities in the same place as an old one, ``dx`` along."""
    index = {}
    for entity in old:
        index.setdefault(_grid(_places(entity)), []).append(entity)
    found, used = {}, set()
    for i, entity in enumerate(new):
        place = _moved(_places(entity), dx)
        kind, gx, gy = _grid(place)
        for candidate in (c for ox in (-1, 0, 1) for oy in (-1, 0, 1)
                          for c in index.get((kind, gx + ox, gy + oy), ())):
            if candidate['entityId'] not in used and _near(_places(candidate)[1], place[1]):
                found[i] = candidate['entityId']
                used.add(candidate['entityId'])
                break
    return found


def _on_one_line(a: Tuple, b: Tuple) -> bool:
    """Whether two straight edges lie along the same line and share some of it."""
    (ax, ay, bx, by), (cx, cy, dx, dy) = a, b
    length = math.hypot(bx - ax, by - ay)
    if not length:
        return False
    ux, uy = (bx - ax) / length, (by - ay) / length
    if any(abs((x - ax) * uy - (y - ay) * ux) > CLOSE for x, y in ((cx, cy), (dx, dy))):
        return False
    spans = sorted((x - ax) * ux + (y - ay) * uy for x, y in ((cx, cy), (dx, dy)))
    return min(length, spans[1]) - max(0.0, spans[0]) > CLOSE


def _rename(entity: Dict, name: str) -> Dict:
    entity = {**entity, 'entityId': name}
    if 'startPointId' in entity:
        entity.update(startPointId=f'{name}.start', endPointId=f'{name}.end')
    if 'centerId' in entity:
        entity['centerId'] = f'{name}.center'
    return entity


def _keep_ids(old: Dict, new: Dict, old_keys: Dict, dxs: Tuple, counter: List[int]) -> Dict:
    """The new sketch, its entities named as the old one's were wherever they are the same."""
    before, after = old['entities'], new['entities']
    names = max((_match(before, after, dx) for dx in dxs), key=len)
    free = {e['entityId']: e for e in before if e['entityId'] not in names.values()}

    def take(i, name):
        names[i] = name
        del free[name]

    # An edge made longer or shorter
    for i, entity in enumerate(after):
        if i not in names and _shape(entity)[0] == 'line':
            for name, candidate in free.items():
                if _shape(candidate)[0] == 'line' and _on_one_line(
                        _shape(candidate)[1], _shape(entity)[1]):
                    take(i, name)
                    break
    # The same cut in GPRO, moved
    by_key = {old_keys[name]: name for name in free if name in old_keys}
    for i, entity in enumerate(after):
        name = by_key.get(entity.get('_key'))
        if i not in names and name in free and _shape(free[name])[0] == _shape(entity)[0]:
            take(i, name)

    entities = []
    for i, entity in enumerate(after):
        if i not in names:
            names[i] = f'n{counter[0]}'
            counter[0] += 1
        entities.append(_rename(entity, names[i]))
    return {**new, 'entities': entities}


# --- A first send ---

def clean(features: List[Dict]) -> Tuple[List[Dict], Dict]:
    """Features ready to send, and {sketch name: {entity id: the cut in GPRO it is}}."""
    keys, cleaned = {}, []
    for definition in features:
        feature = definition['feature']
        if feature['btType'] == _SKETCH:
            keys[feature['name']] = {e['entityId']: e['_key'] for e in feature['entities'] if '_key' in e}
            feature = {**feature, 'entities': [
                {k: v for k, v in e.items() if k != '_key'} for e in feature['entities']]}
        cleaned.append({**definition, 'feature': feature})
    return cleaned, keys


def as_sent(features: List[Dict], ids: Dict[str, str], keys: Dict, origin) -> Dict:
    """What to keep after a first send. ``ids`` is the id Onshape gave each feature, by name."""
    return {'features': [{'id': ids[d['feature']['name']], 'feature': d['feature']} for d in features],
            'keys': keys, 'origin': list(origin), 'next': 1}


def adopt(read: Dict, names: List[str]) -> Optional[Dict]:
    """``sent`` for a part sent before GPRO kept it, from the features Onshape has. None
    if they aren't ones GPRO made."""
    ours = re.compile(r'^(Plate|Tube|Tube section|More holes \d+|Pocket [\d.e-]+ deep( \d+)?|'
                      r'Side [1-4] (holes|pocket [\d.e-]+ deep)( \d+)?)( sketch)?$')
    features = [{'id': f['featureId'], 'feature': f} for f in read['features'] if ours.match(f['name'])]
    if not {f['feature']['name'] for f in features} & set(names):
        return None
    return {'features': features, 'keys': {}, 'origin': None, 'next': 1}


# --- An update ---

def plan(sent: Dict, features: List[Dict], origin, dxs: Tuple = (0.0,)) -> Update:
    """
    The calls that turn what was sent into ``features``.

    Args:
        features: What the part is now, from plate_features or tube_features
        dxs: How far along X, in metres, things in the same place may have moved: a tube is
            measured from its end, which moves if the tube is cut at a different place
    """
    old = {f['feature']['name']: f for f in sent['features']}
    counter = [sent['next']]
    pairs, taken = {}, set()
    names = [d['feature']['name'] for d in features]
    for name in names:
        if name in old:
            pairs[name] = old[name]
            taken.add(name)

    def kind(name):     # 'Side 1 pocket 0.1 deep sketch' and '... 0.2 deep sketch' are one kind
        return re.sub(r'(?<=ocket )[\d.e-]+| \d+(?= sketch$|$)', '', name)
    for name in names:
        if name not in pairs:
            rest = next((o for o in old if o not in taken and kind(o) == kind(name)), None)
            if rest:
                pairs[name] = old[rest]
                taken.add(rest)

    changes, kept, keys, said, disturbed = [], [], {}, [], 0
    for definition in features:
        feature = definition['feature']
        name, before = feature['name'], pairs.get(feature['name'])
        if feature['btType'] == _SKETCH:
            named = (_keep_ids(before['feature'], feature, sent['keys'].get(before['feature']['name'], {}),
                               dxs, counter) if before else feature)
            keys[name] = {e['entityId']: e['_key'] for e in named['entities'] if '_key' in e}
            places = {e['entityId']: _places(e) for e in before['feature']['entities']} if before else {}
            disturbed += sum(not _near(places.get(e['entityId'], ('', ()))[1], _places(e)[1])
                             for e in named['entities'])
            feature = {**named, 'entities': [
                {k: v for k, v in e.items() if k != '_key'} for e in named['entities']]}
        if not before:
            changes.append(Change('add', name, {**definition, 'feature': feature}))
        elif not same(before['feature'], feature):
            changes.append(Change('replace', name, {**definition, 'feature': feature}, before['id']))
        # One label can take several sketches, which is no news the second time
        said += [words for words in _in_words(before and before['feature'], feature)
                 if words not in said or not words.endswith(_ETCHED)]
        kept.append({'id': before and before['id'], 'feature': feature})
    # What uses a sketch goes before the sketch
    for gone in reversed([f for f in sent['features'] if f['feature']['name'] not in taken]):
        changes.append(Change('delete', gone['feature']['name'], None, gone['id']))
        said += [words for words in _in_words(gone['feature'], None)
                 if words not in said or not words.endswith(_ETCHED)]
    return Update(changes, said, {'features': kept, 'keys': keys, 'origin': list(origin),
                                  'next': counter[0]}, disturbed)


def edited(sent: Dict, read: Dict) -> List[str]:
    """Which of our features someone has changed or deleted in Onshape since."""
    now = {f['featureId']: f for f in read['features']}
    return [f['feature']['name'] for f in sent['features']
            if f['id'] not in now or not same(f['feature'], now[f['id']])]


# --- In words ---

def _size(metres: float) -> str:
    return f'{round(metres / INCH, 4):g}"'


def _inches(expression: str) -> str:
    return f'{float(expression.split()[0]):g}"'


def _count(n: int, what: str) -> str:
    return f'{n} {what}{"s" if n != 1 else ""}'


def _in_words(old: Optional[Dict], new: Optional[Dict]) -> List[str]:
    feature = new or old
    where = re.match(r'Side [1-4]', feature['name'])
    where = f'{where[0]}: ' if where else ''
    if feature['btType'] != _SKETCH:
        if not old or not new or _values(old) == _values(new):
            return []       # Its sketch says it
        a, b = _values(old)['depth'], _values(new)['depth']
        what = {'Plate': 'thickness', 'Tube': 'length'}.get(feature['name'], 'depth')
        return [f'{where}{what} {_inches(a)} to {_inches(b)}'] if a != b else []

    a, b = ({e['entityId']: _shape(e) for e in f['entities']} if f else {} for f in (old, new))
    said, both = [], a.keys() & b.keys()
    hole = 'pocket' if 'ocket' in feature['name'] else 'hole'
    resized = Counter((_size(2 * a[k][1][2]), _size(2 * b[k][1][2])) for k in both
                      if a[k][0] == b[k][0] == 'circle' and abs(a[k][1][2] - b[k][1][2]) > CLOSE)
    said += [f'{where}{_count(n, hole)} {x} to {y}' for (x, y), n in resized.items()]
    for ids, source, word in ((b.keys() - a.keys(), b, 'added'), (a.keys() - b.keys(), a, 'removed')):
        holes = sum(source[k][0] == 'circle' for k in ids)
        if holes:
            said.append(f'{where}{_count(holes, hole)} {word}')
    moved = sum(a[k][0] == b[k][0] == 'circle' and not _near(a[k][1][:2], b[k][1][:2]) for k in both)
    if moved:
        said.append(f'{where}{_count(moved, hole)} moved')
    straight = {k: v for k, v in a.items() if v[0] != 'circle'}, {k: v for k, v in b.items() if v[0] != 'circle'}
    if straight[0].keys() != straight[1].keys() or any(
            not _near(straight[0][k][1], straight[1][k][1]) for k in straight[0]):
        said.append(where + (_ETCHED if hole == 'pocket' else 'section changed' if feature['name'] == 'Tube section'
                             else 'outline or cutouts changed'))
    return said

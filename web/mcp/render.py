"""What a tool says, made short: its input schema, and its answer as Markdown.

Every answer has the same few parts, so Claude reads one format:

- a record is ``key: value`` lines, leaving out what is empty;
- a list of records is a table, leaving out columns that are all empty;
- a part or job is read in full by the read tools. A write answers with a
  summary: ids, and what is now set;
- operations are the one thing left as JSON, a line each without defaults,
  because Claude has to send them back in that shape.

An op's output model picks its renderer from ``_RENDERERS``. One that isn't
there gets ``_record``, which suits any flat record or list of them, so a new
op needs nothing here unless its answer is nested or wordy.

Only MCP uses this. The web pages and the JSON API get the op's output as it is.
"""
import json
import re
from collections import Counter
from typing import Any, Dict, Iterable, List, Optional
from xml.etree import ElementTree

from src.constants import CUTTING_PARAMS
from web.ops import OpKind, get_op
from web.ops.build_list import BoughtItem, BoughtItemList, BuildList, Change, LineHistory, RecentChanges
from web.ops.documents import Document, DocumentList, DocumentUploadAddress
from web.ops.core import OpOutput
from web.ops.gcode import JobValidation, PartPreview, PartValidation, Preview, ValidationResult
from web.ops.guides import Guide, GuideList
from web.ops.jobs import Job, JobList
from web.ops.library import CuttingParamsTable, Material, MaterialList
from web.ops.onshape import OnshapeDocument, OnshapeListing, OnshapePart
from web.ops.onshape_export import OnshapeLink, OnshapeUpdateCheck, OnshapeUpdated, OnshapeUploadCheck
from web.ops.parts import Part, PartList
from web.ops.print_runs import PrinterStatusList
from web.ops.printing import ModelUploadAddress, PrintedFromFile, PrintedPart, PrintedPartList, PrintedTab, PrintsChecked, PrintsOfTab
from web.services.onshape_export_service import UNSEEN
from web.services.preview_service import UNITS_PER_INCH


# --- Input schemas ---

def compact_schema(schema: Dict[str, Any]) -> Dict[str, Any]:
    """A pydantic JSON Schema without what a reader gains nothing from: titles,
    null defaults, class docstrings, and a wordier 'or null'."""
    result = _compact(schema)
    result.pop('description', None)
    for definition in result.get('$defs', {}).values():
        definition.pop('description', None)
    return result


def _compact(node: Any) -> Any:
    if isinstance(node, list):
        return [_compact(item) for item in node]
    if not isinstance(node, dict):
        return node
    result = {}
    for key, value in node.items():
        if key in ('properties', '$defs'):      # names chosen by us, not schema keywords
            result[key] = {name: _compact(item) for name, item in value.items()}
        elif key in ('title', 'discriminator') or (key == 'default' and value is None):
            continue
        else:
            result[key] = value if key in ('default', 'enum', 'const') else _compact(value)
    if 'const' in result:
        result.pop('type', None)
    return _merge_null(result)


def _merge_null(node: Dict[str, Any]) -> Dict[str, Any]:
    """Write {'anyOf': [X, null]} as X with null among its types, where X has one type."""
    options = node.get('anyOf', [])
    if len(options) != 2 or options[1] != {'type': 'null'} or not isinstance(options[0].get('type'), str):
        return node
    option = {**options[0], 'type': [options[0]['type'], 'null']}
    if 'enum' in option:
        option['enum'] = [*option['enum'], None]
    return {**option, **{key: value for key, value in node.items() if key != 'anyOf'}}


# --- Answers ---

def render(name: str, output: OpOutput, arguments: Dict[str, Any]) -> str:
    """The answer of the op ``name``, called with ``arguments``, as Markdown."""
    renderer = _RENDERERS.get(type(output), _record)
    return renderer(output, get_op(name).kind is OpKind.READ, arguments)


def _value(value: Any) -> str:
    """A value on one line, safe in a table cell."""
    if value is None:
        return ''
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, (dict, list)):
        value = _json(value)
    return ' '.join(str(value).split()).replace('|', '\\|')


def _json(value: Any) -> str:
    return json.dumps(_whole_numbers(value), separators=(',', ':'), ensure_ascii=False)


def _whole_numbers(value: Any) -> Any:
    """2.0 as 2, all the way down."""
    if isinstance(value, dict):
        return {key: _whole_numbers(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_whole_numbers(item) for item in value]
    return int(value) if isinstance(value, float) and value.is_integer() else value


def _lines(record: Dict[str, Any]) -> List[str]:
    return [f'{key}: {_value(value)}' for key, value in record.items() if value not in (None, '')]


def _table(rows: Iterable[Dict[str, Any]]) -> List[str]:
    """Rows with the same keys as a table; a column that is all empty is left out."""
    rows = list(rows)
    if not rows:
        return ['none']
    columns = [key for key in rows[0] if any(row[key] not in (None, '') for row in rows)]
    return ['|'.join(columns), '|'.join('-' for _ in columns),
            *('|'.join(_value(row[key]) for key in columns) for row in rows)]


def _text(lines: Iterable[str]) -> str:
    return '\n'.join(lines)


def _guide(output: Guide, read: bool, arguments: Dict) -> str:
    """Markdown already."""
    return output.markdown


def _guides(output: GuideList, read: bool, arguments: Dict) -> str:
    """Without what only the page for people needs."""
    return _text([output.intro, '', *_table(
        [guide.model_dump(include={'name', 'title', 'when', 'draft'}) for guide in output.guides])])


def _record(output: OpOutput, read: bool, arguments: Dict) -> str:
    """Any flat record, with its lists as tables."""
    data = output.model_dump(mode='json')
    tables = {key: value for key, value in data.items()
              if isinstance(value, list) and all(isinstance(item, dict) for item in value)}
    lines = _lines({key: value for key, value in data.items() if key not in tables})
    for key, rows in tables.items():
        if len(data) > 1:
            lines.append(f'## {key}')
        lines += _table(rows)
    return _text(lines)


# --- 3D printers ---

def _printers(output: PrinterStatusList, read: bool, arguments: Dict) -> str:
    """Each printer in turn, its print and spools a line each, then the Macs."""
    lines = []
    for printer in output.printers:
        data = printer.model_dump(mode='json', exclude={'name', 'spools', 'run', 'last'})
        if not data['urgent']:
            del data['urgent']
        lines += [f'## {printer.name}', *_lines(data)]
        for label, run in (('printing_now', printer.run), ('last_print', printer.last)):
            if run:
                lines.append(f'{label}: ' + ', '.join(_lines(run.model_dump(
                    mode='json', include={'part_name', 'printed_part_id', 'state', 'problem', 'sent_by', 'changed_at'}))))
        if printer.spools:
            lines.append('spools: ' + '; '.join(_value(spool.name) for spool in printer.spools))
    return _text([*(lines or ['No printers have been added.']), '## lab_macs', *_table(
        [helper.model_dump(mode='json', exclude={'id'}) for helper in output.helpers])])


# --- Library ---

def _params_rows(standards: Dict) -> List[Dict]:
    return [{'tool_type': tool_type, 'size': size,
             **{name: params.get(name) for name in CUTTING_PARAMS}}
            for tool_type, sizes in standards.items() for size, params in sizes.items()]


def _material(material: Material, read: bool, arguments: Dict) -> str:
    return _text([*_lines(material.model_dump(exclude={'gcode_standards'})),
                  '## Cutting parameters', *_table(_params_rows(material.gcode_standards))])


def _materials(output: MaterialList, read: bool, arguments: Dict) -> str:
    """Which tools have cutting parameters, but not the numbers: get_material has those."""
    return _text(_table({
        **material.model_dump(exclude={'gcode_standards'}),
        'tools_with_params': '; '.join(
            f"{tool_type} {' '.join(sizes)}"
            for tool_type, sizes in material.gcode_standards.items() if sizes),
    } for material in output.materials))


def _params_table(output: CuttingParamsTable, read: bool, arguments: Dict) -> str:
    """Every material and tool that has parameters; after a change, only those changed."""
    rows = [{'material_id': material.id, **row,
             'cut_depth': material.cut_depths.get(row['tool_type'], {}).get(row['size'])}
            for material in output.materials for row in _params_rows(material.gcode_standards)]
    if not read:
        changed = {(change['material_id'], change['tool_type'], change['size'])
                   for change in arguments['changes']}
        rows = [row for row in rows if (row['material_id'], row['tool_type'], row['size']) in changed]
    units = ', '.join(f"{name} {info['unit']}" for name, info in CUTTING_PARAMS.items())
    return _text([f'Units: {units}, cut_depth in. '
                  'A pair not listed has no parameters.', *_table(rows)])


# --- Parts and jobs ---

# How a part stands with Onshape, as said in a list
_ONSHAPE = {'current': 'up to date', 'changed': 'out of date', 'imported': 'imported from there',
            'unfinished': 'upload did not finish', 'unknown': 'may be out of date'}

def _parts(output: PartList, read: bool, arguments: Dict) -> str:
    return _text(_table({
        'id': part.id, 'name': part.name, 'project': part.project.name, 'category': part.category.name,
        'material_id': part.material_id, 'working_length': part.working_length,
        'jobs': part.job_count, 'onshape': _ONSHAPE.get(part.onshape),
        'modified': part.modified_at.date().isoformat() if part.modified_at else None,
    } for part in output.parts))


def _part(part: Part, read: bool, arguments: Dict) -> str:
    lines = _lines({
        'id': part.id, 'name': part.name, 'season': part.season.name,
        'project': part.project.name, 'category': part.category.name, 'material_id': part.material_id,
        'working_length': part.working_length, 'tube_axis': part.tube_axis,
        'onshape': ': '.join(filter(None, (_ONSHAPE.get(part.onshape), ', '.join(part.onshape_changes))))
        or 'not sent'})
    if part.tube_sides:
        lines += ['## Tube sides', *_table({
            'side': side.side, 'width': side.width, 'jobs': side.job_count,
            'answer': side.answer or 'undecided'} for side in part.tube_sides)]
    return _text([*lines, *_jobs(part.jobs, read)])


def _jobs(jobs: List[Job], full: bool) -> List[str]:
    """A part's jobs, in run order: each in full, or a line each."""
    if full and jobs:
        return [line for number, job in enumerate(jobs, 1)
                for line in (f'## Job {number}', *_job_lines(job, True))]
    return ['## Jobs, in run order', *_table({
        'id': job.id, 'name': job.name, 'job_type': job.job_type, 'tool_id': job.tool_id,
        'tube_side': job.tube_side, 'operations': len(job.operations)} for job in jobs)]


def _job_list(output: JobList, read: bool, arguments: Dict) -> str:
    return _text(_jobs(output.jobs, read))


def _job(job: Job, read: bool, arguments: Dict) -> str:
    return _text([f'part_id: {job.part_id}', *_job_lines(job, read)])


def _job_lines(job: Job, full: bool) -> List[str]:
    lines = _lines(job.model_dump(include={'id', 'name', 'job_type', 'tool_id', 'tube_side'}))
    if full:
        operations = [_operation(operation) for operation in job.operations] or ['none']
    else:
        operations = _table({'id': operation.id, 'type': operation.type, 'label': operation.label,
                             'points': len(operation.points)} for operation in job.operations)
    return [*lines, 'operations:', *operations]


def _operation(operation: Any) -> str:
    """One operation as update_job takes it. Compensation is said even when it is
    the default: a cut on the wrong side of the line is a ruined part."""
    data = operation.model_dump(exclude_defaults=True)
    if hasattr(operation, 'compensation'):
        data['compensation'] = operation.compensation
    return _json(data)


# --- What a project needs ---

def _build_list(output: BuildList, read: bool, arguments: Dict) -> str:
    """A row for each line, then orders people have started, those placed with what is still to come,
    and prints to count."""
    used = Counter(line.name for line in output.lines)
    # The same screw may be needed in two folders, and each has its own bin
    names = {line.id: line.name if used[line.name] == 1 else f'{line.name} ({line.category.name})'
             for line in output.lines}
    lines = [*_lines({'project': output.project.name}),
             'have is how many are in the bin. to_get is still to make, or to buy if nobody is ordering it.', *_table({
                 **line.model_dump(include={'kind', 'id', 'name'}), 'category': line.category.name,
                 **line.model_dump(include={'need', 'unit', 'have', 'on_order', 'to_get'}),
                 'from_before_it_changed': line.from_before or None, 'check_lab_first': line.check_lab or None,
                 **line.model_dump(include={'ordering_by', 'store', 'url', 'note', 'asked_by'})}
                 for line in output.lines)]
    if output.carts:
        lines += ['## Started, not placed yet', *_table({
            'order_id': order.id, 'store': order.store, 'by': order.by, 'since': order.started_at.date().isoformat(),
            'items': '; '.join(names[line.item_id] for line in order.lines)} for order in output.carts)]
    if output.orders:
        lines += ['## On order', *_table({
            'order_id': order.id, 'store': order.store, 'number': order.number, 'by': order.by, 'placed': order.placed_at.date().isoformat(),
            'still_to_come': '; '.join(f'{line.quantity - line.came} {names[line.item_id]}' for line in order.lines)}
            for order in output.orders)]
    if output.prints:
        lines += ['## Prints that are done: ask how many are good', *_table(
            run.model_dump(include={'id', 'part_name', 'copies', 'sent_by'}) for run in output.prints)]
    return _text(lines)


def _change(change: Change) -> Dict:
    return {'id': change.id, 'at': change.at.date().isoformat(), 'by': change.by, 'what': change.what,
            'can_undo': change.can_undo}


def _line_history(output: LineHistory, read: bool, arguments: Dict) -> str:
    return _text([*_table(_change(change) for change in output.changes), '## Orders', *_table({
        'order_id': order.id, 'store': order.store, 'number': order.number, 'by': order.by,
        'placed': order.placed_at.date().isoformat()} for order in output.orders)])


def _recent_changes(output: RecentChanges, read: bool, arguments: Dict) -> str:
    return _text(_table({'line': change.name, **_change(change)} for change in output.changes))


def _bought(item: BoughtItem) -> Dict:
    return {**item.model_dump(include={'id', 'name'}), 'project': item.project.name, 'category': item.category.name,
            **item.model_dump(include={'need', 'unit', 'store', 'url', 'note'})}


def _bought_items(output: BoughtItemList, read: bool, arguments: Dict) -> str:
    return _text(_table(_bought(item) for item in output.items))


# --- Documents ---

def _document_row(document: Document) -> Dict:
    newest = document.versions[-1]
    return {'id': document.id, 'name': document.name, 'kind': newest.kind, 'version': newest.number,
            'size_mb': f'{newest.size / 1024 / 1024:.1f}', 'by': newest.by, 'at': newest.at.date().isoformat(),
            'removed_by': document.removed_by, 'url': document.url}


def _documents(output: DocumentList, read: bool, arguments: Dict) -> str:
    return _text(['A url opens for a person who is signed in to fpro.team, not for you.',
                  *_table(_document_row(document) for document in output.documents)])


def _document_address(output: DocumentUploadAddress, read: bool, arguments: Dict) -> str:
    page = f', or it does not get there, give the user this page to add it on: {output.page}' if output.page else \
        ', the user can add the newer version on the project\'s page.'
    return _text([
        f'Now send the file itself, as it is, within {output.minutes} minutes:',
        f"curl -sS -T FILE '{output.url}'",
        'It answers with the document, or an error that says why.',
        f"If you can't run that{page}"])


# --- 3D printed parts ---

_SHAPE = {'current': 'same as Onshape', 'changed': 'may be out of date', 'unknown': 'not known',
          'uploaded': 'from a file, not Onshape'}


def _printed(part: PrintedPart) -> Dict:
    return {
        'id': part.id, 'name': part.name, 'project': part.project.name, 'category': part.category.name,
        'size': ' x '.join(f'{side:.2f}' for side in part.size), 'too_big': part.too_big or None,
        'model_from': part.model_from.date().isoformat(), 'shape': _SHAPE[part.shape],
        'checked': part.checked_at.date().isoformat() if part.checked_at else None}


def _printed_parts(output: PrintedPartList, read: bool, arguments: Dict) -> str:
    return _text(['Each has a page in GPRO: /prints/<id>. shape is as of checked, the last time GPRO '
                  'looked in Onshape.', *_table(_printed(part) for part in output.parts)])


def _printed_tab(output: PrintedTab, read: bool, arguments: Dict) -> str:
    missing = [f"NOT GOT: {', '.join(output.missing)}. Onshape did not send them, or two share a name. If they were "
               'renamed there, load_onshape_document with refresh, then try again.'] if output.missing else []
    return _text([*missing, _printed_parts(output, read, arguments)])


def _prints_checked(output: PrintsChecked, read: bool, arguments: Dict) -> str:
    missed = [f"Could not look in Onshape for: {', '.join(output.missed)}"] if output.missed else []
    return _text([*missed, _printed_parts(output, read, arguments)])


def _prints_of_tab(output: PrintsOfTab, read: bool, arguments: Dict) -> str:
    """Which part in Onshape each print is, so a wrong match is seen before its model is replaced."""
    return _text(["For add_printed_parts: each print gets the model of its onshape_id, and keeps its name and page. If one "
                  'is not the same piece, tell the user first.',
                  *_table({'onshape_id': found.onshape_id, **_printed(found.part)} for found in output.prints)])


def _printed_part(part: PrintedPart, read: bool, arguments: Dict) -> str:
    return _text(_lines({**_printed(part), 'page': f'/prints/{part.id}', 'in_onshape': part.url,
                         'file': part.file_name, 'original_file': part.original_url}))


def _upload_address(output: ModelUploadAddress, read: bool, arguments: Dict) -> str:
    return _text([
        f"Now send the file itself, as it is, within {output.minutes} minutes. Don't retype or convert it:",
        f"curl -sS -T FILE '{output.url}'",
        'It answers with the part and its size.',
        f"If you can't run that, or it can't reach GPRO, give the user this page to upload the file on: {output.page}"])


def render_upload(part: PrintedFromFile, page: str) -> str:
    """What is said to whoever sent a file to an address from start_model_upload."""
    return _text([
        'In GPRO. Nothing is printing yet.',
        *_lines({**_printed(part), 'file': part.file_name, 'original_file': part.original_url, 'page': page,
                 'tell_the_user': part.not_kept}),
        'Size is in inches: tell the user, and check it with what they expect. If an STL came out 25.4 times too '
        'small or too big, start_model_upload again with this id and the other units.',
        'A person prints it from its page, where they choose the filament, the strength and how many.'])


# --- Onshape ---

_MOST_FOUND = 60       # parts of a search, before it is asked to be narrower

_ASK = ('ASK THE USER before going on: say what will change and that it uses {calls} of their Onshape calls ({left}). '
        'Only after a yes, call {tool} with approved_calls: {number}. One yes covers this one send.')


def _ask(output, tool: str, calls: str, number: int) -> str:
    allowance = output.allowance
    left = f'{allowance.left} left this year'
    if allowance.left_today is not None:
        left += f', {allowance.left_today} for them today'
    return _ASK.format(calls=calls, left=left, tool=tool, number=number)


def _refused(problems) -> List[str]:
    return ['## In the way, to fix first', *(f'- {p.message}' for p in problems if p.severity == 'error')]


def _cautions(warnings: List[str], problems) -> List[str]:
    found = [*warnings, *(p.message for p in problems if p.severity != 'error')]
    return ['## WARNINGS, to tell the user', *(f'- {text}' for text in found)] if found else []


def _upload_check(check: OnshapeUploadCheck, read: bool, arguments: Dict) -> str:
    if not check.can_upload:
        return _text(['can_upload: false', *_refused(check.problems)])
    return _text(['can_upload: true', *_cautions([], check.problems),
                  'Ask which document it goes in too (browse_onshape). A new document is one call more.',
                  _ask(check, 'upload_part_to_onshape', str(check.calls), check.calls)])


def _update_check(check: OnshapeUpdateCheck, read: bool, arguments: Dict) -> str:
    if not check.can_update:
        return _text(['can_update: false', *_refused(check.problems)])
    if check.link.state == 'current' and check.calls is not None:
        return 'Onshape has this part as it is now. There is nothing to update.'
    number = check.calls or check.most_calls
    return _text([
        'can_update: true', '## What will change in Onshape',
        *(f'- {text}' for text in check.link.changes or ['not known until it is compared']),
        *_cautions(check.warnings, check.problems),
        _ask(check, 'update_onshape_part', str(number) if check.calls else f'up to {number}', number)])


def _updated(output: OnshapeUpdated, read: bool, arguments: Dict) -> str:
    if output.updated:
        return f'Updated in Onshape, in the same tab: {output.link.url}'
    if not output.edited:
        return 'Onshape has this part as it is now. Nothing was sent.'
    if UNSEEN in output.edited:
        why = ('This part was sent before GPRO kept track of changes. If someone has changed it by hand in Onshape, '
               'GPRO cannot tell, and updating DESTROYS those changes.')
    else:
        why = (f"SOMEONE HAS CHANGED THIS PART IN ONSHAPE since GPRO sent it: {', '.join(output.edited)}. "
               'Updating DESTROYS those changes. Steps they added after them, such as a fillet, are kept.')
    return _text([
        'NOT UPDATED.', why, f'See it: {output.link.url}',
        'Tell the user this and ask what to do. Do not decide for them. Only if they say to lose those changes, call '
        f'again with overwrite: {_json(output.edited)} and the calls they agree to.'])


def _onshape_link(link: OnshapeLink, read: bool, arguments: Dict) -> str:
    return f'In Onshape: {link.url}'


def _listing(output: OnshapeListing, read: bool, arguments: Dict) -> str:
    """Folders and documents by name: enough to choose where a part goes. A search has the parts it found."""
    lines = _lines({'in': ' / '.join(folder.name for folder in output.trail) or 'top level',
                    'copied_from_onshape': output.refreshed_at})
    lines += ['## Folders', *_table({'id': f.id, 'name': f.name} for f in output.folders),
              '## Documents', *_table({'id': d.id, 'name': d.name, 'parts': d.part_count}
                                      for d in output.documents)]
    if output.parts:
        lines += ['## Parts', *_table({'document_id': p.document_id, 'document': p.document, **_place(p), 'part': p.name,
                                       'id': p.id,
                                       'in_gpro': _in_gpro([p])} for p in output.parts[:_MOST_FOUND])]
        if len(output.parts) > _MOST_FOUND:
            lines.append(f'{len(output.parts) - _MOST_FOUND} more: search for more words, or use get_onshape_document.')
    if arguments.get('query') and not output.documents and not output.parts:
        lines.append('Nothing found. The copy lacks documents made since it was made, and parts of documents not loaded. '
                     'Ask the user for the link to the document in Onshape and about up to 4 calls, then use '
                     'add_onshape_document. Never have the whole list refreshed for one document.')
    return _text(lines)


def _document(output: OnshapeDocument, read: bool, arguments: Dict) -> str:
    """A row for each tab, folder by folder. Bought parts come last: there can be a lot of them."""
    lines = _lines({'id': output.id, 'name': output.name, 'url': output.url,
                    'copied_from_onshape': output.loaded_at})
    if not output.loaded_at:
        return _text([*lines, 'Its parts are not in GPRO yet. A person can press Load Parts, in GPRO under In Onshape. Or ask '
                      'the user about 2 Onshape calls, then use load_onshape_document.'])
    tabs = {}
    for part in output.parts:
        tabs.setdefault(part.element_id, []).append(part)
    tabs = sorted(tabs.values(), key=lambda parts: (not parts[0].tab_folder, parts[0].tab_folder.lower(),
                                                    parts[0].studio.lower()))
    bought = [parts for parts in tabs if all(part.bought for part in parts)]
    lines.append('Each part has its id after its name. Its whole id, where one is asked for, is <tab_id>.<id>')
    lines += ['## Tabs with solid parts', *_table(_tab(parts) for parts in tabs if parts not in bought)]
    if bought:
        lines += ['## Tabs of bought parts, going by their names', *_table(_tab(parts) for parts in bought)]
    listed = {found.id for part in output.parts for found in part.gpro_parts}
    unlisted = [part for part in output.gpro_parts if part.id not in listed]
    if unlisted:
        lines += ['## GPRO parts linked here but not in this copy', *_table({'id': p.id, 'name': p.name} for p in unlisted)]
    return _text(lines)


def _place(part: OnshapePart) -> Dict:
    return {'folder': part.tab_folder, 'tab': part.studio}


def _tab(parts: List[OnshapePart]) -> Dict:
    return {'tab_id': parts[0].element_id, **_place(parts[0]), 'in_gpro': _in_gpro(parts),
            'parts': ', '.join(f"{part.name} ({part.id.removeprefix(f'{part.element_id}.')})" for part in parts)}


def _in_gpro(parts: List[OnshapePart]) -> str:
    """The ids of the GPRO parts linked to these."""
    return ', '.join(dict.fromkeys(found.id for part in parts for found in part.gpro_parts))


# --- Checks and drawings ---

def _validation(result: ValidationResult, read: bool, arguments: Dict) -> str:
    return _text([_verdict(result.valid),
                  *(f'- error: {message}' for message in result.errors),
                  *(f'- warning: {message}' for message in result.warnings)])


def _part_validation(result: PartValidation, read: bool, arguments: Dict) -> str:
    lines = [_verdict(result.valid), *(f'- warning: {message}' for message in result.warnings)]
    if result.onshape_problems:
        lines += ['## Onshape would refuse it (it may still be cut)',
                  *(f'- {message}' for message in result.onshape_problems)]
    for number, job in enumerate(result.jobs, 1):
        lines += [f'## Job {number}: {_value(job.name)} ({job.job_id})', *_issues(job)]
    return _text(lines)


def _verdict(valid: bool) -> str:
    return 'valid: true' if valid else 'valid: false (errors block G-code)'


def _issues(job: JobValidation) -> List[str]:
    lines = []
    for issue in job.issues:
        where = ' '.join(filter(None, (issue.operation_id, issue.point_id)))
        lines.append(f'- {issue.severity}: {issue.message}' + (f' [{where}]' if where else ''))
    return lines or ['ok']


_SVG = 'http://www.w3.org/2000/svg'
_DRAWING_KEY = (
    f'{UNITS_PER_INCH} units to an inch, y down. pv-origin is X0 Y0; pv-feature the finished shape; '
    "pv-toolpath the tool's centre; pv-lead-in where it comes down.")
_SHORT_KEY = (
    'A group with data-count is a row or grid of that many holes, showing two at opposite corners.')
_DRAWING_STYLE = (
    '*{fill:none;stroke:currentColor}text{fill:currentColor;stroke:none}'
    '.pv-toolpath{stroke-dasharray:5,3}.pv-dot{stroke-width:6;stroke-linecap:round}')
_FURNITURE = {'pv-grid', 'pv-axis', 'pv-seq', 'pv-vertex'}
_LARGE_DRAWING = 20_000         # characters of a full drawing, before the user is asked
_CHARACTERS_PER_TOKEN = 2.5     # a rough guess for SVG, which is mostly numbers
_MOST_HOLES = 4     # of one point, before only its corners are drawn


def _preview(output: Preview, read: bool, arguments: Dict) -> str:
    detail = arguments.get('detail')
    if detail == 'full' and len(output.svg) > _LARGE_DRAWING:
        return _too_large(output.svg)
    if detail in ('full', 'full_confirmed'):
        return f'{_DRAWING_KEY}\n{output.svg}'
    return f'{_DRAWING_KEY} {_SHORT_KEY}\n{_slim_svg(output.svg)}'


def _too_large(svg: str) -> str:
    """What a full drawing would cost, instead of the drawing."""
    tokens = round(len(svg) / _CHARACTERS_PER_TOKEN, -3)
    return (
        f'Not drawn: the full drawing is large, roughly {tokens:,.0f} tokens ({len(svg):,} characters). '
        "Tell the user the size and ask before calling again with detail 'full_confirmed'. "
        "Cheaper: detail 'short', get_job for exact positions, or preview_job for one job.")


def _slim_svg(svg: str) -> str:
    """The drawing, still a drawing, without what is only there for the screen."""
    ElementTree.register_namespace('', _SVG)
    root = ElementTree.fromstring(svg)
    for name in ('class', 'width', 'height', 'data-fit'):
        root.attrib.pop(name, None)
    root.find(f'{{{_SVG}}}style').text = _DRAWING_STYLE
    for group in list(root.iter(f'{{{_SVG}}}g')):
        for shape in list(group):
            if _FURNITURE & set(shape.get('class', '').split()):
                group.remove(shape)
        _fold_holes(group)
    for shape in root.iter():
        for name in ('d', 'points', 'x', 'y', 'cx', 'cy', 'r', 'x1', 'x2', 'y1', 'y2',
                     'width', 'height', 'viewBox'):
            if name in shape.attrib:
                shape.set(name, re.sub(r'\d+\.\d+', _short_number, shape.get(name)))
    return ElementTree.tostring(root, encoding='unicode')


def _short_number(match: re.Match) -> str:
    return f'{float(match[0]):.2f}'.rstrip('0').rstrip('.')


def _fold_holes(group: ElementTree.Element) -> None:
    """Draw a big row or grid of holes as two at opposite corners, and how many there are."""
    holes: Dict[str, List[List[ElementTree.Element]]] = {}
    last: Optional[List[ElementTree.Element]] = None
    for shape in group:
        if shape.get('class') == 'pv-hole':
            last = [shape]
            holes.setdefault(shape.get('data-point'), []).append(last)
        elif last is not None:      # a hole's coordinate label comes after it
            last.append(shape)

    def corner(hole: List[ElementTree.Element]):
        return float(hole[0].get('cx')) + float(hole[0].get('cy'))

    for point_id, found in holes.items():
        if len(found) <= _MOST_HOLES:
            continue
        place = list(group).index(found[0][0])
        kept = (min(found, key=corner), max(found, key=corner))
        for hole in found:
            for shape in hole:
                group.remove(shape)
        folded = ElementTree.Element(
            f'{{{_SVG}}}g', {'data-point': point_id, 'data-count': str(len(found))})
        for hole in kept:
            hole[0].attrib.pop('data-point')
            folded.extend(hole)
        group.insert(place, folded)


_RENDERERS = {
    BuildList: _build_list,
    LineHistory: _line_history,
    RecentChanges: _recent_changes,
    DocumentList: _documents,
    DocumentUploadAddress: _document_address,
    Document: lambda document, read, arguments: _text(_lines(_document_row(document))),
    BoughtItemList: _bought_items,
    BoughtItem: lambda item, read, arguments: _text(_lines(_bought(item))),
    Guide: _guide,
    GuideList: _guides,
    PrinterStatusList: _printers,
    Material: _material,
    MaterialList: _materials,
    CuttingParamsTable: _params_table,
    PartList: _parts,
    Part: _part,
    PrintedPartList: _printed_parts,
    PrintedTab: _printed_tab,
    PrintsChecked: _prints_checked,
    PrintsOfTab: _prints_of_tab,
    PrintedPart: _printed_part,
    ModelUploadAddress: _upload_address,
    Job: _job,
    JobList: _job_list,
    ValidationResult: _validation,
    PartValidation: _part_validation,
    Preview: _preview,
    PartPreview: _preview,
    OnshapeUploadCheck: _upload_check,
    OnshapeUpdateCheck: _update_check,
    OnshapeUpdated: _updated,
    OnshapeLink: _onshape_link,
    OnshapeListing: _listing,
    OnshapeDocument: _document,
}

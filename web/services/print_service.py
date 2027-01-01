"""Parts to be 3D printed: getting their models, from Onshape or a file, and their print files.

Files are kept on disk, not in the database, which is copied whole to storage on every
change (web/db_backup.py). A model is named by its own hash. A print file is named by
everything that went into it, so asking again for the same thing slices nothing.
"""
import hashlib
import io
import json
import os
import re
import struct
import zipfile
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Set

import numpy as np

from slicer import slicing
from web.extensions import db
from web.models import Category, PrintedPart, PrintRun, Project
from web.services import print_picture
from web.services.build_list_service import PRINT, BuildListService
from web.services.errors import ConflictError, InvalidError, NotFoundError, ServiceError
from web.services.model_file import read_model
from web.services.onshape_client import OnshapeClient
from web.services.onshape_library import OnshapeLibrary
from web.services.onshape_usage import OnshapeUsage
from web.services.part_matching import match_by_name, plain_name
from web.services.project_service import ProjectService
from web.services.settings_service import SettingsService
from web.services.slicer_client import SlicerClient

# What getting one model, or a whole tab of them, takes: the request, and the redirect
# Onshape answers it with
MODEL_CALLS = 2
MOST_MODEL_BYTES = 20 * 1024 * 1024    # as much as fits in one request to the slicer
MM_PER_INCH = 25.4

# How a model stands with the part in Onshape, as far as GPRO knows (PrintService.shapes)
CURRENT, CHANGED, UNKNOWN = 'current', 'changed', 'unknown'
UPLOADED = 'uploaded'       # It came from a file, so Onshape doesn't come into it


def files_dir() -> Path:
    """Where models and print files are kept."""
    return Path(os.environ.get('PRINT_FILES_DIR')
                or Path(__file__).resolve().parents[2] / 'output' / 'prints')


def model_size(model: bytes) -> List[float]:
    """The box a binary STL fits in: x, y and z in millimeters.

    Raises:
        InvalidError: If it isn't a binary STL with something in it
    """
    count = struct.unpack('<I', model[80:84])[0] if len(model) >= 84 else 0
    if not count or len(model) != 84 + 50 * count:
        raise InvalidError('There is no model in that which can be printed.')
    triangles = np.frombuffer(model, offset=84, dtype=[('v', '<f4', (4, 3)), ('_', '<u2')])
    corners = triangles['v'][:, 1:].reshape(-1, 3)      # the first of the four is the normal
    if not np.isfinite(corners).all():
        raise InvalidError('There is no model in that which can be printed.')
    return [round(float(side), 2) for side in np.ptp(corners, axis=0)]


class PrintService:

    @staticmethod
    def options() -> Dict:
        """The printer, and the filaments and strengths there are, the usual ones first."""
        presets = slicing.presets()
        return {'printer': presets['printer']['label'], 'size_mm': presets['printer']['size_mm'],
                **{kind: [{'id': id, 'label': choice['label'], 'about': choice['about']}
                          for id, choice in presets[kind].items()]
                   for kind in ('filaments', 'strengths')},
                'most_copies': slicing.MOST_COPIES}

    @staticmethod
    def too_big(size_mm: List[float]) -> bool:
        """Whether a part can't fit the printer whichever way it is turned, square on."""
        room = slicing.presets()['printer']['size_mm']
        return any(side > most for side, most in zip(sorted(size_mm), sorted(room)))

    @staticmethod
    def get_all(season_id: Optional[int] = None,
                project_id: Optional[int] = None) -> List[PrintedPart]:
        """The parts to print of one project, or of one season, the current one by default, by
        category then name."""
        query = PrintedPart.query.join(Category)
        if project_id is not None:
            query = query.filter(PrintedPart.project_id == project_id)
        elif season_id is None:
            season = SettingsService.get_current_season()
            if not season:
                return []
            season_id = season.id
        if project_id is None:
            query = query.join(Project).filter(Project.season_id == season_id)
        return query.order_by(
            db.func.lower(Category.name), db.func.lower(PrintedPart.name)).all()

    @staticmethod
    def require(id: str) -> PrintedPart:
        part = db.session.get(PrintedPart, id)
        if not part:
            raise NotFoundError('Printed part')
        return part

    @staticmethod
    def of_onshape_part(entry: Dict) -> List[PrintedPart]:
        """The parts to print that were made from an entry of the Onshape library."""
        return PrintedPart.query.filter_by(
            element_id=entry['element_id'], onshape_part_id=entry['part_id']).order_by(
            PrintedPart.created_at).all()

    @staticmethod
    def of_tab(document_id: str, element_id: str, season_id: Optional[int] = None,
               mentor: bool = False) -> Dict[str, List[PrintedPart]]:
        """One season's parts to print, the current one's by default, that were made from an
        Onshape tab, by library id. Prints whose part is gone from the tab, because Onshape gave
        it a new id, are matched by name."""
        made: Dict[str, List[PrintedPart]] = {}
        for part in PrintService.get_all(season_id):
            if part.element_id == element_id:
                made.setdefault(part.onshape_part_id, []).append(part)
        tab = OnshapeLibrary.tab(document_id, element_id, mentor)
        found = {entry['id']: made.pop(entry['part_id']) for entry in tab if entry['part_id'] in made}
        renumbered = match_by_name(
            {entry['id']: entry['name'] for entry in tab if entry['id'] not in found},
            {part_id: [part.name for part in parts] for part_id, parts in made.items()})
        return {**found, **{id: made[part_id] for id, part_id in renumbered.items()}}

    @staticmethod
    def add(onshape_id: str, name: str, project_id: int, category: str, mentor: bool = False,
            added_by: Optional[str] = None) -> PrintedPart:
        """Get a part's model from Onshape, to print."""
        entry = OnshapeLibrary.part(onshape_id, mentor)
        project = ProjectService.require(project_id)
        where = {'document_id': entry['document_id'], 'workspace_id': entry['workspace_id'],
                 'element_id': entry['element_id'], 'onshape_part_id': entry['part_id']}
        part = PrintedPart(name=name, project=project, added_by=added_by, **where,
                           **PrintService._get_model(**where))
        part.category = SettingsService.get_or_create_category(category)
        db.session.add(part)
        db.session.commit()
        return part

    @staticmethod
    def add_tab(names: Dict[str, str], project_id: int, category: str, mentor: bool = False,
                added_by: Optional[str] = None) -> Dict:
        """
        Get several parts of one Onshape tab, for the calls one part takes.

        A part already in that project's season (see ``of_tab``) gets its latest model, and
        keeps its id, name and place.

        Args:
            names: The name to give each part in GPRO, by its id in the Onshape library

        Returns:
            'parts', and 'missing': the Onshape names of those that couldn't be got
        """
        entries = [OnshapeLibrary.part(id, mentor) for id in names]
        first = entries[0]
        if any(entry['element_id'] != first['element_id'] for entry in entries):
            raise InvalidError('Those parts are not all in one Onshape tab.')
        project = ProjectService.require(project_id)
        OnshapeUsage.about(first['studio'])
        where = {key: first[key] for key in ('document_id', 'workspace_id', 'element_id')}
        if len(entries) == 1:       # Its tab may hold nothing else, and then there is no zip
            models = {first['id']: PrintService._get_model(**where, onshape_part_id=first['part_id'])}
        else:
            models = PrintService._get_models(entries, **where)
        if not models:
            raise ConflictError('Onshape sent none of those parts. If they were renamed there, a mentor '
                                'can press Refresh This Document, then try again.')

        category = SettingsService.get_or_create_category(category)
        already = PrintService.of_tab(first['document_id'], first['element_id'], project.season_id,
                                       mentor)
        parts = []
        for entry in entries:
            if entry['id'] not in models:
                continue
            here = already.get(entry['id'])
            if not here:
                here = [PrintedPart(name=names[entry['id']], project=project, category=category,
                                    added_by=added_by, **where)]
                db.session.add(here[0])
            for part in here:
                part.onshape_part_id = entry['part_id']
                for field, value in models[entry['id']].items():
                    setattr(part, field, value)
            parts += here
        db.session.commit()
        return {'parts': parts,
                'missing': [entry['name'] for entry in entries if entry['id'] not in models]}

    @staticmethod
    def refresh(id: str) -> PrintedPart:
        """Get the model again, for a part that has changed in Onshape."""
        part = PrintService.require(id)
        if not part.document_id:
            raise InvalidError('This part came from a file, not Onshape. Replace its file instead.')
        for field, value in PrintService._get_model(
                part.document_id, part.workspace_id, part.element_id, part.onshape_part_id).items():
            setattr(part, field, value)
        db.session.commit()
        return part

    # --- From a file ---

    @staticmethod
    def add_file(file: bytes, file_name: str, name: str, project_id: int, category: str, units: str = 'mm',
                 added_by: Optional[str] = None, id: Optional[str] = None) -> PrintedPart:
        """
        Make a part to print from an STL or STEP file.

        Args:
            units: What an STL is in (``read_model``)
            id: The id to give it, for an address that may be used once (``ModelUpload``)
        """
        if id and db.session.get(PrintedPart, id):
            raise ConflictError('This address has been used: its part is in GPRO. Ask for another.')
        project = ProjectService.require(project_id)
        part = PrintedPart(id=id, name=name, project=project, file_name=file_name, added_by=added_by,
                           **PrintService._keep(read_model(file, units)))
        part.category = SettingsService.get_or_create_category(category)
        db.session.add(part)
        db.session.commit()
        return part

    @staticmethod
    def require_uploaded(id: str) -> PrintedPart:
        """A part that came from a file, so its file can be replaced."""
        part = PrintService.require(id)
        if part.document_id:
            raise InvalidError('This part comes from Onshape. Change it there, then get the latest.')
        return part

    @staticmethod
    def replace_file(id: str, file: bytes, file_name: str, units: str = 'mm') -> PrintedPart:
        """Give a part that came from a file another one. It keeps its name, place and prints."""
        part = PrintService.require_uploaded(id)
        for field, value in PrintService._keep(read_model(file, units)).items():
            setattr(part, field, value)
        part.file_name = file_name
        db.session.commit()
        return part

    # --- Whether a model is still the part's shape ---

    @staticmethod
    def _tab_version(document_id: str, element_id: str) -> Optional[str]:
        """A tab's change id as GPRO knows it. Read before a model is got, never after: then an
        edit in between can only make a new model look old, not an old one look new."""
        return OnshapeLibrary.tabs(document_id)['tabs'].get(element_id)

    @staticmethod
    def shapes(parts: List[PrintedPart]) -> Dict[str, Dict]:
        """
        How each part's model stands with Onshape, going by when GPRO last looked. Free.

        Returns:
            By part id, 'shape' and 'checked_at' (None if GPRO never looked). The shape is CURRENT;
            CHANGED, if its tab has been edited since, though perhaps not this part of it; or
            UNKNOWN, if GPRO didn't know the tab's change id when it got the model. One that came from
            a file is UPLOADED
        """
        known = {id: OnshapeLibrary.tabs(id) for id in PrintService._documents(parts)}
        shapes = {}
        for part in parts:
            if not part.document_id:
                shapes[part.id] = {'shape': UPLOADED, 'checked_at': None}
                continue
            tabs, checked_at = known[part.document_id].values()
            if not checked_at or not part.tab_version:
                shape = UNKNOWN
            else:
                shape = CURRENT if tabs.get(part.element_id) == part.tab_version else CHANGED
            shapes[part.id] = {'shape': shape, 'checked_at': checked_at}
        return shapes

    @staticmethod
    def _documents(parts: List[PrintedPart]) -> Set[str]:
        """The Onshape documents parts came from."""
        return {part.document_id for part in parts if part.document_id}

    @staticmethod
    def calls_to_check(season_id: Optional[int] = None, project_id: Optional[int] = None) -> int:
        """The calls ``check`` would make now."""
        return len(PrintService._documents(PrintService.get_all(season_id, project_id)))

    @staticmethod
    def check(season_id: Optional[int] = None, project_id: Optional[int] = None,
              mentor: bool = False) -> Dict:
        """
        Ask Onshape whether the tabs that one season's or project's prints came from have changed: one
        call for each document.

        Returns:
            'parts', those from Onshape, and 'missed': the names of prints whose document couldn't be
            looked at
        """
        parts = [part for part in PrintService.get_all(season_id, project_id) if part.document_id]
        documents = PrintService._documents(parts)
        OnshapeUsage.require(len(documents))
        failed, error = set(), None
        for document_id in documents:
            try:
                OnshapeLibrary.check_tabs(document_id, mentor)
            except ServiceError as problem:     # Deleted, or in a hidden folder: look at the rest
                failed.add(document_id)
                error = problem
        if error and failed == documents:
            raise error
        return {'parts': parts, 'missed': [part.name for part in parts if part.document_id in failed]}

    @staticmethod
    def delete(id: str) -> None:
        """Forget a part to print. Its files stay: another may share them."""
        part = PrintService.require(id)
        PrintRun.query.filter_by(printed_part_id=id).update({'printed_part_id': None})
        BuildListService.forget(PRINT, id)
        db.session.delete(part)
        db.session.commit()

    @staticmethod
    def _get_model(document_id: str, workspace_id: str, element_id: str,
                   onshape_part_id: str) -> Dict:
        OnshapeUsage.require(MODEL_CALLS)
        version = PrintService._tab_version(document_id, element_id)
        model = OnshapeClient.model(document_id, 'w', workspace_id, element_id, onshape_part_id)
        return {**PrintService._keep(model), 'tab_version': version}

    @staticmethod
    def _get_models(entries: List[Dict], document_id: str, workspace_id: str,
                    element_id: str) -> Dict[str, Dict]:
        """The models of these parts of a tab, by library id. One that isn't there, that shares
        its name with another, or that can't be printed is left out."""
        OnshapeUsage.require(MODEL_CALLS)
        version = PrintService._tab_version(document_id, element_id)
        content = OnshapeClient.models(document_id, 'w', workspace_id, element_id)
        try:
            archive = zipfile.ZipFile(io.BytesIO(content))
        except zipfile.BadZipFile:
            raise InvalidError('Onshape did not send models that can be printed.')
        files: Dict[str, List] = {}
        for item in archive.infolist():
            files.setdefault(plain_name(item.filename.removesuffix('.stl')), []).append(item)
        models = {}
        for entry in entries:
            found = files.get(plain_name(f'{entry["studio"]}{entry["name"]}'), [])
            if len(found) == 1 and found[0].file_size <= MOST_MODEL_BYTES:
                try:
                    models[entry['id']] = {**PrintService._keep(archive.read(found[0])),
                                           'tab_version': version}
                except InvalidError:
                    pass
        return models

    @staticmethod
    def _keep(model: bytes) -> Dict:
        """Save a model's file. Returns what a PrintedPart says about it."""
        size = model_size(model)
        if len(model) > MOST_MODEL_BYTES:
            raise InvalidError('This part is too detailed for GPRO to print.')
        name = hashlib.sha256(model).hexdigest()
        PrintService._write(files_dir() / f'{name}.stl', model)
        return {'model': name, 'size_mm': size, 'model_from': datetime.now(UTC)}

    @staticmethod
    def _write(path: Path, content: bytes) -> None:
        """Whole or not at all, in case two people ask at once."""
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(f'{path.name}.{os.getpid()}-{os.urandom(4).hex()}')
        part.write_bytes(content)
        os.replace(part, path)

    # --- Print files ---

    @staticmethod
    def _file(part: PrintedPart, choices: Dict) -> Path:
        made_from = json.dumps([part.model, choices, slicing.presets(), print_picture.VERSION],
                               sort_keys=True)
        return files_dir() / f'{hashlib.sha256(made_from.encode()).hexdigest()}.gcode.3mf'

    @staticmethod
    def prepare(id: str, **choices) -> Dict:
        """
        Make a part's print file, or find the one made before.

        Args:
            choices: strength, filament, copies and orient, as the slicer takes them

        Returns:
            How long it prints ('seconds') and the filament it takes ('grams')
        """
        part = PrintService.require(id)
        if PrintService.too_big(part.size_mm):
            raise InvalidError('This part is too big for the printer.')
        file = PrintService._file(part, choices)
        about = file.with_suffix('.json')
        if file.exists() and about.exists():
            return json.loads(about.read_text())
        model = files_dir() / f'{part.model}.stl'
        if not model.exists():
            raise ConflictError("This part's model is missing. Get it from Onshape, or upload its file, again.")
        made = SlicerClient.slice(model.read_bytes(), **choices)
        content = made.pop('file')
        # Kept before it is drawn: if drawing fails, it isn't sliced all over again
        PrintService._write(file, content)
        PrintService._write(about, json.dumps(made).encode())
        try:
            content, picture = print_picture.add_picture(content)
        except ValueError:
            return made     # It prints just as well without one
        PrintService._write(PrintService._picture_of(file), picture)
        PrintService._write(file, content)
        return made

    @staticmethod
    def _picture_of(file: Path) -> Path:
        return file.with_name(file.name.removesuffix('.gcode.3mf') + '.png')

    @staticmethod
    def file_name(id: str, **choices) -> str:
        """What the print file made with these choices is kept as: a hash."""
        return PrintService._file(PrintService.require(id), choices).name.removesuffix('.gcode.3mf')

    @staticmethod
    def kept(name: str, picture: bool = False) -> bytes:
        """A print file, or its picture, by the name from ``file_name``."""
        file = files_dir() / f'{name}.gcode.3mf'
        file = PrintService._picture_of(file) if picture else file
        if not file.exists():
            raise NotFoundError('Picture' if picture else 'Print file')
        return file.read_bytes()

    @staticmethod
    @lru_cache(maxsize=64)
    def percent_before_printing(name: str) -> int:
        """How much of the printer's percentage goes by before the first layer of a print file.
        The slicer writes both in it: M73 P is the percentage, M73 L the layer."""
        percent = 0
        try:
            with zipfile.ZipFile(io.BytesIO(PrintService.kept(name))) as archive, archive.open(slicing.PLATE) as lines:
                for line in lines:
                    if line.startswith(b'M73 L'):
                        return min(percent, 99)
                    found = re.match(rb'M73 P(\d+)', line)
                    percent = int(found.group(1)) if found else percent
        except (NotFoundError, zipfile.BadZipFile, KeyError):
            pass
        return 0

    @staticmethod
    def picture(name: str) -> Dict:
        """The picture of a print file, by the name from ``file_name``."""
        return {'content': PrintService.kept(name, picture=True), 'filename': 'print.png',
                'mimetype': 'image/png'}

    @staticmethod
    def download(id: str, **choices) -> Dict:
        """The print file, made now if it hasn't been, and a name for it."""
        PrintService.prepare(id, **choices)
        part = PrintService.require(id)
        name = re.sub(r'[^\w-]+', '_', part.name).strip('_') or 'part'
        copies = f'_x{choices["copies"]}' if choices['copies'] > 1 else ''
        return {'content': PrintService._file(part, choices).read_bytes(),
                'filename': f'{name}_{choices["filament"]}_{choices["strength"]}{copies}.gcode.3mf',
                'mimetype': 'model/3mf'}

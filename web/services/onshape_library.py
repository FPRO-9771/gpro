"""The Onshape library: a saved copy of the team's folders, documents and parts.

ROUGH TEST (plans/onshape-import.md): the copy is files under output/onshape.
Browsing and searching read only the copy. Six things call Onshape:

- ``refresh_folders`` copies the folders and the list of documents;
- ``add_by_link`` adds one document to that list, from its link;
- ``load_document`` copies one document's parts, the first time it is opened
  or when a mentor refreshes it;
- ``check_tabs`` asks which of a document's tabs have changed;
- ``load_pictures`` copies pictures of its parts, when someone asks for them;
- opening a part reads its geometry (web/services/onshape_service.py).

Only documents the team's Onshape company owns are ever kept. A mentor can hide
a folder: everyone else then can't see it, or anything in it.
"""
import hashlib
import json
import re
import threading
from contextvars import copy_context
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from web.onshape_url import document_url, folder_url, linked_document
from web.services.errors import ConflictError, InvalidError, NotFoundError, ServiceError
from web.services.onshape_client import SAVE_DIR, OnshapeClient
from web.services.onshape_usage import OnshapeUsage

TEAM_ID = '66ace5f1a80acc5249ebf6ac'   # FPro, the Onshape company that owns the documents
TEAM_NAME = 'FPro'
PAGE = 20              # documents per call: the most Onshape gives
MAX_PAGES = 50         # a stop, in case Onshape's paging never ends
LOAD_CALLS = 2         # to copy a document's parts
LINK_CALLS = 2         # to add a document by its link: itself, and its folder if that is new
MAX_PICTURES = 40      # pictures fetched each time they are asked for: one call each

_BOUGHT = re.compile(r'\b(WCP|REV|AM)-\d', re.IGNORECASE)
_UNNAMED = re.compile(r'^Part Studio \d+( Copy \d+)?$')
_loading = threading.Lock()


def _now() -> str:
    return datetime.now().strftime('%d %B %Y, %H:%M')


def _is_bought(part: Dict) -> bool:
    """Named like something from WCP, REV or AndyMark, so not a part the team makes."""
    return bool(_BOUGHT.search(f'{part["studio"]} {part["name"]}'))


class OnshapeLibrary:

    # Where the copy is kept (tests use another folder)
    folder: Path = SAVE_DIR

    # --- The copy ---

    @staticmethod
    def _tree() -> Dict:
        file = OnshapeLibrary.folder / 'tree.json'
        if not file.exists():
            return {'refreshed_at': None, 'folders': {}, 'documents': {}, 'hidden': []}
        return json.loads(file.read_text())

    @staticmethod
    def _save(name: str, data: Dict) -> None:
        OnshapeLibrary.folder.mkdir(parents=True, exist_ok=True)
        file = OnshapeLibrary.folder / name
        part = file.with_suffix('.part')
        part.write_text(json.dumps(data))
        part.replace(file)   # never half a file, even with someone reading it

    @staticmethod
    def _contents(document_id: str) -> Dict:
        """A document's copied parts: 'loaded_at' (None if never) and 'parts'."""
        file = OnshapeLibrary.folder / f'document-{document_id}.json'
        return json.loads(file.read_text()) if file.exists() else {'loaded_at': None, 'parts': []}

    @staticmethod
    def picture_path(part_id: str) -> Path:
        # Hashed, so an id from a web address can't name any other file
        name = hashlib.sha256(part_id.encode()).hexdigest()[:24]
        return OnshapeLibrary.folder / 'thumbnails' / f'{name}.png'

    # --- Who sees what ---

    @staticmethod
    def _trail(tree: Dict, folder_id: Optional[str]) -> List[Dict]:
        """The folders from the top down to this one."""
        trail = []
        while folder_id in tree['folders'] and len(trail) < 50:
            trail.insert(0, {'id': folder_id, 'name': tree['folders'][folder_id]['name'],
                             'url': folder_url(folder_id),
                             'hidden': folder_id in tree['hidden']})
            folder_id = tree['folders'][folder_id]['parent']
        return trail

    @staticmethod
    def _visible(tree: Dict, folder_id: Optional[str], mentor: bool) -> bool:
        return mentor or not any(f['hidden'] for f in OnshapeLibrary._trail(tree, folder_id))

    @staticmethod
    def _document(tree: Dict, document_id: str, mentor: bool) -> Dict:
        document = tree['documents'].get(document_id)
        if not document or not OnshapeLibrary._visible(tree, document['parent'], mentor):
            raise NotFoundError('Onshape document')
        return {'id': document_id, **document,
                'url': document_url(document_id, document['workspace_id'])}

    # --- Browsing ---

    @staticmethod
    def browse(folder_id: Optional[str] = None, query: str = '', everywhere: bool = False,
               mentor: bool = False) -> Dict:
        """What is in a folder (None is the top); or, with ``query``, the documents and
        loaded parts that match every word, in the folder and below, or everywhere."""
        OnshapeLibrary.check_folder(folder_id, mentor)
        tree = OnshapeLibrary._tree()

        documents = [{'id': key, **value, 'url': document_url(key, value['workspace_id'])}
                     for key, value in tree['documents'].items()
                     if OnshapeLibrary._visible(tree, value['parent'], mentor)]
        words, folders, parts = query.lower().split(), [], []
        if words:
            def inside(document):
                return everywhere or not folder_id or folder_id in [
                    f['id'] for f in OnshapeLibrary._trail(tree, document['parent'])]

            def matches(*names):
                text = ' '.join(names).lower()
                return all(word in text for word in words)

            documents = [document for document in documents if inside(document)]
            for document in documents:
                parts += [part for part in OnshapeLibrary._contents(document['id'])['parts']
                          if matches(document['name'], part['studio'], part['name'])]
            documents = [document for document in documents if matches(document['name'])]
        else:
            documents = [document for document in documents if document['parent'] == folder_id]
            folders = [{'id': key, 'name': value['name'], 'url': folder_url(key),
                        'hidden': key in tree['hidden']}
                       for key, value in tree['folders'].items() if value['parent'] == folder_id
                       and OnshapeLibrary._visible(tree, key, mentor)]

        for document in documents:
            contents = OnshapeLibrary._contents(document['id'])
            document['part_count'] = len(contents['parts']) if contents['loaded_at'] else None
            document['only_part'] = (OnshapeLibrary._shown(contents['parts'][0])
                                     if len(contents['parts']) == 1 else None)
        return {
            'refreshed_at': tree['refreshed_at'], 'trail': OnshapeLibrary._trail(tree, folder_id),
            'folders': sorted(folders, key=lambda folder: folder['name'].lower()),
            'documents': sorted(documents, key=lambda document: document['name'].lower()),
            'parts': [OnshapeLibrary._shown(part) for part in parts],
        }

    @staticmethod
    def document(document_id: str, mentor: bool = False) -> Dict:
        """One document and the copy of its parts."""
        tree = OnshapeLibrary._tree()
        document = OnshapeLibrary._document(tree, document_id, mentor)
        contents = OnshapeLibrary._contents(document_id)
        return {**document, 'trail': OnshapeLibrary._trail(tree, document['parent']),
                'loaded_at': contents['loaded_at'],
                'pictures_to_get': min(MAX_PICTURES, len(OnshapeLibrary._without_picture(contents['parts']))),
                'parts': [OnshapeLibrary._shown(part) for part in contents['parts']]}

    @staticmethod
    def place(document_id: str, mentor: bool = False) -> Dict:
        """A document's 'id', 'name' and 'workspace_id', to put a part in. Only the team's
        own documents are in the library, so nothing can be put anywhere else."""
        return OnshapeLibrary._document(OnshapeLibrary._tree(), document_id, mentor)

    @staticmethod
    def check_folder(folder_id: Optional[str], mentor: bool = False) -> None:
        """Raise NotFoundError unless this is a folder the user can see (None is the top)."""
        tree = OnshapeLibrary._tree()
        if folder_id and (folder_id not in tree['folders']
                          or not OnshapeLibrary._visible(tree, folder_id, mentor)):
            raise NotFoundError('Onshape folder')

    @staticmethod
    def add_document(document_id: str, workspace_id: str, name: str,
                     folder_id: Optional[str]) -> None:
        """Add a document GPRO has just made, so it is listed without copying the folders again."""
        tree = OnshapeLibrary._tree()
        tree['documents'][document_id] = {
            'name': name, 'parent': folder_id, 'workspace_id': workspace_id,
            'modified_at': datetime.now(timezone.utc).isoformat()}
        OnshapeLibrary._save('tree.json', tree)

    @staticmethod
    def add_part(document_id: str, tab_name: str, raw: Dict, new_document: bool = False) -> None:
        """Add a part GPRO has just made to its document's copy. A new document holds nothing
        else, so its copy is then complete; one never loaded is left to be loaded."""
        contents = OnshapeLibrary._contents(document_id)
        if not contents['loaded_at'] and not new_document:
            return
        tree = OnshapeLibrary._tree()
        entries = OnshapeLibrary.entries(
            document_id, tree['documents'][document_id],
            [{'id': raw['elementId'], 'name': tab_name}], [raw])
        OnshapeLibrary._save(f'document-{document_id}.json', {
            **contents, 'loaded_at': contents['loaded_at'] or _now(), 'parts': contents['parts'] + entries})

    @staticmethod
    def rename_tab(document_id: str, element_id: str, name: str) -> None:
        """Rename a tab and its part in the copy, after GPRO has in Onshape."""
        contents = OnshapeLibrary._contents(document_id)
        found = [part for part in contents['parts'] if part['element_id'] == element_id]
        for part in found:
            part.update(studio=name, name=name)
        if found:
            OnshapeLibrary._save(f'document-{document_id}.json', contents)

    @staticmethod
    def part(part_id: str, mentor: bool = False) -> Dict:
        """One part of a document that can be seen."""
        tree = OnshapeLibrary._tree()
        for document_id, document in tree['documents'].items():
            for part in OnshapeLibrary._contents(document_id)['parts']:
                if part['id'] == part_id and OnshapeLibrary._visible(
                        tree, document['parent'], mentor):
                    return OnshapeLibrary._shown(part)
        raise NotFoundError('Onshape part')

    @staticmethod
    def tab(document_id: str, element_id: str, mentor: bool = False) -> List[Dict]:
        """Every part of one tab of a document that can be seen."""
        return [part for part in OnshapeLibrary.document(document_id, mentor)['parts']
                if part['element_id'] == element_id]

    @staticmethod
    def picture(part_id: str, mentor: bool = False) -> bytes:
        if not OnshapeLibrary.part(part_id, mentor)['has_thumbnail']:
            raise NotFoundError('Picture')
        return OnshapeLibrary.picture_path(part_id).read_bytes()

    @staticmethod
    def _shown(part: Dict) -> Dict:
        """A part with its title (its tab's name, or its document's if the tab was never named)
        and whether it looks bought."""
        title = part['document'] if _UNNAMED.match(part['studio']) else part['studio']
        return {**part, 'title': title, 'bought': _is_bought(part),
                'url': document_url(part['document_id'], part['workspace_id'], part['element_id']),
                'has_thumbnail': OnshapeLibrary.picture_path(part['id']).exists()}

    # --- Copying from Onshape ---

    @staticmethod
    def refresh_folders() -> Dict:
        """Copy the folders and the list of documents: one call per 20 documents, and
        one per folder for its name. Hidden folders stay hidden."""
        documents = {}
        for page in range(MAX_PAGES):
            listing = json.loads(OnshapeClient.get('/documents', {
                'filter': 7, 'owner': TEAM_ID, 'ownerType': 1, 'sortColumn': 'createdAt',
                'sortOrder': 'asc', 'limit': PAGE, 'offset': page * PAGE}))
            for item in listing['items']:
                if OnshapeLibrary._is_ours(item):
                    documents[item['id']] = OnshapeLibrary._listed(item)
            if not listing.get('next'):
                break

        folders = {}
        for folder_id in {document['parent'] for document in documents.values()} - {None}:
            if folder_id not in folders:
                folders.update(OnshapeLibrary._folder_path(folder_id))
        tree = OnshapeLibrary._tree()
        tree.update(refreshed_at=_now(), folders=folders, documents=documents)
        OnshapeLibrary._save('tree.json', tree)
        return tree

    @staticmethod
    def _is_ours(item: Dict) -> bool:
        """The company's list also has documents that people shared with it, and the key can
        open the personal ones of whoever it belongs to."""
        return (item.get('owner') or {}).get('id') == TEAM_ID and not item.get('trash')

    @staticmethod
    def _listed(item: Dict) -> Dict:
        """What the copy keeps of a document, from what Onshape says of it."""
        return {'name': item['name'], 'parent': item.get('parentId'),
                'workspace_id': item['defaultWorkspace']['id'], 'modified_at': item.get('modifiedAt')}

    @staticmethod
    def _from_link(link: str) -> str:
        document_id = linked_document(link)
        if not document_id:
            raise InvalidError("That is not a link to an Onshape document. Open the document in Onshape and "
                               "copy the address from the top of the browser.")
        return document_id

    @staticmethod
    def calls_to_add(link: str, mentor: bool = False) -> int:
        """The most calls ``add_by_link`` would make now."""
        document_id, tree = OnshapeLibrary._from_link(link), OnshapeLibrary._tree()
        if document_id not in tree['documents']:
            return LINK_CALLS + LOAD_CALLS
        OnshapeLibrary._document(tree, document_id, mentor)
        return OnshapeLibrary.calls_to_load(document_id)

    @staticmethod
    def calls_to_load(document_id: str, refresh: bool = False) -> int:
        """The calls ``load_document`` would make now."""
        return LOAD_CALLS if refresh or not OnshapeLibrary._contents(document_id)['loaded_at'] else 0

    @staticmethod
    def add_by_link(link: str, mentor: bool = False) -> Dict:
        """Add one of the team's documents to the list, and copy its parts, without copying the
        whole list again: a call for the document, one for its folder if that is new here,
        and two for its parts. One that is here already is only loaded, if it wasn't."""
        document_id = OnshapeLibrary._from_link(link)
        OnshapeUsage.require(OnshapeLibrary.calls_to_add(link, mentor))
        if document_id not in OnshapeLibrary._tree()['documents']:
            item = json.loads(OnshapeClient.get(f'/documents/{document_id}'))
            if not OnshapeLibrary._is_ours(item):
                raise InvalidError(f"That document isn't one of {TEAM_NAME}'s, or it is in the trash. GPRO only "
                                   f'copies documents that {TEAM_NAME} owns.')
            OnshapeUsage.about(item['name'])
            document, folders = OnshapeLibrary._listed(item), {}
            if document['parent'] and document['parent'] not in OnshapeLibrary._tree()['folders']:
                folders = OnshapeLibrary._folder_path(document['parent'])
            tree = OnshapeLibrary._tree()
            tree['folders'] = {**folders, **tree['folders']}
            tree['documents'][document_id] = document
            OnshapeLibrary._save('tree.json', tree)
        return OnshapeLibrary.load_document(document_id, mentor=mentor)

    @staticmethod
    def _folder_path(folder_id: str) -> Dict:
        """A folder and those above it. Onshape's own site uses this call, but its
        published API doesn't list it: without it, folders lose only their names."""
        try:
            path = json.loads(OnshapeClient.get(
                f'/globaltreenodes/folder/{folder_id}', {'getPathToRoot': 'true'}))['pathToRoot']
            path = [step for step in path if step['resourceType'] == 'folder']
            return {step['id']: {
                'name': step['name'], 'parent': path[i + 1]['id'] if i + 1 < len(path) else None,
            } for i, step in enumerate(path)}
        except (ServiceError, KeyError, TypeError, ValueError):
            return {folder_id: {'name': 'Folder (name not available)', 'parent': None}}

    @staticmethod
    def set_hidden(folder_id: str, hidden: bool) -> Dict:
        """Hide a folder from everyone but mentors, or show it again."""
        tree = OnshapeLibrary._tree()
        if folder_id not in tree['folders']:
            raise NotFoundError('Onshape folder')
        tree['hidden'] = sorted(set(tree['hidden']) - {folder_id} | ({folder_id} if hidden else set()))
        OnshapeLibrary._save('tree.json', tree)
        return {'id': folder_id, 'name': tree['folders'][folder_id]['name'],
                'url': folder_url(folder_id), 'hidden': hidden}

    @staticmethod
    def load_document(document_id: str, refresh: bool = False, mentor: bool = False) -> Dict:
        """Copy a document's parts: two calls. Does nothing if they are already here,
        unless ``refresh``. Pictures are left for ``load_pictures``."""
        document = OnshapeLibrary._document(OnshapeLibrary._tree(), document_id, mentor)
        if refresh and not mentor:
            raise InvalidError('Only a mentor can refresh a document.')
        if not _loading.acquire(timeout=1):
            raise ConflictError('GPRO is already loading from Onshape. Try again in a minute.')
        try:
            before = OnshapeLibrary._contents(document_id)
            if refresh or not before['loaded_at']:
                OnshapeUsage.about(document['name'])
                OnshapeUsage.require(LOAD_CALLS)
                where = f'/d/{document_id}/w/{document["workspace_id"]}'
                listed = json.loads(OnshapeClient.get(f'/documents{where}/contents'))
                raw = json.loads(OnshapeClient.get(
                    f'/parts{where}', {'withThumbnails': 'true'}, timeout=240))
                parts = OnshapeLibrary.entries(document_id, document, listed['elements'], raw,
                                               OnshapeLibrary.tab_folders(listed.get('folders')))
                # Geometry read before a change is out of date
                if {p['version'] for p in parts} != {p.get('version') for p in before['parts']}:
                    OnshapeClient.forget(document_id)
                had = {part['id']: OnshapeLibrary._picture_kept(part) for part in before['parts']}
                for part in parts:
                    part['picture_kept'] = had.get(part['id'])
                OnshapeLibrary._save(f'document-{document_id}.json',
                                     {'loaded_at': _now(), 'parts': parts, **OnshapeLibrary._tabs(listed)})
        finally:
            _loading.release()
        return OnshapeLibrary.document(document_id, mentor)

    # --- Which tabs have changed ---

    @staticmethod
    def _tabs(listed: Dict) -> Dict:
        """What a document's copy says about its tabs, from Onshape's list of them: each one's
        change id, which is new whenever the tab is edited, and when that was asked."""
        return {'tabs': {tab['id']: tab['microversionId'] for tab in listed['elements']
                         if tab.get('microversionId')},
                'tabs_checked_at': datetime.now(timezone.utc).isoformat()}

    @staticmethod
    def tabs(document_id: str) -> Dict:
        """'tabs', the change id of each tab when GPRO last looked, by tab id, and
        'tabs_checked_at', None if it never has."""
        contents = OnshapeLibrary._contents(document_id)
        return {'tabs': contents.get('tabs') or {}, 'tabs_checked_at': contents.get('tabs_checked_at')}

    @staticmethod
    def check_tabs(document_id: str, mentor: bool = False) -> None:
        """Ask Onshape for the change id of each of a document's tabs: one call. The copy of its
        parts is left as it is."""
        document = OnshapeLibrary._document(OnshapeLibrary._tree(), document_id, mentor)
        if not _loading.acquire(timeout=1):
            raise ConflictError('GPRO is already loading from Onshape. Try again in a minute.')
        try:
            OnshapeUsage.about(document['name'])
            OnshapeUsage.require(1)
            listed = json.loads(OnshapeClient.get(
                f'/documents/d/{document_id}/w/{document["workspace_id"]}/contents'))
            OnshapeLibrary._save(f'document-{document_id}.json', {
                **OnshapeLibrary._contents(document_id), **OnshapeLibrary._tabs(listed)})
        finally:
            _loading.release()

    @staticmethod
    def tab_folders(group: Optional[Dict], inside: str = '') -> Dict[str, str]:
        """The folder each tab of a document is in, by tab id: 'Chassis', or 'Chassis / Rails'
        for a folder in a folder. ``group`` is Onshape's tree of them, whose top has no name to
        show. A tab in no folder is left out."""
        found = {}
        for item in (group or {}).get('groups') or []:
            if 'groups' in item or 'groupName' in item:
                name = item.get('groupName') or 'Folder'
                found.update(OnshapeLibrary.tab_folders(item, f'{inside} / {name}' if inside else name))
            elif inside and item.get('elementId'):
                found[item['elementId']] = inside
        return found

    @staticmethod
    def entries(document_id: str, document: Dict, tabs: List[Dict], raw: List[Dict],
                folders: Optional[Dict[str, str]] = None) -> List[Dict]:
        """Onshape's list of parts, as the library keeps them. ``folders`` is from ``tab_folders``."""
        studios = {tab['id']: tab['name'] for tab in tabs}
        parts = []
        for part in raw:
            if part.get('bodyType') != 'solid' or part.get('isMesh') or part.get('isHidden'):
                continue
            pictures = {size['size']: size['href']
                        for size in (part.get('thumbnailInfo') or {}).get('sizes', [])}
            parts.append({
                'id': f'{part["elementId"]}.{part["partId"]}', 'document': document['name'],
                'document_id': document_id, 'workspace_id': document['workspace_id'],
                'element_id': part['elementId'], 'part_id': part['partId'],
                'studio': studios.get(part['elementId'], '?'), 'name': part['name'],
                'tab_folder': (folders or {}).get(part['elementId'], ''),
                'material': (part.get('material') or {}).get('displayName'),
                'version': part.get('microversionId'), 'picture_url': pictures.get('300x170'),
            })
        return sorted(parts, key=lambda part: (part['studio'].lower(), part['name'].lower()))

    # --- Pictures: a call each, so only when someone asks ---

    @staticmethod
    def _picture_kept(part: Dict) -> Optional[str]:
        """The address of the picture GPRO has of a part, or None. A copy made before
        that was written down has the one its address names."""
        if not OnshapeLibrary.picture_path(part['id']).exists():
            return None
        return part.get('picture_kept', part.get('picture_url'))

    @staticmethod
    def _without_picture(parts: List[Dict]) -> List[Dict]:
        """Parts the team makes whose picture GPRO lacks, or has from before a change.
        Bought parts go without."""
        return [part for part in parts if part.get('picture_url') and not _is_bought(part)
                and OnshapeLibrary._picture_kept(part) != part['picture_url']]

    @staticmethod
    def load_pictures(document_id: str, mentor: bool = False) -> Dict:
        """Copy the pictures a document's parts lack, as far as today's calls go."""
        document = OnshapeLibrary._document(OnshapeLibrary._tree(), document_id, mentor)
        if not _loading.acquire(timeout=1):
            raise ConflictError('GPRO is already loading from Onshape. Try again in a minute.')
        try:
            contents = OnshapeLibrary._contents(document_id)
            wanted = OnshapeLibrary._without_picture(contents['parts'])
            if wanted:
                OnshapeUsage.about(document['name'])
                OnshapeUsage.require(1)
                left = OnshapeUsage.available()
                most = MAX_PICTURES if left is None else min(MAX_PICTURES, left)
                OnshapeLibrary._fetch_pictures(wanted[:most])
                OnshapeLibrary._save(f'document-{document_id}.json', contents)
        finally:
            _loading.release()
        return OnshapeLibrary.document(document_id, mentor)

    @staticmethod
    def _fetch_pictures(parts: List[Dict]) -> None:
        def fetch(part):
            try:
                picture = OnshapeClient.get(part['picture_url'], accept='image/png')
                OnshapeLibrary.picture_path(part['id']).write_bytes(picture)
                part['picture_kept'] = part['picture_url']
            except ServiceError:
                pass   # a part without a picture is still useful

        (OnshapeLibrary.folder / 'thumbnails').mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(4) as pool:
            # Each thread is told which app this is, and who is asking
            for done in [pool.submit(copy_context().run, fetch, part) for part in parts]:
                done.result()

"""Onshape ops: browse the saved library, read a part, make it a GPRO part.

ROUGH TEST (plans/onshape-import.md). Only what reads the saved copy is on the MCP allow
list, and adding a document by its link, which AI needs a person's yes for: loading a document
or opening a part spends the team's yearly Onshape allowance.
"""
from datetime import datetime
from typing import List, Literal, Optional

from pydantic import Field

from web.ops.core import FileOutput, NoInput, OpContext, OpInput, OpKind, OpOutput, op
from web.ops.library import Material
from web.ops.onshape_usage import require_approval, spending
from web.ops.operations import Operation
from web.ops.parts import Part
from web.services.onshape_library import OnshapeLibrary
from web.services.onshape_link_service import OnshapeLinkService
from web.services.onshape_service import OnshapeService


class GproPart(OpOutput):
    id: str
    name: str


class OnshapePart(OpOutput):
    """``title`` is the name to show: the tab's, or the document's if the tab has no real name.
    ``element_id`` is its tab, and ``tab_folder`` the folder that is in, if any. ``bought`` is a guess from its name. ``gpro_parts`` is the
    GPRO parts already linked to it."""
    id: str
    url: str
    element_id: str
    title: str
    document: str
    document_id: str
    studio: str
    tab_folder: str = ''
    name: str
    material: Optional[str] = None
    has_thumbnail: bool = False
    bought: bool = False
    gpro_parts: List[GproPart] = Field(default_factory=list)


class OnshapeFolder(OpOutput):
    id: str
    url: str
    name: str
    hidden: bool = False


class OnshapeDocumentSummary(OpOutput):
    """``part_count`` is null until the document's parts have been loaded. ``gpro_parts`` is
    the GPRO parts linked to it, and ``only_part`` its part, if it holds just one."""
    id: str
    url: str
    name: str
    modified_at: Optional[datetime] = None
    part_count: Optional[int] = None
    gpro_parts: List[GproPart] = Field(default_factory=list)
    only_part: Optional[OnshapePart] = None


class OnshapeListing(OpOutput):
    """``trail`` is the folders from the top down to this one. ``parts`` is only
    filled by a search."""
    refreshed_at: Optional[str] = None
    trail: List[OnshapeFolder]
    folders: List[OnshapeFolder]
    documents: List[OnshapeDocumentSummary]
    parts: List[OnshapePart]


class OnshapeDocument(OpOutput):
    """``loaded_at`` is null until its parts have been listed. ``gpro_parts`` is every
    GPRO part linked to something in it, listed or not."""
    id: str
    url: str
    name: str
    trail: List[OnshapeFolder]
    loaded_at: Optional[str] = None
    pictures_to_get: int = Field(description='Calls load_onshape_pictures would make now.')
    gpro_parts: List[GproPart]
    parts: List[OnshapePart]


class FoldersRefreshed(OpOutput):
    refreshed_at: str
    folder_count: int
    document_count: int


class BrowseOnshapeInput(OpInput):
    folder_id: Optional[str] = Field(
        default=None, description='Folder id. Leave out for the top level.')
    query: str = Field(default='', max_length=200, description='Words to search for.')
    everywhere: bool = Field(
        default=False, description='Search every folder, not only this one and those in it.')


class OnshapeDocumentRef(OpInput):
    id: str = Field(description='Document id from browse_onshape.')


class LoadOnshapeDocumentInput(OnshapeDocumentRef):
    refresh: bool = Field(
        default=False, description='Load again even if already loaded. Mentors only.')


class AddOnshapeDocumentInput(OpInput):
    link: str = Field(max_length=2000, description="The document's address in Onshape, at any of its tabs.")
    approved_calls: Optional[int] = Field(
        default=None, ge=1,
        description='AI only: how many Onshape calls the user said yes to, for this document, this time. '
                    'Never fill it in without asking.')


class HideOnshapeFolderInput(OpInput):
    id: str = Field(description='Folder id from browse_onshape.')
    hidden: bool = Field(description='True to hide it from everyone but mentors.')


class PlannedJob(OpOutput):
    name: str
    job_type: str
    tool: Optional[str] = None
    tube_side: Optional[int] = None
    operations: List[Operation]


class OnshapeFeature(OpOutput):
    """Holes, hexagons or cutouts that are alike. ``depth`` is null if they go right through;
    ``drill`` is the one in GPRO that suits a hole small enough to drill."""
    kind: Literal['hole', 'hexagon', 'cutout']
    size: Optional[float] = None
    depth: Optional[float] = None
    count: int
    drill: Optional[str] = None


class OnshapeFace(OpOutput):
    """A flat face seen from outside. ``drawing`` is SVG path data, in a box of its size."""
    width: float
    height: float
    both_sides: bool = Field(description='True if the opposite face is the same.')
    drawing: str
    features: List[OnshapeFeature]


class OnshapeTubeSide(OpOutput):
    side: int
    width: float
    answer: Literal['cuts', 'none', 'same']


class OnshapeTube(OpOutput):
    """A part that is a rectangular tube, and what each of its four sides would be in
    GPRO: its own cuts, none, or the same as the opposite side."""
    length: float
    width: float
    height: float
    wall: float
    sides: List[OnshapeTubeSide]
    cut_off_tool: Optional[str] = Field(
        default=None, description='The end mill that would cut the tube to length.')


class OnshapePlan(OpOutput):
    """An Onshape part, and what GPRO would make of it. Sizes are in inches. ``size`` is the
    box it fits in, longest side first. ``modified_at`` is when its document last changed.
    ``tube`` is set if the part is a rectangular tube."""
    part: OnshapePart
    size: List[float]
    modified_at: Optional[datetime] = None
    faces: List[OnshapeFace]
    tube: Optional[OnshapeTube] = None
    materials: List[Material]
    material_id: Optional[str] = None
    can_create: bool
    jobs: List[PlannedJob]
    notes: List[str]


class ReadOnshapePartInput(OpInput):
    id: str = Field(description='Part id from browse_onshape or get_onshape_document.')
    material_id: Optional[str] = Field(
        default=None, description='Material to plan for. Leave out for the first that fits.')


class OnshapePartRef(OpInput):
    id: str = Field(description='Part id from browse_onshape or get_onshape_document.')


class ImportOnshapePartInput(OpInput):
    id: str = Field(description='Part id from browse_onshape or get_onshape_document.')
    name: str = Field(min_length=1, max_length=200, description='Name for the GPRO part.')
    project_id: int = Field(description='The robot or other project it is for, from list_projects.')
    category: str = Field(
        min_length=1, max_length=100, description='Category name, as for create_part.')
    material_id: str = Field(
        description="Material id, one of the materials read_onshape_part says fit the part.")
    cut_to_length: bool = Field(
        default=True,
        description='Tubes only: add a cut across every side at the length of the part, for '
                    'stock that is longer than the part. False if the stock is already cut '
                    'to length.')


@op(
    name='browse_onshape',
    description="List a folder of the team's Onshape documents, or search them and their parts, from GPRO's "
                'saved copy. Free.',
    kind=OpKind.READ,
    input=BrowseOnshapeInput,
    output=OnshapeListing,
)
def browse_onshape(params: BrowseOnshapeInput, ctx: OpContext):
    listing = OnshapeLibrary.browse(params.folder_id, params.query, params.everywhere, ctx.mentor)
    return {**listing, 'parts': OnshapeLinkService.with_gpro_parts(listing['parts']),
            'documents': OnshapeLinkService.with_documents_parts(listing['documents'])}


def _linked(document):
    """A document of the library, with the GPRO parts linked to it."""
    return {**document, 'gpro_parts': OnshapeLinkService.in_document(document['id']),
            'parts': OnshapeLinkService.with_gpro_parts(document['parts'])}


@op(
    name='get_onshape_document',
    description="List a document's tabs, the folders they are in and their parts, from GPRO's saved copy. Free.",
    kind=OpKind.READ,
    input=OnshapeDocumentRef,
    output=OnshapeDocument,
)
def get_onshape_document(params: OnshapeDocumentRef, ctx: OpContext):
    return _linked(OnshapeLibrary.document(params.id, ctx.mentor))


@op(
    name='load_onshape_document',
    description="Copy an Onshape document's parts into GPRO, without their pictures. Spends "
                'two Onshape calls; a big document takes over a minute.',
    kind=OpKind.WRITE,
    input=LoadOnshapeDocumentInput,
    output=OnshapeDocument,
)
def load_onshape_document(params: LoadOnshapeDocumentInput, ctx: OpContext):
    with spending(ctx, 'load_parts'):
        return _linked(OnshapeLibrary.load_document(params.id, params.refresh, ctx.mentor))


@op(
    name='add_onshape_document',
    description="Add an Onshape document browse_onshape doesn't find, by its link. ASK THE USER FIRST, each time: it "
                'spends up to 4 limited calls.',
    kind=OpKind.WRITE,
    input=AddOnshapeDocumentInput,
    output=OnshapeDocument,
)
def add_onshape_document(params: AddOnshapeDocumentInput, ctx: OpContext):
    require_approval(ctx, params.approved_calls, OnshapeLibrary.calls_to_add(params.link, ctx.mentor), 'Adding it')
    with spending(ctx, 'add_document'):
        return _linked(OnshapeLibrary.add_by_link(params.link, ctx.mentor))


@op(
    name='load_onshape_pictures',
    description="Copy the pictures a document's parts lack into GPRO, except bought parts'. "
                'Spends an Onshape call for each, 40 at most.',
    kind=OpKind.WRITE,
    input=OnshapeDocumentRef,
    output=OnshapeDocument,
)
def load_onshape_pictures(params: OnshapeDocumentRef, ctx: OpContext):
    with spending(ctx, 'load_pictures'):
        return _linked(OnshapeLibrary.load_pictures(params.id, ctx.mentor))


@op(
    name='refresh_onshape_folders',
    description="Copy the team's Onshape folders and list of documents into GPRO. "
                'Spends a call per 20 documents and one per folder. Mentors only.',
    kind=OpKind.WRITE,
    input=NoInput,
    output=FoldersRefreshed,
    mentor_only=True,
)
def refresh_onshape_folders(params: NoInput, ctx: OpContext):
    with spending(ctx, 'copy_folders'):
        tree = OnshapeLibrary.refresh_folders()
    return {'refreshed_at': tree['refreshed_at'], 'folder_count': len(tree['folders']),
            'document_count': len(tree['documents'])}


@op(
    name='hide_onshape_folder',
    description='Hide an Onshape folder, and everything in it, from everyone but '
                'mentors; or show it again. Changes nothing in Onshape. Mentors only.',
    kind=OpKind.WRITE,
    input=HideOnshapeFolderInput,
    output=OnshapeFolder,
    mentor_only=True,
)
def hide_onshape_folder(params: HideOnshapeFolderInput, ctx: OpContext):
    return OnshapeLibrary.set_hidden(params.id, params.hidden)


@op(
    name='get_onshape_picture',
    description="Get the saved picture of an Onshape part. Does not call Onshape.",
    kind=OpKind.READ,
    input=OnshapePartRef,
    output=FileOutput,
)
def get_onshape_picture(params: OnshapePartRef, ctx: OpContext):
    return FileOutput(content=OnshapeLibrary.picture(params.id, ctx.mentor),
                      filename='part.png', mimetype='image/png')


@op(
    name='read_onshape_part',
    description='Read one Onshape part and plan its GPRO jobs. Nothing is created. The '
                'first read of a Part Studio spends one Onshape call.',
    kind=OpKind.READ,
    input=ReadOnshapePartInput,
    output=OnshapePlan,
)
def read_onshape_part(params: ReadOnshapePartInput, ctx: OpContext):
    with spending(ctx, 'read_part'):
        plan = OnshapeService.read(params.id, params.material_id, ctx.mentor)
    return {**plan, 'part': OnshapeLinkService.with_gpro_parts([plan['part']])[0]}


@op(
    name='import_onshape_part',
    description='Create a GPRO part, with its jobs and operations, from an Onshape part.',
    kind=OpKind.WRITE,
    input=ImportOnshapePartInput,
    output=Part,
)
def import_onshape_part(params: ImportOnshapePartInput, ctx: OpContext):
    with spending(ctx, 'read_part'):
        return OnshapeService.create_part(
            params.id, params.name, params.project_id, params.category, params.material_id,
            ctx.mentor, ctx.actor, params.cut_to_length)

"""3D printing ops: parts to print, and their print files.

AI may look at the parts, upload a file to print, and with a person's yes to the Onshape calls get
models from there and check for changes. It can't make a print file or print.
"""
from datetime import datetime
from typing import List, Literal, Optional

from pydantic import Field, model_validator

from web.ops.core import FileOutput, NoInput, OpContext, OpInput, OpKind, OpOutput, op
from web.ops.onshape_usage import NeedsApproval, require_approval, spending
from web.ops.parts import Category, ProjectRef, Season
from web.services.model_file import MOST_FILE_BYTES  # noqa: F401 (for the upload routes)
from web.services.model_upload import ModelUpload
from web.services.onshape_library import OnshapeLibrary
from web.services.original_file import OriginalFile
from web.services.print_service import MM_PER_INCH, MODEL_CALLS, PrintService


# --- Shapes ---

class PrintedPart(OpOutput):
    """A part to 3D print. ``size`` is the box it fits in, in inches, as drawn in Onshape.
    ``shape`` is 'current', 'changed' if its tab has been edited in Onshape since the model was
    got, or 'unknown'. It goes by when GPRO last looked, ``checked_at``. A part that came from a
    file has that ``file_name``, the shape 'uploaded', and nothing of Onshape's. ``original_url``
    downloads the file as it was sent, if it was kept."""
    id: str
    onshape_id: Optional[str] = None
    file_name: Optional[str] = None
    original_url: Optional[str] = None
    name: str
    season: Season
    project: ProjectRef
    category: Category
    size: List[float]
    too_big: bool
    url: Optional[str] = None
    document_id: Optional[str] = None
    model_from: datetime
    shape: str
    checked_at: Optional[datetime] = None
    added_by: Optional[str] = None


class PrintedFromFile(PrintedPart):
    """``not_kept`` is why the original file wasn't kept, if it wasn't."""
    not_kept: Optional[str] = None


class PrintedPartList(OpOutput):
    parts: List[PrintedPart]


class PrintedTab(PrintedPartList):
    """``missing`` is the Onshape names of parts that couldn't be got."""
    missing: List[str]


class PrintsChecked(PrintedPartList):
    """``missed`` is the names of parts whose Onshape document couldn't be looked at."""
    missed: List[str]


class PrintOfPart(OpOutput):
    """``onshape_id`` is the part's id now. The print has another if Onshape renumbered the part."""
    onshape_id: str
    part: PrintedPart


class PrintsOfTab(OpOutput):
    prints: List[PrintOfPart]


class PrintedPartDeleted(OpOutput):
    id: str
    deleted: bool = True


class PrintChoice(OpOutput):
    id: str
    label: str
    about: str


class PrintOptions(OpOutput):
    """The first of each list is the usual choice."""
    printer: str
    filaments: List[PrintChoice]
    strengths: List[PrintChoice]
    most_copies: int


class PreparedPrint(OpOutput):
    seconds: int
    grams: float


class PrintedPartRef(OpInput):
    id: str = Field(description='Id from list_printed_parts.')


class ListPrintedPartsInput(OpInput):
    season_id: Optional[int] = Field(
        default=None, description='From list_seasons. Default: the current season.')
    project_id: Optional[int] = Field(
        default=None, description='From list_projects. Default: every project of the season.')


class CheckPrintedPartsInput(ListPrintedPartsInput, NeedsApproval):
    pass


class ListPrintsOfInput(OpInput):
    onshape_id: str = Field(description='Part id from browse_onshape or get_onshape_document.')


class ListPrintsOfTabInput(OpInput):
    document_id: str = Field(description='Document id from browse_onshape.')
    element_id: str = Field(description="The tab's id: element_id from get_onshape_document.")


class AddPrintedPartInput(OpInput):
    onshape_id: str = Field(description='Part id from browse_onshape or get_onshape_document.')
    name: str = Field(min_length=1, max_length=200, description='Name for the part in GPRO.')
    project_id: int = Field(description='The robot or other project it is for, from list_projects.')
    category: str = Field(
        min_length=1, max_length=100, description='Category name, as for create_part.')


class PartToPrint(OpInput):
    onshape_id: str = Field(description='Part id from browse_onshape or get_onshape_document.')
    name: str = Field(min_length=1, max_length=200, description='Name for the part in GPRO.')


class AddPrintedPartsInput(NeedsApproval):
    parts: List[PartToPrint] = Field(
        min_length=1, max_length=200, description='Parts that are all in one Onshape tab.')
    project_id: int = Field(description='The robot or other project it is for, from list_projects.')
    category: str = Field(
        min_length=1, max_length=100, description='Category name, as for create_part.')


class ModelFile(OpInput):
    file_name: str = Field(min_length=1, max_length=200, description='Its name, e.g. spacer.step.')
    units: Literal['mm', 'in'] = Field(
        default='mm', description="What an STL is drawn in: it doesn't say. A STEP file does.")


class KeptFile(ModelFile):
    file: bytes = Field(description='An STL or STEP file, as it is.')
    keep_at: Optional[str] = Field(
        default=None, description='Address at fpro.team to keep the file. Default: one for whoever is signed in.')


class AddPrintedFileInput(KeptFile):
    id: Optional[str] = Field(default=None, max_length=36, description='The id to give it. Default: a new one.')
    name: str = Field(min_length=1, max_length=200, description='Name for the part in GPRO.')
    project_id: int = Field(description='The robot or other project it is for, from list_projects.')
    category: str = Field(
        min_length=1, max_length=100, description='Category name, as for create_part.')


class ReplacePrintedFileInput(KeptFile, PrintedPartRef):
    pass


class StartModelUploadInput(ModelFile):
    name: Optional[str] = Field(
        default=None, min_length=1, max_length=200, description='For a new part: its name.')
    project_id: Optional[int] = Field(default=None, description='For a new part. From list_projects.')
    category: Optional[str] = Field(
        default=None, min_length=1, max_length=100, description='For a new part. As for create_part.')
    id: Optional[str] = Field(
        default=None, description='To replace the file of a part instead: its id, from list_printed_parts.')

    @model_validator(mode='after')
    def new_or_replaced(self):
        new = [self.name, self.project_id, self.category]
        if self.id and any(field is not None for field in new):
            raise ValueError('Send id alone to replace a file, or name, project_id and category for a new part')
        if not self.id and None in new:
            raise ValueError('A new part needs name, project_id and category')
        return self


class ModelUploadAddress(OpOutput):
    """Where to send a file (``url``), or for a person to upload it (``page``)."""
    url: str
    page: str
    minutes: int


class PrintInput(PrintedPartRef):
    strength: str = Field(default='standard', description='From get_print_options.')
    filament: str = Field(default='pla', description='From get_print_options.')
    copies: int = Field(default=1, ge=1, le=20, description='How many to print at once.')
    orient: bool = Field(
        default=True,
        description='Turn the part whichever way up prints best. False leaves it as it is '
                    'drawn, with its Z up.')


def _shown_all(parts):
    shapes = PrintService.shapes(parts)
    return [{**{name: getattr(part, name) for name in PrintedPart.model_fields
                if name not in ('size', 'too_big', 'shape', 'checked_at', 'original_url')},
             'original_url': OriginalFile.url(part),
             'size': [side / MM_PER_INCH for side in part.size_mm],
             'too_big': PrintService.too_big(part.size_mm), **shapes[part.id]} for part in parts]


def _shown(part):
    return _shown_all([part])[0]


def _kept(part, params):
    """The part, once its file has been sent to be kept."""
    problem = OriginalFile.keep(part, params.file, params.keep_at)
    return {**_shown(part), 'not_kept': problem}


def _choices(params):
    return params.model_dump(exclude={'id'})


# --- Ops ---

@op(
    name='get_print_options',
    description='The 3D printer, and the filaments and strengths a part can be printed in.',
    kind=OpKind.READ,
    input=NoInput,
    output=PrintOptions,
)
def get_print_options(params: NoInput, ctx: OpContext):
    return PrintService.options()


@op(
    name='list_printed_parts',
    description="List a season's or project's 3D printed parts, which list_parts leaves out. Free.",
    kind=OpKind.READ,
    input=ListPrintedPartsInput,
    output=PrintedPartList,
)
def list_printed_parts(params: ListPrintedPartsInput, ctx: OpContext):
    return {'parts': _shown_all(PrintService.get_all(params.season_id, params.project_id))}


@op(
    name='check_printed_parts',
    description='See which 3D printed parts may have changed in Onshape. ASK THE USER FIRST, each time: a limited '
                'call for each document.',
    kind=OpKind.WRITE,
    input=CheckPrintedPartsInput,
    output=PrintsChecked,
)
def check_printed_parts(params: CheckPrintedPartsInput, ctx: OpContext):
    require_approval(ctx, params.approved_calls, PrintService.calls_to_check(params.season_id, params.project_id),
                     'Checking them')
    with spending(ctx, 'check_prints'):
        found = PrintService.check(params.season_id, params.project_id, ctx.mentor)
    return {'parts': _shown_all(found['parts']), 'missed': found['missed']}


@op(
    name='list_prints_of_onshape_part',
    description='List the parts for 3D printing that were made from one Onshape part.',
    kind=OpKind.READ,
    input=ListPrintsOfInput,
    output=PrintedPartList,
)
def list_prints_of_onshape_part(params: ListPrintsOfInput, ctx: OpContext):
    return {'parts': _shown_all(PrintService.of_onshape_part(
        OnshapeLibrary.part(params.onshape_id, ctx.mentor)))}


@op(
    name='list_prints_of_onshape_tab',
    description="List this season's 3D printed parts made from one Onshape tab, even if Onshape has renumbered them. "
                'Free.',
    kind=OpKind.READ,
    input=ListPrintsOfTabInput,
    output=PrintsOfTab,
)
def list_prints_of_onshape_tab(params: ListPrintsOfTabInput, ctx: OpContext):
    found = PrintService.of_tab(params.document_id, params.element_id, mentor=ctx.mentor)
    return {'prints': [{'onshape_id': id, 'part': _shown(part)}
                       for id, parts in found.items() for part in parts]}


@op(
    name='get_printed_part',
    description='Get a 3D printed part.',
    kind=OpKind.READ,
    input=PrintedPartRef,
    output=PrintedPart,
)
def get_printed_part(params: PrintedPartRef, ctx: OpContext):
    return _shown(PrintService.require(params.id))


@op(
    name='add_printed_part',
    description='Copy the model of an Onshape part into GPRO, to 3D print. Spends about two '
                'Onshape calls.',
    kind=OpKind.WRITE,
    input=AddPrintedPartInput,
    output=PrintedPart,
)
def add_printed_part(params: AddPrintedPartInput, ctx: OpContext):
    with spending(ctx, 'get_model'):
        return _shown(PrintService.add(
            params.onshape_id, params.name, params.project_id, params.category, ctx.mentor, ctx.actor))


@op(
    name='add_printed_parts',
    description="Get, or update, any number of one tab's parts to 3D print. ASK THE USER FIRST, each time: it spends "
                '2 limited calls.',
    kind=OpKind.WRITE,
    input=AddPrintedPartsInput,
    output=PrintedTab,
)
def add_printed_parts(params: AddPrintedPartsInput, ctx: OpContext):
    require_approval(ctx, params.approved_calls, MODEL_CALLS, 'Getting them')
    with spending(ctx, 'get_model'):
        made = PrintService.add_tab({part.onshape_id: part.name for part in params.parts},
                                    params.project_id, params.category, ctx.mentor, ctx.actor)
    return {'parts': _shown_all(made['parts']), 'missing': made['missing']}


@op(
    name='refresh_printed_part',
    description="Get a printed part's model from Onshape again, after it changed there. Spends "
                'about two Onshape calls.',
    kind=OpKind.WRITE,
    input=PrintedPartRef,
    output=PrintedPart,
)
def refresh_printed_part(params: PrintedPartRef, ctx: OpContext):
    with spending(ctx, 'get_model'):
        return _shown(PrintService.refresh(params.id))


@op(
    name='add_printed_file',
    description='Make a part to 3D print from an STL or STEP file. Uses no Onshape calls.',
    kind=OpKind.WRITE,
    input=AddPrintedFileInput,
    output=PrintedFromFile,
)
def add_printed_file(params: AddPrintedFileInput, ctx: OpContext):
    return _kept(PrintService.add_file(**params.model_dump(exclude={'keep_at'}), added_by=ctx.actor), params)


@op(
    name='replace_printed_file',
    description='Give a part that came from a file a corrected one. It keeps its name, place and prints.',
    kind=OpKind.WRITE,
    input=ReplacePrintedFileInput,
    output=PrintedFromFile,
)
def replace_printed_file(params: ReplacePrintedFileInput, ctx: OpContext):
    return _kept(PrintService.replace_file(**params.model_dump(exclude={'keep_at'})), params)


@op(
    name='start_model_upload',
    description="3D print someone's STL or STEP file, or replace one: get an address to send it to. "
                'No Onshape calls. Nothing private: parents can open it.',
    kind=OpKind.WRITE,
    input=StartModelUploadInput,
    output=ModelUploadAddress,
)
def start_model_upload(params: StartModelUploadInput, ctx: OpContext):
    return ModelUpload.start(ctx.actor, **params.model_dump(), ticket=ctx.ticket)


@op(
    name='delete_printed_part',
    description='Remove a part for 3D printing from GPRO. Nothing in Onshape changes.',
    kind=OpKind.DESTRUCTIVE,
    input=PrintedPartRef,
    output=PrintedPartDeleted,
)
def delete_printed_part(params: PrintedPartRef, ctx: OpContext):
    original = PrintService.require(params.id).original
    PrintService.delete(params.id)
    OriginalFile.forget(original, ctx.ticket)
    return {'id': params.id}


@op(
    name='prepare_print',
    description="Slice a part for the 3D printer, and say how long it takes to print and "
                'how much filament it uses. Prints nothing.',
    kind=OpKind.OUTPUT,
    input=PrintInput,
    output=PreparedPrint,
)
def prepare_print(params: PrintInput, ctx: OpContext):
    return PrintService.prepare(params.id, **_choices(params))


@op(
    name='get_prepared_picture',
    description='The picture of a print file: the parts as they will lie on the bed.',
    kind=OpKind.OUTPUT,
    input=PrintInput,
    output=FileOutput,
)
def get_prepared_picture(params: PrintInput, ctx: OpContext):
    return PrintService.picture(PrintService.file_name(params.id, **_choices(params)))


@op(
    name='download_print_file',
    description='Get the file that prints a part, to open in Bambu Studio.',
    kind=OpKind.OUTPUT,
    input=PrintInput,
    output=FileOutput,
)
def download_print_file(params: PrintInput, ctx: OpContext):
    return PrintService.download(params.id, **_choices(params))

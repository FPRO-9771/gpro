"""Onshape upload and link ops: check a part, upload it, and read or forget its link.

Not on the MCP allow list: an upload writes to the team's Onshape and spends
calls from its yearly allowance.
"""
from datetime import datetime
from typing import List, Optional

from pydantic import Field, model_validator

from web.ops.core import NoInput, OpContext, OpInput, OpKind, OpOutput, op
from web.ops.gcode import ValidationIssue
from web.ops.onshape_usage import spending
from web.ops.parts import PartRef
from web.services.onshape_export_service import OnshapeExportService
from web.services.onshape_link_service import OnshapeLinkService


class OnshapeLink(OpOutput):
    """The Onshape part a GPRO part is. ``made_in`` is 'gpro' if it was uploaded and
    'onshape' if it was imported. ``finished`` is false while it is being uploaded."""
    part_id: str
    made_in: str
    url: Optional[str] = None
    finished: bool
    state: Optional[str] = Field(
        default=None, description="'unfinished', 'imported', 'current', 'changed' (GPRO's part has "
                                  "been changed since it was sent) or 'unknown'.")
    changes: List[str] = Field(default_factory=list, description='What has changed, in words.')
    sent_at: Optional[datetime] = None
    changed_in_gpro: bool
    document_id: Optional[str] = None
    workspace_id: Optional[str] = None
    element_id: Optional[str] = None
    onshape_part_id: Optional[str] = None
    microversion: Optional[str] = None
    part_version: Optional[int] = None
    linked_by: Optional[str] = None
    created_at: Optional[datetime] = None


class UploadProblem(ValidationIssue):
    job_id: Optional[str] = None


class OnshapeUploadCheck(OpOutput):
    """``calls`` is the Onshape calls it would take, and one more for a new document."""
    part_id: str
    can_upload: bool
    calls: Optional[int] = None
    problems: List[UploadProblem]
    link: Optional[OnshapeLink] = None


class OnshapeUpdateCheck(OpOutput):
    """``calls`` is null if it isn't known until the part has been read from Onshape."""
    part_id: str
    can_update: bool
    calls: Optional[int] = None
    problems: List[UploadProblem]
    link: OnshapeLink


class UpdateOnshapeInput(PartRef):
    overwrite: bool = Field(
        default=False, description='True to undo what someone changed in Onshape in the part GPRO made.')


class OnshapeUpdated(OpOutput):
    """``edited``: features someone has changed in Onshape since, which stopped the update."""
    updated: bool
    edited: List[str]
    link: OnshapeLink


class PartOnshapeLink(OpOutput):
    part_id: str
    link: Optional[OnshapeLink] = None


class OnshapeLinkList(OpOutput):
    links: List[OnshapeLink]


class OnshapeUnlinked(OpOutput):
    part_id: str
    unlinked: bool = True


class NewDocument(OpInput):
    name: str = Field(min_length=1, max_length=200, description='Name for the document.')
    folder_id: Optional[str] = Field(
        default=None, description='Folder to make it in, from browse_onshape. Leave out for the top.')


class UploadPartInput(PartRef):
    """Give a document_id, or a new_document to make for the part."""
    document_id: Optional[str] = Field(
        default=None, description='Id of the Onshape document to put the part in, from browse_onshape.')
    new_document: Optional[NewDocument] = Field(
        default=None, description='Make a new document for the part instead.')

    @model_validator(mode='after')
    def _one_place(self):
        if bool(self.document_id) == bool(self.new_document):
            raise ValueError('Give a document_id or a new_document, and not both')
        return self


@op(
    name='get_onshape_link',
    description='The Onshape part a part is linked to, if any. Does not call Onshape.',
    kind=OpKind.READ,
    input=PartRef,
    output=PartOnshapeLink,
)
def get_onshape_link(params: PartRef, ctx: OpContext):
    return {'part_id': params.part_id,
            'link': OnshapeExportService.with_state(OnshapeLinkService.get(params.part_id))}


@op(
    name='list_onshape_links',
    description='Every part that is linked to Onshape, and to what. Does not call Onshape.',
    kind=OpKind.READ,
    input=NoInput,
    output=OnshapeLinkList,
)
def list_onshape_links(params: NoInput, ctx: OpContext):
    return {'links': [OnshapeExportService.with_state(link) for link in OnshapeLinkService.get_all()]}


@op(
    name='check_onshape_upload',
    description='Check whether a part can be uploaded to Onshape: everything in its way, and '
                'the Onshape part it is linked to, if any. Does not call Onshape.',
    kind=OpKind.READ,
    input=PartRef,
    output=OnshapeUploadCheck,
)
def check_onshape_upload(params: PartRef, ctx: OpContext):
    return OnshapeExportService.check(params.part_id)


@op(
    name='upload_part_to_onshape',
    description='Make a flat part in a new tab of an Onshape document, or of a new one, and link the '
                'two. Refused if the part is already linked. Spends about 6 Onshape calls.',
    kind=OpKind.WRITE,
    input=UploadPartInput,
    output=OnshapeLink,
)
def upload_part_to_onshape(params: UploadPartInput, ctx: OpContext):
    with spending(ctx, 'upload'):
        return OnshapeExportService.with_state(OnshapeExportService.upload(
            params.part_id, params.document_id,
            params.new_document.model_dump() if params.new_document else None, ctx.mentor, ctx.actor))


@op(
    name='check_onshape_update',
    description='What sending a part to Onshape again would change, and everything in its way. '
                'Does not call Onshape.',
    kind=OpKind.READ,
    input=PartRef,
    output=OnshapeUpdateCheck,
)
def check_onshape_update(params: PartRef, ctx: OpContext):
    return OnshapeExportService.check_update(params.part_id)


@op(
    name='update_onshape_part',
    description='Send a changed part to Onshape again, into the same tab, so that assemblies using it '
                'follow. Spends a call to look, and one for each sketch or cut that changed.',
    kind=OpKind.WRITE,
    input=UpdateOnshapeInput,
    output=OnshapeUpdated,
)
def update_onshape_part(params: UpdateOnshapeInput, ctx: OpContext):
    with spending(ctx, 'update'):
        return OnshapeExportService.update(params.part_id, params.overwrite)


@op(
    name='unlink_onshape_part',
    description='Forget which Onshape part this part is, so it can be uploaded again. Nothing in '
                'Onshape is changed.',
    kind=OpKind.WRITE,
    input=PartRef,
    output=OnshapeUnlinked,
)
def unlink_onshape_part(params: PartRef, ctx: OpContext):
    OnshapeLinkService.unlink(params.part_id)
    return {'part_id': params.part_id}

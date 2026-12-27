"""Onshape upload and link ops: check a part, upload it, update it, and read or forget its link.

AI may upload and update only with a person's yes each time, because calls to
Onshape are few and shared and what it changes is the team's robot. That isn't
left to its instructions: ``_approved`` refuses it without the number of calls
the person agreed to, and an update names the changes it may undo, which can
only be learned from being refused.
"""
from datetime import datetime
from typing import List, Optional

from pydantic import Field, model_validator

from web.ops.core import (
    SOURCE_MCP, NoInput, OpContext, OpInput, OpInvalid, OpKind, OpOutput, op
)
from web.ops.gcode import ValidationIssue
from web.ops.onshape_usage import OnshapeAllowance, spending
from web.ops.parts import PartRef
from web.services.onshape_export_service import OnshapeExportService
from web.services.onshape_link_service import OnshapeLinkService
from web.services.onshape_usage import OnshapeUsage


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
    allowance: Optional[OnshapeAllowance] = None
    problems: List[UploadProblem]
    link: Optional[OnshapeLink] = None


class OnshapeUpdateCheck(OpOutput):
    """``calls`` is null if it isn't known until the part has been read from Onshape;
    ``most_calls`` is then the most it could be."""
    part_id: str
    can_update: bool
    calls: Optional[int] = None
    most_calls: Optional[int] = None
    allowance: Optional[OnshapeAllowance] = None
    warnings: List[str]
    problems: List[UploadProblem]
    link: OnshapeLink


_APPROVED = ('AI only: how many Onshape calls the user said yes to, for this part, this time, after you told '
             'them the number. Never fill it in without asking.')


class UpdateOnshapeInput(PartRef):
    approved_calls: Optional[int] = Field(default=None, ge=1, description=_APPROVED)
    overwrite: List[str] = Field(
        default_factory=list,
        description="Someone's changes in Onshape that the user agreed to lose, exactly as a refused update named "
                    'them. Leave out otherwise.')


def _approved(ctx: OpContext, approved: Optional[int], needed: int, doing: str) -> None:
    """Refuse AI unless a person has agreed to at least the calls this needs."""
    if ctx.source == SOURCE_MCP and (approved or 0) < needed:
        said = f'The user agreed to {approved}. ' if approved else ''
        raise OpInvalid(
            f"Not sent: this needs the user's approval. {said}{doing} uses up to {needed} of the team's limited "
            'Onshape calls. Tell the user that number and what will change, and wait for a yes. Then call again '
            f'with approved_calls: {needed}.')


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
    approved_calls: Optional[int] = Field(default=None, ge=1, description=_APPROVED)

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
    description='Whether a part can go to Onshape, what is in its way, and the calls it would use. Free.',
    kind=OpKind.READ,
    input=PartRef,
    output=OnshapeUploadCheck,
)
def check_onshape_upload(params: PartRef, ctx: OpContext):
    return {**OnshapeExportService.check(params.part_id), 'allowance': OnshapeUsage.summary(ctx.user_id, ctx.mentor)}


@op(
    name='upload_part_to_onshape',
    description="Make a part in Onshape. ASK THE USER FIRST, each time: it spends the team's limited "
                'calls. See check_onshape_upload.',
    kind=OpKind.WRITE,
    input=UploadPartInput,
    output=OnshapeLink,
)
def upload_part_to_onshape(params: UploadPartInput, ctx: OpContext):
    check = OnshapeExportService.check(params.part_id)
    if check['can_upload']:     # If not, the service says why
        _approved(ctx, params.approved_calls, check['calls'] + bool(params.new_document), 'Uploading it')
    with spending(ctx, 'upload'):
        return OnshapeExportService.with_state(OnshapeExportService.upload(
            params.part_id, params.document_id,
            params.new_document.model_dump() if params.new_document else None, ctx.mentor, ctx.actor))


@op(
    name='check_onshape_update',
    description='What updating a part in Onshape would change, with warnings, and the calls it would use. Free.',
    kind=OpKind.READ,
    input=PartRef,
    output=OnshapeUpdateCheck,
)
def check_onshape_update(params: PartRef, ctx: OpContext):
    return {**OnshapeExportService.check_update(params.part_id),
            'allowance': OnshapeUsage.summary(ctx.user_id, ctx.mentor)}


@op(
    name='update_onshape_part',
    description='Send a changed part to Onshape again. ASK THE USER FIRST, each time: it spends limited '
                'calls. See check_onshape_update.',
    kind=OpKind.WRITE,
    input=UpdateOnshapeInput,
    output=OnshapeUpdated,
)
def update_onshape_part(params: UpdateOnshapeInput, ctx: OpContext):
    most_calls = None
    if ctx.source == SOURCE_MCP:
        check = OnshapeExportService.check_update(params.part_id)
        if check['can_update'] and not (check['link'].state == 'current' and check['calls'] is not None):
            # If what is there has to be read first, the service stops at what was agreed to
            _approved(ctx, params.approved_calls, check['most_calls'], 'Updating it')
            most_calls = params.approved_calls
    with spending(ctx, 'update'):
        return OnshapeExportService.update(params.part_id, params.overwrite, most_calls)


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

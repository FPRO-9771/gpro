"""Onshape upload and link ops: check a part, upload it, and read or forget its link.

Not on the MCP allow list: an upload writes to the team's Onshape and spends
calls from its yearly allowance.
"""
from datetime import datetime
from typing import List, Optional

from pydantic import Field

from web.ops.core import OpContext, OpInput, OpKind, OpOutput, op
from web.ops.gcode import ValidationIssue
from web.ops.parts import PartRef
from web.services.onshape_export_service import OnshapeExportService
from web.services.onshape_link_service import OnshapeLinkService


class OnshapeLink(OpOutput):
    """The Onshape part a GPRO part is. ``made_in`` is 'gpro' if it was uploaded and
    'onshape' if it was imported. ``finished`` is false while it is being uploaded."""
    part_id: str
    made_in: str
    url: str
    finished: bool
    changed_in_gpro: bool
    document_id: str
    workspace_id: str
    element_id: Optional[str] = None
    onshape_part_id: Optional[str] = None
    microversion: Optional[str] = None
    part_version: Optional[int] = None
    linked_by: Optional[str] = None
    created_at: Optional[datetime] = None


class UploadProblem(ValidationIssue):
    job_id: Optional[str] = None


class OnshapeUploadCheck(OpOutput):
    part_id: str
    can_upload: bool
    problems: List[UploadProblem]
    link: Optional[OnshapeLink] = None


class PartOnshapeLink(OpOutput):
    part_id: str
    link: Optional[OnshapeLink] = None


class OnshapeUnlinked(OpOutput):
    part_id: str
    unlinked: bool = True


class UploadPartInput(PartRef):
    document_id: str = Field(
        description='Id of the Onshape document to put the part in, from browse_onshape.')


@op(
    name='get_onshape_link',
    description='The Onshape part a part is linked to, if any. Does not call Onshape.',
    kind=OpKind.READ,
    input=PartRef,
    output=PartOnshapeLink,
)
def get_onshape_link(params: PartRef, ctx: OpContext):
    return {'part_id': params.part_id, 'link': OnshapeLinkService.get(params.part_id)}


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
    description='Make a flat part in a new tab of an Onshape document and link the two. Refused '
                'if the part is already linked. Spends about 6 Onshape calls.',
    kind=OpKind.WRITE,
    input=UploadPartInput,
    output=OnshapeLink,
)
def upload_part_to_onshape(params: UploadPartInput, ctx: OpContext):
    return OnshapeExportService.upload(params.part_id, params.document_id, ctx.mentor, ctx.actor)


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

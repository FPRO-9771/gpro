"""Document ops: the files on a project's page. fpro.team keeps them (web/services/document_service.py).

AI may do all of it but go back to an older version: that is left to a person, who can look at both.
"""
from datetime import datetime
from typing import List, Optional

from pydantic import Field

from web.ops.core import SOURCE_MCP, OpContext, OpInput, OpInvalid, OpKind, OpOutput, op
from web.ops.parts import ProjectIdInput
from web.services.document_service import DocumentService


# --- Shapes ---

class DocumentVersion(OpOutput):
    """``shown`` is whether a browser opens it, rather than downloads it."""
    number: int
    kind: str
    shown: bool
    size: int
    by: str
    at: datetime
    url: str


class Document(OpOutput):
    """``url`` always opens the last of ``versions``, for someone who is signed in."""
    id: str
    name: str
    url: str
    removed_by: Optional[str] = None
    versions: List[DocumentVersion]


class DocumentList(OpOutput):
    """In bytes: no file can be over ``largest``, and over ``large`` ask if it has to be."""
    documents: List[Document]
    large: int
    largest: int


class DocumentUploadAddress(OpOutput):
    """Send the file as the body of a PUT. ``page`` is where a person can add one instead."""
    url: str
    document: str
    minutes: int
    page: Optional[str] = None


class ListDocumentsInput(ProjectIdInput):
    removed: bool = Field(default=False, description='The removed ones instead.')


class StartDocumentUploadInput(OpInput):
    file_name: str = Field(min_length=1, max_length=200, description="The file's name, with its ending.")
    project_id: Optional[int] = Field(default=None, description='For a new document. From list_projects.')
    document_id: Optional[str] = Field(
        default=None, description='For a newer version of this one instead. From list_documents.')
    name: str = Field(default='', max_length=120, description="What to call a new one. Default: the file's name.")


class DocumentRef(OpInput):
    document_id: str = Field(description='From list_documents.')


class RenameDocumentInput(DocumentRef):
    name: str = Field(min_length=1, max_length=120, description='New name.')


class UseVersionInput(DocumentRef):
    version: int = Field(ge=1, description='The older version to go back to.')


def _ticket(ctx: OpContext) -> Optional[str]:
    """Claude's calls need the person's pass. A connection from before GPRO kept it has none."""
    if ctx.source == SOURCE_MCP and not ctx.ticket:
        raise OpInvalid("This connection can't reach documents yet. Try again in an hour, or ask the user to "
                        'connect GPRO again.')
    return ctx.ticket


# --- Ops ---

@op(
    name='list_documents',
    description="List a project's documents: PDFs, drawings, CAD. The user can open them. You can't read them.",
    kind=OpKind.READ,
    input=ListDocumentsInput,
    output=DocumentList,
)
def list_documents(params: ListDocumentsInput, ctx: OpContext):
    return DocumentService.get_all(params.project_id, params.removed, _ticket(ctx))


@op(
    name='start_document_upload',
    description='Get an address to send a document to, for a project. Nothing private: parents and fans can open it.',
    kind=OpKind.WRITE,
    input=StartDocumentUploadInput,
    output=DocumentUploadAddress,
)
def start_document_upload(params: StartDocumentUploadInput, ctx: OpContext):
    return DocumentService.start_upload(**params.model_dump(), ticket=_ticket(ctx))


@op(
    name='rename_document',
    description="Rename a project's document.",
    kind=OpKind.WRITE,
    input=RenameDocumentInput,
    output=Document,
)
def rename_document(params: RenameDocumentInput, ctx: OpContext):
    return DocumentService.rename(params.document_id, params.name, _ticket(ctx))


@op(
    name='use_document_version',
    description='Go back to an older version of a document. The newer ones are kept.',
    kind=OpKind.WRITE,
    input=UseVersionInput,
    output=Document,
)
def use_document_version(params: UseVersionInput, ctx: OpContext):
    return DocumentService.use_version(params.document_id, params.version, _ticket(ctx))


@op(
    name='remove_document',
    description='Remove a document from its project. Only when asked. put_back_document undoes it.',
    kind=OpKind.DESTRUCTIVE,
    input=DocumentRef,
    output=Document,
)
def remove_document(params: DocumentRef, ctx: OpContext):
    return DocumentService.remove(params.document_id, _ticket(ctx))


@op(
    name='put_back_document',
    description='Put back a document that was removed. list_documents with removed lists them.',
    kind=OpKind.WRITE,
    input=DocumentRef,
    output=Document,
)
def put_back_document(params: DocumentRef, ctx: OpContext):
    return DocumentService.put_back(params.document_id, _ticket(ctx))

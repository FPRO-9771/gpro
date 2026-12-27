"""3D printer ops: the team's printers and how to connect to them. None is on the MCP allow
list: a printer's access code is all that protects it."""
from typing import List, Optional

from pydantic import Field

from web.ops.core import NoInput, OpContext, OpInput, OpKind, OpOutput, op
from web.services.printer_service import PrinterService


# --- Shapes ---

class Printer(OpOutput):
    """A 3D printer. Everyone signed in sees the access code: Bambu Studio asks them for it."""
    id: int
    name: str
    ip_address: Optional[str] = None
    access_code: Optional[str] = None
    serial_number: Optional[str] = None


class PrinterList(OpOutput):
    printers: List[Printer]


class PrinterDeleted(OpOutput):
    printer_id: int
    deleted: bool = True


class PrinterRef(OpInput):
    printer_id: int = Field(description='From list_printers.')


class PrinterDetails(OpInput):
    ip_address: Optional[str] = Field(
        default=None, max_length=15, description="Its address on the lab's network.")
    access_code: Optional[str] = Field(
        default=None, max_length=20, description="From the printer's LAN Only Mode screen.")
    serial_number: Optional[str] = Field(
        default=None, max_length=30, description='Tells printers apart in Bambu Studio.')


class CreatePrinterInput(PrinterDetails):
    name: str = Field(max_length=30, description='A short name, as people call it.')


class UpdatePrinterInput(PrinterRef, PrinterDetails):
    """Only the fields that are sent are changed. Null clears one, except the name."""
    name: Optional[str] = Field(
        default=None, max_length=30, description='A short name, as people call it.')


# --- Ops ---

@op(
    name='list_printers',
    description="List the team's 3D printers, by name, with how to connect to each.",
    kind=OpKind.READ,
    input=NoInput,
    output=PrinterList,
)
def list_printers(params: NoInput, ctx: OpContext):
    return {'printers': PrinterService.get_all()}


@op(
    name='create_printer',
    description='Add a 3D printer. Mentors only.',
    kind=OpKind.WRITE,
    input=CreatePrinterInput,
    output=Printer,
    mentor_only=True,
)
def create_printer(params: CreatePrinterInput, ctx: OpContext):
    return PrinterService.create(params.model_dump())


@op(
    name='update_printer',
    description="Change a 3D printer's name or how to connect to it. Mentors only.",
    kind=OpKind.WRITE,
    input=UpdatePrinterInput,
    output=Printer,
    mentor_only=True,
)
def update_printer(params: UpdatePrinterInput, ctx: OpContext):
    return PrinterService.update(
        params.printer_id, params.model_dump(exclude_unset=True, exclude={'printer_id'}))


@op(
    name='delete_printer',
    description='Remove a 3D printer from GPRO. Mentors only.',
    kind=OpKind.DESTRUCTIVE,
    input=PrinterRef,
    output=PrinterDeleted,
    mentor_only=True,
)
def delete_printer(params: PrinterRef, ctx: OpContext):
    PrinterService.delete(params.printer_id)
    return {'printer_id': params.printer_id}

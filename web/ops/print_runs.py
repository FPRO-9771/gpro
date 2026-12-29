"""Ops for sending prints to the 3D printers, and following them. None is on the MCP allow
list: a person has to look at the bed. The last two are only for the print helper."""
from datetime import datetime
from typing import List, Literal, Optional

from pydantic import Field

from web.ops.core import FileOutput, NoInput, OpContext, OpInput, OpInvalid, OpKind, OpOutput, op
from web.ops.printing import PrintedPartRef, PrintInput
from web.services.print_run_service import PrintRunService


# --- Shapes ---

class Spool(OpOutput):
    """``color`` is hex without a #. ``type`` is None if the printer doesn't know."""
    id: int
    name: str
    type: Optional[str] = None
    color: Optional[str] = None


class RunOnPrinter(OpOutput):
    """``mine`` is whether the person asking sent it."""
    id: str
    printed_part_id: Optional[str] = None
    part_name: str
    sent_by: Optional[str] = None
    mine: bool = False
    state: str
    problem: Optional[str] = None
    changed_at: datetime


class PrinterStatus(OpOutput):
    """``run`` is GPRO's print on it now, and ``last`` the one before. It can be printing with no
    ``run``: someone used Bambu Studio."""
    printer_id: int
    name: str
    state: Literal['free', 'printing', 'paused', 'offline']
    step: Optional[str] = None
    percent: Optional[int] = None
    minutes_left: Optional[int] = None
    problem: Optional[str] = None
    spools: List[Spool]
    run: Optional[RunOnPrinter] = None
    last: Optional[RunOnPrinter] = None


class PrinterStatusList(OpOutput):
    printers: List[PrinterStatus]


class PrintRun(OpOutput):
    """``problem`` is why it stopped, or what the printer needs while it is paused."""
    id: str
    printed_part_id: Optional[str] = None
    part_name: str
    printer_name: str
    sent_by: Optional[str] = None
    state: Literal['waiting', 'sending', 'printing', 'done', 'failed', 'cancelled', 'expired', 'unknown']
    paused: bool = False
    step: Optional[str] = None
    percent: Optional[int] = None
    minutes_left: Optional[int] = None
    problem: Optional[str] = None
    copies: int
    seconds: int
    grams: float
    created_at: datetime


class PrintRunList(OpOutput):
    runs: List[PrintRun]


class PrintRunRef(OpInput):
    print_id: str = Field(description='Id from send_print.')


class SendPrintInput(PrintInput):
    printer_id: int = Field(description='From list_printer_status. It has to be free.')
    spool: int = Field(description='Which filament: the id of one of its spools.')
    bed_clear: bool = Field(
        description='A person has just looked: the bed is empty and nothing is in the way.')


# --- For people ---

@op(
    name='list_printer_status',
    description='What each 3D printer is doing now, and the filament in it.',
    kind=OpKind.READ,
    input=NoInput,
    output=PrinterStatusList,
)
def list_printer_status(params: NoInput, ctx: OpContext):
    def shown(run):
        return run and {**{name: getattr(run, name) for name in RunOnPrinter.model_fields if name != 'mine'},
                        'mine': bool(ctx.actor) and run.sent_by == ctx.actor}
    return {'printers': [{**printer, 'run': shown(printer['run']), 'last': shown(printer['last'])}
                         for printer in PrintRunService.printers()]}


@op(
    name='send_print',
    description='Print a part on a 3D printer, now. Refused if the printer is busy.',
    kind=OpKind.WRITE,
    input=SendPrintInput,
    output=PrintRun,
)
def send_print(params: SendPrintInput, ctx: OpContext):
    if not params.bed_clear:
        raise OpInvalid('Go and look at the printer first: the bed has to be empty.')
    return PrintRunService.send(
        params.id, params.printer_id, params.spool, ctx.actor,
        **params.model_dump(include={'strength', 'filament', 'copies', 'orient'}))


@op(
    name='get_print_run',
    description='How one print sent to a 3D printer is going.',
    kind=OpKind.READ,
    input=PrintRunRef,
    output=PrintRun,
)
def get_print_run(params: PrintRunRef, ctx: OpContext):
    return PrintRunService.get(params.print_id)


@op(
    name='list_print_runs',
    description="A part's latest prints on a 3D printer, newest first.",
    kind=OpKind.READ,
    input=PrintedPartRef,
    output=PrintRunList,
)
def list_print_runs(params: PrintedPartRef, ctx: OpContext):
    return {'runs': PrintRunService.of_part(params.id)}


@op(
    name='cancel_print',
    description='Take back a print before it has gone to the printer.',
    kind=OpKind.WRITE,
    input=PrintRunRef,
    output=PrintRun,
)
def cancel_print(params: PrintRunRef, ctx: OpContext):
    return PrintRunService.cancel(params.print_id)


@op(
    name='get_print_picture',
    description='The picture of a print: the parts as they lie on the bed.',
    kind=OpKind.READ,
    input=PrintRunRef,
    output=FileOutput,
)
def get_print_picture(params: PrintRunRef, ctx: OpContext):
    return PrintRunService.picture(params.print_id)


# --- For the print helper ---

class HelperSpool(OpInput):
    id: int = Field(description='As the printer numbers them; 254 is the spool outside an AMS.')
    name: str = Field(max_length=60, description='What to call it.')
    type: Optional[str] = Field(default=None, max_length=20, description='Such as PLA.')
    color: Optional[str] = Field(default=None, pattern=r'^[0-9A-F]{6}$', description='Hex, no #.')


class HelperPrinter(OpInput):
    printer_id: int = Field(description='From an earlier check-in.')
    state: Literal['free', 'printing', 'paused', 'offline'] = Field(description='What it is doing.')
    print_id: Optional[str] = Field(default=None, description="GPRO's print it has, or last had.")
    ended: Optional[Literal['done', 'failed']] = Field(
        default=None, description='How the last print ended, if it is free.')
    step: Optional[str] = Field(default=None, max_length=60, description='Such as Heating the bed.')
    percent: Optional[int] = Field(default=None, ge=0, le=100, description='How far along.')
    minutes_left: Optional[int] = Field(default=None, ge=0, description='Until it is done.')
    problem: Optional[str] = Field(default=None, max_length=300, description='In plain words.')
    spools: List[HelperSpool] = Field(default=[], description='The filament in it.')


class HelperReport(OpInput):
    print_id: str = Field(description='A print it was handed.')
    state: Literal['printing', 'failed', 'unknown'] = Field(description='How sending it went.')
    problem: Optional[str] = Field(default=None, max_length=300, description='In plain words.')


class CheckInInput(OpInput):
    helper: str = Field(min_length=1, max_length=100, description='A name of its own for this helper.')
    printers: List[HelperPrinter] = Field(default=[], description='Those it is connected to.')
    reports: List[HelperReport] = Field(default=[], description='Prints it has sent, or could not.')


class PrinterToReach(OpOutput):
    id: int
    ip_address: str
    access_code: str
    serial_number: Optional[str] = None


class PrintToSend(OpOutput):
    id: str
    printer_id: int
    part_name: str
    spool: int


class CheckedIn(OpOutput):
    in_charge: bool
    printers: List[PrinterToReach]
    print: Optional[PrintToSend] = None


@op(
    name='check_in_print_helper',
    description='Say what the printers are doing, and get the next print to send. Only for the '
                'print helper.',
    kind=OpKind.WRITE,
    input=CheckInInput,
    output=CheckedIn,
)
def check_in_print_helper(params: CheckInInput, ctx: OpContext):
    said = params.model_dump()
    return PrintRunService.check_in(said['helper'], said['printers'], said['reports'])


@op(
    name='get_print_run_file',
    description='The print file of a print being sent. Only for the print helper.',
    kind=OpKind.READ,
    input=PrintRunRef,
    output=FileOutput,
)
def get_print_run_file(params: PrintRunRef, ctx: OpContext):
    return PrintRunService.file(params.print_id)

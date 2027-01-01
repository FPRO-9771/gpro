"""Ops for sending prints to the 3D printers, and following them. AI may look, to help when a
printer is in trouble, but not print: a person has to look at the bed. The last ones are only for
the print helper."""
from datetime import datetime
from typing import List, Literal, Optional

from pydantic import Field

from web.ops.core import FileOutput, NoInput, OpContext, OpInput, OpInvalid, OpKind, OpOutput, op
from web.ops.printing import PrintedPartRef, PrintInput
from web.services.print_helper_service import PrintHelperService
from web.services.print_run_service import PrintRunService


# --- Shapes ---

class Spool(OpOutput):
    """``color`` is hex without a #. ``type`` is None if the printer doesn't know."""
    id: int
    name: str
    type: Optional[str] = None
    color: Optional[str] = None


class Progress(OpOutput):
    """How far along a print is. ``stage`` is the step to tick off up to: warm, load, clean, then
    print. ``percent`` is of the printing alone once it is on that, and of everything if the
    stage isn't known."""
    stage: Optional[Literal['warm', 'load', 'clean', 'print']] = None
    step: Optional[str] = None
    percent: Optional[int] = None
    layer: Optional[int] = None
    layers: Optional[int] = None
    minutes_left: Optional[int] = None


class Problem(OpOutput):
    """``problem`` is what is wrong and ``fix`` what to do, in plain words. ``code`` is Bambu's, if
    the printer gave one. ``urgent`` means it is dangerous."""
    problem: Optional[str] = None
    fix: Optional[str] = None
    code: Optional[str] = None
    urgent: bool = False


class RunOnPrinter(OpOutput):
    """``mine`` is whether the person asking sent it. ``ask_good``: it is done, and someone has to
    say how many are good (count_good_prints). The part's id and Onshape address go if it is
    removed from GPRO."""
    id: str
    printed_part_id: Optional[str] = None
    onshape_url: Optional[str] = None
    part_name: str
    sent_by: Optional[str] = None
    mine: bool = False
    state: str
    problem: Optional[str] = None
    changed_at: datetime
    ask_good: bool = False


class PrinterStatus(Progress, Problem):
    """``run`` is GPRO's print on it now, and ``last`` the one before. It can be printing with no
    ``run``: someone used Bambu Studio. ``trouble`` is where to look when it is offline."""
    printer_id: int
    name: str
    state: Literal['free', 'printing', 'paused', 'offline']
    trouble: Optional[Literal['computer', 'printer', 'details', 'settings', 'connecting']] = None
    ip_address: Optional[str] = None
    spools: List[Spool]
    run: Optional[RunOnPrinter] = None
    last: Optional[RunOnPrinter] = None


class PrintHelper(OpOutput):
    """A lab computer that can send prints."""
    id: str
    computer: str
    on: bool
    last_seen: Optional[datetime] = None
    set_up_by: Optional[str] = None


class PrintHelperList(OpOutput):
    helpers: List[PrintHelper]


class PrintHelperForgotten(OpOutput):
    helper_id: str
    deleted: bool = True


class PrintHelperSetup(OpOutput):
    """``code`` goes on the end of the line a mentor pastes into a computer to set it up."""
    code: str
    hours: int


class PrinterStatusList(PrintHelperList):
    printers: List[PrinterStatus]


class PrintRun(Progress, Problem):
    """``problem`` is why it stopped, or what the printer needs while it is paused."""
    id: str
    printed_part_id: Optional[str] = None
    part_name: str
    printer_name: str
    sent_by: Optional[str] = None
    state: Literal['waiting', 'sending', 'printing', 'done', 'failed', 'cancelled', 'expired', 'unknown']
    paused: bool = False
    copies: int
    seconds: int
    grams: float
    good: Optional[int] = None
    ask_good: bool = False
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
    description='What each 3D printer is doing, what is wrong with it, its filament, and which lab Macs '
                'are on. To fix one, read_guide fixing-printers.',
    kind=OpKind.READ,
    input=NoInput,
    output=PrinterStatusList,
)
def list_printer_status(params: NoInput, ctx: OpContext):
    def shown(run):
        return run and {**{name: getattr(run, name) for name in RunOnPrinter.model_fields if name != 'mine'},
                        'mine': bool(ctx.actor) and run.sent_by == ctx.actor}
    return {'helpers': PrintHelperService.get_all(), 'printers': [{**printer, 'run': shown(printer['run']), 'last': shown(printer['last'])}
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


# --- The lab computers that send prints ---

class PrintHelperRef(OpInput):
    helper_id: str = Field(description='From list_print_helpers.')


@op(
    name='list_print_helpers',
    description='The lab computers set up to send prints to the 3D printers, and which are on.',
    kind=OpKind.READ,
    input=NoInput,
    output=PrintHelperList,
)
def list_print_helpers(params: NoInput, ctx: OpContext):
    return {'helpers': PrintHelperService.get_all()}


@op(
    name='start_print_helper_setup',
    description='Get a code that sets up lab computers to send prints, for a couple of hours. Mentors only.',
    kind=OpKind.WRITE,
    input=NoInput,
    output=PrintHelperSetup,
    mentor_only=True,
)
def start_print_helper_setup(params: NoInput, ctx: OpContext):
    return {'code': PrintHelperService.setup_code(ctx.actor), 'hours': PrintHelperService.CODE_HOURS}


@op(
    name='delete_print_helper',
    description='Stop a lab computer from sending prints, and forget it. Mentors only.',
    kind=OpKind.DESTRUCTIVE,
    input=PrintHelperRef,
    output=PrintHelperForgotten,
    mentor_only=True,
)
def delete_print_helper(params: PrintHelperRef, ctx: OpContext):
    PrintHelperService.forget(params.helper_id)
    return {'helper_id': params.helper_id}


# --- For the print helper ---

class EnrollInput(OpInput):
    code: str = Field(max_length=300, description='From start_print_helper_setup.')
    computer: str = Field(min_length=1, max_length=60, description="The computer's name.")
    helper_id: Optional[str] = Field(
        default=None, max_length=36, description='The id it had, if it is being set up again.')


class Enrolled(OpOutput):
    id: str
    key: str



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
    part_name: Optional[str] = Field(
        default=None, max_length=200, description='The name of the last print, if it is free.')
    step: Optional[str] = Field(default=None, max_length=60, description='Such as Heating the bed.')
    percent: Optional[int] = Field(default=None, ge=0, le=100, description='How far along.')
    minutes_left: Optional[int] = Field(default=None, ge=0, description='Until it is done.')
    stage: Optional[Literal['warm', 'load', 'clean', 'print']] = Field(
        default=None, description='The step it is on, of the few that people are shown.')
    layer: Optional[int] = Field(default=None, ge=0, description='The layer it is on, from 1.')
    layers: Optional[int] = Field(default=None, ge=0, description='How many layers there are.')
    problem: Optional[str] = Field(default=None, max_length=300, description='In plain words.')
    fix: Optional[str] = Field(default=None, max_length=300, description='What to do about it.')
    code: Optional[str] = Field(default=None, max_length=30, description="Bambu's code for it.")
    urgent: bool = Field(default=False, description='Whether it is dangerous.')
    wrong_details: bool = Field(
        default=False, description='Offline because what Settings has for it is wrong.')
    spools: List[HelperSpool] = Field(default=[], description='The filament in it.')


class HelperReport(OpInput):
    print_id: str = Field(description='A print it was handed.')
    state: Literal['printing', 'failed', 'unknown'] = Field(description='How sending it went.')
    problem: Optional[str] = Field(default=None, max_length=300, description='In plain words.')


class CheckInInput(OpInput):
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
    """``version`` is the helper program GPRO has: one that runs another gets it."""
    version: str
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
    PrintHelperService.checked_in(ctx.actor)
    return {'version': PrintHelperService.program()['version'],
            **PrintRunService.check_in(ctx.actor, said['printers'], said['reports'])}


@op(
    name='enroll_print_helper',
    description='Give a computer a key of its own to check in with. Only for setting up the print helper.',
    kind=OpKind.WRITE,
    input=EnrollInput,
    output=Enrolled,
)
def enroll_print_helper(params: EnrollInput, ctx: OpContext):
    return PrintHelperService.enroll(params.code, params.computer, params.helper_id)


@op(
    name='get_print_helper_program',
    description='The print helper itself, a zip. Only for the print helper, to update itself.',
    kind=OpKind.READ,
    input=NoInput,
    output=FileOutput,
)
def get_print_helper_program(params: NoInput, ctx: OpContext):
    program = PrintHelperService.program()
    return {'content': program['content'], 'filename': f'print_helper-{program["version"]}.zip',
            'mimetype': 'application/zip'}


@op(
    name='get_print_run_file',
    description='The print file of a print being sent. Only for the print helper.',
    kind=OpKind.READ,
    input=PrintRunRef,
    output=FileOutput,
)
def get_print_run_file(params: PrintRunRef, ctx: OpContext):
    return PrintRunService.file(params.print_id)

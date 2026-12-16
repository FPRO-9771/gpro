"""The agent's ops: one for every action in the contract, and nothing more.

Each op is the contract's action, called through the same funnel the site's
ops go through (``opcore``). Its input is the contract's own model and its
output is the contract's own status: an op adds no meaning. If a screen needs
something the contract does not have, the contract is changed first; it is
never worked round here.

An action's op is named ``machine_`` and the action: ``machine_jog``,
``machine_run_program``. Five more ops are about the page and not the machine:
who this agent is, who is driving, a held jog button, and diagnostics.

These ops act on a machine, so they are never for AI: their kind is
``OpKind.MACHINE``, and a test keeps every name here off the MCP allow list.
"""
from typing import TYPE_CHECKING, Callable, Dict, List, Optional, Tuple, Type

from pydantic import Field

from machine.contract import (
    Action, BoardSetting, GoToRequest, HomeRequest, JogRequest, Machine, MachineError,
    MachineStatus, NotConnectedError, OverrideRequest, ProbeRequest, Program, RawRequest, RefusedError, SpindleRequest,
    WorkZeroAtRequest, WorkZeroRequest,
)
from machine.report import BY_EYE, AgentIdentity, StatusReport
from opcore import (
    NoInput, OpContext, OpError, OpInput, OpInvalid, OpKind, OpOutput, Registry,
)

if TYPE_CHECKING:
    from machine.server.agent import Agent

# The only caller there is: a page of the GPRO site, in this laptop's browser.
SOURCE_PAGE = 'page'

PREFIX = 'machine_'

# Actions that can only make the machine stop or tell what it is: open to every
# tab, whoever is driving.
OPEN_TO_EVERY_TAB = frozenset({Action.STOP, Action.PAUSE, Action.JOG_CANCEL,
                               Action.READ_SETTINGS})


def op_name(action: Action) -> str:
    return PREFIX + action.value


# --- Errors ---

class OpRefused(OpError):
    """A rule of the contract said no. The message is the reason."""
    code = 'refused'
    http_status = 409


class OpNotConnected(OpRefused):
    """Refused because there is no connection to the machine."""
    code = 'not_connected'


def _translate(error: Exception) -> Optional[OpError]:
    if isinstance(error, RefusedError):
        kind = OpNotConnected if isinstance(error, NotConnectedError) else OpRefused
        return kind(error.reason, details={'action': error.action.value})
    if isinstance(error, MachineError):
        return OpError(error.message)
    return None


# --- Shapes: the contract's own models, as op inputs and outputs ---

class HomeInput(HomeRequest, OpInput):
    pass


class JogInput(JogRequest, OpInput):
    pass


class WorkZeroInput(WorkZeroRequest, OpInput):
    pass


class WorkZeroAtInput(WorkZeroAtRequest, OpInput):
    came_from: str = Field(
        default='a machine position', min_length=1, max_length=200,
        description='Where this position came from, in words a person will be shown '
                    'with the record of it: the name of a saved place, say.')


class GoToInput(GoToRequest, OpInput):
    pass


class ProbeInput(ProbeRequest, OpInput):
    pass


class SpindleInput(SpindleRequest, OpInput):
    pass


class OverrideInput(OverrideRequest, OpInput):
    pass


class ProgramInput(Program, OpInput):
    pass


class RawInput(RawRequest, OpInput):
    pass


class HoldJogInput(OpInput):
    axis: str = Field(description='The axis whose jog button is held.')
    direction: int = Field(description='Which way: 1 or -1.')
    speed: float = Field(gt=0, description='Inches (or degrees) a minute.')


class Status(MachineStatus, OpOutput):
    """The machine's status once the action has been accepted. What happens
    next is in the event stream."""


class Settings(OpOutput):
    settings: List[BoardSetting]


class RawReply(OpOutput):
    lines: List[str]


class AgentInfo(OpOutput):
    """Which agent this is, and which page is driving."""
    agent: AgentIdentity
    driver: Optional[str] = None
    latest_version: Optional[str] = Field(
        default=None, description='The version of the agent the site has, once known.')
    update_available: bool = Field(
        default=False, description='True when the site has a different version from '
                                   'this one: a person should run the install line again.')


class Report(StatusReport, OpOutput):
    """The status report, as the site is sent it (``machine/report.py``)."""


class Diagnostics(OpOutput):
    """What to paste to whoever is helping. It never holds the machine key."""
    info: AgentInfo
    status: MachineStatus
    log: List[str] = Field(description="The agent's recent log, oldest first.")
    board_log: List[str] = Field(
        description='The recent traffic with the board, as text, oldest first.')


# --- The actions ---

# For each action: what it is given, what to say about it, and how it is called.
_Call = Callable[[Machine, OpInput], object]
_ACTIONS: Dict[Action, Tuple[Type[OpInput], str, _Call]] = {
    Action.STOP: (
        NoInput, 'Stop everything as gently as possible and turn the spindle off.',
        lambda m, p: m.stop()),
    Action.PAUSE: (
        NoInput, 'Hold a running program or a plain move. The spindle keeps turning.',
        lambda m, p: m.pause()),
    Action.RESUME: (
        NoInput, 'Carry on from a pause.',
        lambda m, p: m.resume()),
    Action.UNLOCK: (
        NoInput, 'Clear an alarm so the machine will move again.',
        lambda m, p: m.unlock()),
    Action.HOME: (
        HomeInput, "Find the machine's home: every axis, or one.",
        lambda m, p: m.home(p.axis)),
    Action.JOG: (
        JogInput, 'Move one axis by a distance, once. For a held button use hold_jog.',
        lambda m, p: m.jog(p.axis, p.distance, p.speed)),
    Action.JOG_CANCEL: (
        NoInput, 'End a jog now, a held one included.',
        lambda m, p: m.jog_cancel()),
    Action.SET_WORK_ZERO: (
        WorkZeroInput, 'Say that where the tool is now is zero, for these axes.',
        lambda m, p: m.set_work_zero(list(p.axes))),
    Action.SET_WORK_ZERO_AT: (
        WorkZeroAtInput, 'Say that zero is at a machine position, for these axes, '
                         'wherever the tool is now. Nothing moves.',
        lambda m, p: m.set_work_zero_at(dict(p.position))),
    Action.PROBE_Z_ZERO: (
        ProbeInput, 'Find the top of the puck with the probe, make the surface it '
                    'stands on Z work zero, and lift clear. Sets nothing if it '
                    'touches nothing.',
        lambda m, p: m.probe_z_zero(p.height, p.max_travel)),
    Action.GO_TO: (
        GoToInput, 'Lift the tool to the top of its travel, then go to a machine '
                   'position in X and Y.',
        lambda m, p: m.go_to(p.x, p.y)),
    Action.RAISE_Z: (
        NoInput, 'Lift the tool to the top of its travel.',
        lambda m, p: m.raise_z()),
    Action.SPINDLE_ON: (
        SpindleInput, 'Start the spindle at a speed.',
        lambda m, p: m.spindle_on(p.rpm)),
    Action.SPINDLE_OFF: (
        NoInput, 'Stop the spindle turning.',
        lambda m, p: m.spindle_off()),
    Action.SET_OVERRIDE: (
        OverrideInput, 'Speed up or slow down a running program: its feed or its spindle.',
        lambda m, p: m.set_override(p.kind, p.percent)),
    Action.CHECK_PROGRAM: (
        ProgramInput, 'Have the machine read a whole program, moving nothing.',
        lambda m, p: m.check_program(Program(**p.model_dump()))),
    Action.RUN_PROGRAM: (
        ProgramInput, 'Run a program on the machine.',
        lambda m, p: m.run_program(Program(**p.model_dump()))),
    Action.SAVE_SETTINGS: (
        NoInput, "Save the board's current settings as the known-good set.",
        lambda m, p: m.save_settings()),
}


def build_registry(agent: 'Agent') -> Registry:
    """The ops of one agent, on its machine."""
    registry = Registry(allowed=lambda definition, source: source == SOURCE_PAGE,
                        translate=_translate)
    machine = agent.machine

    def drive(action: Action, ctx: OpContext) -> None:
        """Only the driver acts on the machine, except to stop it."""
        if action not in OPEN_TO_EVERY_TAB:
            agent.control.require(ctx.actor)

    def register_action(action: Action, input_model: Type[OpInput], description: str,
                        call: _Call) -> None:
        @registry.op(name=op_name(action), description=description, kind=OpKind.MACHINE,
                     input=input_model, output=Status)
        def run(params, ctx: OpContext):
            drive(action, ctx)
            if action in (Action.STOP, Action.JOG_CANCEL):
                agent.hold.release()
            if action == Action.STOP:
                agent.zeros.stop_pressed()
            if action == Action.PROBE_Z_ZERO:
                agent.zeros.probe_starting(machine.status())
            try:
                call(machine, params)
            except MachineError:
                if action == Action.PROBE_Z_ZERO:
                    agent.zeros.probe_refused()
                raise
            status = machine.status()
            if action == Action.SET_WORK_ZERO:
                agent.zeros.was_set(params.axes, status, BY_EYE)
            elif action == Action.SET_WORK_ZERO_AT:
                agent.zeros.was_set(params.position, status, params.came_from)
            return status

    for action, (input_model, description, call) in _ACTIONS.items():
        register_action(action, input_model, description, call)

    # The board passage: text that is shown and passed on, never interpreted

    @registry.op(name=op_name(Action.READ_SETTINGS), kind=OpKind.MACHINE,
                 description="Read the board's settings, each marked where it differs "
                             'from the known-good set.',
                 input=NoInput, output=Settings)
    def read_settings(params, ctx: OpContext):
        return {'settings': machine.read_settings()}

    @registry.op(name=op_name(Action.SEND_RAW), kind=OpKind.MACHINE,
                 description="Send one line to the board in its own language, and "
                             'return the lines that came back.',
                 input=RawInput, output=RawReply)
    def send_raw(params: RawInput, ctx: OpContext):
        drive(Action.SEND_RAW, ctx)
        return {'lines': machine.send_raw(params.line)}

    # About the page, not the machine

    @registry.op(name='get_agent_info', kind=OpKind.READ,
                 description='Which agent this is, its versions, what kind of machine '
                             'is behind it, and which page is driving.',
                 input=NoInput, output=AgentInfo)
    def get_agent_info(params, ctx: OpContext):
        return agent.info()

    @registry.op(name='get_status_report', kind=OpKind.READ,
                 description='What the machine is doing now, in the shape of the report '
                             'the site is sent: for a page that shows the same picture '
                             'on this laptop, live, as other computers see from reports.',
                 input=NoInput, output=Report)
    def get_status_report(params, ctx: OpContext):
        return agent.report()

    @registry.op(name='get_diagnostics', kind=OpKind.READ,
                 description="For \"Copy diagnostics\": who this agent is, the machine's "
                             "status, the agent's recent log and the recent traffic "
                             'with the board.',
                 input=NoInput, output=Diagnostics)
    def get_diagnostics(params, ctx: OpContext):
        return agent.diagnostics()

    @registry.op(name='take_control', kind=OpKind.MACHINE,
                 description='Make this page the one that drives the machine, whichever '
                             'page was. A held jog of the other page ends.',
                 input=NoInput, output=AgentInfo)
    def take_control(params, ctx: OpContext):
        if agent.control.driver != ctx.actor:
            agent.hold.release()
        agent.control.take(ctx.actor)
        return agent.info()

    @registry.op(name='release_control', kind=OpKind.MACHINE,
                 description='Stop being the page that drives the machine, so that '
                             'another can.',
                 input=NoInput, output=AgentInfo)
    def release_control(params, ctx: OpContext):
        agent.hold.release(ctx.actor)
        agent.control.release(ctx.actor)
        return agent.info()

    @registry.op(name='hold_jog', kind=OpKind.MACHINE,
                 description='A jog button is held. Call it again several times a '
                             'second for as long as it is: the machine keeps moving '
                             'while these arrive and stops when they do not. On '
                             'letting go, call machine_jog_cancel.',
                 input=HoldJogInput, output=Status)
    def hold_jog(params: HoldJogInput, ctx: OpContext):
        if params.direction not in (1, -1):
            raise OpInvalid('direction: must be 1 or -1')
        drive(Action.JOG, ctx)
        agent.hold.beat(ctx.actor, params.axis, params.direction, params.speed)
        return machine.status()

    return registry


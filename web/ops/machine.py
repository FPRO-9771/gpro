"""Machine ops: what the site knows about the CNC machine.

The site never talks to a machine. The agent on the shop laptop tells it what
the machine is doing and what it has cut, with the machine key
(``web/ops/machine_key_ops.py``), and every page reads that back. No op here
can move anything: there is no way for the site to send the agent a command.
"""
from datetime import datetime
from typing import List, Literal, Optional

from pydantic import Field

from machine.report import StatusReport
from web.ops.core import NoInput, OpContext, OpInput, OpKind, OpOutput, op
from web.services.machine_service import MachineService

ControlLevel = Literal['off', 'status', 'on']
RunEnding = Literal['finished', 'stopped', 'failed']


# --- Shapes ---

class ReportInput(StatusReport, OpInput):
    """The agent's report, exactly as ``machine/report.py`` defines it."""


class Received(OpOutput):
    received: bool


class MachineControl(OpOutput):
    control: str   # 'off', 'status' or 'on'


class SetMachineControlInput(OpInput):
    control: ControlLevel = Field(
        description="'off': nothing about the machine is shown. 'status': the CNC menu "
                    "item and the read-only CNC page, on every computer. 'on': controls "
                    "and Cut as well, in the shop laptop's browser.")


class SiteMachineStatus(OpOutput):
    control: str                         # the switch: 'off', 'status' or 'on'
    report: Optional[StatusReport]       # the latest report; None if there has been none
    received_at: Optional[datetime]      # when it arrived, by the site's clock
    age_seconds: Optional[float]
    fresh: bool                          # False: no report for a minute, or never one


class StartMachineRunInput(OpInput):
    run_id: str = Field(
        min_length=8, max_length=36,
        description='An id the agent makes for this cut, e.g. a UUID. Sending the same '
                    'start again changes nothing.')
    part_id: str = Field(description='The part being cut.')
    job_id: str = Field(description='The job of that part being cut.')
    part_name: str = Field(max_length=200, description="The part's name when the cut was loaded.")
    job_name: str = Field(max_length=200, description="The job's name when the cut was loaded.")
    tool: Optional[str] = Field(
        default=None, max_length=100, description='The tool the job uses, as shown to people.')
    agent_id: Optional[str] = Field(
        default=None, max_length=64, description='The id of the agent that is cutting it.')
    started_at: datetime = Field(description="When the cut started, by the agent's clock.")


class FinishMachineRunInput(OpInput):
    run_id: str = Field(description='The id the cut was started with.')
    outcome: RunEnding = Field(
        description="How the program ended, as the machine reported it: 'finished', "
                    "'stopped' or 'failed'.")
    finished_at: datetime = Field(description="When it ended, by the agent's clock.")


class MachineRun(OpOutput):
    run_id: str
    part_id: Optional[str]    # None if the part has been deleted since
    job_id: Optional[str]
    part_name: str
    job_name: str
    tool: Optional[str]
    started_at: datetime
    finished_at: Optional[datetime]
    # 'finished', 'stopped', 'failed'; 'cutting' while the machine says it is on
    # this job; 'not_reported' when it ended and the site was never told how
    state: str


class ListMachineRunsInput(OpInput):
    part_id: Optional[str] = Field(
        default=None, description='Only the cuts of this part. Leave out for every part.')
    limit: int = Field(default=10, ge=1, le=100, description='How many, newest first.')


class MachineRunList(OpOutput):
    runs: List[MachineRun]


# --- The switch ---

@op(
    name='set_machine_control',
    description='Switch how much of machine control anyone can see: off, status only, '
                'or on. Off until a mentor turns it.',
    kind=OpKind.WRITE,
    input=SetMachineControlInput,
    output=MachineControl,
    mentor_only=True,
)
def set_machine_control(params: SetMachineControlInput, ctx: OpContext):
    return {'control': MachineService.set_control(params.control)}


# --- Status ---

@op(
    name='report_machine_status',
    description='Tell the site what the CNC machine is doing now. Called by the machine '
                'agent on the shop laptop, with the machine key; nobody else can.',
    kind=OpKind.WRITE,
    input=ReportInput,
    output=Received,
)
def report_machine_status(params: ReportInput, ctx: OpContext):
    MachineService.receive(params)
    return {'received': True}


@op(
    name='get_machine_status',
    description='What the CNC machine is doing, as its agent last reported: state, the '
                'job being cut and its progress, and how old that report is.',
    kind=OpKind.READ,
    input=NoInput,
    output=SiteMachineStatus,
)
def get_machine_status(params: NoInput, ctx: OpContext):
    return MachineService.status()


# --- Cut history ---

@op(
    name='start_machine_run',
    description='Record that the machine has started cutting a job. Called by the machine '
                'agent, with the machine key. Safe to send twice.',
    kind=OpKind.WRITE,
    input=StartMachineRunInput,
    output=MachineRun,
)
def start_machine_run(params: StartMachineRunInput, ctx: OpContext):
    run = MachineService.start_run(**params.model_dump())
    return MachineService.described(run, MachineService.cutting_job_id())


@op(
    name='finish_machine_run',
    description='Record how a cut ended: finished, stopped or failed. Called by the '
                'machine agent, with the machine key. Safe to send twice, or late.',
    kind=OpKind.WRITE,
    input=FinishMachineRunInput,
    output=MachineRun,
)
def finish_machine_run(params: FinishMachineRunInput, ctx: OpContext):
    run = MachineService.finish_run(params.run_id, params.outcome, params.finished_at)
    return MachineService.described(run, None)


@op(
    name='list_machine_runs',
    description='Cut history: the jobs most recently cut on the machine, newest first, '
                'for one part or for every part.',
    kind=OpKind.READ,
    input=ListMachineRunsInput,
    output=MachineRunList,
)
def list_machine_runs(params: ListMachineRunsInput, ctx: OpContext):
    return {'runs': MachineService.runs(params.part_id, params.limit)}

"""The status report: all that passes from the agent to the GPRO site.

The agent posts one of these to the site every few seconds, so every computer
can see what the machine is doing. It is built from the contract's
``MachineStatus`` and says nothing about what kind of controller the machine
has. Both sides import this module: the agent to build a report, the site to
read one.

Imports: the contract, pydantic and the standard library. No serial port, no
board.
"""
from datetime import datetime, timedelta
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from machine.contract import (
    Activity, MachineKind, MachineStatus, Problem, ProgramOutcome, State,
)


# How a report reaches the site: the op it is posted to, and the header that
# carries the machine key
REPORT_OP = 'report_machine_status'
KEY_HEADER = 'X-Machine-Key'


class _Shape(BaseModel):
    model_config = ConfigDict(frozen=True)


class AgentIdentity(_Shape):
    """Which agent this is. Made once at install; never changes for that install."""
    agent_id: str = Field(description='A random id made when the agent was installed.')
    agent_name: str = Field(description='The name it was given, e.g. "Shop laptop".')
    agent_version: str = Field(description="The version of the agent's code.")
    contract_version: str = Field(description='The version of the machine contract it speaks.')
    machine_kind: MachineKind = Field(
        description='Whether the machine behind it is real, simulated or fake.')


class ReportJob(_Shape):
    """The job of a part being cut, as the site knows it."""
    part_id: str = Field(description="The part's id on the site.")
    job_id: str = Field(description="The job's id on the site.")
    part_name: str = Field(description="The part's name.")
    job_name: str = Field(description="The job's name.")
    tool: Optional[str] = Field(default=None, description='The tool the job uses.')


class StatusReport(_Shape):
    """What the machine is doing, as of ``sent_at``."""
    agent: AgentIdentity = Field(description='Which agent is reporting.')
    state: State = Field(description="The machine's state: one of the contract's six.")
    activity: Activity = Field(description='What it is doing within that state.')
    problem: Optional[Problem] = Field(
        default=None, description='What is wrong, when something is, with its sentence.')
    job: Optional[ReportJob] = Field(
        default=None, description='The job being cut, when the cut was started from a job.')
    operation: Optional[str] = Field(
        default=None, description='The operation of the job being cut now.')
    program_name: Optional[str] = Field(
        default=None, description='The name of the program being run, or the last one.')
    is_check: bool = Field(
        default=False, description='True when the program is only being checked: nothing moves.')
    outcome: Optional[ProgramOutcome] = Field(
        default=None, description='Whether that program is running, or how it ended.')
    percent_done: Optional[float] = Field(
        default=None, description='How far through the program, 0 to 100, while one runs.')
    seconds_remaining: Optional[float] = Field(
        default=None, description='Time left in the program, when it is known.')
    expected_finish: Optional[datetime] = Field(
        default=None, description='When the program should end, when it is known.')
    sent_at: datetime = Field(description="When this was sent, by the agent's clock.")


def build_report(status: MachineStatus, agent: AgentIdentity, now: datetime,
                 job: Optional[ReportJob] = None, operation: Optional[str] = None,
                 seconds_remaining: Optional[float] = None) -> StatusReport:
    """The report for this status. The job, its operation and the time left are
    what the caller knows beyond the contract; without them they are left out."""
    program = status.program
    running = program is not None and program.outcome == ProgramOutcome.RUNNING
    percent = None
    if running and program.total_lines:
        percent = round(100.0 * program.line_reached / program.total_lines, 1)
    remaining = seconds_remaining if running else None
    return StatusReport(
        agent=agent,
        state=status.state,
        activity=status.activity,
        problem=status.problem,
        job=job if program is not None else None,
        operation=operation if running else None,
        program_name=program.name if program else None,
        is_check=bool(program and program.is_check),
        outcome=program.outcome if program else None,
        percent_done=percent,
        seconds_remaining=remaining,
        expected_finish=now + timedelta(seconds=remaining) if remaining is not None else None,
        sent_at=now,
    )

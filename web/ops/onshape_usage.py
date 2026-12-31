"""Onshape usage ops: how many calls are left, who used them, and the limits.

Every op that can call Onshape runs inside ``spending``, so each call is put
down to a person and a reason. None of these ops calls Onshape.
"""
from datetime import date, datetime
from typing import List, Optional

from pydantic import Field

from web.ops.core import SOURCE_MCP, NoInput, OpContext, OpInput, OpInvalid, OpKind, OpOutput, op
from web.services.onshape_usage import OnshapeUsage


def spending(ctx: OpContext, action: str):
    """Put every Onshape call made inside down to the caller. ``action`` is one of ACTIONS
    in web/routes/settings.py, which has the words shown for it."""
    return OnshapeUsage.spending(ctx.actor, ctx.user_id, ctx.mentor, action)


class NeedsApproval(OpInput):
    """Input of an op that spends Onshape calls and that AI may use. The op calls ``require_approval``."""
    approved_calls: Optional[int] = Field(
        default=None, ge=1,
        description='AI only: how many Onshape calls the user said yes to, for this. Never fill it in without asking.')


def require_approval(ctx: OpContext, approved: Optional[int], needed: int, doing: str) -> None:
    """Refuse AI unless a person has agreed to at least the calls this needs."""
    if ctx.source == SOURCE_MCP and (approved or 0) < needed:
        said = f'The user agreed to {approved}. ' if approved else ''
        raise OpInvalid(
            f"Not done: this needs the user's approval. {said}{doing} uses up to {needed} of the team's limited "
            'Onshape calls. Tell the user that number and what will change, and wait for a yes. Then call again '
            f'with approved_calls: {needed}.')


class OnshapeAllowance(OpOutput):
    """The year's Onshape calls. ``pace`` is calls a day lately, and ``affordable_pace`` the most
    that lasts until ``renews``; ``runs_out`` is set if they won't last. ``checked_at`` is when
    the count was last set to Onshape's own. ``left_today`` is the caller's; null is no limit."""
    yearly_calls: int
    used: int
    left: int
    year_started: date
    renews: date
    days_to_go: int
    pace: float
    affordable_pace: float
    runs_out: Optional[date] = None
    plates_left: int
    tubes_left: int
    low: bool
    checked_at: Optional[datetime] = None
    left_today: Optional[int] = None
    daily_per_person: int
    daily_team: int


class OnshapeDay(OpOutput):
    day: date
    calls: int


class OnshapePerson(OpOutput):
    user_id: Optional[str] = None
    name: str
    today: int
    month: int
    year: int
    last: datetime


class OnshapeAction(OpOutput):
    action: str
    times: int
    calls: int


class OnshapeRun(OpOutput):
    """One thing someone did that called Onshape. ``error`` is the status of a call that failed."""
    at: datetime
    who: str
    action: str
    subject: Optional[str] = None
    calls: int
    error: Optional[int] = None


class OnshapeUsageReport(OpOutput):
    allowance: OnshapeAllowance
    days: List[OnshapeDay]
    people: List[OnshapePerson]
    actions: List[OnshapeAction]
    recent: List[OnshapeRun]


class UpdateOnshapeAllowanceInput(OpInput):
    """Only the fields that are sent are changed."""
    yearly_calls: Optional[int] = Field(
        default=None, ge=1, le=1_000_000, description="Calls a year on the team's Onshape plan.")
    renews_month: Optional[int] = Field(
        default=None, ge=1, le=12, description='Month the allowance starts again.')
    renews_day: Optional[int] = Field(
        default=None, ge=1, le=31, description='Day of that month.')
    daily_per_person: Optional[int] = Field(
        default=None, ge=0, le=100_000, description='Calls a day for each person who is not a mentor.')
    daily_team: Optional[int] = Field(
        default=None, ge=0, le=100_000,
        description='Calls a day for the whole team, after which only mentors can make more.')


class SetOnshapeCallsUsedInput(OpInput):
    used: int = Field(
        ge=0, le=1_000_000, description="Calls used this year, from Onshape's own usage page.")


@op(
    name='get_onshape_allowance',
    description='How many Onshape calls the team has left this year, and the user today. Free.',
    kind=OpKind.READ,
    input=NoInput,
    output=OnshapeAllowance,
)
def get_onshape_allowance(params: NoInput, ctx: OpContext):
    return OnshapeUsage.summary(ctx.user_id, ctx.mentor)


@op(
    name='get_onshape_usage',
    description='Who has used the Onshape calls, on what and when, with how many are left. '
                'Mentors only.',
    kind=OpKind.READ,
    input=NoInput,
    output=OnshapeUsageReport,
    mentor_only=True,
)
def get_onshape_usage(params: NoInput, ctx: OpContext):
    return {'allowance': OnshapeUsage.summary(ctx.user_id, ctx.mentor), **OnshapeUsage.report()}


@op(
    name='update_onshape_allowance',
    description='Change the yearly number of Onshape calls, when it renews, and the daily '
                'limits. Mentors only.',
    kind=OpKind.WRITE,
    input=UpdateOnshapeAllowanceInput,
    output=OnshapeAllowance,
    mentor_only=True,
)
def update_onshape_allowance(params: UpdateOnshapeAllowanceInput, ctx: OpContext):
    OnshapeUsage.update(params.model_dump(exclude_unset=True, exclude_none=True))
    return OnshapeUsage.summary(ctx.user_id, ctx.mentor)


@op(
    name='set_onshape_calls_used',
    description="Set this year's count to what Onshape's own page says, and count on from "
                'there. Mentors only.',
    kind=OpKind.WRITE,
    input=SetOnshapeCallsUsedInput,
    output=OnshapeAllowance,
    mentor_only=True,
)
def set_onshape_calls_used(params: SetOnshapeCallsUsedInput, ctx: OpContext):
    OnshapeUsage.set_used(params.used)
    return OnshapeUsage.summary(ctx.user_id, ctx.mentor)

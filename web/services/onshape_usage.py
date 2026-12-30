"""Who has used the team's Onshape calls, how many are left, and the daily limits.

Onshape gives a fixed number of calls a year and has no way to ask how many are
left, so GPRO counts its own. It can't see calls made without it (Onshape's own
Claude connectors, scripts), so a mentor can type in what Onshape's page says,
and the count carries on from there.

An op says who is asking and what for, with ``spending``. A service asks for
room with ``require`` before it starts something, so nothing stops part-way, and
``OnshapeClient`` writes down each call with ``record``.
"""
import threading
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Dict, List, Optional

from flask import g, has_app_context
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from web import team_time
from web.extensions import db
from web.models import OnshapeAllowance, OnshapeCall
from web.services.errors import ConflictError, InvalidError

NOBODY = 'GPRO itself'
CLAUDE_FOR = 'Claude for '   # and then whose Claude it is
PACE_DAYS = 28           # the pace is what was used over this many days...
LEAST_PACE_DAYS = 7      # ...or since the first call, but never judged on less than this
CHART_DAYS = 30
RECENT = 50              # things done, in the list on the usage page
WARN_AT = 0.8            # of the year's calls
PLATE_CALLS, TUBE_CALLS = 5, 9    # about what an upload takes (plans/onshape-json/README.md)


@dataclass
class Spender:
    who: str = NOBODY
    user_id: Optional[str] = None
    mentor: bool = False
    action: str = 'other'
    subject: Optional[str] = None
    run: str = field(default_factory=lambda: uuid.uuid4().hex)


_writing = threading.Lock()      # Pictures come several at once, and SQLite takes one writer
_spender: ContextVar[Optional[Spender]] = ContextVar('onshape_spender', default=None)


def _now() -> datetime:
    """Now, as times are stored."""
    return datetime.now(UTC).replace(tzinfo=None)


def _anniversary(year: int, month: int, day: int) -> date:
    try:
        return date(year, month, day)
    except ValueError:      # 29 February
        return date(year, 3, 1)


class OnshapeUsage:

    # --- Who is asking, and writing calls down ---

    @staticmethod
    @contextmanager
    def spending(who: Optional[str], user_id: Optional[str], mentor: bool, action: str):
        """Every call made inside is put down to this person and action."""
        token = _spender.set(Spender(who or NOBODY, user_id, mentor, action))
        try:
            yield
        finally:
            _spender.reset(token)

    @staticmethod
    def about(subject: str) -> None:
        """Name the part or document that the calls from here on are for."""
        if _spender.get():
            _spender.get().subject = subject[:200]

    @staticmethod
    def record(method: str, path: str, status: int) -> None:
        """Write down one answered call. Saved at once and by itself, so that it stays
        written whatever becomes of the work it was part of."""
        spender = _spender.get() or Spender()
        with _writing, Session(db.engine) as session:
            session.add(OnshapeCall(
                user_id=spender.user_id, who=spender.who[:150], run=spender.run,
                action=spender.action, subject=spender.subject, method=method, path=path[:500],
                # Onshape charges for calls that work, and those it sends elsewhere
                status=status, counted=200 <= status < 400))
            session.commit()
        g.db_changed = True     # web/db_backup.py watches db.session, which this isn't

    @staticmethod
    def can_record() -> bool:
        """False in a script run without the app."""
        return has_app_context()

    # --- The daily limits ---

    @staticmethod
    def allowance() -> OnshapeAllowance:
        allowance = db.session.get(OnshapeAllowance, 1)
        if not allowance:
            allowance = OnshapeAllowance(id=1)
            db.session.add(allowance)
            db.session.commit()
        return allowance

    @staticmethod
    def _count(*where) -> int:
        return db.session.query(func.count(OnshapeCall.id)).filter(
            OnshapeCall.counted, *where).scalar()

    @staticmethod
    def left_today(user_id: Optional[str], mentor: bool) -> Optional[int]:
        """How many more calls someone may use today. None for a mentor: no limit."""
        if mentor:
            return None
        allowance = OnshapeUsage.allowance()
        today = OnshapeCall.made_at >= team_time.start_of(team_time.today())
        team = allowance.daily_team - OnshapeUsage._count(today)
        own = allowance.daily_per_person - OnshapeUsage._count(today, OnshapeCall.user_id == user_id)
        return max(0, min(team, own))

    @staticmethod
    def available() -> Optional[int]:
        """How many more calls whoever is asking may use today. None for no limit."""
        spender = _spender.get()
        if not spender or not OnshapeUsage.can_record():
            return None
        return OnshapeUsage.left_today(spender.user_id, spender.mentor)

    @staticmethod
    def require(calls: int) -> None:
        """Refuse something that needs more calls than are left today, before it starts."""
        left = OnshapeUsage.available()
        if left is None or calls <= left:
            return
        needs = f'This needs {calls} Onshape call{"s" if calls != 1 else ""}'
        limit = OnshapeUsage.allowance().daily_per_person
        if calls > limit:
            raise ConflictError(f'{needs}, more than the {limit} a day each person has. '
                                'Ask a mentor to do it: they have no limit.')
        raise ConflictError(f'{needs}, and {left or "none"} of today\'s {"are" if left != 1 else "is"} '
                            'left. Try again tomorrow, or ask a mentor to do it.')

    # --- The year ---

    @staticmethod
    def year(allowance: OnshapeAllowance) -> tuple:
        """The first day of the current allowance year, and of the next."""
        today, when = team_time.today(), (allowance.renews_month, allowance.renews_day)
        start = _anniversary(today.year, *when)
        if start > today:
            return _anniversary(today.year - 1, *when), start
        return start, _anniversary(today.year + 1, *when)

    @staticmethod
    def summary(user_id: Optional[str] = None, mentor: bool = False) -> Dict:
        """Used and left this year, how long that lasts at the present pace, and what
        this person may still use today."""
        allowance = OnshapeUsage.allowance()
        start, renews = OnshapeUsage.year(allowance)
        since, said = team_time.start_of(start), 0
        checked = allowance.onshape_said_at
        if checked and checked >= since:
            since, said = checked, allowance.onshape_said
        else:
            checked = None
        used = said + OnshapeUsage._count(OnshapeCall.made_at > since)
        left = max(0, allowance.yearly_calls - used)

        today = team_time.today()
        days_to_go = (renews - today).days
        first = db.session.query(func.min(OnshapeCall.made_at)).scalar()
        pace, runs_out = 0.0, None
        if first:
            days = min(PACE_DAYS, max(LEAST_PACE_DAYS, (today - team_time.local(first).date()).days + 1))
            pace = OnshapeUsage._count(
                OnshapeCall.made_at >= team_time.start_of(today - timedelta(days=days - 1))) / days
            if pace and left / pace < days_to_go:
                runs_out = today + timedelta(days=int(left / pace))
        return {
            'yearly_calls': allowance.yearly_calls, 'used': used, 'left': left,
            'year_started': start, 'renews': renews, 'days_to_go': days_to_go,
            'pace': round(pace, 1), 'affordable_pace': round(left / days_to_go, 1),
            'runs_out': runs_out, 'plates_left': left // PLATE_CALLS, 'tubes_left': left // TUBE_CALLS,
            'low': used >= allowance.yearly_calls * WARN_AT,
            'checked_at': checked and team_time.local(checked),
            'left_today': OnshapeUsage.left_today(user_id, mentor),
            'daily_per_person': allowance.daily_per_person, 'daily_team': allowance.daily_team,
        }

    @staticmethod
    def report() -> Dict:
        """Who used the calls, on what, and when. Only calls GPRO made."""
        start, _ = OnshapeUsage.year(OnshapeUsage.allowance())
        today = team_time.today()
        this_year = OnshapeCall.made_at >= team_time.start_of(start)

        def calls(*extra):      # how many of a group's calls counted
            return func.sum(case((db.and_(OnshapeCall.counted, *extra), 1), else_=0))

        # By user, so that "Claude for Sam" is Sam's; a name alone for whoever has no id
        person = func.coalesce(db.cast(OnshapeCall.user_id, db.String), OnshapeCall.who)
        people = db.session.query(
            func.max(OnshapeCall.user_id).label('user_id'),
            calls(OnshapeCall.made_at >= team_time.start_of(today)).label('today'),
            calls(OnshapeCall.made_at >= team_time.start_of(today - timedelta(days=CHART_DAYS - 1))).label('month'),
            calls().label('year'), func.max(OnshapeCall.made_at).label('last'),
            func.max(OnshapeCall.id).label('latest'),
        ).filter(this_year).group_by(person).order_by(calls().desc()).all()
        actions = db.session.query(
            OnshapeCall.action, func.count(OnshapeCall.run.distinct()).label('times'), calls().label('calls'),
        ).filter(this_year).group_by(OnshapeCall.action).order_by(calls().desc()).all()
        runs = db.session.query(
            func.max(OnshapeCall.id).label('latest'), func.min(OnshapeCall.made_at).label('at'),
            calls().label('calls'), func.max(OnshapeCall.status).label('worst'),
        ).group_by(OnshapeCall.run).order_by(func.max(OnshapeCall.id).desc()).limit(RECENT).all()

        latest = {call.id: call for call in OnshapeCall.query.filter(
            OnshapeCall.id.in_([row.latest for row in [*people, *runs]]))}
        return {
            'days': OnshapeUsage._days(today),
            'people': [{'user_id': row.user_id, 'name': OnshapeUsage._name(latest[row.latest]),
                        'today': row.today, 'month': row.month, 'year': row.year,
                        'last': team_time.local(row.last)} for row in people],
            'actions': [row._asdict() for row in actions],
            'recent': [{'at': team_time.local(row.at), 'who': latest[row.latest].who,
                        'action': latest[row.latest].action, 'subject': latest[row.latest].subject,
                        'calls': row.calls, 'error': row.worst if row.worst >= 400 else None}
                       for row in runs],
        }

    @staticmethod
    def _name(call: OnshapeCall) -> str:
        """Their name as it was at their latest call, whoever made it for them."""
        return call.who.removeprefix(CLAUDE_FOR)

    @staticmethod
    def _days(today: date) -> List[Dict]:
        """Calls on each of the last days in the shop's time, with the days of none."""
        days = {today - timedelta(days=n): 0 for n in reversed(range(CHART_DAYS))}
        for made_at, in db.session.query(OnshapeCall.made_at).filter(
                OnshapeCall.counted, OnshapeCall.made_at >= team_time.start_of(min(days))):
            day = team_time.local(made_at).date()
            days[day] = days.get(day, 0) + 1
        return [{'day': day, 'calls': calls} for day, calls in days.items()]

    # --- Settings ---

    @staticmethod
    def update(changes: Dict) -> OnshapeAllowance:
        allowance = OnshapeUsage.allowance()
        month = changes.get('renews_month', allowance.renews_month)
        day = changes.get('renews_day', allowance.renews_day)
        try:
            date(2028, month, day)      # a leap year, so 29 February is a day
        except ValueError:
            raise InvalidError('There is no such day to renew on.')
        for name, value in changes.items():
            setattr(allowance, name, value)
        db.session.commit()
        return allowance

    @staticmethod
    def set_used(used: int) -> None:
        """Take what Onshape says has been used this year, and count on from it."""
        allowance = OnshapeUsage.allowance()
        allowance.onshape_said, allowance.onshape_said_at = used, _now()
        db.session.commit()

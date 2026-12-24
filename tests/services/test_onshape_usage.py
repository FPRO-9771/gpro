"""Counting Onshape calls: who made them, what is left, and the daily limits. Nothing here calls Onshape."""
from datetime import date, datetime, timedelta

import pytest

from web import team_time
from web.extensions import db
from web.models import OnshapeCall
from web.ops import SOURCE_WEB, OpContext, OpDenied, run_op
from web.services import onshape_usage
from web.services.errors import ConflictError, InvalidError
from web.services.onshape_usage import OnshapeUsage

TODAY = date(2027, 1, 20)


@pytest.fixture(autouse=True)
def january(app, monkeypatch):
    monkeypatch.setattr(team_time, 'today', lambda: TODAY)
    monkeypatch.setattr(onshape_usage, '_now', lambda: at(0))


def at(days_ago=0, hour=17):
    """A stored time: noon in the shop, unless ``hour`` (UTC) says otherwise."""
    return datetime.combine(TODAY - timedelta(days=days_ago), datetime.min.time()).replace(hour=hour)


def add(count, days_ago=0, user_id=1, who='Sam', hour=16, **fields):
    for _ in range(count):
        db.session.add(OnshapeCall(**{
            'made_at': at(days_ago, hour), 'user_id': user_id, 'who': who, 'run': f'{who}{days_ago}', 'action': 'upload',
            'method': 'GET', 'path': '/api', 'status': 200, 'counted': True, **fields}))
    db.session.commit()


def spending(user_id=1, mentor=False, who='Sam'):
    return OnshapeUsage.spending(who, user_id, mentor, 'upload')


def test_a_call_is_put_down_to_whoever_asked_and_why():
    with spending(7, who='Claude for Sam'):
        OnshapeUsage.about('Side Plate')
        OnshapeUsage.record('POST', '/api/x', 200)
        OnshapeUsage.record('GET', '/api/y', 307)
        OnshapeUsage.record('GET', '/api/y', 404)
    OnshapeUsage.record('GET', '/api/z', 200)
    calls = OnshapeCall.query.order_by(OnshapeCall.id).all()
    assert [(c.user_id, c.who, c.action, c.subject, c.counted) for c in calls] == [
        (7, 'Claude for Sam', 'upload', 'Side Plate', True), (7, 'Claude for Sam', 'upload', 'Side Plate', True),
        (7, 'Claude for Sam', 'upload', 'Side Plate', False), (None, 'GPRO itself', 'other', None, True)]
    assert len({c.run for c in calls[:3]}) == 1 and calls[3].run != calls[0].run


def test_a_call_stays_written_when_the_work_is_undone(sample_part):
    sample_part.name = 'Changed'
    db.session.flush()
    db.session.rollback()
    OnshapeUsage.record('GET', '/api', 200)
    db.session.rollback()
    assert OnshapeCall.query.count() == 1


def test_each_person_has_a_limit_a_day():
    add(20)
    add(30, days_ago=1)
    add(20, user_id=2, who='Alex')
    with spending():
        OnshapeUsage.require(5)
        with pytest.raises(ConflictError, match='needs 6 Onshape calls, and 5 of today'):
            OnshapeUsage.require(6)
        with pytest.raises(ConflictError, match='more than the 25 a day'):
            OnshapeUsage.require(26)
    with spending(3):
        OnshapeUsage.require(25)


def test_the_team_has_a_limit_too_that_mentors_count_toward_but_are_not_held_to():
    add(70, user_id=9, who='Mentor')
    assert OnshapeUsage.left_today(1, False) == 5
    add(30, user_id=9, who='Mentor')
    assert OnshapeUsage.left_today(1, False) == 0
    with spending(), pytest.raises(ConflictError, match='none of today'):
        OnshapeUsage.require(1)
    with spending(9, mentor=True):
        OnshapeUsage.require(500)


def test_a_day_is_the_shops_day():
    add(4, hour=4)      # 11 at night the day before, in Michigan
    assert OnshapeUsage.left_today(1, False) == 25
    assert OnshapeUsage.report()['days'][-2:] == [
        {'day': date(2027, 1, 19), 'calls': 4}, {'day': TODAY, 'calls': 0}]


def test_the_year_starts_on_the_day_it_renews():
    allowance = OnshapeUsage.allowance()
    assert OnshapeUsage.year(allowance) == (date(2026, 9, 4), date(2027, 9, 4))
    OnshapeUsage.update({'renews_month': 1, 'renews_day': 20})
    assert OnshapeUsage.year(allowance) == (TODAY, date(2028, 1, 20))
    OnshapeUsage.update({'renews_month': 2, 'renews_day': 29})
    assert OnshapeUsage.year(allowance) == (date(2026, 3, 1), date(2027, 3, 1))
    with pytest.raises(InvalidError):
        OnshapeUsage.update({'renews_month': 2, 'renews_day': 30})


def test_what_is_left_counts_on_from_what_onshape_said():
    add(100, days_ago=200)      # last year's
    add(30, days_ago=10)
    summary = OnshapeUsage.summary()
    assert (summary['used'], summary['left'], summary['checked_at']) == (30, 2470, None)
    OnshapeUsage.set_used(500)
    assert OnshapeUsage.summary()['left'] == 2000
    add(3, hour=18)             # after it was set
    summary = OnshapeUsage.summary()
    assert (summary['used'], summary['checked_at'].hour) == (503, 12)
    assert (summary['plates_left'], summary['tubes_left']) == (1997 // 6, 1997 // 15)


def test_onshapes_number_from_last_year_is_forgotten(monkeypatch):
    OnshapeUsage.set_used(2400)
    monkeypatch.setattr(team_time, 'today', lambda: date(2027, 9, 4))
    assert (OnshapeUsage.summary()['used'], OnshapeUsage.summary()['checked_at']) == (0, None)


def test_the_pace_says_when_they_run_out():
    assert (OnshapeUsage.summary()['pace'], OnshapeUsage.summary()['runs_out']) == (0, None)
    add(70)                     # one day of use is judged as a week
    assert OnshapeUsage.summary()['pace'] == 10
    assert OnshapeUsage.summary()['runs_out'] is None      # 243 days off, 227 to go
    add(70, days_ago=1)
    summary = OnshapeUsage.summary()
    assert (summary['pace'], summary['runs_out']) == (20, TODAY + timedelta(days=118))
    assert not summary['low']
    OnshapeUsage.set_used(2000)
    assert OnshapeUsage.summary()['low']
    OnshapeUsage.set_used(9999)
    assert OnshapeUsage.summary()['left'] == 0


def test_the_report_counts_a_person_and_their_claude_together(add_user):
    sam = add_user('Sam')
    add(3, user_id=sam.id, who='Sam')
    add(2, user_id=sam.id, who='Claude for Sam', days_ago=5, action='load_parts', subject='Robot')
    add(1, user_id=None, who='GPRO itself')
    add(1, user_id=999, who='Someone Removed', status=409, counted=False)
    report = OnshapeUsage.report()
    assert [(p['name'], p['today'], p['month'], p['year']) for p in report['people']] == [
        ('Sam', 3, 5, 5), ('GPRO itself', 1, 1, 1), ('Someone Removed', 0, 0, 0)]
    assert {(a['action'], a['times'], a['calls']) for a in report['actions']} == {
        ('upload', 3, 4), ('load_parts', 1, 2)}
    assert [(r['who'], r['calls'], r['error']) for r in report['recent']] == [
        ('Someone Removed', 0, 409), ('GPRO itself', 1, None), ('Claude for Sam', 2, None), ('Sam', 3, None)]


def test_only_mentors_see_who_or_change_limits():
    student = OpContext(source=SOURCE_WEB, actor='Sam', user_id=1)
    assert run_op('get_onshape_allowance', {}, student).left_today == 25
    for name, data in (('get_onshape_usage', {}), ('update_onshape_allowance', {'daily_team': 9000}),
                       ('set_onshape_calls_used', {'used': 0})):
        with pytest.raises(OpDenied):
            run_op(name, data, student)

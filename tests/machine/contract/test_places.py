"""Stories for work zero at a known place, going to a place, and probing Z.

See ``plans/machine-control/11-places-and-probe.md``, "The contract: three actions".
"""
import pytest

from machine.contract import Action, ProblemKind, RefusedError, State
from machine.rig import Situation

PUCK = 0.75     # inches tall


@pytest.fixture
def probing(make_bench):
    """Homed, with a probe; the bit brought down to an inch below the top."""
    return lowered(make_bench(Situation(homed=True, has_probe=True)))


def lowered(bench, by=1.0):
    bench.machine.jog('z', -by, 60)
    bench.settle()
    return bench


def machine_at(bench):
    return dict(bench.machine.status().machine_position)


def a_place(bench, dx=2.0, dy=-3.0):
    """Somewhere else on this machine's table."""
    here = machine_at(bench)
    edges = bench.machine.status().capabilities.table
    return (min(max(here['x'] + dx, edges['x'][0]), edges['x'][1]),
            min(max(here['y'] + dy, edges['y'][0]), edges['y'][1]))


# --- set_work_zero_at ---

def test_zero_at_a_place_moves_nothing_and_is_measured_from_there(homed):
    before, (x, y) = machine_at(homed), a_place(homed)
    homed.machine.set_work_zero_at({'x': x, 'y': y})
    status = homed.settle()
    assert status.machine_position == pytest.approx(before, abs=0.001)
    assert status.position['x'] == pytest.approx(before['x'] - x, abs=0.001)
    assert status.position['y'] == pytest.approx(before['y'] - y, abs=0.001)
    assert status.work_zero()['x'] == pytest.approx(x, abs=0.001)


def test_zero_at_a_place_sets_only_the_axes_given(make_bench):
    bench = make_bench(Situation(homed=True))
    x, _ = a_place(bench)
    bench.machine.set_work_zero_at({'x': x})
    zeroed = bench.settle().work_zero_set
    assert (zeroed['x'], zeroed['y'], zeroed['z']) == (True, False, False)


def test_the_same_zero_comes_back_after_the_estop_and_a_home(homed):
    zero = homed.machine.status().work_zero()
    homed.rig.press('E-stop')
    homed.rig.release('E-stop')
    homed.machine.unlock()
    assert homed.machine.status().work_zero() is None       # it does not know
    with pytest.raises(RefusedError, match='Home first'):
        homed.machine.set_work_zero_at({'x': zero['x'], 'y': zero['y']})
    homed.machine.home()
    homed.settle()
    homed.machine.set_work_zero_at({'x': zero['x'], 'y': zero['y']})
    again = homed.settle()
    assert again.work_zero()['x'] == pytest.approx(zero['x'], abs=0.001)
    assert again.work_zero()['y'] == pytest.approx(zero['y'], abs=0.001)
    assert again.work_zero_set['x'] and not again.work_zero_set['z']


def test_zero_off_the_table_is_refused(homed):
    edge = homed.machine.status().capabilities.table['x'][1]
    with pytest.raises(RefusedError, match='2.00 inches past the end of X'):
        homed.machine.set_work_zero_at({'x': edge + 2})


# --- go_to ---

def test_go_to_lifts_before_it_travels(homed):
    lowered(homed)
    start, (x, y) = machine_at(homed), a_place(homed)
    homed.machine.go_to(x, y)
    assert homed.machine.status().state == State.MOVING
    top = homed.machine.status().capabilities.table['z'][1]
    while homed.machine.status().state == State.MOVING:
        now = homed.after(0.05).machine_position
        if abs(now['x'] - start['x']) > 0.01 or abs(now['y'] - start['y']) > 0.01:
            assert now['z'] > top - 0.1
    end = homed.settle()
    assert (end.state, end.problem) == (State.READY, None)
    assert end.machine_position['x'] == pytest.approx(x, abs=0.001)
    assert end.machine_position['y'] == pytest.approx(y, abs=0.001)


def test_stop_while_lifting_means_it_never_travels(homed):
    lowered(homed, by=3.0)
    start = machine_at(homed)
    homed.machine.go_to(*a_place(homed))
    homed.after(0.2)
    homed.machine.stop()
    homed.after(1.0)
    status = homed.machine.status()
    assert status.state == State.READY
    assert status.machine_position['x'] == pytest.approx(start['x'], abs=0.001)
    assert status.machine_position['y'] == pytest.approx(start['y'], abs=0.001)


def test_go_to_can_be_paused_and_carried_on(homed):
    lowered(homed, by=3.0)
    x, y = a_place(homed)
    homed.machine.go_to(x, y)
    homed.after(0.2)
    homed.machine.pause()
    held = homed.until(lambda s: s.state == State.PAUSED)
    assert homed.after(1.0).machine_position == pytest.approx(held.machine_position, abs=0.05)
    homed.machine.resume()
    assert homed.settle().machine_position['x'] == pytest.approx(x, abs=0.001)


def test_go_to_is_refused_unhomed_with_the_spindle_on_or_off_the_table(bench, homed):
    with pytest.raises(RefusedError, match='Home first'):
        bench.machine.go_to(1, 1)
    edges = homed.machine.status().capabilities.table
    with pytest.raises(RefusedError, match='past the end of Y'):
        homed.machine.go_to(edges['x'][0], edges['y'][0] - 1)
    homed.machine.spindle_on(10000)
    with pytest.raises(RefusedError, match='spindle'):
        homed.machine.go_to(*a_place(homed))


# --- probe_z_zero ---

def test_probing_sets_z_zero_below_the_puck_and_lifts_clear(probing):
    top = machine_at(probing)['z'] - 0.4
    probing.rig.place_puck(top)
    probing.machine.probe_z_zero(PUCK, 1.0)
    status = probing.settle()
    assert (status.state, status.problem) == (State.READY, None)
    assert status.work_zero()['z'] == pytest.approx(top - PUCK, abs=0.001)
    assert status.work_zero_set['z'] and not status.work_zero_set['x']
    assert status.machine_position['z'] > top + 0.2


def test_probing_is_one_move_from_start_to_end(probing):
    probing.rig.place_puck(machine_at(probing)['z'] - 0.2)
    probing.machine.probe_z_zero(PUCK, 1.0)
    seen = set()
    while not probing.machine.status().work_zero_set['z']:
        seen.add(probing.after(0.05).state)
    assert seen == {State.MOVING}


def test_a_probe_that_touches_nothing_sets_nothing_and_goes_back_up(probing):
    before = machine_at(probing)['z']
    probing.machine.probe_z_zero(PUCK, 0.5)
    status = probing.settle()
    assert status.state == State.READY
    assert status.problem.kind == ProblemKind.PROBE_NO_TOUCH
    assert '0.50 inches' in status.problem.sentence
    assert not status.work_zero_set['z']
    assert status.machine_position['z'] == pytest.approx(before, abs=0.001)


def test_probing_needs_no_homing(make_bench):
    bench = make_bench(Situation(has_probe=True))
    start = machine_at(bench)['z']
    bench.rig.place_puck(start - 0.3)
    bench.machine.probe_z_zero(PUCK, 1.0)
    status = bench.settle()
    assert status.problem is None and status.work_zero_set['z']
    zero = status.machine_position['z'] - status.position['z']
    assert zero == pytest.approx(start - 0.3 - PUCK, abs=0.001)


def test_probing_is_refused_while_touching_with_the_spindle_on_or_with_no_probe(probing, homed):
    assert homed.machine.status().actions[Action.PROBE_Z_ZERO.value].reason \
        == 'This machine has no probe'
    probing.rig.place_puck(machine_at(probing)['z'] + 0.1)
    with pytest.raises(RefusedError, match='already touching'):
        probing.machine.probe_z_zero(PUCK, 1.0)
    probing.rig.place_puck(None)
    probing.machine.spindle_on(10000)
    with pytest.raises(RefusedError, match='spindle'):
        probing.machine.probe_z_zero(PUCK, 1.0)


def test_stop_ends_a_probe_and_sets_nothing(probing):
    probing.rig.place_puck(machine_at(probing)['z'] - 0.9)
    probing.machine.probe_z_zero(PUCK, 1.0)
    probing.after(1.0)
    probing.machine.stop()
    stopped = probing.machine.status()
    assert stopped.state == State.READY and not stopped.work_zero_set['z']
    assert probing.after(1.0).machine_position == pytest.approx(
        stopped.machine_position, abs=0.001)


def test_the_estop_ends_a_probe_and_sets_nothing(probing):
    probing.rig.place_puck(machine_at(probing)['z'] - 0.9)
    probing.machine.probe_z_zero(PUCK, 1.0)
    probing.after(1.0)
    probing.rig.press('E-stop')
    status = probing.after(0.5)
    assert status.state == State.ALARM
    assert status.problem.kind == ProblemKind.ESTOP
    assert not status.work_zero_set['z']

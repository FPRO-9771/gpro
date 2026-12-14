"""Every capture, replayed through the mapper's translation with no board.

``tests/machine/grbl/test_capture.py`` checks that the parser understood every
line. This checks the next step up: that nothing the board said became a state
or a problem GPRO does not recognise.
"""
from pathlib import Path

import pytest

from machine.contract import ProblemKind
from machine.grbl.capture import CaptureFile, replay
from machine.mapper.__main__ import main, replay_statuses
from machine.mapper.profile import OMIO_PICOBOB
from machine.mapper.status import STATE_NOT_KNOWN, StatusFolder

CAPTURES = sorted((Path(__file__).resolve().parents[1] / 'captures').glob('*.json'))


@pytest.mark.parametrize('path', CAPTURES, ids=lambda path: path.stem)
def test_no_state_in_a_capture_is_one_the_mapper_cannot_translate(path):
    fold = StatusFolder(OMIO_PICOBOB)
    for event in replay(CaptureFile(path)):
        if event.record is None:
            continue
        fold.hear(event.record)
        status = fold.status()
        # Check mode with no program of ours is rightly not recognised: a
        # capture has only what the board said, none of what we were doing.
        if status.problem is not None and status.problem.raw != 'Check':
            assert status.problem.sentence != STATE_NOT_KNOWN, (event.step, event.text)


def test_the_firmware_on_a_desk_as_the_contract_would_have_shown_it():
    changes = replay_statuses(CaptureFile(CAPTURES[0]), only='hold_resume_move')
    said = [what.split(' at ')[0] for _, _, _, what in changes]
    said = [what for at, what in enumerate(said) if at == 0 or what != said[at - 1]]
    assert said[:4] == ['ready', 'moving (moving)', 'paused (moving)', 'moving (moving)']

    changes = replay_statuses(CaptureFile(CAPTURES[0]), only='reset_during_move')
    assert any(ProblemKind.UNKNOWN.value in what and 'reset while it was moving' in what
               for _, _, _, what in changes)
    assert changes[-1][3].startswith('ready')


def test_the_command_prints_each_step(tmp_path):
    said = []
    assert main(['replay', str(CAPTURES[0]), '--step', 'spindle'], say=said.append) == 0
    assert any('spindle 1000' in line for line in said)
    assert main(['replay', str(tmp_path / 'nothing.json')], say=said.append) == 2

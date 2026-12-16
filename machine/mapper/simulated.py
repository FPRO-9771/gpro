"""The mapper on our simulated board, with the rig: a pretend machine that goes
through every layer below the contract.

For the contract tests (the second implementation they run against) and for
``python -m machine --sim``. The simulated board runs on real time, on threads,
so each rig event waits until the mapper has heard of it: a story can then read
the status straight afterwards, as it can with the fake machine.
"""
from dataclasses import replace
from typing import Optional

from machine.contract import MachineKind
from machine.grbl import protocol
from machine.grbl.sim import SimRig, SimTransport, SimulatedGrbl
from machine.mapper.machine import POLL_SECONDS, RETRY_SECONDS, GrblMachine
from machine.mapper.profile import OMIO_PICOBOB, Profile
from machine.rig import Rig, Situation
from machine.rules import Policy

# Where a board that starts homed is found: the middle of the table, Z at the top.
MID_TABLE = {'X': -400.0, 'Y': -275.0}


class SimulatedMachine(GrblMachine, Rig):

    def __init__(self, situation: Situation = Situation(), policy: Policy = Policy(),
                 speed: float = 1.0, profile: Profile = OMIO_PICOBOB):
        self.situation = situation
        # Set up as the real board will be: homing, hard limits and soft limits on.
        self.sim = SimulatedGrbl(speed=speed, settings={
            protocol.SETTING_SOFT_LIMITS: 1, protocol.SETTING_HARD_LIMITS: 1,
            protocol.SETTING_HOMING: 1 if situation.can_home else 0})
        if situation.homed:
            self.sim.axes_homed = set(self.sim.homing_axes)
            self.sim.position.update(MID_TABLE, Z=-float(self.sim.settings[27]))
        if situation.moving:
            self.sim.feed(b'G21 G90 G1 X254 F762\n')    # 10 inches at 30 a minute
            self.sim.take_output()
        self._transport = SimTransport(self.sim)
        self._rig = SimRig(self.sim, self._transport)
        super().__init__(lambda: self._transport,
                         profile=replace(profile, has_probe=situation.has_probe),
                         policy=policy, kind=MachineKind.SIMULATED,
                         poll_seconds=POLL_SECONDS / speed,
                         retry_seconds=min(RETRY_SECONDS, 0.5 / speed))

    def start(self) -> 'SimulatedMachine':
        """Connect, and be the machine the situation asks for before returning."""
        super().start()
        self.wait_until_connected()
        if self.situation.homed:
            self.wait_for(lambda: self._fold.homed, 2.0)
        if self.situation.work_zero_set:
            self.set_work_zero([axis.name for axis in self.status().axes])
        return self

    # --- The rig ---

    def press(self, input_name: str) -> None:
        self._rig.press(input_name)
        self.refresh()

    def release(self, input_name: str) -> None:
        self._rig.release(input_name)
        self.refresh()

    def place_puck(self, top: Optional[float]) -> None:
        self._rig.place_puck(top)
        self.refresh()

    def drop_link(self) -> None:
        self._rig.drop_link()
        self.ask()      # the write fails, which is how a dropped link is found

    def restore_link(self) -> None:
        self._rig.restore_link()
        self._wake.set()
        self.wait_until_connected()

    def fail_next(self, action: str, sentence: Optional[str] = None) -> None:
        self._rig.fail_next(action, sentence)

    def fail_program_at(self, line: int) -> None:
        self._rig.fail_program_at(line)

    def advance(self, seconds: float) -> None:
        self._rig.advance(seconds)
        self.refresh()

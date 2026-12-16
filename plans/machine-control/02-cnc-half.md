# Plan 02: The CNC Half and the Bring-Up Kit

**Status:** Built 14 December 2026, against our simulator and against grblHAL's own
firmware on a desk (see "Found on the firmware on a desk"). Not yet run against the
board. How it is built: `docs/architecture/README-MACHINE.md` · Part of
[machine-control](README.md)

## Where this sits

| | |
|---|---|
| Side of the contract | **Below.** It does not know the contract exists |
| May import | `pyserial`, the standard library, `src/utils/units.py`, `machine/rig.py` (for the simulator's switches). Not `machine.contract`, not `machine.mapper`, not `web` |
| Tested against | The simulator, and later captures from the real board |
| After verification at the machine | **Changes, and is expected to.** This and the mapper are where bring-up's fixes go |
| Needed by | The mapper ([03](03-mapper.md)) and bring-up ([09](09-bring-up.md)). Nothing above the contract |

## Goal

Everything that speaks grblHAL, and nothing else: the serial port, the text protocol, a
simulated board, and a **bring-up kit** of command-line tools that assume almost
nothing about how the board behaves. The kit is the first thing run against the real
hardware.

```bash
python -m machine.grbl ports               # every serial port, the likely board marked
python -m machine.grbl console             # type lines, see every reply; all of it logged
python -m machine.grbl capture             # guided: do each step, record what the board says
python -m machine.grbl capture --list      # the steps, and which are done
python -m machine.grbl replay <capture>    # what our code makes of a capture, with no board
```

All take `--sim` and `--port`. Note the command: `python -m machine.grbl` is the kit,
below the contract. `python -m machine` ([01](01-contract.md)) goes through the
contract.

## Found on the firmware on a desk (14 December 2026)

The whole capture was run against grblHAL's own simulator (core 20261212, four
axes). It is in `tests/machine/captures/grblhal-simulator.json`: 32 steps, 3,287
lines from the firmware, every one read by the parser. `sim.py` was corrected to
match. **This is the firmware's core, not the PicoBOB's build of it,** so each row
is still to be seen on the board.

| Seen | What it means |
|------|---------------|
| **After a G-code line is refused, every G-code line after it is refused with the same error,** until an empty line or a `$` command is sent | A program stops taking lines at its first bad one by itself. The mapper ([03](03-mapper.md)) must send an empty line before anything else will be accepted. Moves taken in before the bad line are still carried out |
| **The firmware takes in 100 moves ahead of the tool,** then holds back its `ok` until there is room | The line sent ran up to 100 lines ahead of the line reached |
| `Ln:` in the status report is the line being carried out, **only for lines sent with an `N` number** | The mapper sends every program line with its `N` |
| A feed hold during a jog was **ignored** (the documentation says it cancels the jog) | Either way `pause` is not for jogs. `jog_cancel` took about 0.6 s to stop |
| A feed hold on an **idle** board puts it in `Hold`, until a resume or a reset | A stray pause must not be sent when nothing is moving |
| A hold reports `Hold:1` while slowing and `Hold:0` once stopped; resume answers `[MSG:]` | Paused means `Hold:0` |
| The stop byte `0x19` slows to a stop in about 0.6 s, says `[MSG:Stop]`, and leaves the board idle with its position and no alarm | It is the gentle stop the contract's `stop` wants. A reset is not needed |
| A reset during a move gave `ALARM:3` one time and no alarm another; during a jog, none. The position was kept each time | The mapper treats any reset during motion as position lost |
| `G4 P1` took one second. During a dwell the board reports `Idle`, and reads nothing else until it is over | "Idle" alone does not mean a program has finished |
| Leaving check mode (`$C`) resets the board | As documented |
| An arc ending 0.025 mm off its circle is error 33 | As documented |
| With `$376=1` a 10 degree A move under `G20` moved 10 degrees | As documented |
| Homing off: `$H` and `$HX` answer error 5 | |
| Closing and reopening the (network) port during a jog did not stop or reset it | To be tried on USB, where it may differ |
| Its spindle maximum (`$30`) was 1000, and `S6000` was quietly held to it | The settings check at bring-up must read `$30` |
| Its switches and E-stop cannot be driven from outside, and it cannot home | Everything about inputs and homing in `sim.py` is still a guess, marked GUESS |

Added later the same day, from the steps written for the mapper's guesses
([09](09-bring-up.md), "One step for each guess"):

| Seen | What it means |
|------|---------------|
| `M5` sent during a move was answered only when the move ended, and the spindle stayed on until then | A program's spindle commands are in step with its moves. `sim.py` does the same |
| Feed override at 50 percent halved a cutting move's speed at once; a rapid ran at full speed | As documented. `sim.py` does the same |
| The stop byte turned the spindle off, moving or not | `stop` needs nothing more; the mapper's `M5` afterwards is a second belt |
| While held, the spindle stop byte (`0x9E`) turned the spindle off; on resume the board said `[MSG:Restoring spindle]` and turned it on before moving | The board can stop the spindle safely during a pause. Not used yet: see [03](03-mapper.md), "To settle at the machine" |
| A feed hold during a dwell put the board in `Hold:0`, and the dwell waited | A pause during a dwell could be a real hold. The mapper only holds back the next line there |
| Asked ten times a second for a minute, it answered 581 times; the longest gap was 0.19 s | No sign of a board going quiet. This is a network port, not USB |
| Closing and opening the port did not reset it. The first report after opening had no work offset; the third did | The mapper does not depend on the first report |

## What was there before

*(Kept for the record: the state before this unit was built.)*

`machine/grbl/` holds a first draft written on 13 December 2026, **before the contract
was designed and before any board was available.** Treat it as a head start to be
checked, not as finished work.

| File | What it is | State |
|------|------------|-------|
| `protocol.py` | Parses the board's lines into records; builds commands | Draft. Formats are from memory of grblHAL's documentation, not checked against its source |
| `transport.py` | The serial port through `pyserial`; finding the board by USB identity | Draft. Never opened a real port. The USB vendor id is a guess |
| `link.py` | Reader thread, send a line and wait for its reply, real-time bytes, status poll, traffic log | Draft |
| `sim.py` | The simulated grblHAL | Draft, and the largest guess of all. Does not yet implement the rig |
| `errors.py` | Port, link and board errors | Draft |

- **No tests exist for any of it.** The only check made was a by-hand run on the day:
  through the link to the simulator, a reset, `$I`, one jog and one refused line all
  behaved. That shows the pieces fit together, and nothing about real grblHAL.
- Not yet written: `capture.py`, the kit's commands (`__main__.py`), the tests.
- It imports `src/utils/units.py` for inches and millimetres, and nothing from the
  contract or from `web/`.
- If a file turns out to be more hindrance than help when the unit is built, replace
  it. Nothing else depends on these yet.

## Background

- **It is built before the board exists.** The simulator is our best reading of
  grblHAL's documented protocol. It is a guess until bring-up; the plan is to correct
  it then.
- **Check what can be checked now,** against grblHAL's source and wiki, before writing
  more: the status report's fields and pin letters, how an E-stop is reported, the
  formats of `$ES`, `$EA` and `$EE`, the stop byte (`0x19`), the unit of `G4 P`, and
  homing one axis at a time (`$HX`).
- **Checked on 14 December 2026** (sources in the [README](README.md), "Review"):

  | Fact | Source says |
  |------|-------------|
  | `ok` | The line was parsed and queued, not carried out |
  | The line being carried out | `Ln:` in the status report, when `$10` has bit 2 set. Whether lines must carry `N` numbers: to confirm |
  | Feed hold | Acts only in idle, run or jog. Cancels a jog and empties its queue. Does not stop the spindle |
  | Homing | No status request is answered until it ends. A reset aborts it (alarm 6) |
  | Jog | Accepted only in idle or jog |
  | `G4 P` | Seconds |
  | Check mode off | The board resets itself |
  | E-stop | Alarm 10; pin letter `E`; a reset does not clear it while pressed; `$484` decides whether unlock is allowed after |
  | Stop byte `0x19` | Like reset, without the warm restart, "leaving more internal states intact" |
  | Homed | `H:0` or `H:1` in the status report, only when homing is enabled |
  | Alarms | 1 hard limit, 2 soft limit, 3 abort during a cycle, 6-9 homing failures, 10 E-stop, 11 homing required |
  | Errors | 18 reset asserted, 33 invalid target (an arc that does not close), 45 limits engaged, 46 homing required, 50 E-stop |
  | Rotary axes | `$376` marks them; they are then "not scaled in imperial mode" |
- Facts from [00-hardware.md](00-hardware.md):
  - X and Z limit switches share one input; Y has its own; A has none.
  - Five inputs in all, so a probe may not be wired. (There is a probe, a puck:
    15 December 2026. Wiring it and using it is unit
    [11](11-places-and-probe.md).)
  - The E-stop input only tells grblHAL to stop.
  - The limit switches are not yet known to work, so the board starts with homing and
    limits turned off.

## The real grblHAL, on a desk

grblHAL publishes its own simulator
([grblHAL/Simulator](https://github.com/grblHAL/Simulator)): **the real firmware
core,** compiled to run on a computer, with only the chip's hardware emulated. It
is a second, independent pretend board, and it was not written by us from our
guesses.

- **Build** (macOS and Linux): `brew install cmake socat`, clone with
  `--recurse-submodules`, `mkdir build && cd build && cmake .. && make`. The Web
  Builder offers it ready-built for Linux and Windows only.
- **Connect:** `grblHAL_sim -p <port>` listens on a TCP port; or through `socat` as a
  serial port (the README has the macOS line). In TCP mode its own keyboard input
  triggers hardware events: feed hold, cycle start, setting and clearing limit
  switches.
- It runs in roughly real time and can write its step pulses to a file.
- It also builds **`grblHAL_validator <file>`,** which says whether grblHAL parses a
  program with no errors ([10](10-proving-gcode.md), level 2). **As built here it
  crashes on any program** (found in unit 07, 14 December 2026: a fault inside the
  firmware's stepper code, before a line is read). The same check is made by the
  simulator itself in check mode: `python -m machine --port tcp://localhost:23230
  check job.nc`.
- Its README calls it experimental. Not stated there: a four-axis build, the
  E-stop, whether settings are kept. Find out by building it.

How it is used:

- The transport gains a TCP form (`--port tcp://localhost:<port>`), so `console`,
  `capture` and `replay` run against it exactly as against the board.
- **Run the whole capture against it before the board arrives.** Every line it sends
  that our parser does not know, and every place our own simulator answers
  differently, is a bring-up finding made a week early. Its capture is committed
  with the others.
- Our own simulator (`sim.py`) stays: it is what the contract tests run on, it is
  fast, and it has the rig. The real core is what it is corrected against, until
  the board itself takes over that job.
- The contract tests may later run on it too (a third value of the fixture), as far
  as its switches can be driven. Not needed for this unit to be done.

## Scope

In: `machine/grbl/`, the simulator, the kit, tests.

Out: anything about what a machine *is* or what is *allowed* (that is the contract and
its rules, [01](01-contract.md)); turning grblHAL into the contract
([03](03-mapper.md)).

## Approach

### Modules

| Module | Owns |
|--------|------|
| `machine/grbl/transport.py` | Opening a port; bytes in and out; finding the board by USB identity (not by a port name), with `--port` to override |
| `machine/grbl/protocol.py` | Lines parsed into typed records; command builders. Pure. **Never fails on a line it does not know:** it becomes an `Unknown` record, and an unknown status field is kept as text |
| `machine/grbl/link.py` | The reader thread; sending a line and waiting for its `ok` or `error`; real-time bytes that skip the queue; the status poll; the traffic log |
| `machine/grbl/sim.py` | A simulated grblHAL behind the transport interface. Implements the rig (press an input, drop the link) so the contract tests can use it |
| `machine/grbl/capture.py` | The capture steps, the capture file, replaying one |
| `machine/grbl/errors.py` | Port could not be opened, no reply, the board said `error:N`, the board alarmed. The mapper turns these into the contract's |
| `machine/grbl/__main__.py` | The kit's commands |

### The traffic log

Every line sent and received, timestamped, in a file per session (a status report only
when it differs from the last). `console` and `capture` can add a note to it ("pressing
X limit now"). It is the ground truth when our code and the board disagree.

### `console`

A raw terminal: what is typed is sent, what comes back is printed untouched, beside
how the parser read it (so a line it did not understand stands out). No rules, no
guards. Shortcuts for the real-time bytes (`/status`, `/hold`, `/resume`, `/reset`,
`/jogcancel`) and `/note <text>`.

### `capture`: mapping what the board says

A guided session. Each **step** has a name, an instruction, and either a command to
send or something for the person to do. Everything the board sends during the step is
recorded verbatim under the step's name, with timings, in one **capture file** (JSON).

- Steps can be skipped, repeated and resumed another day; the file records which are
  done.
- **The agent must not be running:** it would have the port. The kit says so if it is
  (`python -m machine.server stop`).
- Steps that move anything come last, each asks first, and none is offered until the
  E-stop check in [00-hardware.md](00-hardware.md) ("Before anything moves") has been
  confirmed in the file.
- Steps, in order:
  - **Nothing moves:** reset and welcome line; `$I`; `$$`; `$ES`, `$EA`, `$EE`; `$#`;
    `$G`; idle status reports for a few seconds; a deliberately wrong line (to see an
    error); check mode on and off (`$C`); a one-second dwell, timed, to learn whether
    `G4 P1` is a second or a millisecond; the status report with line numbers
    switched on (`$10`), for a program with `N` numbers and one without; an arc
    whose end is a little off its circle (error 33); with a four-axis build, an A
    move under `G20`, before and after `$376`.
  - **Inputs, by hand:** press, hold and release each of: X limit, Z limit, Y limit,
    E-stop, probe if wired. Then the same with hard limits switched on, to see the
    alarm. Then unlock and reset from each alarm.
  - **Motion** (after the E-stop confirmation): a small jog on each axis, both ways;
    jog cancel during a long jog; feed hold and resume during a move; reset during a
    move; a move past a soft limit; a move onto a limit switch; homing each axis
    alone; a homing that fails (switch never reached); status requests sent during
    homing (expect silence), and a hold and a reset during it; **closing the port
    during a long move, cable left in,** as a stopped agent would (does it carry
    on? does opening the port again reset it?).
  - **Spindle:** on at a low speed, a speed change, off.
  - **A program:** a dozen lines sent one after another; the same with a bad line in
    the middle; a feed hold and a reset part way through. Many short moves sent as
    fast as the board takes them, to see how far the lines taken in run ahead of
    the line being carried out.
- `replay` runs a capture through the parser with no board attached and shows, step by
  step, every record and every line it did not understand. So a capture made in the
  shop can be worked on anywhere. (Seeing what the *contract* would have reported for
  the same capture is the mapper's command, `python -m machine.mapper replay`, unit
  03: the CNC half does not know the contract.)
- **Captures are test data.** They are committed under `tests/machine/captures/`, and
  one test replays every capture and fails on any line the parser does not know. Each
  surprise from the board is first a failing test, then a fix to the parser **and** to
  the simulator, so the simulator ends up behaving like the real board.

## Tasks

- [x] First draft of `protocol`, `transport`, `link`, `sim`, `errors` in `machine/grbl/`
      (untested)
- [x] Review that draft against this plan and the contract; tests for all of it
- [x] Check the guesses against grblHAL's source and wiki; correct the simulator
      (the table under "Background", then the firmware itself)
- [x] Build grblHAL's own simulator (`scripts/grblhal_sim.sh`); a TCP form of the
      transport; run the capture against it; fix the parser and `sim.py` to match;
      that capture is in `tests/machine/captures/`
- [x] Tests for the protocol, the simulator and the link (including a dropped
      connection)
- [x] The simulator implements the rig from unit 01 (`SimRig`). How well it matches
      the fake machine's rig is only proven when the contract tests run on it, in
      unit 03
- [x] `capture.py`: steps, capture file, replay; the test that replays every capture
- [x] `python -m machine.grbl`: `ports`, `console`, `capture`, `replay`
- [x] `README-MACHINE.md`: the CNC half, the kit, how a capture becomes a test
- [ ] Not done: the three capture steps that cannot be scripted safely (a homing that
      fails, a move past a soft limit, a move onto a switch) are **by hand**: the
      kit shows what to do and records what is typed. And the kit cannot yet tell
      that the agent has the port (there is no agent until unit 04); it gives the
      hint whenever a port will not open

## Done when

Against the simulator: `console` talks to it, `capture` runs every step and writes a
file, `replay` reads it back with no unknown lines, and the tests pass. Nothing here
imports the contract.

## Open questions

- Is a probe wired? (Five inputs: X/Z, Y, E-stop, and two more.)

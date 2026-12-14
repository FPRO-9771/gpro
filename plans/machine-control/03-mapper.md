# Plan 03: The Mapper

**Status:** Not started · Part of [machine-control](README.md) · Builds on
[01-contract.md](01-contract.md) and [02-cnc-half.md](02-cnc-half.md)

## Where this sits

| | |
|---|---|
| Side of the contract | **Below, and it implements it.** The only code that knows both the contract and grblHAL |
| May import | `machine.contract`, `machine.rules`, `machine.grbl`. Not `machine.server`, not `web` |
| Tested against | **The contract tests from unit 01,** on the simulator; its own tests of translation |
| After verification at the machine | **Changes, and is expected to.** Most of bring-up's fixes land here, many of them in the profile |
| Needed by | The real machine. Nothing above the contract imports it; it is plugged in at start-up |

## Before starting: what the firmware on a desk changed

Unit 02 ran grblHAL's own firmware ([02](02-cnc-half.md), "Found on the firmware on
a desk"). Several first guesses in the tables below are now known to be wrong or
incomplete. The list, and what this unit does about each, is in the
[README](README.md), "What the firmware on a desk changed". In short:

- `stop` is the stop byte (`0x19`), not hold, wait, reset.
- Every program line is sent with its line number as `N`, so `Ln:` can be trusted.
- After a refused line, an empty line must be sent before anything else is accepted.
- `pause` sends a hold only when the board says it is running.
- Finished means the last line answered **and** idle; a dwell also reports idle.
- Any reset during motion clears `position_trusted`, whether or not it alarmed.
- The simulator's rig (`SimRig`) is only proven here, when the contract tests run on
  it. Expect to fix `sim.py` as well as the mapper.

## Goal

A `Machine` ([contract.md](contract.md)) for a grblHAL board. From above it is
indistinguishable from the fake machine. Underneath, it translates:

- **up:** what the board says (states, pin letters, alarm and error numbers,
  millimetres) into the contract's status (the six states, named inputs, problem
  kinds, inches);
- **down:** each of the contract's actions into the commands grblHAL needs.

When it passes the contract tests on the simulator, `python -m machine` from unit 01
drives the simulated board with `--sim`, and will drive the real one.

## Scope

In: `machine/mapper/`, the profile, sending a program, reconnecting, the known-good
settings, `--sim` and the real board in `python -m machine`.

Out: deciding what is allowed (`machine/rules.py`, unit 01: the mapper calls it, it
does not have rules of its own); HTTP.

## Approach

### Modules

| Module | Owns |
|--------|------|
| `machine/mapper/profile.py` | **This machine's facts, as data:** which pin letter is which named input ("X" and "Z" → "X/Z limit"); which alarm and error numbers are which problem kind, with the sentence shown; the axes and which are rotary; the capabilities; the careful speed. One profile: the OMIO with the PicoBOB |
| `machine/mapper/status.py` | Records from the CNC half folded into a `MachineStatus`, using the profile. Pure: records in, status out, so a capture can be replayed through it |
| `machine/mapper/machine.py` | `GrblMachine`, the `Machine`: asks `machine/rules.py`, then sends. Connecting, identifying the board, reconnecting when it reappears |
| `machine/mapper/run.py` | Sending a program: one line, wait for its reply, the next; pause, resume, stop; the line reached |
| `machine/mapper/board.py` | The board passage: settings with names and units, the known-good set (`machine/known_good_settings.json`), raw lines, the recent traffic |

### Translating up (first guesses, all to be corrected at bring-up)

| The board says | The contract says |
|----------------|-------------------|
| No port, or the link dropped | `disconnected`, problem `link_lost`. A program that was running has outcome failed |
| `Alarm` | `alarm`, with the problem from the profile's table for that alarm number; `unknown` with the raw text if the number is not in the table |
| `Idle` | `ready` |
| `Jog`, `Home`, or `Run` with no program loaded | `moving`, with the activity |
| Nothing at all, after a homing command | Still `moving`, activity homing: the board answers no status request until homing ends. The link's "no reply" timer must not call this a lost link |
| A state not in this table (`Door`, `Sleep`, `Tool`…) | `alarm`, problem `unknown`, raw text |
| `H:1`, where the board reports it | `homed` true, also on first connecting. Otherwise the flags start false ([contract.md](contract.md), "What the flags are when the agent starts") |
| `Run` with a program loaded; `Check` | `running` |
| `Hold` | `paused` |
| Pin letters | The named inputs in the profile; a letter not in the profile becomes an input named by its letter, kind "other" |
| An alarm, or a reset during motion | `position_trusted` false |
| A successful homing | `homed` and `position_trusted` true |
| `error:N` to a program line | problem `program_error` with the line |
| Millimetres | Inches (rotary axes stay in degrees) |
| A line or field the parser did not know | Kept in the board passage's log; never dropped |

### Translating down

| Action | Sends (first guess) |
|--------|---------------------|
| `stop` | Jogging: jog cancel. Running: feed hold, wait until it has stopped, then reset. Otherwise: reset. A reset in the middle of a move halts without slowing and the board then distrusts its position, hence the order. grblHAL's own stop byte may do all this: bring-up finds out |
| `pause`, `resume` | Feed hold, cycle start |
| `unlock`, `home` | `$X`, after a reset where the alarm needs one (a hard limit, an E-stop once released); `$H`, or one axis at a time in the profile's order. `home` returns once the command is sent: the board's `ok` comes only when homing ends |
| `jog`, `jog_cancel` | `$J=…` in millimetres; the jog cancel byte |
| `set_work_zero`, `raise_z` | `G10 L20 …`; a move in machine coordinates |
| `spindle_on`, `spindle_off` | `M3 S…`, `M5` |
| `check_program`, `run_program` | Check mode on, send, off; or just send (`run.py`) |
| The board passage | `$$` with `$ES`; `$n=value` never from here, only by `send_raw` |

### Sending a program

The board's `ok` means a line was taken in, not carried out, and it takes in
dozens of moves ahead of the tool. So `run.py`:

- **Reports the line being carried out,** from `Ln:` in the status report (`$10`,
  bit 2; lines are sent with `N` numbers if the board needs them for that). Until
  that is seen working, the line reached is marked approximate.
- **Calls a program finished** only when the last line has been answered and the
  board has gone back to `Idle`.
- **On a refused line:** stops sending, then does what `stop` does (hold, wait,
  reset), so that the moves already taken in are not finished blind and the
  spindle is off. Then `program_error`, outcome failed.
- **On an alarm or a dropped link:** outcome failed; nothing more is sent.

**The mapper never refuses anything on its own judgment.** Whether an action is
allowed is `machine/rules.py`'s answer on the current status. If the board then
refuses what the rules allowed, that is a `problem` in the status (`refused`,
`off_table`…), and a sign that the translation up is wrong somewhere.

### The contract tests

The fixture from unit 01 gets its second value: `GrblMachine` on the simulator, with
the simulator's rig. Every story runs again. A story that passes on the fake and fails
here is, by definition, a mapper bug (or a simulator bug), and is fixed here.

Its own tests besides: the translation tables row by row; replaying the captures from
unit 02 through `status.py`.

## Tasks

- [ ] `profile.py`: the OMIO with the PicoBOB, from [00-hardware.md](00-hardware.md)
- [ ] `status.py`, with tests for every row of the table above
- [ ] `machine.py`: actions, connecting, reconnecting
- [ ] `run.py`: sending a program; tests (bad line, pause, stop, alarm, dropped link;
      the line reached lags the line sent; finished only at idle; spindle off after
      a failure)
- [ ] `board.py`: settings, known-good set, raw line
- [ ] The contract tests pass on the simulator
- [ ] `python -m machine` with `--sim` and with the real board
- [ ] `python -m machine.mapper replay <capture>`: the contract status after each step
      of a capture, with no board (the CNC half's `replay` shows only what was parsed)
- [ ] `README-MACHINE.md`: the mapper, the profile, where a bring-up fix goes

## Done when

Every contract test passes against `GrblMachine` on the simulator, and
`python -m machine --sim` does everything `--fake` does.

## Open questions

- The careful speed for jogs before the position is trusted: 30 inches a minute?

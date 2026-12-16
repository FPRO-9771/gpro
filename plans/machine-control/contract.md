# The Machine Contract

**Status:** The shape was agreed with Brian on 13 December 2026: the six states,
actions that return when accepted, `homed` and `position_trusted` as separate flags,
and judgment calls kept as policy. The review of 14 December 2026 added provisional
amendments, not yet agreed and not yet tested (listed under "Agreed, and still
open"). It is built as `machine/contract.py` (unit
[01](01-contract.md), 14 December 2026), and this page stays as its description.
What writing the code settled is listed under "Settled in building unit 01" · Part of
[machine-control](README.md)

**Every unit's plan points here. Read this before building any of them.**

## What it is

One description of a CNC machine, in GPRO's words, that sits in the middle of the
program on the shop laptop. Everything on GPRO's side talks to the machine only
through it. Everything that knows about the controller board sits below it.

```
   GPRO site (cnc.fpro.team)  ◀── status reports ──┐
        │  serves the pages                        │
   CNC screen (a GPRO page, in the shop laptop's browser)
        │  calls the local API, http://localhost:8765
        │                                          │
   ┌────┴───────────────────────────────────────── │ ──┐
   │  GPRO half       machine/server/       ───────┘   │   knows GPRO, pages, HTTP
   │      │                                            │   knows nothing of grblHAL
   │  ════╪════ THE CONTRACT  machine/contract.py ═══  │
   │      │                                            │
   │  mapper          machine/mapper/                  │   knows both; translates
   │      │                                            │
   │  CNC half        machine/grbl/                    │   knows grblHAL and the port
   └──────┼────────────────────────────────────────────┘   knows nothing of GPRO
          │  USB                                  the agent: one program
       PicoBOB (grblHAL)
```

**Why:** the code is being built before anyone has driven the board. When the real
machine shows how it differs from our guesses, the fixes must stay below the line, so
that nothing built above it has to change.

## The words

Used the same way in every plan.

| Word | Means |
|------|-------|
| **The agent** | The whole program on the shop laptop: everything in `machine/` |
| **CNC half** | `machine/grbl/`. The serial port and grblHAL's text protocol. Unit [02](02-cnc-half.md) |
| **Mapper** | `machine/mapper/`. Implements the contract for a grblHAL board by translating both ways. Unit [03](03-mapper.md) |
| **Contract** | `machine/contract.py`. This page. Unit [01](01-contract.md) |
| **GPRO half** | `machine/server/`. The local API that the site's pages call, status reports, running a job for the screen. It serves no pages. Unit [04](04-gpro-half.md) |
| **GPRO site** | cnc.fpro.team, the Flask app in `web/`. Unit [05](05-gpro-site.md) |
| **Fake machine** | `machine/fake.py`. A second implementation of the contract, with no board and no grblHAL in it |
| **Simulator** | `machine/grbl/sim.py`. A pretend grblHAL board. Below the line: only the CNC half and the mapper ever meet it |
| **Profile** | `machine/mapper/profile.py`. The facts about *this* machine that the mapper needs: which pin is which input, which alarm number is which problem, what it can do |

## The rules

1. **Nothing above the line imports anything below it.** `machine/server/`, `web/`,
   the screen and the contract itself never import `machine/mapper/` or
   `machine/grbl/`. A test enforces this.
2. **No grblHAL words in the contract.** No `$` settings, no pin letters, no alarm
   numbers, no "Idle" or "Hold". If a name would mean nothing on a different
   controller, it does not belong.
3. **Two implementations, one behaviour.** The fake machine and the mapper must answer
   the same way to the same situation. One set of tests (the contract tests) runs
   against both.
4. **The rules for what is allowed are part of the contract,** written once, in the
   contract's own states, and used by both implementations. They are not grblHAL
   logic and do not live in the mapper. Where a rule is a judgment call, its
   strictness is a **policy** value that can be changed without changing the
   contract (see Policy).
5. **Above the line is built and tested against the fake machine only.** It never
   meets the simulator, except in one end-to-end test that joins everything.
6. **After verification at the machine, fixes go below the line:** the CNC half, the
   mapper, the profile, the simulator. The contract tests must still pass.
7. **Changing the contract is a decision, not a fix.** If something found at the
   machine cannot be handled below the line, stop, write down what and why, and agree
   the change. Adding to the contract is cheap. Changing or removing something that
   is built on is not.
8. **Nothing is dropped.** What the mapper cannot translate is carried up as raw text,
   marked as such, so it can be shown and logged.

## The status

One snapshot, `MachineStatus`. The GPRO half gets it on request and is told when it
changes (at least five times a second while anything is moving).

**Except while homing.** A grblHAL board answers no status request during a homing
cycle, so the machine may have nothing new to say until homing ends. The status
then stays `moving`, activity homing, with the last known position, and `as_of`
shows its age. Silence during homing is not a lost link. The fake machine goes
quiet in the same way, so the screen is built for it.

| Field | What |
|-------|------|
| `state` | One of the six states below |
| `activity` | What it is doing within that state: nothing, jogging, homing, moving, checking a program, running a program |
| `problem` | Present when something is wrong: see Problems |
| `axes` | The axes this machine has, in order, each linear (inches) or rotary (degrees) |
| `position` | Work position per axis. What the student sees |
| `machine_position` | Position from the machine's own home, per axis |
| `homed` | Has it been homed since it was last unsure of itself |
| `position_trusted` | Does the machine believe its position. False after an alarm or a hard stop, even if it was homed. Separate from `homed` on purpose |
| `work_zero_set` | **Per axis:** has this axis's work zero been set since the position was last lost. A program needs every linear axis set |
| `inputs` | A list: each a name ("X/Z limit", "Y limit", "E-stop", "Probe"), a kind (limit, e-stop, probe, other) and whether it is active now. A list the machine supplies, not a fixed set |
| `spindle` | On or off; speed asked for, in RPM |
| `feed` | Current speed of travel, inches a minute |
| `overrides` | Feed and spindle percentages, when the machine has them |
| `program` | The program being run, or the last one: its name, lines in all, the line reached, whether it is a check, time started, and its **outcome** (running, finished, stopped, failed). Kept until the next program starts, so whoever asked for it can see how it ended |
| `actions` | For every action below: allowed now, or the reason it is not ("Home first") |
| `capabilities` | What this machine has: see Capabilities |
| `board` | The marked passage for what only this board has: see The board passage |
| `as_of` | When this snapshot was true |

### States

| State | Means | The screen says |
|-------|-------|-----------------|
| `disconnected` | The agent cannot talk to the board (box off, cable out). `problem` says why if known | Not connected |
| `alarm` | The machine has locked itself and will not move until told. `problem` says why | Alarm |
| `ready` | Still, and will accept an action | Ready |
| `moving` | Moving under a manual action: jog, home, a move | Moving / Homing |
| `running` | Working through a program (a check, an air run or a cut) | Cutting / Checking |
| `paused` | A move or a program is held and can be resumed | Paused |

These six are the whole list. Every screen and every menu state on GPRO's side is one
of them (plus "no report lately", which is the GPRO site's own knowledge, not the
machine's).

A board has states of its own beyond these (a door open, asleep, waiting for a
tool). One that the mapper has no translation for becomes `alarm` with the problem
`unknown` and the raw text: locked and visible, never guessed at.

**What the flags are when the agent starts.** `homed`, `position_trusted` and every
`work_zero_set` start false, unless the machine itself can vouch for them (a
grblHAL board reports whether it is homed). The board keeps its saved work offset
through a power cut, so a position that looks set is not proof that it is. If the
agent starts and finds the machine already moving, it reports that as `moving`; it
does not stop it, and Stop is available.

### Problems

A `problem` has a **kind** from this list, a plain **sentence** for the student, and
the **raw text** from the board for the log.

| Kind | Example sentence |
|------|------------------|
| `estop` | The E-stop is pressed |
| `limit` | A limit switch was hit. The machine no longer knows exactly where it is |
| `off_table` | That move would go past the edge of the table |
| `homing_failed` | Homing did not find the switch |
| `link_lost` | The connection to the control box dropped. **The machine may still be moving and the spindle may still be on. Use the E-stop** |
| `program_error` | The machine refused line 214 of the program |
| `refused` | The machine refused that command |
| `probe_no_touch` | The probe touched nothing in 1.00 inches. Nothing was set |
| `probe_touching` | The probe is already touching something |
| `unknown` | The machine reported something GPRO does not recognise (raw text shown) |

`unknown` is expected to be used. It is how an alarm we have never seen still reaches
the screen instead of being lost.

## The actions

The `Machine` interface. Each action is allowed or refused by the rule beside it,
judged on the status alone. A refused action raises `RefusedError` with the reason, and
the same reason is already in `status.actions`.

| Action | Does | Allowed when |
|--------|------|--------------|
| `stop` | Stops everything as gently as it can and turns the spindle off | Always, unless disconnected |
| `pause` | Holds a program, or a plain move such as `raise_z` | `running`; or `moving` when the activity is a plain move. **Not while jogging or homing:** on the board a hold ends a jog for good and is ignored during homing. Use `jog_cancel` or `stop` |
| `resume` | Carries on | `paused` |
| `unlock` | Clears an alarm | `alarm`, and the E-stop not pressed |
| `home` (all axes, or one) | Finds the machine's home | `ready` or `alarm`; E-stop not pressed; the machine can home |
| `jog` (axis, distance, speed) | One move by a distance. (Holding a jog button is a run of short jogs, each asked for while the button is still held, ended by `jog_cancel`. Never one long jog: see "How actions behave") | `ready`, or `moving` while jogging. If the position is not trusted: limited as the policy says (see Policy) |
| `jog_cancel` | Ends a jog now | Always |
| `set_work_zero` (axes) | Here is zero | `ready` |
| `set_work_zero_at` (machine position, per axis) | Zero is there, wherever the tool is now. Nothing moves | `ready`; homed and position trusted; the position on the table |
| `go_to` (machine X and Y) | Lifts Z to the top, then travels. Z stays at the top | `ready`; homed and position trusted; spindle off; the place on the table |
| `probe_z_zero` (height of the puck, longest distance down) | Feeds down until the probe touches, again slowly, sets Z work zero that height below the touch, lifts clear. If nothing is touched: nothing set, and back up to where it began | `ready`; has a probe, not already touching; spindle off. Homing is not needed |
| `raise_z` | Lifts the tool to the top of its travel | `ready`, homed and position trusted (it needs the machine's own coordinates, so this one is not policy) |
| `spindle_on` (rpm) | Starts the spindle | `ready`; speed within the machine's range |
| `spindle_off` | Stops it | Always, unless disconnected |
| `set_override` (feed or spindle, percent) | Speeds up or slows down a running program | `running` or `paused`; the machine has overrides |
| `check_program` (program) | The machine reads the whole program and moves nothing | `ready`; the machine can check |
| `run_program` (program) | Runs it | `ready`; the program is in this machine's dialect; what the policy asks for (see Policy); and **the program passes the checks before a cut**, among them, on a machine that is homed and trusts its position, that the whole of it stays on the table from the work zero it has now ("Running a program") |

`pause`, `resume` and `stop` apply to a running program as they do to anything else.

### Policy: the rules we expect to change our minds about

Some of the rules above are facts about any machine (you cannot resume what is not
paused). Others are **judgment calls about how strict to be**, and nobody can know the
right answer until the machine has been used. Those are not fixed in the contract.
They are a short list of named values, the **policy** (`machine/rules.py`), with
starting values:

| Policy | Starting value | The stricter choice |
|--------|----------------|---------------------|
| What a program needs before it will run | Work zero set since the machine last lost its position | Homed as well |
| Longest jog while the position is not trusted | No limit | 1 inch |
| Fastest jog while the position is not trusted | The careful speed (30 inches a minute, to confirm) | Slower |
| Must the machine be homed again after an alarm | No: unlock is enough, and the position shows as not trusted | Yes |
| Longest single jog while a button is held | 0.25 inch, topped up while held | Shorter |

- **The starting values assume the machine may be used without homing,** as it is
  today: jog to the corner of the stock by eye, set zero, cut. On such a machine the
  position is never "trusted", so a rule that only allowed one-inch jogs until homed
  would make it unusable. If homing turns out to work well, the stricter column
  becomes reasonable.
- **Changing a policy value is not a contract change.** The shape stays the same: an
  action is allowed, or refused with a reason. Nothing above the line looks at the
  policy; it only shows what `status.actions` says. So these can be tried one way,
  found annoying, and changed in one line.
- The status carries one more flag for the first row: `work_zero_set`, cleared
  whenever the position is lost (an alarm from a switch or the E-stop, a dropped
  link). On a machine that is never homed the position is never trusted, and the
  flags still hold until one of those happens.
- **How "homed again after an alarm" works when it is on:** `unlock` is refused with
  "Home the machine to clear the alarm", and `home`, which is allowed in an alarm,
  is the way out. (On a machine that cannot home, `unlock` stays allowed.)
- **A jog that asks for more speed than is allowed is slowed, not refused.**
- To weigh when choosing: grblHAL is believed to enforce the edges of the table only
  after homing. Without homing, nothing stops a program driving to the end of travel
  but the limit switches. To confirm at bring-up.
- The values are settled at the end of bring-up ([09](09-bring-up.md), stage F), from
  how the machine was to use.

### How actions behave

- **An action returns as soon as the machine has accepted it,** not when the motion is
  finished. What happens next is seen in the status: `moving`, then `ready`. If it
  fails after being accepted, the status shows the `problem`.
- **`stop` is the exception:** it returns once the machine has stopped.
- **Units going in:** inches, inches a minute, degrees, RPM.
- **A dropped connection is a state, not a crash.** The machine goes `disconnected`,
  keeps trying to reconnect, and comes back by itself. Nothing above the line
  reconnects anything.
- **A dropped connection does not stop the machine.** The board carries on with
  whatever moves it had already been given, and the spindle stays as it was. Software
  cannot reach it; only the E-stop can. The `link_lost` sentence says so, and bring-up
  measures how far it goes. (When the connection comes back, the GPRO half stops a
  machine it finds busy: [04](04-gpro-half.md), "Built: living on the laptop". That
  is its rule, not the contract's: a machine found moving is still reported as it is.)
  - On this machine that is the case where **the agent stops or hangs while the
    cable stays in.** A pulled cable, or a laptop that sleeps and cuts power to its
    USB port, is different: the PicoBOB is powered through that cable, so the
    controller itself dies and motion ends at once, with the position lost
    ([00](00-hardware.md)). The sentence covers both, because from above they
    cannot be told apart.
- **Nothing may be handed to the machine that it would be dangerous to finish
  unattended.** Whatever the board has been given, it will complete even if the
  agent dies. So holding a jog button is a run of short jogs, topped up only while
  the button is held; the most the machine can travel after the agent dies is one
  of them (a policy value, starting at 0.25 inch).
- **How long a problem lasts.** With `alarm` or `disconnected`, as long as that state
  does. In `ready` (a refused command, a move off the table, a program that failed),
  until the next action is accepted. So the screen can show it without having to
  decide when to take it down.

## Running a program

- A **program** is G-code text plus a name and the **dialect** it was written for.
  It also has `faults`: what the checks before a cut found wrong with it. **The
  machine fills these in itself** when it is asked to run the program; a caller
  leaves them out, and anything sent is replaced.
- **The checks before a cut** (agreed 14 December 2026). `run_program` is refused,
  before anything moves, for a program with a fault, and the fault is the reason.
  The checks are GPRO's one list (`src/utils/program_checks.py`), the same list
  the site runs before a job can be downloaded: every line readable, every arc
  closed, a feed and a turning spindle for every cut, speeds and feeds the machine
  can do, and the table check.
- **The table check** is one of them. On a machine that is homed and trusts its
  position, the program's reach is added to where work zero is and held against
  `capabilities.table`: "This cut would go 1.20 inches past the right edge of the
  table". A machine that is not homed cannot judge it (its machine positions are
  measured from wherever it was switched on) and that check is not made.
- `check_program` and `run_program` return at once; `status.program` then carries the
  line reached. The state is `running` until it ends, then `ready` (finished), `alarm`
  or `ready` with a `problem` (a refused line: `program_error` with the line number
  and text). `status.program.outcome` says which: finished, stopped or failed.
- **The line reached is the line the machine is carrying out,** not the last line
  handed to it. A board takes lines in well ahead of the tool (dozens of moves), so
  the two differ, sometimes by a whole operation. Where the machine cannot say which
  line it is on, the status says so (`line_reached` is marked approximate) rather
  than pass off the line sent as the line reached.
- **Finished means the motion has ended,** not that the last line was taken in.
- **However a program ends other than finished, the spindle is off and nothing is
  still moving** by the time the state leaves `running`. A refused line means the
  program's own "spindle off" was never sent, and moves taken in before it are still
  being carried out; the machine stops them and turns the spindle off, as `stop`
  would.
- The contract promises nothing about *how* lines are sent. That is the mapper's
  business.
- **Dialect is the one place the kind of controller shows above the line.** GPRO's
  engine has to write G-code the controller accepts, so the machine names its dialect
  in `capabilities` ("grblhal"), and refuses a program written for another. See
  [07](07-gcode.md).

## Capabilities

Facts about this machine that do not change while it runs. The screen shows only what
they allow (no Home button on a machine that cannot home).

| Capability | For example |
|------------|-------------|
| `can_home`, `homes_one_axis_at_a_time` | X and Z share a switch input |
| `has_probe` | Only if one is wired |
| `has_overrides` | |
| `can_check_program` | |
| `dialect` | `grblhal` |
| `travel` per axis | Inches, when known |
| `table` per axis | The lowest and highest machine position: the edges of the table. For the table check |
| `spindle_range` | Lowest and highest RPM |
| `careful_speed` | The fastest jog allowed before the position is trusted |
| `top_speed` per axis | Inches a minute, for time estimates |
| `held_jog_step` | The longest single jog to ask for while a button is held. It is the policy's value, shown here because the GPRO half needs it and may not read the policy |

## The board passage

Some things belong to this board and no other, and a person still needs to reach them
from the screen. They pass through the contract in one clearly marked place,
`status.board` and four methods, **as text the GPRO half never interprets**:

- **Identity:** `status.board` says what the board calls itself, and whether the
  machine is real, simulated or fake. Nothing else is in the status, so that a
  snapshot sent five times a second stays small.
- **Settings:** `read_settings()` returns a list of entries, each an id, a name, a
  unit, a value, and whether it differs from the saved known-good set.
  `save_settings()` saves the current set as known-good. Both allowed in `ready` or
  `alarm`.
- **Console:** `send_raw(line)` returns the lines of text that came back. Allowed in
  `ready` or `alarm`. For a mentor, behind a warning.
- **Log:** `board_log()` returns the recent traffic, as text, for "Copy
  diagnostics". Always allowed.

Rule: the GPRO half may display these and pass them on. It may never branch on what
they say.

## Two implementations

| | Fake machine (`machine/fake.py`) | Mapper (`machine/mapper/`) |
|---|---|---|
| Underneath | Nothing: plain Python, a clock | The CNC half, and through it a real board or the simulator |
| For | Building and testing everything above the line; trying the screen | The real machine |
| Changes after verification | No, unless the contract changes | Yes: this is where the fixes go |

**The fake machine must be able to be bad.** It can be put into every state and every
problem on demand: E-stop pressed, a limit hit mid-move, the link lost mid-program, a
program refused at line N, a machine that cannot home. If the fake only ever behaves,
the screen is only ever built for a machine that behaves. It has a small control
surface (the **rig**: press an input, drop the link, fail the next action) used by
tests and by a developer trying the screen.

The simulator has the same rig, so the contract tests can make the same things happen
to both.

## The contract tests

`tests/machine/contract/`. Each is a short story: start in a situation, do actions and
rig events, check the status. They check states, flags, problems and which actions are
allowed. They do not check exact positions mid-move or exact timings.

Every story runs twice: against the fake machine, and against the mapper on the
simulator. Examples:

- Not homed, with the strict policy: a 2 inch jog is refused with a reason; a 0.5
  inch jog moves and ends `ready`. With the starting policy: both move, neither
  faster than the careful speed.
- E-stop pressed while jogging: `alarm`, problem `estop`, position not trusted, unlock
  refused until released.
- Link dropped while running a program: `disconnected`, problem `link_lost`; link
  back: not `running`, position not trusted.
- A program with a bad line 3: `program_error` naming line 3, outcome failed, the
  spindle off and nothing moving. (Lines 1 and 2 may or may not have been carried
  out: the machine takes line 3 in, and refuses it, while it is still on an earlier
  one.)
- Homing: the status goes quiet, stays `moving`, and is not `disconnected`; pause is
  refused with a reason; stop works.
- Pause while jogging is refused with a reason; `jog_cancel` ends it `ready`.
- Zero set on X only: `run_program` is refused, naming the axes still to set.
- Stop while running: ends `ready` or `alarm`, spindle off, and says whether the
  position is still trusted.

**What they prove:** that the GPRO half, built against the fake, will see the same
machine when the mapper is underneath. **What they cannot prove:** that the simulator
behaves like the real board. That is what bring-up ([09](09-bring-up.md)) is for, and
why its fixes are made to the simulator as well as the mapper.

## What is not in the contract

- Anything about GPRO: parts, jobs, operations, ops, HTTP, the machine key.
- How the board is spoken to.
- Tool changes, probing routines, resuming a program part way. Not in scope; each
  would be an addition. (One has been made: probing Z, with going to a place and
  setting zero at one. See "Zero at a known place", at the end.)

## Agreed, and still open

Agreed 13 December 2026:

- The six states and the problem kinds, as a starting list. Adding one later is an
  addition, not a break.
- **Actions return when accepted, not when finished;** progress is read from the
  status. `stop` is the exception.
- `homed` and `position_trusted` as two separate flags.
- Judgment calls are policy, with starting values, to be settled in practice at the
  end of bring-up.

### Settled in building unit 01 (14 December 2026)

Small points this page left open, decided while writing the code and written into
the text above. Each is for Brian to confirm or change.

| Point | What the code does |
|-------|--------------------|
| What `status.board` holds | Identity and real/simulated/fake only. Settings and the log are asked for (`read_settings`, `board_log`), not carried in every snapshot |
| How the GPRO half learns the held-jog step | A capability, `held_jog_step`, filled from the policy |
| "Home again after an alarm", when on | `unlock` is refused; `home` clears the alarm |
| A jog asked for too fast | Slowed to what is allowed, not refused |
| `homed` after an alarm | Stays as it was; only `position_trusted` and `work_zero_set` are cleared. After the link comes back, `homed` is false |
| A problem's line | `problem.line` and `problem.line_text`, for `program_error` and a program line that would leave the table |
| `set_override` | 10 to 200 percent |
| Which states allow `pause` | A check can be paused as a run can |

### Provisional, from the review of 14 December 2026

**Proposed, not agreed, and not tested.** Each is written into the text above so
that unit 01 is built on the best reading we have, but none is a ruling. They are
of two kinds, confirmed in two different ways.

**What the board is documented to do.** Taken from grblHAL's source and wiki; no
one has seen this board do it. Bring-up ([09](09-bring-up.md)) confirms or
overturns each, and the capture steps that do so are in
[02](02-cnc-half.md). If the board behaves otherwise, the amendment is dropped or
changed, and that is expected, not a failure of the contract.

| Amendment | Rests on | Confirmed by |
|-----------|----------|--------------|
| `pause` is not allowed while jogging or homing | A hold cancels a jog and is ignored during homing | The hold-during-jog and hold-during-homing steps. **On the firmware on a desk (14 December 2026) a hold during a jog was ignored, not a cancel:** the rule stands either way. Homing could not be tried there |
| The status may go quiet during homing | No status request is answered until homing ends | Status requests sent during homing. Not yet seen anywhere |
| The line reached is the line being carried out, and may be marked approximate; finished means the motion has ended | `ok` means queued, not done | The many-short-moves step, with line numbers on. **Seen on the firmware on a desk:** it took lines in 100 ahead of the tool, and reported the line being carried out for lines sent with a number |

**Design choices.** No test of the board settles these; they are proposals for how
GPRO should treat any machine, to be judged by using it, as the policy values are.
Any of them can be struck or changed by saying so.

| Amendment | Why it was proposed |
|-----------|---------------------|
| `work_zero_set` is per axis | Zeroing X alone should not let a program run |
| A program that does not finish leaves the spindle off and nothing moving | A refused line means the program's own spindle-off is never sent |
| Holding a jog button is a run of short jogs (0.25 inch to start, a policy value) | If the agent dies, the board finishes whatever it was given |
| A board state with no translation is `alarm`, problem `unknown` | Locked and visible is safer than a guess |
| `homed`, `position_trusted` and `work_zero_set` start false when the agent starts | The agent cannot know what happened while it was not running |

At the end of bring-up (stage F) each row is marked confirmed, changed or dropped,
and what survives moves up into "Agreed".

### The checks before a cut, the table check among them (agreed and built, 14 December 2026)

An addition to the contract, made on purpose (rule 7). `CONTRACT_VERSION` is 0.2.

- `run_program` has one more condition: on a machine that is homed and whose
  position is trusted, **the whole program, placed at the current work zero, must
  lie inside the table.** Refused otherwise, with the reason and by how much, before
  anything moves. See "Running a program".
- On a machine that is not homed the condition cannot be judged, and is not applied.
  The command line says how far the program reaches from work zero before every
  run, for a person to check by eye; the screen should do the same
  ([08](08-cut-button.md)).
- **The machine makes the checks itself** (`machine/precut.py`, with GPRO's G-code
  reader and its one list of checks), so they cannot be got wrong, or left out,
  by whoever built the program. The rule stays pure: it is given the faults in
  the `Program`.
- **The same day it grew from the table check alone to every check before a cut**
  (`Program.faults` in place of a reach): a program the board would refuse
  part-way through, such as an arc that does not close, is refused before it
  starts.
- `capabilities.table` is new: a lowest and a highest machine position per axis.
  `travel` (one number) stays as it was. The mapper's `table` is a guess until
  bring-up ([09](09-bring-up.md), "Numbers GPRO is waiting for").
- It strengthens the case for the stricter policy value "a program needs the machine
  homed", to be weighed at the end of bring-up.

### Zero at a known place, going to a place, probing Z (built, 16 December 2026)

An addition made on purpose (rule 7), designed with Brian on 15 December 2026.
`CONTRACT_VERSION` is 0.3. The actions are in the tables above; why they are shaped
as they are is in [11](11-places-and-probe.md), "The contract: three actions".

- Two new problems: `probe_no_touch`, `probe_touching`.
- `status.knows_position` (homed, and the position trusted) and `status.work_zero()`
  (where work zero is, as a machine position; none until it knows) are worked out
  from the status, not new fields in it. Everything that needs either uses these.
- A probe never looks lower than the end of Z travel, however far it is asked to,
  once the machine knows where that is.
- "Tool changes, probing routines" stay out ("What is not in the contract"). A
  change of tool is a person's work at a place the machine was sent to; probing is
  this one action. Saved places, which place is for what, and the record of zeros
  are GPRO's knowledge, above the line.

Still open: the policy values themselves (by design), and whether a probe is wired.

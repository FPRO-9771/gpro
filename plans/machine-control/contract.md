# The Machine Contract

**Status:** The shape was agreed with Brian on 13 December 2026: the six states,
actions that return when accepted, `homed` and `position_trusted` as separate flags,
and judgment calls kept as policy. It becomes `machine/contract.py` in unit
[01](01-contract.md), and this page stays as its description · Part of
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
| `work_zero_set` | Has work zero been set since the position was last lost |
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
| `pause` | Holds a move or a program | `moving` or `running` |
| `resume` | Carries on | `paused` |
| `unlock` | Clears an alarm | `alarm`, and the E-stop not pressed |
| `home` (all axes, or one) | Finds the machine's home | `ready` or `alarm`; E-stop not pressed; the machine can home |
| `jog` (axis, distance, speed) | One move by a distance. (Holding a jog button is a long jog ended by `jog_cancel`) | `ready`, or `moving` while jogging. If the position is not trusted: limited as the policy says (see Policy) |
| `jog_cancel` | Ends a jog now | Always |
| `set_work_zero` (axes) | Here is zero | `ready` |
| `raise_z` | Lifts the tool to the top of its travel | `ready`, homed and position trusted (it needs the machine's own coordinates, so this one is not policy) |
| `spindle_on` (rpm) | Starts the spindle | `ready`; speed within the machine's range |
| `spindle_off` | Stops it | Always, unless disconnected |
| `set_override` (feed or spindle, percent) | Speeds up or slows down a running program | `running` or `paused`; the machine has overrides |
| `check_program` (program) | The machine reads the whole program and moves nothing | `ready`; the machine can check |
| `run_program` (program) | Runs it | `ready`; the program is in this machine's dialect; and what the policy asks for (see Policy) |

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
  whenever `position_trusted` becomes false.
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
  measures how far it goes.
- **How long a problem lasts.** With `alarm` or `disconnected`, as long as that state
  does. In `ready` (a refused command, a move off the table, a program that failed),
  until the next action is accepted. So the screen can show it without having to
  decide when to take it down.

## Running a program

- A **program** is G-code text plus a name and the **dialect** it was written for.
- `check_program` and `run_program` return at once; `status.program` then carries the
  line reached. The state is `running` until it ends, then `ready` (finished), `alarm`
  or `ready` with a `problem` (a refused line: `program_error` with the line number
  and text). `status.program.outcome` says which: finished, stopped or failed.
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
| `spindle_range` | Lowest and highest RPM |
| `careful_speed` | The fastest jog allowed before the position is trusted |
| `top_speed` per axis | Inches a minute, for time estimates |

## The board passage

Some things belong to this board and no other, and a person still needs to reach them
from the screen. They pass through the contract in one clearly marked place,
`status.board` and two actions, **as text the GPRO half never interprets**:

- **Settings:** a list of entries, each an id, a name, a unit, a value, and whether it
  differs from the saved known-good set. Actions: read them; save the current set as
  known-good.
- **Console:** `send_raw(line)` returns the lines of text that came back. Allowed in
  `ready` or `alarm`. For a mentor, behind a warning.
- **Identity and log:** what the board calls itself; the recent traffic, as text, for
  "Copy diagnostics".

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
- A program with a bad line 3: lines 1 and 2 run, then `program_error` naming line 3.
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
  would be an addition.

## Agreed, and still open

Agreed 13 December 2026:

- The six states and the problem kinds, as a starting list. Adding one later is an
  addition, not a break.
- **Actions return when accepted, not when finished;** progress is read from the
  status. `stop` is the exception.
- `homed` and `position_trusted` as two separate flags.
- Judgment calls are policy, with starting values, to be settled in practice at the
  end of bring-up.

Still open: the policy values themselves (by design), and whether a probe is wired.

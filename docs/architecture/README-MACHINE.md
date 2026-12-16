# Machine Control: the Agent

How the code in `machine/` is built. It is the program that runs on the shop laptop
and connects GPRO to the CNC. The plans it is built from are in
`plans/machine-control/`; **[contract.md](../../plans/machine-control/contract.md) is
the description of the contract and must be read first.**

**State of the build:** units 01 to 03 and 07 are done: the contract, the rules,
the fake machine, the contract tests and the command line (01); the CNC half and
the bring-up kit (02); the mapper (03); `compare` (07, whose other half is GPRO's
engine: `README-GCODE.md`, "Dialects"); the GPRO half (04): the local API, and
living on the laptop (see "The GPRO half"). The install line has been run in a
sandbox on a development Mac, not yet on the shop laptop. Everything below the contract is tested against
our simulated board and has been run against grblHAL's own firmware on a desk.
**Nothing here has met the real board.**

## The layers

```
   GPRO half      machine/server/                  knows GPRO; knows nothing of grblHAL
   ═════════════  THE CONTRACT         machine/contract.py, rules.py, fake.py, rig.py
   mapper         machine/mapper/                  translates
   CNC half       machine/grbl/        (unit 02)   knows grblHAL; knows nothing of GPRO
```

| File | What it is | May import |
|------|------------|------------|
| `machine/contract.py` | The contract: `MachineStatus`, the `Machine` interface, `Program`, the errors | pydantic, the standard library |
| `machine/rules.py` | What is allowed, written once: `judge`, `require`, `availability`, `Policy` | the contract |
| `machine/rig.py` | The control surface for making a pretend machine misbehave | the standard library |
| `machine/fake.py` | The fake machine: the contract in plain Python | the contract, the rules, the rig, `src/utils/units.py` |
| `machine/cli.py` | The command line. It is handed a `Machine` | the contract, the rig, `machine/compare.py` |
| `machine/precut.py` | The checks before a cut, as the agent makes them: GPRO's one list (`src/utils/program_checks.py`), run with what this machine knows. Also what `run` says first | the contract, GPRO's G-code reader and checks |
| `machine/compare.py` | A recorded run held against its program: see "Comparing a run with its program" | GPRO's G-code reader (`src/utils/gcode_reader.py`). No machine of any kind |
| `machine/choose.py` | Chooses the machine: fake, simulated or real. The one place that may know every kind | anything in `machine/` |
| `machine/__main__.py`, `machine/server/__main__.py` | The two start-up files: the command line and the local API. Each takes its machine from `choose.py` | `machine/choose.py` |
| `machine/report.py` | The status report: all that passes from the agent to the site | the contract |
| `machine/server/` | The GPRO half: the local API. See "The GPRO half" | the contract, the report, `opcore/` |
| `opcore/` (beside `machine/`) | What an op is, shared with the site (`README-OPS.md`) | pydantic, the standard library |
| `machine/mapper/` | The contract for a grblHAL board: see "The mapper" | the contract, the rules, the rig, `machine/grbl/`, `src/utils/units.py` |
| `machine/grbl/` | The port and grblHAL's text protocol: see "The CNC half" | the rig, `src/utils/units.py`. Not the contract |

`tests/machine/test_layers.py` reads every file's imports and fails if a layer
reaches across: nothing above the line imports `machine.mapper` or `machine.grbl`,
`machine/` imports nothing from `web/`, `web/` imports only `machine.contract` and
`machine.report`, the CNC half does not import the contract, and the mapper
imports nothing of the agent but the contract, the rules, the rig, `machine/precut.py`
and the CNC half. The GPRO half imports the contract, the report and the op core and
nothing else; only `choose.py` imports both sides of the line.

## The contract (`machine/contract.py`)

- **`MachineStatus`** is one frozen snapshot: state (one of six), activity, problem,
  positions, the flags (`homed`, `position_trusted`, `work_zero_set` per axis),
  inputs, spindle, program progress, `actions`, capabilities, the board passage.
- **`Machine`** is the interface: `status()`, `subscribe(listener)` (which returns the
  function that ends it), and one method per action. An action returns once
  accepted; what happens next is read from the status. `stop` returns once stopped.
- **`status.actions`** has an entry for every member of `Action`: allowed, or the
  reason not. The screen shows this and decides nothing itself.
- **Requests** (`JogRequest`, `HomeRequest`, `Program`...) are what an action is
  given, as models with every field described. Unit 04's ops use them as their
  inputs.
- **Errors:** `RefusedError` (a rule said no; `.reason` is the same text as in
  `status.actions`), and `NotConnectedError`, which is a `RefusedError`.
- **`CONTRACT_VERSION`** grows when the contract grows. It is 0.3: 0.3 added
  `set_work_zero_at`, `go_to` and `probe_z_zero`, and 0.2: the table check
  the checks before a cut
  added `Program.faults` and `Capabilities.table`.
- No grblHAL words anywhere in it.

## The rules (`machine/rules.py`)

`judge(status, action, request=None, policy=Policy())` returns `None` or the reason.
It is pure, and written in the contract's states only.

- Without a request it answers for the action in general (this fills
  `status.actions`); with one, for that request too (an unknown axis, a speed out of
  range, the wrong dialect).
- Every implementation calls `require(...)` before acting and `availability(...)`
  when it builds a status. So two implementations cannot disagree on what is allowed.
- **The checks before a cut** are the last condition on `run_program`. Each
  implementation calls `precut.checked(program, status)` before it asks the
  rules: that reads the program and runs GPRO's one list of checks
  (`README-GCODE.md`, "Checks Before a Cut"), the same list the site runs before
  a download, with the numbers this machine knows, and puts what it finds in
  `Program.faults`. The rule refuses a program with a fault; the first fault is
  the reason. So the checks are made by the machine, and a caller cannot get them
  wrong or leave them out.
  - **The table check is one of them.** It is made only on a machine that is homed
    and trusts its position: `limits_of` gives the edges of the table and where
    work zero is only then.
  - `check_program` is not held to them: it asks the board itself to read the
    program.
- `jog_speed(...)` is the speed a jog is actually made at: a jog that asks for too
  much is slowed, not refused.
- **`Policy`** holds the judgment calls, with the starting values from contract.md.
  `STRICT` is the stricter column. Changing a value is not a contract change.
  With "home again after an alarm", `unlock` is refused and `home` (which is allowed
  in an alarm) is the way out.

## The fake machine (`machine/fake.py`)

A `Machine` with nothing underneath but a clock. Everything above the line is built
and tested against it.

- **Clocks.** `ManualClock` moves only when the rig's `advance(seconds)` is called:
  tests are exact and take no time. `RealClock(speed)` follows the wall clock;
  `start()` runs a thread that keeps listeners told.
- **It can be bad,** through the rig, which it implements: press and release inputs,
  drop and restore the link, make the next action fail, make a program fail at a
  line. `Situation` chooses what it starts as (cannot home, has a probe, homed,
  work zero set, already moving).
- **It is awkward as a board is documented to be:** silent while homing; program
  lines taken in ahead of the tool (`LINES_AHEAD`), so a bad line is refused while an
  earlier one is being carried out; a failed program stops what was queued and turns
  the spindle off.
- **It has limit switches a little past each end of travel.** Not homed, nothing
  guards the edge of the table, and a long jog runs onto a switch and alarms. Homed
  and trusted, a move past the edge is refused (`off_table`).
- **It reads enough G-code to move as a program says:** `G0`-`G3` (arcs by `I` and
  `J`; an arc with no axis word is a full circle), `G4 P` in seconds, `G20`/`G21`, `G90`/`G91`, `G53`, `F`, `S`, `M3`/`M5`,
  `M2`/`M30`. Words it does not know are passed over. It is a stand-in for a
  controller, not a check of the program: that is unit 07's reader.
- Its travel, speeds and settings are made-up numbers of about the right size.

## The contract tests (`tests/machine/contract/`)

Stories: a situation, actions and rig events, then checks on the status. A story may
use only the `Machine` interface and the rig.

- The machine is a fixture (`conftest.py`): `bench`, `homed`, `zeroed`, or
  `make_bench(situation, policy)`. A `Bench` has `.machine`, `.rig`, and
  `until(...)`, `settle()` and `after(seconds)` to let time pass.
- `BENCHES` has two entries, so **every story runs twice:** on the fake, and on the
  mapper over the simulated board (`SimulatedMachine`). A story that passes on the
  fake and fails on the mapper is a mapper bug or a simulator bug, and is fixed
  below the line.
- The fake runs on a clock that only the rig moves. The simulated board runs on
  real time and threads, 20 times faster than life, and its rig waits until the
  mapper has heard of each event; so a story reads the status straight after an
  event on either.
- `test_actions.py` covers each row of the actions table; `test_problems.py` each
  state and problem kind; `test_programs.py` a program to each way it can end.

Also: `tests/machine/test_rules.py` (the table and each policy value, on statuses
made by hand), `test_fake.py` (what only the fake does), `test_cli.py`.

## The command line

```bash
python -m machine --fake status [--watch]
python -m machine --fake jog x 0.5 [--at 60]
python -m machine --fake home [axis] | unlock | stop | pause | resume | raise
python -m machine --fake zero x y z
python -m machine --fake spindle 12000 | spindle off
python -m machine --fake check job.nc
python -m machine --fake run job.nc [--air] [--out file]
python -m machine --fake settings [--save] | raw '<line>' | log
python -m machine --fake shell
python -m machine compare job.run.jsonl job.nc [--svg file] [--tolerance 0.002]
```

`--fake` is the fake machine. `--sim` is the mapper on our simulated board. With
neither, it is the real board, found on USB; `--port` names it instead
(`--port tcp://localhost:23230` is grblHAL's own simulator). The real machine
writes everything said either way to `traffic-<time>.log`.

- Each command does one action and follows the status until the machine is still.
  Ctrl-C while following stops the machine.
- **`shell`** takes the same commands one after another on one machine. It is needed
  for anything with more than one step: the flags a program needs (`work_zero_set`)
  start false in every new process. With a pretend machine the shell also has the
  rig: `press e-stop`, `release e-stop`, `drop`, `restore`, `fail home`,
  `fail-line 5`, `puck -1.5` (the probe's puck, its top at that machine Z).
- `--speed 10` runs a pretend machine ten times faster.
- `run` first says how far the program reaches from work zero and about how long
  it takes. `run --air` then asks: no tool, work zero well above the table.
- **`run` writes a run file** (`<program>.run.jsonl`): the first line describes the
  run (with `speed`, for a pretend machine run faster than life) and holds a whole
  status; each line after is `{"t": seconds, "status": {...}}` for every status
  the machine reported. `compare` reads it.
- **`compare` needs no machine:** it reads a run file and the program.
- Which machine is built is decided in `machine/__main__.py`; `cli.py` is handed a
  `Machine` and knows no kind of it.

## Comparing a run with its program (`machine/compare.py`)

```bash
python -m machine --sim shell          # zero x y z, then: run job.nc
python -m machine compare job.run.jsonl job.nc
```

The program is read with GPRO's G-code reader (`README-GCODE.md`, "Reading G-Code
Back") from where the machine stood, which gives the path expected. Each status in
the run file is then found on that path, going forwards only.

| Check | A fault when |
|-------|--------------|
| On the path | A recorded position is more than the tolerance (0.002 inch) from the path, in X, Y and Z together. So a pass at the wrong depth is off the path |
| In order, none passed over | A stretch between two statuses took less time than its feeds and waits allow. A lap that was skipped, or a wait cut short, shows here |
| Depth | The tool went deeper than the program ever does |
| Feeds | A feed reported inside a cutting move is above the feed programmed (times the override). Not judged where the path comes straight back over the same place |
| The end | It did not finish, ended somewhere else, left the spindle on, or reported a problem on the way |
| The program | The reader found an issue in it (a code not accepted, an arc that does not close) |

- It exits 0 only with no faults, prints notes (how many statuses, the longest
  stretch between two, the highest feed seen for each feed programmed, the deepest
  Z), and **draws both as an SVG:** the program in grey, what was recorded in blue,
  anything off the path in red; and below, depth along the path.
- **Position alone places a status,** going forwards only. The line the machine
  reports is not used: on grblHAL's firmware it runs a little ahead of the tool.
- **A path passes one place more than once** (a hole is left by the line it was
  drilled on; a path is traced there and back). Just after the turn, which of the
  two moves the tool is on cannot be told from where it is, so the feed is not
  judged there.
- **What it cannot see.** Positions arrive a few times a second. "On the path" is
  the strong check. What the tool did between two statuses is known only by how
  long it took; the notes give the longest such stretch. A run slowed by a feed
  override is not judged on time.
- A pretend machine run faster than life is judged more loosely on time (the
  recording computer's own delays are multiplied by the speed).
- Tested on made-up runs with one thing wrong each, and on real runs from the fake
  machine and the simulated board (`tests/machine/test_compare.py`). All twenty
  proving programs were run on both and on grblHAL's own firmware
  (`plans/machine-control/07-gcode.md`, "Built: what it found").

## The CNC half (`machine/grbl/`)

Everything that speaks grblHAL, and nothing else. It does not know the contract
exists (a test keeps it so).

| File | Owns |
|------|------|
| `transport.py` | Bytes in and out. `SerialTransport` (USB, found by its USB identity), `TcpTransport` (`tcp://host:port`, for grblHAL's own simulator), and `sim.SimTransport` |
| `protocol.py` | Lines parsed into records (`Ok`, `Error`, `Alarm`, `Welcome`, `Setting`, `Feedback`, `StatusReport`); command builders; the real-time bytes. Pure. **A line it has no rule for becomes `Unknown`; a status field it does not know is kept as text in `extra`.** It never raises on what the board sends |
| `link.py` | The reader thread; `send` (one line, wait for its `ok` or `error`; with `timeout=None` for as long as it takes, and an `allowed` check made at the last moment with the port held); `abandon` (give up on the line that is waiting); `write` (no waiting); `realtime` bytes that skip the queue; an optional status poll; the traffic log; `on_traffic` for anything that wants to hear every line |
| `sim.py` | `SimulatedGrbl`, our pretend board, and `SimRig`, which gives it the same rig as the fake machine |
| `capture.py` | The capture steps, the capture file, replay |
| `errors.py` | Port, link and board errors. The mapper will turn these into the contract's |
| `__main__.py` | The kit's commands |

### The bring-up kit

```bash
python -m machine.grbl ports
python -m machine.grbl console  [--sim | --port <device or tcp://host:port>]
python -m machine.grbl capture  [--sim | --port ...] [--file f.json] [--only STEP...] [--yes]
python -m machine.grbl capture --list [--file f.json]
python -m machine.grbl replay <capture> [--step NAME] [--unknown]
```

- **`console`** is a raw terminal: what is typed is sent, each reply is shown beside
  how the parser read it, and everything goes to a traffic log. `/status`, `/hold`,
  `/resume`, `/reset`, `/stop`, `/jogcancel` send the real-time bytes; `/note` writes
  a remark in the log.
- **`capture`** runs the steps in `capture.STEPS` in order and records, per step,
  every line both ways with its time. A step is a short script of plain actions
  (`line`, `write`, `rt`, `poll`, `idle`, `stream`, `press`, `release`, `reopen`,
  `by_hand`). It can be stopped and carried on another day.
  - Steps that move anything come last, each asks first, and none is offered until
    the E-stop check is confirmed in the file.
  - With `--sim` the rig presses the switches; with a real board the person is
    asked to. `--yes` (pretend boards only) asks nothing and skips what needs a
    person.
- **`replay`** shows what the parser makes of a capture, with no board. It fails if
  any line was not understood.

### Two pretend boards

| | Ours (`sim.py`, `--sim`) | grblHAL's own (`scripts/grblhal_sim.sh`) |
|---|---|---|
| What it is | Python, written by us | The real firmware core, compiled for this computer |
| Reached by | `python -m machine --sim`, `python -m machine.grbl ... --sim` | `--port tcp://localhost:23230` on either |
| Good for | Tests: fast, has switches and an E-stop (the rig), can be made to fail | Finding out what grblHAL really does |
| Cannot | Be trusted where it is marked GUESS: switches, the E-stop, homing | Have its switches or E-stop driven; home |

`scripts/grblhal_sim.sh build` builds it into `.grblhal-sim/` (not committed);
`scripts/grblhal_sim.sh run` puts it on `tcp://localhost:23230`.

### How a capture becomes a test

1. Capture against the board (or grblHAL's simulator) and put the file in
   `tests/machine/captures/`.
2. `tests/machine/grbl/test_capture.py` replays every file there and fails on any
   line the parser does not know.
3. Fix the parser. Then make `sim.py` do what the capture shows, with a test in
   `tests/machine/grbl/test_sim.py`, and take the word GUESS off that part.

`tests/machine/captures/grblhal-simulator.json` is the first: the whole capture run
against grblHAL's firmware on 14 December 2026. What it showed is listed in
`plans/machine-control/02-cnc-half.md`, "Found on the firmware on a desk".

## The mapper (`machine/mapper/`)

A `Machine` for a grblHAL board. From above it is the same machine as the fake.
The tables it implements are in `plans/machine-control/03-mapper.md`.

| File | Owns |
|------|------|
| `profile.py` | **This machine's facts, as data** (`OMIO_PICOBOB`): which pin letter is which named input, which alarm and error numbers are which kind of problem and whether the position survives, the rotary axes, the order to home in, the careful speed, the spindle's range. First guesses |
| `status.py` | `StatusFolder`: translating up. Records from the CNC half go in (`hear`), the mapper notes what it did (`zero_set`, `homing_started`, `program_started`...), `status()` gives the `MachineStatus`. Pure: no port, no threads |
| `machine.py` | `GrblMachine`: translating down. Asks the rules, sends, owns the threads, connects and reconnects |
| `run.py` | Sending a program: `ProgramRun`, lines numbered with `N`, the override steps |
| `board.py` | The board passage: identity, settings with names and units, the known-good set (`machine/known_good_settings.json`), the recent traffic; and the facts read from the board's settings (travel, top speeds, whether homing is on) |
| `simulated.py` | `SimulatedMachine`: the mapper on our simulated board, with the rig. For the contract tests and `--sim` |
| `__main__.py` | `python -m machine.mapper replay <capture>` |

### Translating up

- **States.** `Idle` is ready; `Jog`, `Home` and `Run` are moving; `Hold:0` is
  paused and `Hold:1` (still slowing) is not yet; `Alarm` is alarm. With a program
  of ours under way the state is running whatever the board says, short of a hold
  or an alarm: **a dwell reports `Idle`.** A state with no translation (`Door`,
  `Sleep`, `Check` with no program of ours) is alarm, problem `unknown`, with the
  raw text.
- **Homing.** The board answers nothing while it homes. The status says homing
  because the mapper knows it asked, not because the board says so.
- **Problems.** An alarm's problem comes from the profile's table for its number;
  a number not in the table is `unknown` with the board's own words. An `error:N`
  to one of our commands is `refused`, or `off_table` for a jog past travel.
- **The flags are the mapper's memory, not the board's.** `position_trusted` and
  every `work_zero_set` are cleared by an alarm whose table entry says the
  position is lost, by any restart of the board while it was moving (alarm or
  not), and by a lost link. The board's own "homed" (`H:1`) is believed for
  `homed`, and for trust only on connecting.
- **Units.** Millimetres become inches unless the board reports inches (`$13`);
  a rotary axis stays in degrees.
- **The line reached** is the board's `Ln:`, never the line sent. A number left
  showing from the program before is not believed. If the board names no line,
  the line taken in is given, marked approximate.

### Translating down

| Action | Sends |
|--------|-------|
| `stop` | The stop byte (`0x19`); during a homing, a reset. Then waits until the board is still; resets it if it is not within 3 seconds; clears a refused line; leaves check mode; sends `M5` if the spindle still shows on |
| `pause`, `resume` | A feed hold, only if the board says `Run`; cycle start, only if it says `Hold`. A pause also holds back the program's next line, which is the whole of a pause during a check or a dwell |
| `unlock` | `$X`; if refused, a reset and `$X` again. For a state with no translation, a reset |
| `home` | `$HZ`, `$HX`, `$HY` in turn (the profile's order), each waiting for its `ok`, which comes when that axis is done |
| `jog`, `jog_cancel` | `$J=G91 G21 ...` in millimetres (degrees for a rotary axis) at the speed the rules allow; the jog cancel byte |
| `set_work_zero` | `G10 L20 P0 X0 ...` |
| `set_work_zero_at` | `G21 G10 L2 P0 X...`: zero is at that machine position |
| `go_to` | The `raise_z` line, then `G21 G90 G53 G0 X.. Y..`. A **sequence**: see below |
| `probe_z_zero` | `G38.3` down, up a little, `G38.3` again slowly, `G10 L2 P0 Z`, up clear. A sequence |
| `raise_z` | `G21 G90 G53 G0 Z-<pull-off>`: the top of Z is taken to be the homing pull-off below the switch. A guess |
| `spindle_on`, `spindle_off` | `M3 S...`; `M5`. In an alarm nothing is sent. **While anything is moving, `spindle_off` is `stop`:** the board cannot turn the spindle off mid-move |
| `set_override` | Steps of ten and one from the present value: the board has no "set to" |
| `check_program`, `run_program` | See below |

- **Every action asks `machine/rules.py` first** (`_accept`). If the board then
  refuses what the rules allowed, nothing is raised: it is a `problem` in the
  status, gone at the next accepted action.
- **A sequence** (`_begin_sequence`) is a plain move that takes more than one line.
  It runs on a job's thread, as homing does: the status stays `moving` between its
  lines, though the board says `Idle` there; a pause holds the next line back; and
  once `stop` has been called no further line can be sent.
- **After a G-code line is refused, an empty line is sent** (`_clear_error`), or
  the board would refuse every line after it.
- **After each action the board is asked for its status and the answer waited
  for** (`refresh`), so the status read straight after an action is true.

### Sending a program (`run.py`)

On a thread of its own: one line, wait for its `ok`, the next.

- Each line goes as `N<its line number> <text>`, any `N` of its own replaced;
  blank lines and `%` are not sent.
- The wait for an `ok` has no time limit: the board holds it back while its 100
  moves are full, during a dwell, and while held. `stop` ends the wait
  (`Link.abandon`), and from the moment `stop` is called no further line can be
  sent (`allowed`).
- **Finished** is every line answered, then two status reports in a row saying
  `Idle`.
- **A refused line:** nothing more is sent; the machine is brought to rest as
  `stop` would; then `program_error` with the line. The state stays running until
  that is done.
- **An alarm or a lost link** ends the program at once as failed, in the folder,
  whether or not a line was waiting.
- **A check** turns check mode on (`$C`), sends the lines, and turns it off, which
  restarts the board. The work offset is compared before and after; if it moved,
  the zero flags are cleared and the status says so.

### Threads

| Thread | Does |
|--------|------|
| The link's reader | Calls `_on_record` for each line from the board |
| The keeper | Finds the board, finds it again when lost, and reads its facts (`$I`, `$$`, `$ES`, `$EA`, `$EE`) once it is still |
| A job | A homing or a program: its replies come only when motion ends |
| The caller's | Actions |

- `_lock` guards what is known and is never held while waiting for the board (the
  reader needs it to deliver the reply). `_doing` lets one action talk to the board
  at a time. Stop, pause and the other real-time bytes wait for neither.
- **Listeners are called on whichever thread changed the status, often the
  reader. A listener must return quickly and must not call an action.** The GPRO
  half's listener should only put the status in a queue.

### Replay

```bash
python -m machine.mapper replay <capture> [--step NAME]
```

The contract's status through a capture, with no board: each line from the board
that changed the state, the problem, the inputs or the position. A capture holds
none of our actions, so the flags that actions set stay as they start.
`tests/machine/mapper/test_replay.py` replays every file in
`tests/machine/captures/`.

### Where a bring-up fix goes

| Found at the machine | Fix |
|----------------------|-----|
| An alarm or error number means something else, or is new | `profile.py`: the `alarms` or `errors` table |
| A pin letter is a different input; a probe is wired | `profile.py`: `inputs`, `has_probe` |
| The homing order, the careful speed, the spindle's range | `profile.py` |
| The board says a state differently (a new substate, a new state) | `status.py`: `StatusFolder.state`, with a row in `tests/machine/mapper/test_status.py` |
| An action needs different commands (unlock after an E-stop, the top of Z) | `machine.py`, with a test in `tests/machine/mapper/test_machine.py` |
| How a program must be sent | `run.py` |
| A line the parser did not know | `machine/grbl/protocol.py` |

And in every case: make `machine/grbl/sim.py` do what the board did, and take the
word GUESS off that part.

## The GPRO half (`machine/server/`)

The part of the agent that faces GPRO: the local API that a page of the site, open in
the shop laptop's browser, calls. It is handed one `Machine` when it starts and never
learns what is behind it. It serves no pages.

```bash
python -m machine.server --fake --site http://localhost:5000   # for a local copy of the site
python -m machine.server --sim                                 # the mapper on our simulated board
python -m machine.server                                       # the real board; starts with it off, too
```

`--listen` changes the port and `--config` the folder its settings are kept in, for
that run.

| File | What it is |
|------|------------|
| `agent.py` | `Agent`: one machine, who this agent is, who is driving. Everything else hangs off it |
| `ops.py` | The ops: `build_registry(agent)` |
| `drive.py` | `Control` (one driver at a time) and `JogHold` (a held jog button) |
| `events.py` | `Hub` and `Mailbox`: each new status, handed to every open stream |
| `api.py` | `LocalApi`: the HTTP server, and who may call it |
| `sender.py` | `ReportSender`: status reports to the site |
| `outbox.py` | `Outbox`: records the site has not been told, kept in `outbox.json` until it has; `may_report`. Cuts will use it too |
| `zeros.py` | `ZeroRecorder`: every way of setting zero ends in it. Keeps the newest in `work_zero.json` |
| `settings.py` | `AgentSettings`: what an install remembers (id, name, site, machine key, port) |
| `awake.py` | `KeepAwake`: the laptop kept awake while a program runs or is paused |
| `updates.py` | `UpdateCheck`: asks the site which agent version it has |
| `diagnostics.py` | `RecentLog`: the last 400 log lines, for "Copy diagnostics" |
| `service.py` | `setup`, `stop`, `start`, `status`: the agent as something the laptop keeps running |
| `platform/` | Everything that differs by operating system, and the install scripts. Only macOS so far |

`machine/package.py` (beside `machine/server/`, and imported by the site) builds the
agent package: see "Living on the laptop".

### The API

| | |
|---|---|
| `POST /machine/api/ops/<name>` | Run one op. The same envelopes as the site's `/api/ops/<name>` |
| `GET /machine/api/status` | The `MachineStatus`, once |
| `GET /machine/api/events` | Server-Sent Events: `status` (a `MachineStatus`) and `agent` (who this is, who drives) now, then each time either changes. Only the CNC screen opens it |

The server is the standard library's `ThreadingHTTPServer`, so the agent's install
needs only `pydantic` and `pyserial`. A stream gets the newest status and never a
backlog: a slow page misses the ones in between and holds nothing up.

### The ops

**One op for every action in the contract, and nothing more.** An action's op is
`machine_` and the action (`machine_jog`, `machine_run_program`). Its input is the
contract's own model and its output is the `MachineStatus` once the action has been
accepted; what happens next is in the stream. They are declared with the same `op()`
as the site's (`opcore/`, `README-OPS.md`), in a registry of the agent's own, and
their kind is `OpKind.MACHINE`.

| The machine says | The op answers |
|------------------|----------------|
| `RefusedError` | `refused`, 409, with the reason (the one already in `status.actions`) and the action |
| `NotConnectedError` | `not_connected`, 409 |
| Another tab is driving | `conflict`, 409 |

Six ops are about the page and not the machine: `get_agent_info`, `get_status_report`
(the report the site is sent, for a page on this laptop to show live), `get_diagnostics`,
`take_control`, `release_control` and `hold_jog`. `get_diagnostics` is "Copy
diagnostics": who the agent is, the `MachineStatus`, the agent's recent log and the
board's recent traffic. Never the machine key.

**The API only grows.** The site changes on every deploy and the agent only when a
person updates it, so an op or a field may be added and never changed or removed.
`get_agent_info` gives the agent's version and the contract's.

### Who may call it

- It listens on 127.0.0.1 only.
- **The `Origin` of every request must be the site** (`AgentSettings.site`), so no
  other website open on the laptop can drive the machine; and **the `Host` must be
  this computer** (`localhost` or `127.0.0.1`, with the port), so no other name made
  to point here can either. Anything else is refused with no cross-origin answer.
  There are no exceptions: a command line that wants to ask the agent something sends
  the `Origin` itself.
- A request that changes anything is a `POST` with `Content-Type: application/json`.
  That is what makes the browser ask first (the advance check, answered for the one
  origin only); a form post, which a browser sends without asking, is not taken.

### One driver, and a held jog

- **One driver at a time.** A page names its tab with the `X-GPRO-Client` header. The
  first tab to act holds control; another is refused until it calls `take_control`.
  What can only make the machine stop is open to every tab: `machine_stop`,
  `machine_pause`, `machine_jog_cancel` (and reading the settings).
- **Holding a jog button** is `hold_jog`, called again several times a second for as
  long as the button is held, and `machine_jog_cancel` on letting go. `JogHold` keeps
  the machine one short jog ahead (the contract's `held_jog_step`; a rotary axis is
  kept ahead by time) and cancels when no call has come for 250 ms. The heartbeat
  covers the page dying; the short jogs cover the agent dying. At the edge of the
  table, or on an alarm, it stops asking until the button is let go.

### Status reports

`machine/report.py` is the `StatusReport`: the contract's state, activity and problem,
who the agent is, and the job and its progress. `ReportSender` posts it to the site's
`report_machine_status` op with the machine key (`X-Machine-Key`): every 30 seconds,
every 2.5 while a program runs or is paused, and at once when what the machine is
doing changes. A report that cannot be sent is dropped. A fake or simulated machine
reports only to a copy of the site on this computer. The site's side is
`web/ops/machine.py` (`README-OPS.md`, "The machine on the site").

### The record of work zero

- The funnel in `ops.py` calls the recorder after `machine_set_work_zero`,
  `machine_set_work_zero_at` (with `came_from`, words for a person) and, when it has
  ended, `machine_probe_z_zero`.
- **A record is read back from the machine,** not built from what was asked: where
  zero now is for each axis that has one (`zeros_set` in `machine/report.py`). An axis
  that was not touched is carried along, with where it came from.
- **None is made while the machine does not know where it is,** by a refused action,
  or by a probe that touched nothing or was stopped before it set Z.
- The status report carries `work_zero` (now) and `last_zero` (the newest record,
  whether or not the machine still has it: what to offer after an E-stop and a home).
- **The outbox** sends in order on the report sender's thread, and tries again after 30
  seconds. The site being away, or refusing the key, keeps a record; an op the site does
  not have yet is passed over for now; a record the site will never take (400, 409, 422)
  is dropped and logged. Each is for the site it was made for, so what a pretend machine
  did at a local copy of the site never reaches the live one.

### Living on the laptop

**One pasted line installs, repairs and updates it:**
`curl -fsSL https://cnc.fpro.team/agent/install.sh | sh`. No admin password;
everything goes in the user's own folders. `uninstall.sh` removes it all.

| On the laptop (macOS) | |
|---|---|
| `~/Library/Application Support/GPRO Machine Agent/agent.json` | Its settings, the machine key included; readable by that user only |
| `…/versions/<version>/` | One unpacked package with its own Python environment (`.venv`). The newest and the one before it are kept |
| `…/current` | A link to the version that runs |
| `…/uv/`, `…/python/` | `uv` and the Python it fetched (3.12), off the user's `PATH` |
| `~/Library/LaunchAgents/team.fpro.gpro-machine-agent.plist` | Starts it at login and again if it dies |
| `~/Library/Logs/GPRO Machine Agent/` | `agent.log` (kept to five files of 2 MB), `traffic.log`, `launchd.log` |

**The package** (`machine/package.py`) is all of `machine/` and `opcore/`, and from
the rest of the repository only the modules those import, found by reading the
imports: today five files of `src/`. Their packages get empty `__init__.py` files,
because GPRO's own load the whole engine. **Its version is a hash of every file in
it,** written into the package as `machine/server/VERSION`, so it changes only when
what is installed would change. A checkout has no such file and its version is `dev`.
What the agent needs installed is `machine/requirements.txt` (`pydantic`, `pyserial`).

**The site publishes it** (`web/routes/agent.py`, no login: `curl` has no session):
`/agent/install.sh`, `/agent/uninstall.sh`, `/agent/gpro-machine-agent.tar.gz` and
`/agent/version`. The package is built from the site's own files the first time it
is asked for. The script is served with the site's address filled in, so a local
copy of the site installs an agent that answers to that copy.

**What the install script does** (`platform/install.sh`): refuses while a program is
running; asks for the machine key at the terminal (never from standard input, which
is the script); downloads and unpacks the package; installs `uv`, Python and the
requirements; points `current` at the new version; calls `python -m machine.server
setup`; and waits for the local API to answer. If it does not answer, `current`
goes back to the version before and that one is started again.

| Command | |
|---|---|
| `python -m machine.server status` | Is it running, and what is the machine doing. Ends with 0 (running), 3 (not running) or 4 (a program is running: the scripts read this) |
| `python -m machine.server stop` | Stop the installed agent, to free the USB port for the command line. Refused while a program runs |
| `python -m machine.server start` | Run it again |
| `python -m machine.server setup` | Save the settings and have the system keep the agent running. The install script calls it |

They work from a checkout as well as from the installed copy: both ask the system
about the same installed agent.

- **Updates are by hand.** `UpdateCheck` asks `/agent/version` at start and every
  hour. `get_agent_info` (and the `agent` event) carry `latest_version` and
  `update_available`; the screen says so and a person runs the install line again.
- **Awake.** `KeepAwake` holds the platform's `keep_awake` from the start of a
  program to its end, a pause included. It cannot stop a closed lid sleeping a Mac.
- **The machine does nothing the agent did not ask for** (`agent.py`). At two
  moments it would otherwise be left working with nobody behind it, and at both the
  agent calls the contract's `stop` (brought to rest, spindle off) if the machine is
  moving, running, paused or has its spindle on:
  - **Ending** (a logout, a shutdown, Ctrl-C): `Agent.bring_to_rest`, before
    everything is closed, the machine last. The LaunchAgent gives it 30 seconds.
  - **Found busy:** the first status after the agent starts, and the first after a
    lost connection comes back. An agent that died in a cut is started again within
    seconds and finds the board still cutting from the moves it holds; nothing can
    carry that program on, so it is stopped.

  This is the GPRO half's rule, made with the contract alone. **The mapper and the
  command line do not do it:** at bring-up a board found moving is something to
  look at. What it cannot cover is the time with no agent at all (killed and not
  yet back, a frozen laptop): then the board runs out the moves it holds, and only
  the E-stop reaches it.
- **The platform** (`platform/__init__.py`) is one interface: the two folders, the
  service (install, start, stop, state), `keep_awake` and the install line. Only
  `platform/macos.py` and the two scripts know they are on a Mac, and a test keeps it
  so. `MacOS` takes stand-ins for the system's commands, so its tests run none.

### Tests (`tests/machine/server/`)

On the fake machine, with its clock in the test's hands: every op and every kind of
problem (`test_ops.py`), the driver and the held jog (`test_drive.py`), the API over
real HTTP (`test_api.py`), the report and its sender (`test_report.py`).
`test_joined.py` is **the joining test**: the same API on the mapper on the simulated
board, the first time the two halves met. It passed with no change above the line.
`test_living.py` is living on the laptop: the macOS file against a stand-in for
`launchctl`, awake, updates, diagnostics and the commands. `tests/machine/test_package.py`
builds the package, **unpacks it and imports every module with nothing else of the
repository in reach**, and holds the scripts to the names the code uses.

## Where a change goes

| What changed | Where |
|--------------|-------|
| Something learned at the machine | Below the line: `machine/grbl/`, `machine/mapper/`. The contract tests must still pass |
| How strict a rule is | A `Policy` value in `machine/rules.py` |
| What a page may do, who may call, how a jog button is held | `machine/server/`. Never by working round the contract |
| A new action, field, state or problem kind | A contract change: a decision, not a fix. Change `contract.md`, `contract.py`, `rules.py`, the fake and the contract tests together |

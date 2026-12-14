# Machine Control: the Agent

How the code in `machine/` is built. It is the program that runs on the shop laptop
and connects GPRO to the CNC. The plans it is built from are in
`plans/machine-control/`; **[contract.md](../../plans/machine-control/contract.md) is
the description of the contract and must be read first.**

**State of the build:** unit 01 is done (the contract, the rules, the fake machine,
the contract tests, the command line), and unit 02 (the CNC half and the bring-up
kit), tested against our simulated board and against grblHAL's own firmware running
on a desk. The mapper (unit 03) is next. Nothing here has met the real board.

## The layers

```
   GPRO half      machine/server/      (unit 04)   knows GPRO; knows nothing of grblHAL
   ═════════════  THE CONTRACT         machine/contract.py, rules.py, fake.py, rig.py
   mapper         machine/mapper/      (unit 03)   translates
   CNC half       machine/grbl/        (unit 02)   knows grblHAL; knows nothing of GPRO
```

| File | What it is | May import |
|------|------------|------------|
| `machine/contract.py` | The contract: `MachineStatus`, the `Machine` interface, `Program`, the errors | pydantic, the standard library |
| `machine/rules.py` | What is allowed, written once: `judge`, `require`, `availability`, `Policy` | the contract |
| `machine/rig.py` | The control surface for making a pretend machine misbehave | the standard library |
| `machine/fake.py` | The fake machine: the contract in plain Python | the contract, the rules, the rig, `src/utils/units.py` |
| `machine/cli.py` | The command line. It is handed a `Machine` | the contract, the rig |
| `machine/__main__.py` | Chooses which machine the command line gets. The one place that may know every kind | anything in `machine/` |

`tests/machine/test_layers.py` reads every file's imports and fails if a layer
reaches across: nothing above the line imports `machine.mapper` or `machine.grbl`,
`machine/` imports nothing from `web/`, `web/` imports only `machine.contract` and
`machine.report`, and the CNC half does not import the contract.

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
- **`CONTRACT_VERSION`** grows when the contract grows.
- No grblHAL words anywhere in it.

## The rules (`machine/rules.py`)

`judge(status, action, request=None, policy=Policy())` returns `None` or the reason.
It is pure, and written in the contract's states only.

- Without a request it answers for the action in general (this fills
  `status.actions`); with one, for that request too (an unknown axis, a speed out of
  range, the wrong dialect).
- Every implementation calls `require(...)` before acting and `availability(...)`
  when it builds a status. So two implementations cannot disagree on what is allowed.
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
  `J`), `G4 P` in seconds, `G20`/`G21`, `G90`/`G91`, `G53`, `F`, `S`, `M3`/`M5`,
  `M2`/`M30`. Words it does not know are passed over. It is a stand-in for a
  controller, not a check of the program: that is unit 07's reader.
- Its travel, speeds and settings are made-up numbers of about the right size.

## The contract tests (`tests/machine/contract/`)

Stories: a situation, actions and rig events, then checks on the status. A story may
use only the `Machine` interface and the rig.

- The machine is a fixture (`conftest.py`): `bench`, `homed`, `zeroed`, or
  `make_bench(situation, policy)`. A `Bench` has `.machine`, `.rig`, and
  `until(...)`, `settle()` and `after(seconds)` to let time pass.
- `BENCHES` has one entry today, the fake. **Unit 03 adds the mapper on the simulator
  there, and every story runs again unchanged.**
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
```

- Each command does one action and follows the status until the machine is still.
  Ctrl-C while following stops the machine.
- **`shell`** takes the same commands one after another on one machine. It is needed
  for anything with more than one step: the flags a program needs (`work_zero_set`)
  start false in every new process. With a pretend machine the shell also has the
  rig: `press e-stop`, `release e-stop`, `drop`, `restore`, `fail home`,
  `fail-line 5`.
- `--speed 10` runs a pretend machine ten times faster.
- `run --air` asks first: no tool, work zero well above the table.
- **`run` writes a run file** (`<program>.run.jsonl`): the first line describes the
  run and holds a whole status; each line after is `{"t": seconds, "status": {...}}`
  for every status the machine reported. Unit 07's `compare` reads it.
- Only `--fake` exists so far. Unit 03 adds `--sim` and the real board in
  `machine/__main__.py`; `cli.py` does not change.

## The CNC half (`machine/grbl/`)

Everything that speaks grblHAL, and nothing else. It does not know the contract
exists (a test keeps it so).

| File | Owns |
|------|------|
| `transport.py` | Bytes in and out. `SerialTransport` (USB, found by its USB identity), `TcpTransport` (`tcp://host:port`, for grblHAL's own simulator), and `sim.SimTransport` |
| `protocol.py` | Lines parsed into records (`Ok`, `Error`, `Alarm`, `Welcome`, `Setting`, `Feedback`, `StatusReport`); command builders; the real-time bytes. Pure. **A line it has no rule for becomes `Unknown`; a status field it does not know is kept as text in `extra`.** It never raises on what the board sends |
| `link.py` | The reader thread; `send` (one line, wait for its `ok` or `error`); `write` (no waiting); `realtime` bytes that skip the queue; an optional status poll; the traffic log; `on_traffic` for anything that wants to hear every line |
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

## Where a change goes

| What changed | Where |
|--------------|-------|
| Something learned at the machine | Below the line: `machine/grbl/`, `machine/mapper/`. The contract tests must still pass |
| How strict a rule is | A `Policy` value in `machine/rules.py` |
| A new action, field, state or problem kind | A contract change: a decision, not a fix. Change `contract.md`, `contract.py`, `rules.py`, the fake and the contract tests together |

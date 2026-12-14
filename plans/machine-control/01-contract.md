# Plan 01: The Contract and the Fake Machine

**Status:** Built 14 December 2026, against the fake machine; 148 tests. What the
code settled that the plan had left open is in [contract.md](contract.md), "Settled
in building unit 01", for Brian to confirm. How it is built:
`docs/architecture/README-MACHINE.md` · Part of [machine-control](README.md)

## Where this sits

| | |
|---|---|
| Side of the contract | It is the line |
| May import | `pydantic`, the standard library, `src/utils/units.py`. Nothing else in `machine/`, nothing in `web/` |
| Tested against | Itself: the contract tests run on the fake machine |
| After verification at the machine | Does not change, except by a deliberate decision ([contract.md](contract.md), rule 7) |
| Everything else needs | This unit, and for units 04-08, only this unit |

## Goal

Turn [contract.md](contract.md) into code that everything else can be built on,
before any of it touches a board:

- the contract itself, as types;
- the rules for what is allowed, written once;
- a fake machine that obeys it and can be made to misbehave;
- the tests that any implementation must pass;
- a command line that drives a machine through the contract.

At the end of this unit the fake machine can be jogged, homed, alarmed and run through
a program from a terminal, and units 04-08 can start.

## Scope

In: `machine/contract.py`, `machine/rules.py`, `machine/fake.py`, the rig, the contract
tests, the import test, the contract command line, the start of
`docs/architecture/README-MACHINE.md`.

Out: anything that knows grblHAL ([02](02-cnc-half.md), [03](03-mapper.md)); HTTP
([04](04-gpro-half.md)).

## Approach

### `machine/contract.py`

Exactly what [contract.md](contract.md) says, as pydantic models and one interface:

- `MachineStatus` and the types inside it (state, activity, problem, axis, input,
  spindle, program progress, capabilities, the board passage).
- `Machine`: the interface with the actions, plus `status()` and `subscribe(listener)`.
- `Program`: name, G-code text, dialect.
- The errors: `MachineError`, `RefusedError` (a rule said no, with the reason),
  `NotConnectedError`.
- Every field described, as GPRO's op models are, because these descriptions become
  the local API's documentation in unit 04.

If writing the code shows the page is wrong or unclear, the page is corrected too. They
must not drift.

### `machine/rules.py`: what is allowed

One function: given a `MachineStatus` and an action (with its input), allowed, or the
reason not. Pure. It is the table in [contract.md](contract.md) under "The actions".

- The fake machine and the mapper both call it before doing anything, and both use it
  to fill in `status.actions`. So the two cannot disagree about what is allowed.
- The judgment calls are a small `Policy` object with defaults, passed in: the values
  in [contract.md](contract.md) under "Policy". Tests cover each policy value both
  ways. Changing one is never a contract change.
- Written in the contract's states only. If a rule seems to need a grblHAL state, the
  mapper's translation of that state is what is wrong, not the rule.

### `machine/fake.py`: the fake machine

A `Machine` in plain Python: positions that move over time, a spindle, inputs, a
program that advances line by line on a clock. Its default is a machine like ours:
X, Y, Z in inches and A in degrees, an "X/Z limit" and a "Y limit" input and an E-stop,
homes one axis at a time.

**It can be bad** ([contract.md](contract.md), "Two implementations"). Its **rig**:

- press and release any input, the E-stop included;
- drop the link and bring it back;
- make the next action fail, or a program fail at line N;
- start as a machine that cannot home, or has no probe, or has not been homed;
- run faster than real time, for tests.

**It is awkward in the ways a real board is documented to be**
([contract.md](contract.md), "Provisional": to be confirmed at bring-up), so the
screen is built for them:

- it says nothing while homing, then reports where it ended;
- it takes program lines in ahead of the tool, so the line handed over and the line
  reached differ, and "finished" comes only when the motion has ended;
- a program that fails stops what was still queued and turns the spindle off;
- it can be started already moving, as a board is found when the agent restarts.

The rig is a small interface of its own (`machine/rig.py`), because the simulator in
unit 02 implements it too, and the contract tests drive both through it.

### The contract tests

`tests/machine/contract/`. Stories, as in [contract.md](contract.md): a situation,
actions and rig events, then checks on the status. Written so that the machine under
test is a fixture: here it is the fake; unit 03 adds the mapper on the simulator as a
second value of the same fixture, and every story runs again unchanged.

Cover every row of the actions table (allowed and refused), every state, every problem
kind, and a program from start to each way it can end.

### The import test

`tests/machine/test_layers.py`: reads the imports of every file and fails if

- `machine/contract.py`, `machine/rules.py`, `machine/fake.py` or `machine/server/`
  import `machine.mapper` or `machine.grbl`;
- anything in `web/` imports anything in `machine/` except `machine.contract` and
  `machine.report`;
- anything in `machine/` imports `web`.

### The command line, through the contract

```bash
python -m machine status [--watch]
python -m machine unlock | home [axis] | stop
python -m machine jog x 0.1
python -m machine zero x y
python -m machine spindle 6000 | spindle off
python -m machine check job.nc
python -m machine run job.nc [--air]     # --air: asks the questions for an air run first
python -m machine settings [--save]      # the board passage
python -m machine raw '<line>'           # the board passage
python -m machine shell                  # several commands on one machine
```

- **`shell` was added in building.** Each command line is a new process, and the
  flags a program needs (`work_zero_set`) start false in every one, so `zero` then
  `run` as two commands could never work. The shell takes the same commands one
  after another on one machine, and with a pretend machine the rig's as well
  (`press e-stop`, `drop`, `fail home`, `fail-line 5`).

- `--fake` uses the fake machine (all this unit has). Unit 03 adds the real one and
  `--sim`, and nothing else about these commands changes: they only ever call the
  contract.
- **If the agent is already running on this computer it has the USB port,** and a
  second program cannot open it. These commands notice, say so, and say how to stop
  the agent (`python -m machine.server stop`, unit 04).
- `run --air` cannot know where the table is. It asks the person to confirm: no tool
  in the spindle, and work zero set well above the table. It says that the spindle
  will start if the program says so.
- `run` writes a **run file**: every status while the program runs, with the time and
  the line reached. Unit [07](07-gcode.md) compares it with the path expected.
- This is the first thing built above the line, and the proof that the contract is
  enough to drive a machine by hand.

## Tasks

- [x] [contract.md](contract.md) agreed with Brian (13 December 2026)
- [x] `machine/contract.py`
- [x] `machine/rules.py`, with a test for every row of the actions table
- [x] `machine/rig.py`, `machine/fake.py`
- [x] Contract tests, with the machine as a fixture
- [x] Import test
- [x] `machine/cli.py` and `python -m machine`, with `--fake`; the run file

A natural place to divide this unit in two: the contract, rules and tests first; the
fake machine's rig and the command line second.
- [x] `docs/architecture/README-MACHINE.md` started: the contract and the layers; add it
      to `CLAUDE.md`
- [ ] The "agent is already running and has the port" notice: left for units 03 and
      04, when there is a port and an agent to notice

## Done when

A person can drive the fake machine through every action from the terminal, make each
problem happen with the rig, and see the status say the right thing; the contract
tests and the import test pass.

## Open questions

Those still open in [contract.md](contract.md): the policy values, settled in
practice.

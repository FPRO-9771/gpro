# Plan 10: Proving the G-Code at the Machine

**Status:** Not started. Follows [09-bring-up.md](09-bring-up.md) · Part of
[machine-control](README.md) · Done by Brian, at the machine. No students

## Where this sits

| | |
|---|---|
| What it tests | GPRO's G-code engine, on the real controller: that the programs from [07](07-gcode.md) move the machine as the design says |
| How programs reach the machine | Only through the contract: `python -m machine check` and `run` ([01](01-contract.md)). The same `run_program` the Cut button will use |
| Where its fixes go | **The engine (`src/`),** with a test in unit 07's on-paper proof that would have caught it. If instead the program was right and it was *sent* wrongly, that is the mapper ([03](03-mapper.md)) |
| What must not change | The contract, the GPRO half, the screen, the site |

## Goal

Know, before any student cuts a part, that the programs GPRO writes make the new
controller move the machine the way the design says: every kind of cut, every lead-in,
the right path, the right depth, the right speed.

## Background

- By now the machine homes, jogs and spins correctly (09), and every program in the
  proving set has been shown on paper to trace the same path as its Mach3 version
  (07).
- **Getting the programs:** on the site, set the controller to grblHAL (Settings >
  Machine), make the proving part (the `create_proving_part` op, with the material
  and tools of the scrap to be cut), and download the part: one ZIP, a folder per
  job in run order, each with its one program. What is not yet known is whether the *controller* reads those programs the way
  the paper proof assumed.
- **What the machine can tell us:** it reports where it has commanded the tool to be,
  several times a second, and `run` records that. It is the controller's own count of
  steps, not a measurement: it proves the program was understood, not that no motor
  slipped. Only measuring a cut part proves that.

## Five levels, each cheaper than the next one's mistakes

A program has to pass each level before it goes to the next.

| Level | What is checked | How | Risk |
|-------|-----------------|-----|------|
| 1. On paper | The grblHAL program traces the same path as the Mach3 program | Done in [07](07-gcode.md) | None |
| 2. Checked by the board | The board reads the whole program and accepts every line | `python -m machine check job.nc` | None: nothing moves. The bare board on the bench will do |
| 3. Air run, recorded | The path the controller took is the path expected | `python -m machine run job.nc --air`, then `compare` | Low |
| 4. Soft material | The cut is the right shape, size and depth | `run`, then measure | Low |
| 5. Scrap aluminium | The real thing: finish, sound, the tool survives | `run` | Real |

## Approach

### Level 2: checked by the board

Every program in the proving set through `check`. A refused line is reported as the
contract's `program_error`, with the line.

- If the board is right to refuse it: fix the engine (07), and take that code off the
  accepted list.
- This level can be done on the bare board during bring-up's stage A, before the swap.
- **And before the board arrives:** grblHAL's own simulator
  ([02](02-cnc-half.md), "The real grblHAL, on a desk") puts a program through the
  firmware's real parser on a desk: `python -m machine --port tcp://localhost:23230
  check job.nc`. **Done for the whole set in unit 07** ([07](07-gcode.md), "Built:
  what it found"). It does not stand in for the board (its build options may
  differ), but a line refused there will be refused here. (`grblHAL_validator`,
  planned for this, crashes.)

### Level 3: air run, recorded and compared

No tool in the spindle, spindle off, work zero set a few inches above the table.

- `run --air` asks first: no tool, work zero set high. It says what it is about to do
  (the program's size on the table, deepest Z, time). **The spindle will start,**
  because the program says so; with no tool that is harmless, and it is part of what
  is being proved (does it start, reach speed, wait, and stop when the program ends).
- Then `compare` ([07](07-gcode.md)) on the run file: on the path, all of the path,
  the right depths, the right feeds, the right dwells, the right end. And the drawing
  of expected against recorded.
- Watch it as well. Eyes on the machine catch what a position report cannot: a stall,
  a noise, a cable snagging.
- Pause, resume and stop a program part way, on purpose, and see that the status says
  the right thing each time.

### Levels 4 and 5: cutting

- Foam or wood first, with a real tool: measure hole positions, diameters, hexagon
  flats, depths. Compare with the drawing.
- Then scrap aluminium, the set once through, at the library's feeds.
- Measurements and anything odd are written into the table below.

### When something is wrong

It will be, somewhere. Work out which side it is on:

- **The program is wrong for this controller** (the paper proof assumed something the
  board does differently) → the engine, with a test in 07; the program starts again at
  level 1.
- **The program is right but was sent or reported wrongly** (a line lost, progress
  wrong, a pause that did not hold) → the mapper, with a contract test.

### Last: one cut from the Cut button

When the set has passed, load one proving job from the part screen and cut it with the
Cut button ([08](08-cut-button.md)). It uses the same `run_program`, so it should
simply work; this is the check that it does, before students are shown it.

## Results

| Program | 2 Checked | 3 Air run | 4 Soft | 5 Aluminium | Notes |
|---------|-----------|-----------|--------|-------------|-------|
| (one row per program in the proving set) | | | | | |

## Done when

Every program in the proving set has passed all five levels, one real part has been
cut and measured, and one job has been cut from the Cut button.

## Tasks

- [ ] Level 2 for the whole set
- [ ] Level 3 for the whole set
- [ ] Levels 4 and 5; measurements recorded above
- [ ] One cut from the Cut button
- [ ] `README-GCODE.md` and the accepted-codes list brought up to what was found

## Open questions

- Do we keep the Mach3 dialect working once grblHAL is proven, in case of a revert?

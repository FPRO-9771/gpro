# Plan 07: G-Code for the New Board

**Status:** Built, 14 December 2026: the dialect, the reader, the proving set, the
proof on paper, and `compare`. What it found is in "Built: what it found"; what is
left is in "Tasks". How it is built: `docs/architecture/README-GCODE.md`
("Dialects", "Reading G-Code Back") and `README-MACHINE.md` ("Comparing a run with
its program") · Part of [machine-control](README.md)

## Where this sits

| | |
|---|---|
| Side of the contract | **Beside it.** This is GPRO's G-code engine (`src/`), not the agent. It meets the contract in one place: a program carries the **dialect** it was written for, and the machine names the dialect it accepts ([contract.md](contract.md), "Running a program") |
| May import | The engine and the reader (`src/`) import nothing from `machine/`: `src/` stays plain Python. The one piece here that lives in `machine/` is `compare` (`machine/compare.py`, above the line: it reads a run file of contract statuses and uses the reader) |
| Tested against | Tests in `tests/src/`. No machine of any kind |
| After verification at the machine | **May change,** if a program turns out not to move the machine as designed ([10](10-proving-gcode.md)). Those fixes are here, in the engine, not in the agent |

## Built: what it found (14 December 2026)

**What was built differently from the plan, and why:**

| Planned | Built | Why |
|---------|-------|-----|
| The engine's inline mode (`supports_subroutines=False`) becomes the grblHAL path | **The grblHAL program is the Mach3 program with every `M98` loop written out in full,** and hold dwells in seconds. Nothing else differs | The inline mode is not the same path for a row of drilled holes: it lifts to the safety height after each peck, where the subroutine lifts to the surface. Measured: 52 differences on a row of four holes. (For circles, hexagons and paths the two modes did trace the same path.) Written out, the grblHAL program is the trusted path by construction |
| The proving set through `grblHAL_validator` | Through grblHAL's simulator in check mode, by `python -m machine check` | The validator crashes on any program (a fault in the firmware's stepper code, before a line is read) |
| Every proving job cut as the shop's settings say | All but one name their own lead-in | A shop Ramp needs about 1.3 inches of room beside each cut, and the set would no longer fit its scrap or pass validation. "Shop lead-in, with a hold" follows the shop setting, with room left for it |

- **The loops are in the Mach3 output for one reason:** the 500-line limit of the
  shop's Mach3 (Brian, 14 December 2026). They carry no meaning of their own.
- **One switch.** Settings > Machine, the controller: grblHAL (added to the list)
  or GRBL gives the new dialect; Mach3 gives exactly the files it gave before. The
  two are one engine, so a fix to a cut lands in both, and the proof keeps them
  the same path for good.

**Found by the proving set:**

| Finding | What was done |
|---------|---------------|
| **A hold time on a circle or a hexagon never reached the G-code.** It was dropped when patterns were expanded; only a path's hold did anything. In the Mach3 output too | Fixed (`src/pattern_expander.py`), with a test. A job with a hold on a circle or hexagon now waits, as it was asked to |
| **A full circle written with no X or Y word** (`G02 I-0.4062 J0 F36`: the flat lap of a Ramp or Plunge circle) **was skipped by both our pretend machines.** grblHAL's own firmware accepts it and cuts the circle | The fake machine and `sim.py` now cut it, each with a test. It was `compare` that caught it: every position was on the path, and a lap of four seconds took none |
| `grblHAL_validator` crashes | Noted in [02](02-cnc-half.md) and [10](10-proving-gcode.md); `scripts/grblhal_sim.sh validate` says what to use instead |
| The engine writes no A word | A tube job is an ordinary X and Y program for one face. The doubt about the A axis under `G20` does not touch 07's programs |

**Seen, not changed** (worth a look in the air run):

- Every program begins `G00 X0 Y0 Z0`: a rapid to work zero **at the surface**,
  spindle still off, before it lifts to the safety height. It is in the Mach3
  program we trust, so the proof holds it in place.
- With the shop's lead-in set to Ramp or Plunge **and** the slower first pass
  turned off, a circle's or hexagon's hold is repeated on every pass (it is
  inside the loop). With the settings as installed it happens once. Never seen
  on the machine: until the fix above, such a hold did not arrive at all.

**The proof on paper** (`tests/src/test_proving_set.py`): twenty jobs (sixteen on
sheet, four on tube), each generated in both dialects by name and read back, the
Mach3 one with its loops followed. Same moves, point for point, same feeds, same
waits in seconds, same spindle speed. Repeated under six shop settings (as
installed; shop Ramp; shop Plunge; no slower first pass; that with Ramp; no
slowing for corners or arcs): 120 comparisons, no difference.

**On every real job** (14 December 2026): the proof was run on a copy of the live
database, all 219 jobs of 217 parts (107 drill operations, 63 circles, 154 paths,
one hexagon), with the rapid clearance at 0 and at 0.05.

| Result | Jobs |
|--------|------|
| Both dialects trace the same path, and the reader finds nothing wrong | 194 |
| Same path, but **an arc that grblHAL would refuse** (error 33), part-way through the cut | 25 |
| The two dialects differ | 0 |
| Refused by the new checks with the placeholders as they are | 0 |

- **The 25 are wrong as they were entered,** not as the engine wrote them: the
  arc's centre is not the same distance from both its ends. Eight are out by
  0.001 to 0.005 inch (coordinates typed to three places); seventeen by 0.012 to
  0.32 inch, which is a mistake in the drawing. Mach3 has been cutting them; what
  it does with such an arc is not known.
- **Done about it** (agreed 14 December 2026), in both dialects:
  - an arc out by no more than 0.005 inch is put right by the engine. The eight
    now pass, cut on an arc that closes;
  - an arc further out is refused when the job is validated, by name, with how far
    out it is. **For Mach3 too:** until now it was a warning and the job was cut.
    Seventeen parts are refused until their arcs are corrected: the list is below;
  - and the agent refuses any program with such an arc before it starts.
- After the change: 202 of the 219 jobs pass every check, and 17 are refused, the
  same 17 with either controller.

  | Part | Out by (inches) |
  |------|-----------------|
  | Side Arm; Motor Arm | 0.31; 0.32 |
  | Conveyer Belt Side W/ Foot | 0.175 |
  | Hopper Ext R; Intake v2 Side; Hopper Back | 0.146; 0.133; 0.116 |
  | Hopper Ext L; Conveyer Belt Side w/ foot v3 | 0.096; 0.077 |
  | Shooter mk2 cut; Hopper Wall 2 - Pass-Right | 0.071; 0.069 |
  | H Feed Official v1 - Motor; v2 - Motor | 0.063 |
  | H Feed Official v1 - Side; v2 - Side - Bracket | 0.060 |
  | Intake Motor Plate V3 Cut | 0.045 |
  | H Feed Prototype v3; Intake Sides V4 | 0.018; 0.012 |

- The longest grblHAL program is 6,015 lines (a plate of drilled holes); twelve
  are over 500. The longest job is about an hour.

**On a pretend machine** (`python -m machine run`, then `compare`):

| Machine | Result |
|---------|--------|
| The fake machine (`--fake`) | All twenty programs run and `compare` passes each |
| Our simulated board, through the mapper (`--sim`) | All twenty run and pass |
| grblHAL's own firmware (`scripts/grblhal_sim.sh run`) | **All twenty** were read by the firmware in check mode with no line refused, then run, and `compare` passes each. The first fourteen ran with the simulator's settings as shipped (its top speed of 500 mm a minute capped the feeds). The last six ran after the checks before a cut were built, which refused them until the simulator's top speed and spindle maximum were raised; the two tube drilling programs ran with the drill's speed changed from 3000 to 6000 RPM, the lowest the agent's profile allows |

- The firmware's simulator moves no faster than 500 mm a minute on an axis as it
  is set up (its default), so its rapids are slow and a feed of 36 inches a
  minute is reported as about 27. That is the simulator's setting, not the program.

**What `compare` had to learn from real runs:**

- **The line the board reports runs a little ahead of the tool** on grblHAL's
  firmware (it was already on the next line while the tool finished a short
  rapid). So a status is placed by position alone, going forwards only.
  Something for [08](08-cut-button.md) to know: progress by line is a fraction
  of a second early.
- A path passes one place more than once: a hole is left by the line it was
  drilled on, and a traced path goes there and back. Just after the turn, which
  move the tool is on cannot be told from where it is, so the feed is not judged
  there.
- A tool that is waiting has not passed anything over: time counts from when it
  arrived.
- A full circle ends where it starts: the tool is at its start first.
- A pretend machine run twenty times faster than life delivers statuses in bursts,
  so time is judged more loosely the faster it runs. At the real machine's speed
  the allowance is about a third of a second.

## Goal

GPRO can write a job as G-code the new controller should accept, and we can show
**on paper** that it traces exactly the path of the Mach3 program we already trust.
Plus the tools unit 10 needs at the machine: a fixed set of proving programs, and a
way to compare a recorded run with the path expected.

## Background

- **GPRO's programs were written for Mach3 and will not run on grblHAL as they are:**
  - `M98 (-C:\Mach3\GCode\…\1000.nc) Lnn` calls subroutine files in a loop. The new
    board has no files to call. The engine already has an inline mode
    (`supports_subroutines=False`), tested but never cut with; it becomes the path for
    this dialect.
  - **Dwell.** grblHAL reads `G04 P` in seconds (confirmed from its documentation,
    14 December 2026; the capture times it anyway). **The engine writes two units
    today.** Hold times are in milliseconds (`gcode_generator.py`,
    `subroutine_generator.py`): a half-second hold would become 500 seconds. The
    spindle warm-up is already in seconds (`gcode_format.py`,
    `G04 P{warmup_seconds}`): right for grblHAL as it stands, and on a Mach3 set to
    milliseconds, almost no warm-up at all. So:
    - the dialect converts hold times and leaves the warm-up alone, by naming the
      two kinds of dwell apart, not by dividing every `P` by 1000;
    - the proof on paper compares each dwell as **intended** seconds, not as Mach3
      happens to read it, or it would hold the new dialect to a two-millisecond
      warm-up;
    - find out which unit the shop's Mach3 is set to (General Config, "Dwell in
      ms"), and whether the warm-up has been wrong on it all along.
  - **The A axis under `G20`.** grblHAL leaves an axis's values unscaled in inch
    mode only if the axis is marked rotary (`$376`). Unmarked, degrees are believed
    to be multiplied by 25.4. A setting, not a dialect change, but a tube program
    is the one that would show it ([09](09-bring-up.md), stage D).
  - **Arcs must close.** grblHAL refuses an arc (error 33) whose end is off its
    circle by more than 0.005 mm and also by more than 0.1% of the radius, or by
    more than 0.5 mm in any case. Four decimal places of an inch round to about
    0.0013 mm, so GPRO's arcs should pass; the reader checks every arc against the
    same rule, so one that would not is caught on paper.
  - The programs lean on things worth doubting on a new controller: relative moves
    (`G91`) for every pass, arcs with a Z move in relative mode (Trace on a path with
    arcs), full circles (`G02 … I J` with no change of end point), the header and
    footer.
- `MachineSettings.controller_type` already exists and is the switch between the two
  dialects. The Mach3 output is not touched: it is the reference, and the way back.
- The air-cut list in `plans/README.md` ("Engine: what is left") is folded into the
  proving set below.

## Scope

In: the grblHAL dialect in the engine, a G-code reader, the on-paper proof, the
accepted-codes check, the proving set, comparing a run file with a program.

Out: sending anything to a machine (the contract's `run_program`; the mapper,
[03](03-mapper.md)); running the proving set at the machine ([10](10-proving-gcode.md)).

## Approach

### The dialect in the engine

- With `controller_type` set to grblHAL: one program per job, no subroutines, no
  comments, dwells in the controller's unit.
- `generate_gcode` and `download_gcode` say which dialect a program is in, so the GPRO
  half can hand it to the machine labelled ([08](08-cut-button.md)).
- **As built:** the grblHAL program is the Mach3 program with each `M98` loop
  written out in full, not the engine's inline mode (see "Built: what it found").

### A G-code reader (`src/utils/`)

Written once, pure, tested in `tests/src/`: it follows a program (absolute and relative
moves, arcs, dwells, subroutine loops) and gives back the path as a list of moves with
feed and time. Look first at the replay check the trace tests already use, and grow
that rather than start again. It serves four things:

1. **The on-paper proof** (below).
2. **The accepted-codes check:** a grblHAL program uses only codes on a list. The list
   starts as what grblHAL documents and is corrected to what the board was seen to
   accept at bring-up. It runs on every program before it is sent, for good. With
   it, the arc rule above. (It runs in the agent, so the reader is part of the
   agent's package: [04](04-gpro-half.md), "What gets published".)
3. **Comparing a run with what was expected** (below).
4. **The time estimate** the part screen and the Cut button show.

### Checks before a cut (agreed and built, 14 December 2026)

**One list, in one place:** `src/utils/program_checks.py`, `CHECKS`. It is run on
the site when a job is validated (so before any download), and by the agent when
a cut is about to start. Adding a check is adding a function to that list; both
places then run it. The table is in `README-GCODE.md`, "Checks Before a Cut".

| Check | Refused when | The number comes from |
|-------|--------------|-----------------------|
| Readable | A line cannot be read, or uses a code the controller is not known to take | |
| Arcs close | An arc does not end on its own circle | |
| Feeds set, spindle on | A cut has no feed, or the spindle is off | |
| Spindle speed, feed | Outside the machine's range; above its top speed | Site: Settings > Machine. Agent: the board |
| Depth | Deeper than the stock is thick plus the **depth allowance** | Site: the material; Settings > General |
| Rapids | Down to below the surface plus the **rapid clearance**, or sideways under it | Site: Settings > General |
| Z travel | The program's whole range of Z is more than the machine's | Site: Settings > Machine. Agent: the board |
| On the table | From this work zero, any of the program is off the table | Agent only, once homed |

- **Where they are made.** On the site as part of validating a job
  (`GCodeService.program_issues`): the program is generated, read back and
  checked, so what is checked is exactly what would be written. A job that fails
  one cannot be generated or downloaded, and the reason is in the part screen's
  validation list. In the agent by every machine's `run_program`
  (`machine/precut.py`): refused before anything moves, with the fault as the
  reason. A check whose number is not known in one place is made in the other.
- **Arcs.** An arc out by up to 0.005 inch is put right by the engine, in both
  dialects (its centre moved the least it can be). One further out is refused, in
  both dialects: for Mach3 too, which until now only warned.
- **The rapid clearance is obeyed, not only checked.** With a clearance set, the
  engine never writes a rapid nearer the surface than that: it rapids to the
  clearance and feeds the rest at the plunge rate, and the header lifts to the
  safety height before it goes over work zero (today it rapids to `X0 Y0 Z0`
  first). **With the clearance at 0, which is where it starts, every program is
  exactly as it was.** Both dialects change together, and the proof on paper is
  repeated with a clearance set.
- **The machine's numbers are placeholders** (Z travel 4 inches, top speed 200,
  spindle 0 to 24000) until they are measured: [09](09-bring-up.md), "Numbers GPRO
  is waiting for", says how. A setting left empty is not checked.
- GPRO's existing check of `max_x` and `max_y` stays. It asks whether the part is
  bigger than the machine, not whether this run stays on the table.

### The proof on paper

For every program in the proving set: the path of the Mach3 output (loops followed) and
the path of the grblHAL output must be the same, point for point, with the same feeds
and the same dwell times (as intended seconds: see "Dwell"). A test. This is level 1
of [10](10-proving-gcode.md).

The test asks the engine for each dialect by name; it does not depend on what
`controller_type` happens to be set to.

**What it does not prove:** both programs are read by one reader, written by us. It
shows the two dialects agree with each other, not that either controller reads them
as the reader does. For grblHAL that doubt can be met this week, without the
machine: every grblHAL program in the set is also put through `grblHAL_validator`
and run on grblHAL's own simulator ([02](02-cnc-half.md), "The real grblHAL, on a
desk"), with `compare` on the result.

### The proving set

A fixed set of small programs that between them use everything the engine can write.
Generated from GPRO itself (a "Proving" part with one job per row, kept as a fixture in
`tests/` and creatable on the live site), so it is the real pipeline being proved.

| Program | Why it is in the set |
|---------|----------------------|
| A row of drilled holes | Peck cycle, dwell, the move between holes |
| Circle, Trace | Relative arcs going down, the flat lap (`G02` full circle) |
| Circle, Ramp; circle, Plunge | The other lead-ins |
| Hexagon, Trace | Straight relative moves with Z |
| Open path, Trace | There and back; one pass depth at most |
| Open path, Ramp; open path, Plunge | Fixed in December; never cut |
| Closed path with arcs, Trace | Relative `G02`/`G03` with Z |
| Path with sharp corners | Corner slowdown: legs at full feed |
| Inside and outside compensation | Tool offset both ways |
| A cut with hold time | Dwell unit |
| A tube part, both faces | If the A axis is to be used |
| One real part from last season | Everything together |

Each is sized to fit a small piece of scrap and to finish in a minute or two.

### Comparing a run with the program

`python -m machine run` ([01](01-contract.md)) writes a run file: the contract's status
many times a second, with the line reached. `python -m machine compare <run file>
<program>` reads the two and checks:

- every recorded position lies on the expected path, within a small tolerance;
- every part of the expected path was visited, in order;
- the deepest Z of each pass, and of the whole cut, is what the job asked for;
- the feeds reported are the feeds programmed (which also shows corner slowdown);
- each dwell lasted as long as it should;
- it ended where it should, with no problem reported.

And draws it: expected path and recorded path overlaid, as an SVG, so a wrong arc is
seen at a glance.

**What it can and cannot see.** Positions arrive a few times a second, so at cutting
speed the samples are far apart compared with a small hole. "On the path" is a strong
check (a sample off the path is a real fault); "all of the path was visited" is judged
per operation and per pass, not per tiny move. For a closer look, run the air cut
slowly (a feed override) or ask the machine for status more often.

Because the run file is the contract's status, `compare` works the same on a run from
the fake machine, the simulator or the real one. Built and tested here against runs
from the fake and the simulator; used in earnest in unit 10.

## Tasks

- [x] The proving part: `ProvingService`, made on the site by the
      `create_proving_part` op (a material, a drill, an end mill). The same op makes
      the fixture in `tests/src/test_proving_set.py`
- [x] G-code reader in `src/utils/gcode_reader.py`, with tests
- [x] Engine: the grblHAL dialect by `controller_type` (grblHAL added to Settings >
      Machine); the dialect named in `generate_gcode`'s output and in a download's
      `config.txt`; tests
- [x] The on-paper proof for the whole proving set, under six shop settings; dwells
      compared as intended seconds; the two kinds of dwell named apart in the engine
- [x] The proving set checked and run on grblHAL's own simulator, with `compare`
      on each run. Not through `grblHAL_validator`, which crashes (see above)
- [x] The accepted-codes check and the arc rule: two of the checks before a cut
- [x] `compare`, with the drawing; every proving program on the fake machine, the
      simulated board and grblHAL's own simulator
- [x] Time estimate and extent from the reader (`ProgramPath.seconds`, `.extent`)
- [x] Docs: `README-GCODE.md`, `README-MACHINE.md`, `README-SETTINGS.md`
- [x] **Real parts from last season:** the proof run over every job in a copy of
      the live database (see "On every real job")
- [x] An arc a few thousandths out is put right by the engine; one further out is
      refused in both dialects
- [ ] The 17 parts with an arc that is really wrong ("On every real job") need
      their arcs corrected on the site before they can be cut on either controller
- [x] The checks wired in where programs are sent: every machine's `run_program`
      makes them (`machine/precut.py`)
- [ ] The reader's time and extent on the part screen (`run` on the command line
      now says them): unit [08](08-cut-button.md)
- [x] The checks before a cut: depth, rapids (with the rapid clearance obeyed by the
      engine), spindle, feeds, Z travel in machine settings; the table check in the
      agent. Placeholders for what must be measured, listed in
      [09](09-bring-up.md)
- [ ] Find out which unit the shop's Mach3 reads a dwell in (General Config, "Dwell
      in ms")

## Done when

Every program in the proving set is generated in both dialects and proven on paper to
trace the same path, and `compare` passes a simulated run of each. **Met, 14 December
2026,** but for the real part from last season.

## Open questions

- Is the A axis (tube parts) in scope for the first season on the new controller, or
  flat parts first?
- What tolerance counts as "on the path"? Start at 0.002 inch.

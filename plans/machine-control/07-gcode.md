# Plan 07: G-Code for the New Board

**Status:** Not started. Can be done at any point in the build week: it touches only
GPRO's engine · Part of [machine-control](README.md)

## Where this sits

| | |
|---|---|
| Side of the contract | **Beside it.** This is GPRO's G-code engine (`src/`), not the agent. It meets the contract in one place: a program carries the **dialect** it was written for, and the machine names the dialect it accepts ([contract.md](contract.md), "Running a program") |
| May import | The engine and the reader (`src/`) import nothing from `machine/`: `src/` stays plain Python. The one piece here that lives in `machine/` is `compare` (`machine/compare.py`, above the line: it reads a run file of contract statuses and uses the reader) |
| Tested against | Tests in `tests/src/`. No machine of any kind |
| After verification at the machine | **May change,** if a program turns out not to move the machine as designed ([10](10-proving-gcode.md)). Those fixes are here, in the engine, not in the agent |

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

### What the reader can check before a cut (proposed 14 December 2026)

From the [README](README.md), "The table check". Not agreed; listed here because
the reader is where it would be built.

- **The program's extent:** the lowest and highest X, Y, Z (and A) it reaches, in
  the part's own coordinates. The agent adds work zero to it for the table check;
  the screen shows it on a machine that is not homed.
- **Depth:** the deepest Z against the stock's thickness plus a small allowance.
- **No rapid below the surface:** no `G0` with Z under zero.
- **Spindle:** on for every cut; every `S` within the machine's range.
- **Feeds:** none above the machine's top speed.
- GPRO's existing check of `max_x` and `max_y` (`src/utils/validators.py`) stays,
  with Z travel added to machine settings. It asks whether the part is bigger than
  the machine, not whether this run stays on the table.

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

- [ ] The proving part: fixture, and a way to create it on the live site
- [ ] G-code reader in `src/utils/`, with tests
- [ ] Engine: the grblHAL dialect by `controller_type`; the dialect named in the ops'
      output; tests
- [ ] The on-paper proof for the whole proving set; dwells compared as intended
      seconds; the two kinds of dwell named apart in the engine
- [ ] The proving set through `grblHAL_validator` and grblHAL's own simulator
- [ ] The accepted-codes check
- [ ] `compare`, with the drawing; tried on runs from the fake machine and the
      simulator
- [ ] Time estimate from the reader
- [ ] If agreed: the program's extent and the static checks above (depth, rapids,
      spindle, feeds); Z travel in machine settings
- [ ] Docs: `README-GCODE.md` (the two dialects, the reader)

## Done when

Every program in the proving set is generated in both dialects and proven on paper to
trace the same path, and `compare` passes a simulated run of each.

## Open questions

- Is the A axis (tube parts) in scope for the first season on the new controller, or
  flat parts first?
- What tolerance counts as "on the path"? Start at 0.002 inch.

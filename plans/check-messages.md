# Plan: Checks That Point at the Operation

**Status:** Steps 1 to 3 built 15 December 2026, on the `check-messages` branch
(from `machine-control-plans`, where the checks are). Seen working on the part screen.
Step 4 waits for unit 08; step 5 is not built ·
**Priority:** before students meet the checks

## Goal

When a check before a cut finds a fault, the student sees **which operation and
point it is about, in the words of the part screen,** not a line of G-code. And they
see it when they make the mistake, not when they go to download.

## Background

- The checks before a cut are one list: `src/utils/program_checks.py`, `CHECKS`
  (`docs/architecture/README-GCODE.md`, "Checks Before a Cut"). They are made on the
  program itself: the job is written as G-code, read back, and checked.
- **The part screen already runs them as you edit.** Every change sends the unsaved
  jobs to `validate_part`, which runs `validate_issues`, which runs the list. So a
  fault shows in the validation list under the drawing within a moment of being
  made. Nothing waits for a download.
- **What is missing is where.** The older validation errors carry an `operation_id`
  and `point_id`; clicking one opens the row and marks it red. The checks from the
  list carry neither. They are reported against the job as a whole.

| Where a fault is shown | What the person sees today | What is wrong with it |
|------------------------|----------------------------|-----------------------|
| The part screen | "An arc ends 0.0600 inches off its circle: its centre is not the same distance from both its ends", under the job's name | Which path? Which of its arcs? A job can have a dozen |
| The agent (`python -m machine run`, later the Cut button) | "Line 9 (G02 X0 Y0 Z-0.0625 I-0.4062 J0.0000 F25.2): Feed 25.2 is above the machine's top speed" | A line of G-code. The student never sees the G-code |

- **Why:** a program is flat text. Once it is written, nothing in it says which
  operation a line came from. The reader knows the line; nobody knows the operation.
- **Not every fault has an operation.** "The spindle's range" and "top speed" are
  about the material's cutting parameters or the machine's settings; "Z travel" is
  about the safety height. Those should say where to go to fix them, not point at
  a row.

## Approach

### 1. The engine says where each line came from

**Built.** `WebGCodeGenerator.generate` builds the program cut by cut. It keeps,
beside the lines, **a list with one entry per line: the operation and point** that
wrote it. `GenerationResult.sources`, and `source_at(line)` to look one up. Not in
the G-code: no comments, ever.

- For Mach3, a line in a subroutine belongs to the call that ran it, which the
  reader already works out. So the list covers the main program only.
- Header and footer lines belong to no operation.
- **The ids had to be carried to where the lines are written.** They were lost on
  the way: a hole became a bare (x, y), a copy of a patterned path lost its id.
  Now every item the engine is given has `operation_id` (and `point_id`, but for
  a path), the expander passes them on, and each cut is noted as it is written
  (`_wrote`). A hole is still only its place, so it is matched back by where it is.
- **Lines not all accounted for name nothing.** Better no operation than the wrong
  one.
- **A path names its operation, not which of its points.** Compensation makes
  the path again from new points, and a trace starts part-way round it. Naming
  the arc is its own task (below).

### 2. A fault carries where it is

**Built.** `ProgramIssue` gains the operation and point ids, looked up from the list by its
line. `program_issues` passes them on, and the part screen's validation list does
the rest with no change: click, the row opens, marked red.

- **One message per operation.** Today a fault on many lines is said once for the
  whole program, at the first line (`_once`). With ids that would mark only the
  first operation red. So each move carries its source, and a fault is said once
  for each operation it is in.
- **By operation, not by point.** A depth that is too deep is too deep in every
  hole of an operation: said once a hole it would fill the list. The site gives
  the reader operations only. No check today has a fault that is one point's.
- The reader is given the list and puts the source on each `Move`. It is opaque to
  the checks. The agent gives none and is as it is today.
- A fault that is not about an operation (the spindle's range, the top speed, Z
  travel) names none, though it is found on an operation's lines: see `about` in
  step 3.

### 3. Messages in the part screen's words

**Built.** Each check's message is rewritten once, in the list, for someone looking at
operations and points. As built the spindle message is "The spindle speed is 3000
RPM. The machine runs from 6000 to 24000", and the site adds "Change it for this
material and tool in Settings > Materials":

| Today | Proposed |
|-------|----------|
| An arc ends 0.0600 inches off its circle: its centre is not the same distance from both its ends | This arc's centre is not the same distance from both its ends (out by 0.06"). Check the centre and the two points |
| Z goes to -0.3750, deeper than the stock and its allowance (-0.2250) | This cut goes 0.375" deep. The stock is 0.125" thick, and 0.1" below it is the most allowed |
| Spindle speed 3000 is outside the machine's range (6000 to 24000 RPM) | The spindle speed for this material and tool is 3000 RPM. The machine runs from 6000 to 24000. Change it in Settings > Materials |

- **A check may say what kind of thing it is about** (`about`: an operation, the
  cutting parameters, the shop's settings, the machine), so the screen can offer
  the right link. One field on `Check`.
- **The check states the fault; the site says where to go.** The list is run by
  the agent too, where there is no Settings page. So "Change it in Settings >
  Materials" is added by the site from `about`, not written in the check.
- **The depth message needs two numbers the check has as one.** `ProgramLimits`
  has `deepest_z`, and now `stock_thickness` where it is known (the site). Without
  it the message says only the most allowed.
- **A fifth kind, `program`:** a fault nothing drawn can cause (a line that cannot
  be read, a cut with the spindle off). The site adds "This should not happen:
  tell a mentor".
- **Not built: a link.** The site says where to go in words. `about` is given out
  by the `validate_part` op, so the screen can make it a link later.
- Seven tests hold today's wording and change with it: five in
  `tests/services/test_gcode_service.py`, two in
  `tests/machine/contract/test_problems.py`.

### 4. The agent says the same thing

The Cut button ([machine-control/08](machine-control/08-cut-button.md)) hands the
agent a program. For the agent's refusal to name an operation, the program must
carry the map from step 1 (a contract addition: `Program.sources`, opaque to the
machine, passed back with each fault). Then the CNC screen can say "Bearing bores,
the second circle" and link to the part.

- Until then the agent's reason keeps its G-code line, which is right for the
  command line.

### 5. Catching it as it is typed (explore)

The checks already run on every edit, a moment later, on the server. What could be
nearer still:

- **Mark the field,** not only the row: an arc's centre boxes in red, with the
  message beside them. Needs the fault to name the field. Small, after step 2.
- **Show it on the drawing:** the bad arc drawn in red in the live preview. The
  preview already has ids on every shape.
- **Offer the fix:** for an arc, "Move the centre to (3.000, 2.058)", worked out by
  the same function that puts right an arc a little out (`close_arc_center`).
  Likely the most useful thing here: 17 real parts have such an arc.
- **Not proposed:** a second copy of any check in JavaScript. The list is the one
  place; the browser asks the server, as it does now.

## Tasks

- [x] The engine's list of what wrote each line; tests (every kind of cut, each
      lead-in, both dialects, with and without subroutines, the whole proving set)
- [x] `ProgramIssue` carries the source; `program_issues` passes it on; one message
      per operation; tests that a fault names the right operation
- [x] Seen on the part screen, in a browser: the arc fault opens its path. An
      operation with an error is pink
- [x] Messages rewritten in the list; `about` on `Check`; the site adds where to go
- [x] A fault with an arc names the point of the path it is drawn to: by where
      the fault is, not by its line (for Mach3 the arcs are in a subroutine)
- [x] `README-GCODE.md` and `README-PARTS.md`, for steps 1 and 2 (again with step 3's wording)
- [ ] Later, with unit 08: `Program.sources`, and the CNC screen's link to the part
- [ ] Explore: the field marked, the drawing marked, the offered fix for an arc

## Open questions

- Should a fault the student cannot fix (the machine's top speed) be shown to them
  at all, or only to a mentor? Proposed: shown, worded "ask a mentor". The job is
  blocked either way, and they should see why.
- ~~One message per operation?~~ Yes: see step 2.

## Found on the way

- **With subroutines on, a hole over the hollow of a tube was drilled anyway.**
  `_generate_drill_with_subroutines` went through the operations as given, not
  the holes left after `filter_operations_for_tube`. Fixed: a row with a hole left
  out is drilled hole by hole; a whole row is still a loop.

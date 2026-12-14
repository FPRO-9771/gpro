# Plan: Checks That Point at the Operation

**Status:** Proposed 14 December 2026. Nothing built. Lives on the
`machine-control-plans` branch with the checks it is about · **Priority:** after
machine-control unit 07; before students meet the checks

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

`WebGCodeGenerator.generate` already builds the program cut by cut. Have it keep,
beside the lines, **a map from line number to the operation and point** that wrote
it (the ids are already in what the engine is given). `GenerationResult.sources`.
Not in the G-code: no comments, ever.

- For Mach3, a line in a subroutine belongs to the call that ran it, which the
  reader already works out.
- Header and footer lines belong to no operation.

### 2. A fault carries where it is

`ProgramIssue` gains the operation and point ids, looked up from the map by its
line. `program_issues` passes them on, and the part screen's validation list does
the rest with no change: click, the row opens, marked red.

### 3. Messages in the part screen's words

Each check's message is rewritten once, in the list, for someone looking at
operations and points:

| Today | Proposed |
|-------|----------|
| An arc ends 0.0600 inches off its circle: its centre is not the same distance from both its ends | This arc's centre is not the same distance from both its ends (out by 0.06"). Check the centre and the two points |
| Z goes to -0.3750, deeper than the stock and its allowance (-0.2250) | This cut goes 0.375" deep. The stock is 0.125" thick, and 0.1" below it is the most allowed |
| Spindle speed 3000 is outside the machine's range (6000 to 24000 RPM) | The spindle speed for this material and tool is 3000 RPM. The machine runs from 6000 to 24000. Change it in Settings > Materials |

- **A check may say what kind of thing it is about** (`about`: an operation, the
  cutting parameters, the shop's settings, the machine), so the screen can offer
  the right link. One field on `Check`.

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

- [ ] The engine's map from line to operation and point; tests
- [ ] `ProgramIssue` carries the ids; `program_issues` passes them on; a test that
      each check's fault opens the right row
- [ ] Messages rewritten in the list; `about` on `Check`
- [ ] `README-GCODE.md` and `README-PARTS.md`
- [ ] Later, with unit 08: `Program.sources`, and the CNC screen's link to the part
- [ ] Explore: the field marked, the drawing marked, the offered fix for an arc

## Open questions

- Should a fault the student cannot fix (the machine's top speed) be shown to them
  at all, or only to a mentor?
- When one fault is on thirty lines of one operation, and another operation has
  the same fault: one message per operation?

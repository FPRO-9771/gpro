# UX Sub-plan 6: The Part Screen

**Status:** Built (7 December 2026): stages A, B and C. Not yet used by students; see
"What was built" for where it differs from the plan and what is left.

The big rework: one screen per Part, with its jobs, operations and points in an
accordion on the left and one live preview of the whole part on the right. It replaced
the placeholder part page from 05 and retired the per-job editor
(`templates/project/edit.html`, `static/js/project-editor.js`).

Showing other people's and Claude's edits live, and the comments panel, come after this
in [../foundation.md](../foundation.md).

It is large. It is written as three stages that each leave the app working, so it can
be one long session or three.

## What was built (7 December 2026)

How it works is in `docs/architecture/README-UI.md` ("Part Screen", "Part Editor"),
`README-OPS.md` and `README-SERVER.md`; how to use it is in
`docs/usage/README-PARTS.md`.

A mock-up was built first (`static/mockups/part-screen.html`, on real parts and the
real drawing), agreed on 7 December, then built as the screen and deleted.

- **Drawing:** `PreviewService` draws any number of jobs on one SVG with `data-job`,
  `data-op` and `data-point`; ops `preview_part` and `validate_part` take unsaved jobs.
- **Screen:** `templates/part/view.html` and `PartEditor`, `PartTree`, `PartPreview`
  (`static/js/part-editor*.js`). Inline editing at all three levels, explicit Save,
  live drawing, eye toggles, pointing in both directions, zoom / pan / fit.
- **Validation says where:** `validate_part` returns each problem with its operation
  and point; rows are marked and the list links to them.
- **Reordering:** dragging at three levels and between lists of the same type;
  Alt+Up / Alt+Down; Run earlier / Run later on the job menu.
- **Removed:** the old editor's template and script, `validation.js`, the
  `coord_input`, `pattern_fields` and `lead_in_fields` partials, and the routes for
  renaming, moving and deleting a job (the editor uses the ops).

Decisions made, where they differ from the plan below:

1. Row density is compact; hold time, lead-in and repeat are behind a gear.
2. Job name and tool are fields at the top of the open job, not a menu item.
3. Save and Discard sit bottom left: bottom right covered the validation list.
4. Compensation reads "Tool runs: Inside / Outside / On the line".
5. A new point starts as a copy of the one above, so the drawing never breaks.
6. A sheet has no size, so its outline is the machine bed. Holes are drawn at the
   drill's size.
7. The view stays put while editing; it does not refit as the part grows. **Fit** refits.
8. Cut order numbers and coordinates hide when an inch is under 60 px on screen.
9. Field format is checked in the tree (blank or not a number); bounds and tool fit
   come from `validate_part`. There is no separate client-side validation module.
10. The lead-in partial was not reused: the settings are three fields in a row.
11. Duplicate, move and delete a job go through `API.op` and reload the page.
12. A path's problems name the operation, not the point: compensation moves and can
    add points, so they don't map back one to one.
13. A modal that holds a form (Edit Part, New Job, Move to part) asks to save first
    before it opens, rather than on top of the filled-in form.
14. Changing a job's face on a tube part shows that face. An empty job starts open.
15. Lead-ins are drawn for circles and hexagons as well as paths (asked for on 7
    December), and come from the engine (`WebGCodeGenerator.plan_cut`), not from a
    second calculation in the preview. This made two engine problems visible, which
    led to the Trace lead-in (see "Done so far" in [../README.md](../README.md)).

Left to do:

- **Touch.** Dragging rows uses SortableJS, which handles touch; panning the drawing
  uses pointer events; neither was tried on a tablet.
- **SortableJS is loaded from a CDN,** like Bootstrap. Vendor it if the shop machine
  is ever offline.

## Goal
## Goal

- See every job of a part on one drawing, with one origin.
- Edit jobs, operations and points in place, and watch the drawing change.
- Reorder by dragging. Show, hide and highlight any job, operation or point.

## Background

- `Part` has ordered `Job`s; each Job has a type, a tool and `operations`: an ordered
  list of type + shared settings + points (`web/ops/operations.py`,
  `docs/architecture/README-DATA.md`).
- Today's editor is one class of ~1,500 lines built around a single project and a
  modal per operation type. Modals hide the preview.
- `PreviewService.generate_svg` (`web/services/preview_service.py`) draws one
  job's operations with no ids on the SVG elements. `preview_job` and `validate_job`
  accept unsaved operations.
- Existing pieces to reuse: `partials/coord_input.html`, `pattern_fields.html`,
  `lead_in_fields.html`, `unsaved_indicator.html`; `api.js`, `validation.js`,
  `unsaved-changes.js`, `notify.js`.
- Messages and confirmations go through `Notify` (toasts, `Notify.confirm`,
  `data-confirm` on forms, `data-download` on download links). No `alert()`,
  `confirm()` or inline banners.
- `static/js/materials-compare.js` is a working example of the state approach wanted
  here: `saved` and `current` copies, everything else derived, hints updated in place
  while typing.

### Problems in today's editor to design out

Found by using the current editor in December 2026:

- The preview is empty until "Refresh Preview" is clicked, and adding, editing or
  deleting an operation does not refresh it (only reorder and duplicate do).
- The preview draws the whole 25 x 32 in bed at a fixed size in a much smaller panel,
  opening on the top-left corner, so the origin and most of a tall part are off screen.
  There is no stock outline and no fit-to-part. At 50% zoom the labels are unreadable.
- Coordinate labels and hole numbers overlap each other.
- **Validation checks the saved project, not what is on screen.** An unsaved edit that
  sent a profile through a cutout still showed "All validations passed". Validation on
  this screen must take the unsaved state (as `preview_project` already does).
- Validation does not notice a path crossing another cut.
- A line cut's row says only "10 points [exterior] *"; the `*` means a manual lead-in
  override and nothing explains it.
- Line paths have no "closed" option (the first point is retyped at the end), and arcs
  need a hand-typed centre.
- Changing the project type wipes every operation.
- One plate's 114 holes took 29 separate drill operations, each through a modal.
- Overlaying "Base Plate Cut Real" and "Base Plate Holes" shows holes on the edge of
  the large cutout: the two were designed apart and don't agree.

## Screen layout

```
[<- Parts]  Base Plate   Aluminum 1/4"  · Shooter · 2027      [Edit] [Download] [...]  [+ New Job]
+--------------------------------------+---------------------------------------------+
| v (eye) 1 Drill   #7 drill      [..] |  Preview        Coords [off v]   - 100% +   |
|   v (eye) Mounting holes  6 pts      |                                             |
|        ::  x [1.000] y [1.000]   x   |                                             |
|        ::  x [5.000] y [1.000]   x   |            (whole part, colour per job)     |
|        [+ point] [+ pattern]         |                                             |
|   > (eye) Bearing holes   2 pts      |                                             |
|   [+ operation]                      |                                             |
| > (eye) 2 Cut     1/4" end mill      |  Validation: 1 warning                      |
+--------------------------------------+---------------------------------------------+
                                                     [Unsaved changes  Save  Discard]
```

- **Header:** name, then material, category, season as plain text. **Edit** opens the
  part modal from 05. **Download** is `download_part`. The "..." menu holds Duplicate
  and Delete. **New Job** opens the New Job modal from 05.
- **Left:** jobs accordion. **Right:** preview, sticky, with validation under it.
  Stacked on small screens.

## Approach

### Operations are groups of points (built)

"Open an operation to see its points" only fitted line cuts in the old model, where
each drilled hole was its own operation. An operation is now **type + shared settings +
a list of points**:

| Type | Shared settings | A point is |
|------|-----------------|------------|
| `drill` | label | a hole: `single` (x, y) or a pattern row (`linear` / `grid`) |
| `circle` | label, diameter, compensation, hold time, lead-in | a centre, or a `linear` row |
| `hexagon` | label, flat-to-flat, compensation, hold time, lead-in | a centre, or a `linear` row |
| `line` | label, compensation, hold time, lead-in, pattern | a path vertex; `arc` rows add centre and direction |

- `Job.operations` is an ordered list of these, each with a stable `id`; each point
  also has an `id`. Typed pydantic models in `web/ops/operations.py`.
- A drill job holds drill operations; a cut job holds circle, hexagon and line
  operations.
- `OperationService.to_engine` (`web/services/operation_service.py`) flattens the list
  into the four lists the engine takes. The engine did not change.
- **Order:** the engine runs all circles, then hexagons, then lines. Operations are
  sorted that way on save, so the list shows the run order. Honouring free order is
  under "Later".
- Existing data was migrated with identical G-code; neighbouring holes, circles and
  hexagons with the same settings were merged into one operation.

### Editor state and saving

- One `PartEditor` controller holds the whole part (jobs, operations, points) in
  memory. Split by concern into a few files rather than one: state and save, accordion
  rendering, preview. Every edit updates state, marks dirty and schedules a preview.
- **Explicit Save** for the whole part, using the existing unsaved-changes indicator
  and guard. Nothing half-edited reaches the machine: Download saves first, or is
  blocked while invalid.
- Save is one op, `save_part_jobs` (part id, full ordered jobs with operations), so a
  save is all-or-nothing. Structural actions outside the editor's state (new job,
  delete job, move job, edit part) ask to save first if dirty.

### Accordion

- **Job row:** eye toggle, run-order number, name, type badge, tool, operation count,
  colour swatch matching the preview. Body: tool select, tube options when the material
  is a tube, then its operations and "+ operation" (types allowed by the job type).
  Menu: rename, duplicate, move to part, delete.
- **Operation row:** eye toggle, label, summary ("6 holes", "⌀0.500 interior, 2
  places"). Body: shared settings inline, then point rows, then "+ point" and
  "+ pattern". Lead-in overrides and hold time go behind a small settings button
  (popover or modal using `lead_in_fields.html`), since they're rarely changed.
- **Point row:** drag handle, x and y inputs (`coord_input.html`), delete. A pattern
  row shows its start, spacing and count inline. An arc row expands to centre and
  direction. Tab and Enter move through fields; Enter on the last row adds a point.
- Inline validation beside the field (`validation.js` for format, server validation
  for bounds and tool fit).
- Accordion open/closed state and visibility toggles are view state: kept in
  `localStorage` per part, not saved to the part.

### Preview

- New op `preview_part` (part id, optional unsaved jobs, coords mode) returns one SVG
  for all jobs. Rendering stays on the server so compensation and arc maths live in
  one place.
- `PreviewService` is refactored so the stock, grid and axes are drawn once, then each
  job is drawn as `<g data-job="...">`, each operation as `<g data-op="...">` inside
  it, and each point's shape carries `data-point="..."`. Colour per job, with the
  same colour on the job row.
- **Live:** on any edit, debounce ~300 ms, call `preview_part` with the unsaved state,
  swap the SVG, keep zoom and scroll. Cancel the in-flight request when a newer one
  starts. A failed render (mid-typing) keeps the last good drawing and shows a quiet
  note.
- **Toggles:** the eye on a job or operation adds a class that hides the matching
  group. No re-render.
- **Hover:** hovering a job, operation or point row adds a highlight class to the
  matching SVG elements and dims the rest. Hovering a shape in the preview highlights
  its row; clicking it opens and scrolls to it.
- Keep zoom controls and the coords selector from today's editor.
- Validation runs per job (`validate_job` on unsaved state, or a `validate_part` op)
  and is listed under the preview, grouped by job, each message linked to its row.

### Drag reordering

- SortableJS (vendored in `static/vendor/`, or CDN like Bootstrap), with a handle so
  inputs stay usable. It handles nested lists and touch.
- Three levels: jobs within the part (run order), operations within a job, points
  within an operation. Also allow dragging a point to another operation of the same
  type, and an operation to another job of the same type.
- A drop updates state, marks dirty and re-renders the preview. Keep the up/down
  keyboard alternative on each row's menu.

## Stages

**A. Layout and combined preview.** New part screen with the jobs accordion and
`preview_part`, toggles and hover at job and operation level. Operations keep today's
shape and are still added and edited with today's modals, moved onto this page. Per-job
editor page retired. This already delivers "one part, one drawing".

**B. Operations as points, inline editing.** Schema change, adapter and data migration;
point rows; inline settings; modals removed; point-level hover; inline validation.

**C. Drag reordering.** SortableJS at all three levels, cross-container moves.

## Tasks

Stage A
- [x] `PreviewService`: draw many jobs into one SVG with `data-job` / `data-op` groups
      and per-job colours.
- [x] `preview_part` op (accepts unsaved jobs); add to MCP allow list; tests.
- [x] `validate_part` op (accepts unsaved jobs); tests.
- [x] Mock-up reviewed and agreed, then deleted.
- [x] `save_part_jobs` op; tests.
- [x] Part screen template and `PartEditor` (state, accordion, preview modules).
- [x] Debounced live preview with request cancelling; zoom and coords carried over.
- [x] Eye toggles and hover highlight for jobs and operations, both directions.
- [x] ~~Existing operation modals working from the part screen.~~ Skipped: stages A
      and B were built together, so the modals were never moved.
- [x] Preview shows the stock outline and an origin marker, and has the view that
      fits the part (`data-fit`). A sheet has no size of its own, so its outline is
      the machine bed.
- [x] Remove `templates/project/edit.html`, `project-editor.js`, the job editor route.

Stage B
- [x] Typed operation and point models; `Job.operations` as an ordered list.
- [x] Adapter to engine inputs; data migration; identical-G-code test.
- [x] Preview: `data-point` on each point's shape; pattern rows expand to many shapes
      sharing the row's id.
- [x] Point rows, pattern rows, arc rows; inline operation settings; settings popover.
- [x] Keyboard flow (Tab, Enter adds a point).
- [x] Inline validation; validation list linked to rows.
- [x] Remove the operation modals and now-unused partial code.

Stage C
- [x] Add SortableJS; drag handles at three levels; cross-container rules.
- [x] Keyboard move up/down on each row.

Throughout
- [x] Docs: `README-UI.md`, `README-DATA.md`, `README-OPS.md`,
      `docs/usage/README-PARTS.md`, `CLAUDE.md` file lists.

## Later

- **Profile-last warning:** flag a through-cut profile that isn't the last thing to
  run, since the part comes loose once it's cut out.
- **Free cut order inside a job:** make the engine honour the operation list order
  instead of circles, then hexagons, then lines.
- **One file with a tool-change pause** (`M0`/`M6`) as an alternative to one program
  per job. Depends on how the team changes tools.
- **Tool-width toolpath in the preview,** so students see what actually gets removed.
- **Click the preview to add a point; drag points to move them.** Probably needs the
  preview drawn in the browser. Decide once this screen is in students' hands.
- **Undo/redo.**

## Open questions

Defaults below are what gets built unless changed.

- **Explicit Save or autosave?** Default: explicit Save for the whole part. Autosave
  is smoother, but there is no way to discard or undo until part history exists.
- **Cut order inside a job.** Default: keep the engine's order (circles, hexagons,
  lines) and show operations in that order, with dragging limited to within a type.
  Honouring free order means an engine change and is worth doing, but separately (see
  Later).
- **Mock-up first?** Yes (decided 7 December); done.
- **Tube parts.** Jobs on different faces don't share a 2D drawing. Default: the
  preview draws jobs that share the part's first job's orientation, and lists the
  others as "other face" with a switch.
- **Per-operation tool.** Not in this model: one tool per job. A different tool means
  a new job.

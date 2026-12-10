# Plan: UX Redo

**Status:** In progress: 05 and 06 built (7 December 2026) · **Priority:** 1

## Goal

Make it fast for students to design a part and check it on screen before cutting.
Fewer pages, fewer clicks, no mental math, no copy/paste between screens.

## What's painful today

1. **Drill and cut are separate projects.** A plate with a profile and holes is two
   unrelated projects, each with its own origin. Lining them up takes finesse and students
   struggle.
2. **Input → save → go view the picture → come back → edit.** There's no live feedback
   while entering points.
3. **Tool parameters are hard to see.** Feeds and speeds live in Settings → Materials;
   from a project it takes several clicks to see (or change) what will actually run.
4. **Rounded corners need hand math.** Students compute arc points or guess and check.

## Principles

- **The picture is always on screen.** Every edit updates the preview immediately.
- **One part, one origin.** Everything that gets cut from one piece of stock lives
  together.
- **Show the numbers that will run.** Resolved feeds and speeds visible in the editor.
- **The system does the geometry.** Students describe intent (radius, fillet), not
  coordinates of arc endpoints.
- **Keep the engine.** The UX layer produces the same operation dicts the engine
  already consumes; new shapes compile down to existing line/arc/circle operations.

## The model

**Part → Job → operations → points.** A Part is one piece of stock, in a category and a
season. It has ordered Jobs; a Job is one tool and one G-code program (drill or cut).
A Job has operations, and an operation is a type, its settings and a list of points.
All jobs of a part share one origin and one drawing.

## Sub-plans

| Order | Sub-plan | Fixes | Size |
|-------|----------|-------|------|
| 1 | [05-parts-and-home.md](05-parts-and-home.md): Part → Job model, categories, seasons, migration, new home screen. **Done** | Pain 1 | Medium |
| 2 | [06-part-screen.md](06-part-screen.md): the part screen, a jobs / operations / points accordion with a live combined preview | Pains 1, 2 | Large |
| 3 | [02-inline-tool-params.md](02-inline-tool-params.md): feeds and speeds panel per job | Pain 3 | Small |
| 4 | [04-shapes-and-fillets.md](04-shapes-and-fillets.md): rounded rectangles, corner fillets | Pain 4 | Medium |

05 and 06 are each written to be done in their own session. Showing edits made by
others (including Claude via MCP) live, and comments, come after 06 in
[../foundation.md](../foundation.md).

## Done so far

- **Compare Materials** (Settings > Materials > Compare All) covers the library half of
  pain 3: all feeds, speeds and depths side by side, editable, with the pass counts the
  machine will run. The editor half is still [02-inline-tool-params.md](02-inline-tool-params.md),
  which now has less to build (see its Background).
- **Shared UI pieces** the new screens should use, not rebuild:
  - `Notify` (`static/js/notify.js`) for every message and every "are you sure?".
  - `partials/unsaved_indicator.html` with `UnsavedChanges` for the save/discard box.
  - The pattern in `static/js/materials-compare.js`: keep `saved` and `current` copies
    of the data, derive everything else (dirty state, hints, the save payload) from
    them, and update hints in place on every keystroke.

## Technology

Stay on Flask + Jinja + Bootstrap + vanilla JS for now. The live preview can reuse the
server SVG endpoint (fast enough with debouncing). Moving preview rendering to the
browser (canvas/SVG in JS) is a later option if we want drag-to-edit points — note it,
don't start there.

## Open questions

- Who's using it and where: team laptops in the shop? Touchscreen? (Where it is
  hosted is settled: https://cnc.fpro.team, on Google Cloud Run; `docs/deploy.md`.)
- Is there value in a separate "design" vs "machine" view, or is one screen enough?

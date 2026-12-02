# Plan: UX Redo

**Status:** Builds on [../foundation.md](../foundation.md) · **Priority:** 2

## Goal

Make it fast for students to design a part and check it on screen before cutting.
Fewer pages, fewer clicks, no mental math, no copy/paste between screens.

## What's painful today

1. **Drill and cut are separate projects.** A plate with a profile and holes is two
   projects, each with its own origin. Lining them up takes finesse and students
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

## Phases (sub-plans)

| # | Sub-plan | Fixes | Size |
|---|----------|-------|------|
| 1 | [01-live-editor.md](01-live-editor.md) — side-by-side editor with live preview | Pain 2 | Small–medium |
| 2 | [02-inline-tool-params.md](02-inline-tool-params.md) — feeds/speeds panel in editor | Pain 3 | Small |
| 3 | [03-part-model.md](03-part-model.md) — Part with multiple tools/operations | Pain 1 | Medium–large |
| 4 | [04-shapes-and-fillets.md](04-shapes-and-fillets.md) — rounded rectangles, corner fillets | Pain 4 | Medium |

The Part schema, migration and versioning come from [../foundation.md](../foundation.md),
so the editor is built once, directly on Parts. Sub-plans 1–3 then land together as
"the new editor"; sub-plan 3 covers the Part-specific UX and output on top of the
foundation's data model. The editor also shows edits made by others (including Claude
via MCP) live, using the foundation's change events.

## Technology

Stay on Flask + Jinja + Bootstrap + vanilla JS for now. The live preview can reuse the
server SVG endpoint (fast enough with debouncing). Moving preview rendering to the
browser (canvas/SVG in JS) is a later option if we want drag-to-edit points — note it,
don't start there.

## Open questions

- Who's using it and where: team laptops in the shop, Heroku-hosted? Touchscreen?
- Is there value in a separate "design" vs "machine" view, or is one screen enough?
- Do we migrate existing projects into Parts, or start fresh this season?

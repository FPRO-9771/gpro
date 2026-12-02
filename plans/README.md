# GPRO Plans — 2027 Season

Written December 2026, about a month before the FRC season starts. GPRO hadn't been
touched since March 2026.

## Direction

**Keep the G-code engine, rebuild the UX.**

The engine (`src/` — path generation, tool compensation, M98 subroutines, safety feed
adjusters; ~4k lines, 440 passing tests) is mostly sound. Its problems are specific,
fixable bugs, not design flaws. The user-facing side — the data model and the editor —
is where the students struggle, and that's what gets rebuilt.

A full rewrite a month before season would risk shipping a v2 nobody trusts yet while
v1 still has a bit-breaking bug.

## The plans

| Plan | What | Status | Priority |
|------|------|--------|----------|
| [gcode-fixes.md](gcode-fixes.md) | Engine bug fixes: helical lead-in breaking bits, big circles failing | Ready to start | **1, in parallel** (separate session) |
| [foundation.md](foundation.md) | Part & operation schema, migration of existing projects, versioning & live change events, comments (accounts deferred) | Ready to start | **1, first new work** |
| [ux-redo/](ux-redo/README.md) | Live editor, inline tool settings, multi-tool Parts, shapes & fillets | Builds on foundation | 2 |
| [mcp-access.md](mcp-access.md) | Full MCP access for everyone: Claude can design, render, validate, generate and discuss parts | Builds on foundation | 3 |
| [dxf-import.md](dxf-import.md) | Import flat parts from Onshape as DXF into operations | Builds on foundation | 4 |
| [machine-control.md](machine-control.md) | GPRO talks directly to the CNC ("print" button) | **Ambition**, blocked on replacing the interface board | 5 |

## Suggested order

Two tracks run in parallel:

- **Engine track: G-code fixes.** The helical lead-in generates invalid arcs that cut
  through solid material. Self-contained in `src/`; land it before anyone cuts metal.
- **App track:**
  1. **Foundation.** One Part/operation schema that the UI, MCP and DXF import all
     share, migration of existing projects into Parts, and part versioning/change events. Everything else
     builds on it, so it goes first to avoid building the editor twice.
  2. **UX: Part model + live editor + inline tool panel.** The editor built directly
     on the new schema, showing changes (including Claude's) live.
  3. **MCP access.** Thin tools over the same services; render-for-review; comments.
     Can start as soon as the foundation services exist, in parallel with the editor.
  4. **UX: shapes & fillets.** New operation types in the schema.
  5. **DXF import.** Produces a Part in the same schema.
  6. **Machine control.** Only once a new interface board is installed.

## Conventions for these docs

- Each plan has: Goal, Background, Scope, Approach, Tasks (checkboxes), Open questions.
- Check off tasks as they land; note the PR next to the task.
- When a plan is done, mark its status here rather than deleting it.

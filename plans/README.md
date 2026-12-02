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
| [gcode-fixes.md](gcode-fixes.md) | Engine bug fixes — helical lead-in breaking bits, big circles failing | Ready to start | **1 — do first** |
| [ux-redo/](ux-redo/README.md) | Live editor, inline tool settings, multi-tool Parts, shapes & fillets | Ready to start | 2 |
| [dxf-import.md](dxf-import.md) | Import flat parts from Onshape as DXF → operations | After UX Part model | 3 |
| [mcp-access.md](mcp-access.md) | Full MCP access: an AI assistant can design, preview, validate and generate parts | Design with Part model, build after | 3 |
| [machine-control.md](machine-control.md) | GPRO talks directly to the CNC ("print" button) | **Ambition** — blocked on replacing the interface board | 4 |

## Suggested order

1. **G-code fixes.** Safety first: the helical lead-in is generating invalid arcs that
   cut through solid material. Small, contained, should land before anyone cuts metal.
2. **UX phase 1 — live editor + inline tool panel.** Biggest day-to-day win for the
   least work; preview endpoint already accepts unsaved data.
3. **UX phase 2 — Part model.** One part, one origin, drill + mill together.
4. **UX phase 3 — shapes & fillets.** Rounded rectangles, corner fillets.
5. **DXF import.** Builds on the Part model (one DXF → one Part with drill + cut ops).
6. **MCP access.** Design the operation schema with the Part model so UI, DXF import
   and MCP share it; build the MCP server once the Part model is in.
7. **Machine control.** Only once a new interface board is installed.

## Conventions for these docs

- Each plan has: Goal, Background, Scope, Approach, Tasks (checkboxes), Open questions.
- Check off tasks as they land; note the PR next to the task.
- When a plan is done, mark its status here rather than deleting it.

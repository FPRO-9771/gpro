# UX Sub-plan 2: Inline Tool Parameters

**Status:** Ready to start

## Goal

While editing a project, see (and adjust) the exact feeds, speeds and depths that will
run, without leaving the page.

## Background

- Parameters come from `Material.gcode_standards` JSON, keyed by tool type then tool
  size as a string (`web/models.py`). Lookup: material + tool → params.
- `GET /api/materials/<id>/gcode-params` already exists (`web/routes/api.py`).
- Safety settings (first-pass factor, arc/corner slowdown, helix pitch, stepdown limit)
  are in General Settings and modify the effective feed. Students currently can't see
  the combined effect.

## Approach

- A "Tool & Cutting" panel in the editor, always visible, showing for the selected
  material + tool:
  - spindle speed, feed rate, plunge rate, pass depth / peck depth
  - number of passes for this material thickness
  - **effective** feeds after safety adjustments (e.g. "first pass 21 in/min, arcs 24")
  - warnings (stepdown too aggressive, missing params for this tool size)
- Changing material or tool in the editor updates the panel and the preview live.
- Allow a **per-project override** of any value, clearly marked as overridden, with
  "reset to library" and "save to library" actions.
- If the material has no params for the chosen tool, say so plainly with a link/inline
  form to add them, instead of failing at generate time.

## Tasks

- [ ] Panel partial + JS, fed by the existing gcode-params endpoint.
- [ ] Server helper that returns effective feeds (reuse `src/utils/safety` coordinator,
      don't duplicate the math in JS).
- [ ] Per-project override storage (JSON field on project/part) and engine plumbing.
- [ ] "Save to library" action writing back into `gcode_standards`.
- [ ] Tests for override precedence and effective-feed calculation.

## Open questions

- Who may "save to library"? With no accounts yet (see ../foundation.md), anyone in
  the UI can; for MCP it's controlled by the action registry (deny to start, see
  ../mcp-access.md). Revisit when accounts land.

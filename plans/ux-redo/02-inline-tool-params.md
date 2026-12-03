# UX Sub-plan 2: Inline Tool Parameters

**Status:** After the part screen ([06-part-screen.md](06-part-screen.md))

## Goal

While editing a job on the part screen, see (and adjust) the exact feeds, speeds and depths that will
run, without leaving the page.

## Background

- Parameters come from `Material.gcode_standards` JSON, keyed by tool type then tool
  size as a string (`web/models.py`). Lookup: material + tool → params.
- The `get_cutting_params` op (`web/ops/gcode.py`) returns the parameters for one
  material + tool: `API.op('get_cutting_params', {material_id, tool_id})`.
- Safety settings (first-pass factor, arc/corner slowdown, helix pitch, stepdown limit)
  are in General Settings and modify the effective feed. Students currently can't see
  the combined effect.
- **Already built (December 2026, with Compare Materials):**
  - The parameter fields, labels and units are defined once: `CUTTING_PARAMS` and
    `TOOL_TYPE_INFO` in `src/constants.py`. The panel should take its rows from there
    (the `get_cutting_params_table` op returns them as `tool_types`).
  - `GCodeService.get_cut_depth(material, is_drill, tip_compensation)` gives the depth
    the tool is driven to: thickness plus the cut-through buffer for end mills, plus
    tip compensation for drills. The number of passes is
    `calculate_num_passes(that depth, pass depth)`. Use it; don't divide by the bare
    thickness.
  - `update_cutting_params` changes individual values, all-or-nothing, and refuses a
    material and tool pair left half set. That is "save to library".
  - The Compare Materials screen is the place to send someone when a pair has no
    parameters.

## Approach

- A "Tool & Cutting" panel in each job's body on the part screen, showing for the
  part's material + the job's tool:
  - spindle speed, feed rate, plunge rate, pass depth / peck depth
  - number of passes for this material thickness
  - **effective** feeds after safety adjustments (e.g. "first pass 21 in/min, arcs 24")
  - warnings (stepdown too aggressive, missing params for this tool size)
- Changing the part's material or the job's tool updates the panel and the preview live.
- Allow a **per-job override** of any value, clearly marked as overridden, with
  "reset to library" and "save to library" actions.
- If the material has no params for the chosen tool, say so plainly with a link/inline
  form to add them (or a link to Compare Materials), instead of failing at generate time.
- If the material has no thickness stored, say so: the engine silently assumes 0.125".

## Tasks

- [ ] Panel partial + JS, fed by the existing `get_cutting_params` op.
- [ ] Server helper that returns effective feeds (reuse `src/utils/safety` coordinator,
      don't duplicate the math in JS).
- [ ] Per-job override storage (JSON field on Job) and engine plumbing.
- [ ] "Save to library" writing back into `gcode_standards`, using the existing
      `update_cutting_params` op.
- [ ] Tests for override precedence and effective-feed calculation.

## Open questions

- Who may "save to library"? With no accounts yet (see ../foundation.md), anyone in
  the UI can; for MCP it's controlled by the allow list in
  `web/ops/mcp_allowlist.py` (denied today, see ../mcp-access.md). Revisit when accounts land.

# Plan: MCP Access

**Status:** Builds on [foundation.md](foundation.md) · **Priority:** 3 (can run in
parallel with the new editor once foundation services exist)

## Goal

Make GPRO fully usable through MCP (Model Context Protocol), **for everyone on the
team, students included**. Part of the program is teaching students to work with AI,
so an assistant like Claude should be able to do anything a student can do in the UI
(subject to the action registry below): look up materials and tools, create and edit
parts, render and review them, validate, generate G-code, and discuss the part in
comments.

### The loop we want

1. A student asks Claude: *"Make a 6 × 4 aluminum plate, 1/4" thick, 0.25" corner
   radius, with four #10 clearance holes 0.5" in from each corner."*
2. Claude creates the Part through MCP. Students with the part open in GPRO **watch it
   appear live** in the editor.
3. Claude **renders the drawing** and looks at it to check its own work, and runs
   validation.
4. Students review on screen and **leave comments** ("holes should be 0.75 in from
   the edge", or pinned to an operation).
5. Claude reads the comments, makes changes, replies, and resolves them.
6. A student (a person, not the AI) runs the job.

## Decisions (from discussion)

- **Everyone uses MCP**, students and mentors.
- **Connects to the live app**, the same deployed GPRO students use in the browser.
  No local install; remote MCP is the primary target.
- **MCP edits show up live** in any open editor, and **comments** are the channel
  between students and Claude.
- **A dedicated render tool** returns the drawing to Claude as an image for review.
- **No user accounts yet.** GPRO keeps its open/shared login. What MCP may do is
  controlled by an **action registry** (allow list), not by user roles.

## Principles

- **Same service layer, no second implementation.** MCP tools are thin wrappers over
  `web/services/`, as the Flask routes are. Logic now in routes or JS moves down into
  services first.
- **One operation schema**, the pydantic models from [foundation.md](foundation.md).
  MCP tool input schemas are generated from them, not hand-copied.
- **Intent-level inputs.** Same high-level shapes students use (rounded rectangle,
  fillet radius, bolt circle), not just raw coordinates.
- **Claude can see what it made.** Rendered images plus structured validation results.
- **Same rules as the UI.** Every write goes through the same validation and version
  checks, and is attributed ("Claude (robotics laptop 3)").
- **Default deny.** MCP can only do what the registry explicitly allows.
- **A human starts the cut.** MCP never moves the machine. See Safety.

## Action registry

Every action GPRO can perform is declared **once**, in a registry. The registry is the
single place that says what an action is, how to call it, and whether MCP may use it.
Adjusting what AI can do is a one-line change.

### What an entry holds

```python
# web/actions/registry.py (sketch)
Action(
    name="add_operation",
    description="Add an operation (drill, circle, rounded_rect, ...) to a part.",
    handler=PartService.add_operation,      # the service method; no logic here
    input_model=AddOperationInput,          # pydantic → JSON Schema for MCP
    kind="write",                           # read | write | destructive | output
    mcp="allow",                            # allow | deny
)
```

- `kind` documents risk and drives defaults and UI cues; `mcp` is the actual switch.
- The **MCP server is generated from the registry**: it registers one MCP tool per
  action with `mcp="allow"`, using the action's description and input schema. Denied
  actions **don't appear in the tool list at all**, and are also refused at call
  time as a second check.
- **New actions default to `deny`.** Adding a service method never silently exposes
  it to AI.
- The REST API can be generated from (or at least checked against) the same registry,
  so UI and MCP can't drift apart.

### Where the allow list lives

- **Start:** in code (a single `MCP_POLICY` dict or the `mcp=` field per entry),
  changed by a commit. Easy to review: a diff shows exactly what AI gained or lost.
- **Later (optional):** a mentor-only Settings page to toggle actions at runtime,
  stored in the DB and overriding code defaults, with a log of who changed what.
- **Possible extension:** a third mode, `propose`. The MCP call creates a pending
  change that shows in the editor for a person to Accept or Reject. Useful for
  actions we want AI to suggest but not apply (e.g. library edits).

### Starting policy

| Action | Kind | MCP | Why |
|--------|------|-----|-----|
| `list_materials`, `get_material`, `list_tools`, `get_cutting_params` | read | allow | Needed to design anything |
| `list_parts`, `get_part`, `get_part_history` | read | allow | |
| `render_part`, `validate_part` | read | allow | Core of the review loop |
| `create_part`, `update_part`, `duplicate_part` | write | allow | |
| `add_operation`, `update_operation`, `remove_operation`, `reorder_operations` | write | allow | Version-checked, logged, undoable |
| `undo_last_change` | write | allow | Claude can back out its own change |
| `list_comments`, `add_comment`, `resolve_comment` | write | allow | The student ↔ Claude channel |
| `generate_gcode` | output | **decide** | Harmless (running is the risk), but may be worth keeping human as a teaching moment |
| `delete_part` | destructive | deny | |
| `create_tool`, `update_cutting_params` | write (library) | deny (later: propose) | Shared library affects every part |
| General/machine settings | write (settings) | deny | |
| Migration: `list_migrated_parts`, `suggest_part_pairs`, `combine_parts` | write | allow **during migration only** | See [foundation.md](foundation.md) |
| `import_dxf` | write | allow (when built) | |
| Machine status | read | deny until [machine-control.md](machine-control.md) exists | |
| Any machine motion / job start | — | **never** | Not even registered as an MCP-capable action |

## Proposed surface (details)

- **Operations** take the Part `version` they're based on and fail cleanly if someone
  else changed it.
- **`render_part`** returns a PNG of the drawing for Claude to review. Options: view
  (features / toolpath / both), highlight an operation, zoom to an operation or
  region, show dimensions, tool-colored layers. Also returns a short text summary
  (bounding box, op count, tools used).
- **`validate_part`** returns structured results tied to operation ids (bounds, tool
  fit, stepdown, missing params, op order, fillet too large…).
- **`list_comments`** filters by unresolved and by operation.
- **`generate_gcode`** returns per-tool file list, warnings, download link; optional
  inline text of one file.

### Resources

- `gpro://parts/{id}`, `gpro://parts/{id}/render.png`, `gpro://parts/{id}/gcode/{file}`
- `gpro://materials`, `gpro://tools`
- `gpro://docs/{name}`: usage docs, so the assistant knows the conventions (origin,
  inches, point-up hexagons, what interior/exterior compensation means).

### Prompts

- "Design a plate": stock → profile → holes → render → validate → summarize.
- "Address comments on this part": read unresolved comments, change, reply, resolve.
- "Review this part before cutting": validation, render, feed sanity checks.

## Rendering for review

- Built on the existing SVG preview (`web/services/preview_service.py`), so what Claude
  sees matches what students see.
- SVG → PNG on the server. matplotlib is already a dependency; `cairosvg` is cleaner
  but needs system Cairo. Check what works on Heroku.
- Make the image readable to a model: high contrast, labeled operations, optional
  dimension callouts, a scale bar, origin marker, stock outline. Iterate by actually
  asking Claude to review real parts.

## Architecture

- **Library:** official MCP Python SDK (`mcp` package, `FastMCP`), which already uses
  pydantic.
- **Transport:** Streamable HTTP served from the deployed app at `/mcp`.
  - Flask is WSGI; the MCP SDK's HTTP transport is ASGI. Options: run both under one
    ASGI server (Flask wrapped with `asgiref`'s `WsgiToAsgi`, MCP mounted at `/mcp`,
    served by uvicorn on the same dyno), or a separate Heroku app sharing the DB.
    **Spike first.**
- **Generated from the registry:** `web/mcp/server.py` loops over allowed actions and
  registers tools. No per-tool MCP code beyond the registry entry.
- **Live updates:** MCP writes go through the same services, which emit the
  foundation's change events, so open editors refresh with no MCP-specific code.
- A local stdio entry point is still handy for development and tests.
- Tests in `tests/mcp/`: every allowed action works end-to-end; every denied action is
  absent from the tool list and refused if called directly; new actions default to
  deny.

## Auth (no accounts yet)

- The endpoint is on the public internet, so it can't be open. Match today's model, a
  shared secret:
  - **MCP tokens** created on a Settings page, each with a label ("robotics laptop 3",
    "mentor Claude Code"), revocable. The label is used for attribution.
- Connecting from claude.ai / Claude Desktop as a custom connector: check the current
  connector auth requirements at build time. If OAuth is required, a minimal OAuth
  flow backed by the same tokens / shared login.
- When accounts arrive later, tokens attach to users, and the registry can gain
  per-role policies (e.g. `mcp={"student": "allow", "mentor": "allow"}`).

## Safety

- MCP never starts or moves the machine. Those actions are never MCP-capable,
  regardless of registry edits.
- No validation bypass flags. Same warnings and errors as the UI.
- All AI edits are attributed and undoable; history shows exactly what Claude changed.
- Rate limits per token, so a runaway loop can't flood a part with operations.

## Tasks

- [ ] Audit routes and `project-editor.js` for logic not yet in services; move it down.
      (Overlaps with foundation work.)
- [ ] Action registry: `Action` definition, registry module, entries for foundation
      services, default-deny, tests.
- [ ] Spike: FastMCP Streamable HTTP alongside Flask on Heroku (one dyno vs. two apps).
- [ ] MCP server generated from registry; deny = absent + refused.
- [ ] `render_part`: SVG → PNG on Heroku; readability options (labels, dims, zoom).
- [ ] MCP tokens (labeled, revocable) + connector auth.
- [ ] Verify live updates: MCP edit → open editor refreshes and highlights.
- [ ] Migration pairing session via MCP (with [foundation.md](foundation.md)), then
      switch migration actions back to deny.
- [ ] Try it with students: design 3–5 real team parts from plain-English requests,
      including a comment round-trip. Fix action descriptions and errors wherever
      Claude stumbles.
- [ ] Rate limiting.
- [ ] Later: Settings page for the allow list; `propose` mode.
- [ ] Docs: `docs/architecture/README-MCP.md` (including how to add an action and
      change its policy), and a student-facing "Using GPRO with Claude" page.

## Open questions

- `generate_gcode`: allow or keep human?
- Which clients will students mostly use: claude.ai, Claude Desktop, Claude Code?
  Determines which auth path to build first.

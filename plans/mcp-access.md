# Plan: MCP Access

**Status:** Planned · **Priority:** Design alongside UX Part model; build after it

## Goal

Make GPRO fully usable through MCP (Model Context Protocol), so an AI assistant such
as Claude can do anything a student can do in the UI: look up materials and tools,
create and edit parts, preview them, check them for problems, and produce G-code.

Example of what this should allow:

> "Make a 6 × 4 aluminum plate, 1/4" thick, 0.25" corner radius, with four #10
> clearance holes 0.5" in from each corner."

The assistant creates the Part, adds a rounded-rectangle profile and a drill pattern,
renders the preview, looks at it, fixes anything validation flags, and hands back a
link for a student to review in the live editor.

## Principles

- **Same service layer, no second implementation.** MCP tools are thin wrappers over
  `web/services/` (as the Flask routes are). If the UI can do it, it goes through a
  service method MCP can call too. Any logic currently in routes or JS moves down into
  services as part of this work.
- **One operation schema.** The Part/operation format from
  [ux-redo/03-part-model.md](ux-redo/03-part-model.md) is defined once (JSON
  Schema / dataclasses) and used by the UI, the REST API, DXF import, and MCP. MCP tool
  input schemas are generated from it, not hand-copied.
- **Intent-level inputs.** Tools accept the same high-level shapes students use
  (rounded rectangle, fillet radius, bolt circle), not just raw coordinates.
- **The assistant can see what it made.** Preview is returned as an image (PNG
  rendered from the existing SVG), plus structured validation results, so the model
  can check its own work.
- **A human signs off on cutting.** MCP can create and generate, but never moves the
  machine. See Safety below.

## Proposed surface

### Tools

| Area | Tools |
|------|-------|
| Library (read) | `list_materials`, `get_material`, `list_tools`, `get_cutting_params` (material + tool → feeds/speeds, including effective feeds after safety adjustments) |
| Library (write) | `create_tool`, `update_cutting_params` (mentor-only; see Auth) |
| Parts | `list_parts`, `get_part`, `create_part`, `update_part` (name, material, stock), `duplicate_part`, `delete_part` |
| Operations | `add_operation`, `update_operation`, `remove_operation`, `reorder_operations` |
| Check | `validate_part` (bounds, tool fit, stepdown, missing params, op order), `preview_part` (image + optional SVG; options like toolpath vs. feature view, highlight an operation) |
| Output | `generate_gcode` (returns per-tool file list, warnings, and a download link; optional inline text of one file) |
| Import | `import_dxf` (once [dxf-import.md](dxf-import.md) exists; returns the classified features for review) |
| Machine | Read-only status, only if [machine-control.md](machine-control.md) happens — see Safety |

### Resources

- `gpro://parts/{id}`, `gpro://parts/{id}/preview.svg`, `gpro://parts/{id}/gcode/{file}`
- `gpro://materials`, `gpro://tools`
- `gpro://docs/{name}`: the usage docs, so the assistant knows the conventions (origin,
  inches, point-up hexagons, compensation meanings).

### Prompts

- "Design a plate": walks through stock, profile, holes, preview, validate.
- "Review this part before cutting": validation, preview, feed sanity checks.

## Architecture

- **Library:** official MCP Python SDK (`mcp` package, `FastMCP`).
- **Phase A, local (stdio):** a `gpro-mcp` entry point that creates the Flask app
  context and calls services directly. Good for development and for Claude Code /
  Claude Desktop on a mentor's laptop pointed at a local or production database.
- **Phase B, remote (HTTP):** serve MCP over Streamable HTTP from the deployed app so
  it can be added as a connector without installing anything.
  - Flask is WSGI and the MCP SDK's HTTP transport is ASGI. Options: run both under one
    ASGI server (Flask wrapped with `asgiref`'s `WsgiToAsgi`, MCP app mounted at
    `/mcp`, served by uvicorn), or run MCP as a separate Heroku app sharing the
    database. Decide with a spike.
- MCP tools register in one module (e.g. `web/mcp/`), each a few lines calling a
  service, with tests in `tests/mcp/` that exercise tools end-to-end against the test
  database.

## Auth

- Today GPRO uses a single shared `APP_PASSWORD` session login. That doesn't suit MCP.
- Phase A (stdio): runs with local access; no extra auth.
- Phase B (remote): token-based auth at minimum (per-user or per-device API tokens,
  revocable, created on a settings page). Connecting from claude.ai as a custom
  connector likely needs OAuth; check current connector requirements at build time.
- Roles: **student** (parts, preview, generate) vs. **mentor** (library edits,
  deletes, settings). This would also give the UI the role split asked about in
  [ux-redo/02-inline-tool-params.md](ux-redo/02-inline-tool-params.md).

## Safety

- MCP never starts or moves the machine. If machine control happens, MCP gets
  **read-only** status (state, position, alarms) at most. Starting a job stays a human
  action at the machine.
- Write tools validate exactly as the UI does; no bypass flags.
- Destructive tools (`delete_part`, library writes) are mentor-only and say so in their
  descriptions so clients prompt for confirmation.
- Generated G-code from MCP is identical to UI output and gets the same warnings.

## Tasks

- [ ] Audit routes and `project-editor.js` for business logic not yet in services;
      move it down.
- [ ] Define the shared Part/operation schema (with the UX Part model work).
- [ ] PNG rendering of preview SVG for image returns (e.g. `cairosvg`, or matplotlib
      which is already a dependency). Check it installs on Heroku.
- [ ] Phase A: stdio server with library-read, parts, operations, validate, preview,
      generate tools. Tests.
- [ ] Try it: design 3–5 real team parts from plain-English requests; fix tool
      descriptions and errors wherever the model stumbles.
- [ ] Phase B spike: ASGI mount vs. separate app on Heroku.
- [ ] API tokens + student/mentor roles.
- [ ] Phase B: remote Streamable HTTP endpoint; connector setup docs.
- [ ] `import_dxf` tool once DXF import lands.
- [ ] Docs: `docs/architecture/README-MCP.md` and a usage page with example prompts.

## Open questions

- Who uses MCP: mentors only, or students too? Changes how much auth and role work
  is needed up front.
- Which clients: Claude Code, Claude Desktop, claude.ai connector? Decides whether
  Phase B (remote) is needed early.
- Should MCP edits show up live in an open editor tab (e.g. an assistant and a student
  working on the same part)? Nice to have; needs change notifications.

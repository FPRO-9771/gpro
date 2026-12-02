# Plan: MCP Access

**Status:** Builds on [foundation.md](foundation.md) · **Priority:** 3 (can run in
parallel with the new editor once foundation services exist)

## Goal

Make GPRO fully usable through MCP (Model Context Protocol), **for everyone on the
team, students included**. Part of the program is teaching students to work with AI,
so an assistant like Claude should be able to do anything a student can do in the UI:
look up materials and tools, create and edit parts, render and review them, validate,
generate G-code, and discuss the part in comments.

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
6. A student (a person, not the AI) generates G-code and runs the job.

## Decisions (from discussion)

- **Everyone uses MCP**, students and mentors, each with their own account.
- **Connects to the live app**, the same deployed GPRO students use in the browser.
  No local install; remote MCP is the primary target, not a later phase.
- **MCP edits show up live** in any open editor, and **comments** are the channel
  between students and Claude.
- **A dedicated render tool** returns the drawing to Claude as an image for review.

## Principles

- **Same service layer, no second implementation.** MCP tools are thin wrappers over
  `web/services/`, as the Flask routes are. Logic now in routes or JS moves down into
  services first.
- **One operation schema**, from [foundation.md](foundation.md). MCP tool input schemas
  are generated from it, not hand-copied.
- **Intent-level inputs.** Same high-level shapes students use (rounded rectangle,
  fillet radius, bolt circle), not just raw coordinates.
- **Claude can see what it made.** Rendered images plus structured validation results.
- **Same rules as the UI.** Every write goes through the same validation and version
  checks, and is attributed: "Claude (via Sam)".
- **A human starts the cut.** MCP never moves the machine. See Safety.

## Proposed surface

### Tools

| Area | Tools |
|------|-------|
| Library (read) | `list_materials`, `get_material`, `list_tools`, `get_cutting_params` (material + tool → feeds/speeds, including effective feeds after safety adjustments) |
| Library (write, mentor) | `create_tool`, `update_cutting_params` |
| Parts | `list_parts`, `get_part`, `create_part`, `update_part` (name, material, stock), `duplicate_part`, `delete_part` (mentor) |
| Operations | `add_operation`, `update_operation`, `remove_operation`, `reorder_operations`. All take the Part `version` they're based on and fail cleanly if someone else changed it. |
| **Render** | `render_part`: returns a PNG of the drawing for Claude to review. Options: view (features / toolpath / both), highlight an operation, zoom to an operation or region, show dimensions, show tool-colored layers. Also returns a short text summary (bounding box, op count, tools used) alongside the image. |
| Check | `validate_part`: bounds, tool fit, stepdown, missing params, op order, fillet too large, etc., as structured results tied to operation ids. |
| Comments | `list_comments` (filter: unresolved, by operation), `add_comment` / reply, `resolve_comment` |
| History | `get_part_history` (who changed what), `undo_last_change` (own changes) |
| Output | `generate_gcode`: per-tool file list, warnings, download link; optional inline text of one file |
| Import | `import_dxf`, once [dxf-import.md](dxf-import.md) exists |
| Machine | Read-only status at most, only if [machine-control.md](machine-control.md) happens |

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
- Make the image readable to a model: high contrast, labeled operations (by label or
  short id), optional dimension callouts, a scale bar, origin marker, stock outline.
  Iterate on this by actually asking Claude to review real parts.

## Architecture

- **Library:** official MCP Python SDK (`mcp` package, `FastMCP`).
- **Transport:** Streamable HTTP served from the deployed app at `/mcp`.
  - Flask is WSGI; the MCP SDK's HTTP transport is ASGI. Options: run both under one
    ASGI server (Flask wrapped with `asgiref`'s `WsgiToAsgi`, MCP mounted at `/mcp`,
    served by uvicorn on the same dyno), or a separate Heroku app sharing the DB.
    **Spike first.**
- **Live updates:** MCP writes go through the same services, which emit the
  foundation's change events, so open editors refresh with no MCP-specific code.
- A local stdio entry point is still handy for development and tests, but isn't the
  product.
- Tools live in one module (e.g. `web/mcp/`), each a few lines calling a service. Tests
  in `tests/mcp/` exercise tools end-to-end against the test database.

## Auth

- Every MCP connection acts **as a specific user** (accounts from
  [foundation.md](foundation.md)), with that user's role.
- Connecting from claude.ai / Claude Desktop as a custom connector: check the current
  connector auth requirements at build time (likely OAuth). Plan for an OAuth flow
  that logs in with the student's GPRO account.
- Personal API tokens (created on a profile page, revocable) for Claude Code and other
  clients.
- Students get everything except mentor-only actions (library edits, deletes,
  settings, accounts).

## Safety

- MCP never starts or moves the machine. If machine control happens, MCP gets
  **read-only** status at most. Starting a job stays a human action at the machine.
- No validation bypass flags. Same warnings and errors as the UI.
- Mentor-only tools say so in their descriptions, so clients prompt for confirmation.
- All AI edits are attributed and undoable; history shows exactly what Claude changed.
- Rate limits per token, so a runaway loop can't flood a part with operations.

## Tasks

- [ ] Audit routes and `project-editor.js` for logic not yet in services; move it down.
      (Overlaps with foundation work.)
- [ ] Spike: FastMCP Streamable HTTP alongside Flask on Heroku (one dyno vs. two apps).
- [ ] `render_part`: SVG → PNG on Heroku; readability options (labels, dims, zoom).
- [ ] Tools: library-read, parts, operations (with version checks), render, validate,
      comments, history, generate. Tests.
- [ ] Auth: OAuth for connectors + personal tokens; role checks; attribution.
- [ ] Verify live updates: MCP edit → open editor refreshes and highlights.
- [ ] Try it with students: design 3–5 real team parts from plain-English requests,
      including a comment round-trip. Fix tool descriptions and errors wherever
      Claude stumbles.
- [ ] Rate limiting.
- [ ] `import_dxf` tool once DXF import lands.
- [ ] Docs: `docs/architecture/README-MCP.md`, and a student-facing "Using GPRO with
      Claude" page with setup steps and example prompts.

## Open questions

- Which clients will students mostly use: claude.ai, Claude Desktop, Claude Code?
  Determines which auth path to build first.
- Should Claude be able to generate G-code, or should that always be a student
  clicking the button? (Generating is harmless, since running is the risk, but it may
  be a good teaching moment to keep it human.)

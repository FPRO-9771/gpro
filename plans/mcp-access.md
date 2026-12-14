# Plan: MCP Access

**Status:** Op registry, MCP server and sign-in built (December 2026;
`docs/architecture/README-MCP.md`); the rest builds on Parts and Jobs
([ux-redo/05-parts-and-home.md](ux-redo/05-parts-and-home.md)) and on
[foundation.md](foundation.md) for versions and comments · **Priority:** 3 (can run in
parallel with the part screen once the Part and Job ops exist)

## Goal

Make GPRO fully usable through MCP (Model Context Protocol), **for everyone on the
team, students included**. Part of the program is teaching students to work with AI,
so an assistant like Claude should be able to do anything a student can do in the UI
(subject to the MCP allow list below): look up materials and tools, create and edit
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
- **User accounts exist** (December 2026; `docs/architecture/README-SERVER.md`,
  "Signing in"), but what MCP may do is still controlled by the **MCP allow list** over
  the op registry, not by user roles.

## Principles

- **Same service layer, no second implementation.** MCP tools are thin wrappers over
  `web/services/`, as the Flask routes are. Logic now in routes or JS moves down into
  services first.
- **One operation schema**, the pydantic models in `web/ops/` (Part → Job →
  operations → points; see [ux-redo/06-part-screen.md](ux-redo/06-part-screen.md)).
  MCP tool input schemas are generated from them, not hand-copied.
- **Intent-level inputs.** Same high-level shapes students use (rounded rectangle,
  fillet radius, bolt circle), not just raw coordinates.
- **Claude can see what it made.** Rendered images plus structured validation results.
- **Same rules as the UI.** Every write goes through the same validation and version
  checks, and is attributed ("Claude (robotics laptop 3)").
- **Default deny.** MCP can only do what the registry explicitly allows.
- **A human starts the cut.** MCP never moves the machine. See Safety.

## Op registry (built)

Every action GPRO can perform is declared **once**, as an *op* in `web/ops/`. This
part is done, including the Part and Job ops (December 2026); see
`docs/architecture/README-OPS.md` for how it works and how to add an op.

```python
# web/ops/parts.py
@op(
    name='get_part',
    description='Get one part with all of its jobs, in run order, and their operations.',
    kind=OpKind.READ,              # read | write | destructive | output
    input=PartRef,                 # pydantic model → JSON Schema for MCP
    output=Part,
)
def get_part(params, ctx):
    return require(PartService.get(params.part_id), 'Part')
```

- `op()` is the only way to register an op and rejects definitions that aren't a
  complete tool definition. `run_op()` is the only way to run one; the web pages, the
  JSON API (`/api/ops/<name>`) and MCP all go through it.
- **The allow list is one file**, `web/ops/mcp_allowlist.py`: a set of op names. An op
  not named there is left out of the MCP tool list and refused if called. New ops are
  therefore denied until added, and the diff of that file shows exactly what AI gained
  or lost.
- **The MCP server will be generated from the registry**: `tool_definitions(SOURCE_MCP)`
  is the tool list, and each call is `run_op(name, args, OpContext(source=SOURCE_MCP))`.
- `kind` documents risk and gives MCP its read-only / destructive hints. A test keeps
  destructive ops off the allow list.

### Still to design

- **Later (optional):** a mentor-only Settings page to toggle ops at runtime, stored in
  the DB, with a log of who changed what. It should only be able to narrow what the
  code allow list permits.
- **Possible extension:** a third mode, `propose`. The MCP call creates a pending
  change that shows in the editor for a person to Accept or Reject. Useful for ops we
  want AI to suggest but not apply (e.g. library edits).
- **Machine ops** (see [machine-control/](machine-control/README.md)) get their own
  `kind` that the allow list can never include, enforced by a test.

### Starting policy

The first block is what `web/ops/mcp_allowlist.py` holds today, for the ops that exist.
The rest is the intended policy, including ops that arrive with history, comments and
DXF.

**Today:**

| Op | Kind | MCP |
|----|------|-----|
| `list_materials`, `get_material`, `list_tools`, `get_cutting_params`, `get_machine_settings`, `get_general_settings` | read | allow |
| `list_seasons`, `list_categories`, `list_parts`, `get_part`, `get_job`, `preview_job`, `validate_job`, `preview_part`, `validate_part` | read | allow |
| `create_part`, `update_part`, `duplicate_part`, `create_job`, `update_job`, `save_part_jobs`, `move_job`, `reorder_jobs` | write | allow |
| `list_users`, `create_user`, `update_user` | read / write, mentors | allow (offered to mentors only) |
| `generate_gcode`, `download_gcode`, `download_part` | output | deny until decided |
| `delete_part`, `delete_job`, `delete_material`, `delete_tool` | destructive | deny |
| `create_season`, `set_current_season`, `rename_category` | write (shop-wide) | deny |
| `create_material`, `update_material`, `create_tool`, `update_tool`, `update_cutting_params`, `get_cutting_params_table` | write / read | allow (decided 2026-12-14: the library is editable over MCP, as it is for anyone on the Settings pages) |
| `update_machine_settings`, `update_general_settings` | write (settings) | deny |

**Planned.** History, undo, fine-grained
operation ops and comments arrive with
[foundation.md](foundation.md).

| Action | Kind | MCP | Why |
|--------|------|-----|-----|
| `list_materials`, `get_material`, `list_tools`, `get_cutting_params` | read | allow | Needed to design anything |
| `list_seasons`, `list_categories` | read | allow | |
| `list_parts`, `get_part`, `get_job`, `get_part_history` | read | allow | |
| `preview_part`, `preview_job`, `render_part`, `validate_job` | read | allow | Core of the review loop |
| `create_part`, `update_part`, `duplicate_part` | write | allow | |
| `create_job`, `update_job`, `move_job`, `reorder_jobs`, `save_part_jobs` | write | allow | A job is one tool and one program |
| `add_operation`, `update_operation`, `remove_operation`, `reorder_operations` | write | allow | Version-checked, logged, undoable |
| `undo_last_change` | write | allow | Claude can back out its own change |
| `list_comments`, `add_comment`, `resolve_comment` | write | allow | The student ↔ Claude channel |
| `generate_gcode` | output | **decide** | Harmless (running is the risk), but may be worth keeping human as a teaching moment |
| `delete_part`, `delete_job` | destructive | deny | |
| `create_season`, `set_current_season`, `rename_category` | write (shop-wide) | deny | |
| `create_tool`, `update_cutting_params` | write (library) | allow (was: deny, later propose; changed 2026-12-14) | Shared library affects every part, so Claude is told to change only what was asked and report old and new values |
| General/machine settings | write (settings) | deny | |
| `import_dxf` | write | allow (when built) | |
| Machine status | read | deny until [machine-control/](machine-control/README.md) is built | |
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
- **`generate_gcode`** returns per-job file list, warnings, download link; optional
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
  but needs system Cairo, and the app is built from source with no Dockerfile
  (`docs/deploy.md`), so a system library means adding one. Prefer something that
  installs from `requirements.txt` alone.
- Make the image readable to a model: high contrast, labeled operations, optional
  dimension callouts, a scale bar, origin marker, stock outline. Iterate by actually
  asking Claude to review real parts.

## Architecture

- **Library:** official MCP Python SDK (`mcp` package, `FastMCP`), which already uses
  pydantic.
- **Transport:** Streamable HTTP served from the deployed app at `/mcp`.
  - Flask is WSGI; the MCP SDK's HTTP transport is ASGI. Run both in one process:
    Flask wrapped with `asgiref`'s `WsgiToAsgi`, MCP mounted at `/mcp`, served by
    uvicorn in place of gunicorn in the `Procfile`. **Spike first.**
  - **It has to be the same process.** The database is one SQLite file held by the one
    running instance, saved to a bucket after each write (`web/db_backup.py`,
    `docs/deploy.md`). A second service or a second worker would have its own copy
    and the two would overwrite each other. So "a separate app sharing the database"
    is not an option unless the database moves to a server (Cloud SQL) first.
  - The save to the bucket is hooked to Flask requests. Writes that arrive through MCP
    must trigger it too; check this in the spike.
- **Generated from the registry:** `web/mcp/server.py` loops over
  `tool_definitions(SOURCE_MCP)` and registers tools that call `run_op`. No per-tool
  MCP code. MCP runs outside a Flask request, so it must push an app context.
- **Live updates:** MCP writes go through the same services, which emit the
  foundation's change events, so open editors refresh with no MCP-specific code.
- A local stdio entry point is still handy for development and tests.
- Tests in `tests/mcp/`: every allowed op works end-to-end; every denied op is
  absent from the tool list and refused if called directly; new actions default to
  deny.

## Auth

GPRO has users now: each signs in with Google or a username and password, and a mentor
keeps the list (`docs/architecture/README-SERVER.md`, "Signing in"). MCP should sign
people in as those same users rather than add a second kind of credential.

- The endpoint is on the public internet, so it can't be open.
- **Connecting from claude.ai / Claude Desktop as a custom connector** needs OAuth.
  ScoutPro already does this (`web/services/oauth_service.py` and `web/routes/oauth.py`
  in that project): the site is a small OAuth server whose codes and tokens are values
  signed with `SECRET_KEY`, and it asks Google who the person is. GPRO can take the same
  approach, and its sign-in page already covers both Google and passwords. Check the
  connector auth requirements again at build time.
- Each call runs as a user, so `OpContext` gets that user's `user_id`, `actor` and
  `mentor`, with `source=SOURCE_MCP`. `mentor_only` ops stay off the allow list (a test
  enforces it).
- **Wanted (asked for 2026-12-14): mentors manage users from their AI**, as ScoutPro's
  lead mentors do ("let Sam sign in, his address is ..."). The user ops exist
  (`list_users`, `create_user`, `update_user`, `set_user_password`, `delete_user`) and
  are `mentor_only`, so the funnel already refuses them to anyone else. Today a test
  keeps every `mentor_only` op off the allow list; to do this, allow the non-destructive
  ones for a connection signed in as a mentor and change that test to match. Passwords
  typed into a chat stay in that chat's history, so consider leaving `set_user_password`
  and password users to the page.
- Later, the registry can gain per-role policies
  (e.g. `mcp={"student": "allow", "mentor": "allow"}`).

## Safety

- MCP never starts or moves the machine. Those actions are never MCP-capable,
  regardless of registry edits.
- No validation bypass flags. Same warnings and errors as the UI.
- All AI edits are attributed and undoable; history shows exactly what Claude changed.
- Rate limits per user, so a runaway loop can't flood a part with operations.

## Tasks

- [ ] Audit routes and the part screen's editor (`static/js/part-editor*.js`) for logic
      not yet in services; move it down. `project-editor.js`, which this task was
      written about, is gone. Routes are thin. What the editor still works out on its
      own, and an MCP caller would not get: the starting values of a new operation or
      point (`addOperation`, `addPoint`), "Close the path", and where a new operation
      goes in the run order (the server re-sorts on save, so that one is only for
      show).
- [x] Action registry for the **current** system (December 2026). Built as `web/ops/`
      and called "ops" rather than "actions": `op()` / `run_op()` funnel, allow list in
      `web/ops/mcp_allowlist.py`, one `/api/ops/<name>` endpoint, all routes and JS moved
      onto it. See `docs/architecture/README-OPS.md`.
- [ ] Part and Job ops and their allow-list entries (done as part of
      [ux-redo/05-parts-and-home.md](ux-redo/05-parts-and-home.md)); version checks,
      attribution and change events go in `run_op` with [foundation.md](foundation.md).
- [x] ~~Spike: FastMCP alongside Flask.~~ Not needed (December 2026): `/mcp` is a plain
      Flask route that answers the protocol's few messages itself, as ScoutPro's does.
      No MCP library, no ASGI, still gunicorn, and the database save after a write is
      the ordinary one. The "Architecture" section above is kept as the record of what
      was considered.
- [x] MCP server generated from registry; deny = absent + refused (`web/mcp/protocol.py`,
      `tests/mcp/`). Not yet tried from a real Claude client against the live site.
- [ ] `render_part`: SVG → PNG with what installs from `requirements.txt`; readability
      options (labels, dims, zoom). Until then Claude reads the SVG from `preview_part`.
      Needs a decision on a library that draws SVG: matplotlib and Pillow don't, and the
      preview is styled with CSS, so a second drawing in either would be a second
      implementation.
- [x] Connector auth: OAuth for GPRO's users, after ScoutPro's (`web/mcp/oauth.py`).
      Differs in one way: it goes through GPRO's own sign-in page, so password users can
      connect too, and then asks the person to Allow.
- [x] Mentors manage users from their AI: `list_users`, `create_user`, `update_user`
      allowed, offered to mentors only. Deleting users and setting passwords stay on
      the page. `create_user` still takes a password if a mentor types one.
- [ ] Verify live updates: MCP edit → open editor refreshes and highlights.
- [ ] Try it with students: design 3–5 real team parts from plain-English requests,
      including a comment round-trip. Fix action descriptions and errors wherever
      Claude stumbles.
- [x] Rate limiting: 120 calls a minute per user.
- [ ] Later: Settings page for the allow list; `propose` mode.
- [x] Docs: `docs/architecture/README-MCP.md`. The student-facing instructions are the
      card on the Account page.
- [ ] A fuller student-facing "Using GPRO with Claude" page, once students have tried it.

## Open questions

- `generate_gcode`: allow or keep human?
- Which clients will students mostly use: claude.ai, Claude Desktop, Claude Code?
  Determines which auth path to build first.

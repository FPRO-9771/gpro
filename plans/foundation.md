# Plan: Foundation: Part Schema, Migration, Versioning

**Status:** Ready to start · **Priority:** 1 for new work (G-code fixes run in parallel)

## Goal

Build the shared base that every other plan stands on, once, before building on top
of it:

1. **Part & operation schema:** one definition of a Part and its operations, used by
   the UI, REST API, MCP, DXF import and the G-code engine adapter.
2. **Migration:** move existing drill and cut projects into Parts, mechanically, with
   proof that the G-code didn't change, plus an MCP-assisted pass to combine matching
   drill + cut projects into single Parts.
3. **Versioning & change events:** every Part has a version, and every change is an
   event others can subscribe to. This lets a student watch Claude edit a part live,
   and stops two editors from overwriting each other.
4. **Comments:** on a Part or one operation, the student ↔ Claude review channel.

**User accounts are deferred.** GPRO keeps its current open/shared login for now
(see "Identity without accounts" below). Accounts get their own plan later.

## Why first

| Consumer | Needs |
|----------|-------|
| Live editor ([ux-redo/01](ux-redo/01-live-editor.md)) | Schema to edit; change events to show MCP edits live |
| Part model ([ux-redo/03](ux-redo/03-part-model.md)) | This *is* the schema's data model |
| Shapes & fillets ([ux-redo/04](ux-redo/04-shapes-and-fillets.md)) | New operation types defined in the schema |
| MCP ([mcp-access.md](mcp-access.md)) | Tool input schemas generated from it; versions for safe edits |
| DXF import ([dxf-import.md](dxf-import.md)) | Output target |

Building the editor first and the schema later would mean building the editor twice.

The G-code engine fixes ([gcode-fixes.md](gcode-fixes.md)) are independent: they're
inside `src/` and don't touch this. Do them in parallel.

## 1. Part & operation schema

### Shape

- **Part:** id, name, material, stock (sheet: width/height/thickness; tube: existing
  tube fields), origin convention, `version`, created/modified at and by (display
  name, see below).
- **Operations:** ordered list. Each has: `id` (stable, so the UI, comments and MCP can
  point at one), `type`, `tool_id`, geometry fields for its type, optional parameter
  overrides, optional `label` ("mounting holes", "outer profile").
- **Operation types:** start with what exists (drill point/pattern, circle, hexagon,
  line path with arcs) and add `rounded_rect`, `slot`, `bolt_circle` and per-vertex
  `fillet` as the shapes plan lands. Store **intent** (a rounded rect with radius),
  and expand to engine geometry at generate/preview time.

### One definition, many outputs: pydantic

Define the schema as **pydantic** models. Pydantic is a Python library where a data
shape is a class with typed fields and constraints (`width: float = Field(gt=0)`).

- **Validates** incoming JSON from the browser, API, MCP or DXF import, with clear
  per-field errors ("width: must be greater than 0").
- **Exports JSON Schema**, which is exactly what MCP tool definitions need, and can
  also drive front-end validation.
- **Not really a new dependency choice:** the official MCP Python SDK is built on
  pydantic, so it comes with MCP anyway.

An **adapter** turns a Part into the engine's current inputs (the existing
`drill_holes` / `circular_cuts` / `hexagonal_cuts` / `line_cuts` dicts plus tool
params), one call per tool. The engine stays as-is.

## 2. Migration

Existing data: `Project` rows, each `drill` or `cut`, with operations as JSON grouped
by type, and one drill tool or end-mill tool. Target: one `Part` per project, then
optionally combine pairs.

### Step 1: Mechanical conversion (script)

A Flask CLI command, e.g. `flask parts migrate`, that is:

- **Safe:** takes a DB backup first (`pg_dump` on Heroku, or a Heroku Postgres
  backup), never deletes or modifies `Project` rows, and only adds `Part` rows.
- **Repeatable:** `--dry-run` prints a report without writing; re-running skips
  projects already migrated (tracked by a `migrated_from_project_id` on Part).
- **Mapping:**
  - Part name, material, tube settings ← Project.
  - Each operation in `drill_holes` → drill op with the project's drill tool;
    `circular_cuts` / `hexagonal_cuts` / `line_cuts` → ops with the end-mill tool.
  - Per-op fields (compensation, lead-in mode/angle, hold time, patterns) carry over.
  - Every op gets a new stable id; labels default to type + index.
- **Verified:** for every migrated project, generate G-code the old way (Project →
  engine) and the new way (Part → adapter → engine) and require the output to be
  **byte-identical**. Any mismatch is reported and that Part is flagged, not used.
- **Report:** counts, any projects with missing tools/materials or unknown fields, and
  any verification failures.

### Step 2: Combine drill + cut pairs (MCP-assisted)

The big UX win is one Part for a piece that used to be two projects. Deciding which
projects belong together is a judgment call (names like "Gearbox plate drill" /
"Gearbox plate cut", same material, overlapping geometry), so it suits Claude via MCP
with a person confirming:

- MCP tools (migration-only, enabled in the action registry just for this, see
  [mcp-access.md](mcp-access.md)):
  - `list_migrated_parts`: with source project type, material, bounding box, name.
  - `suggest_part_pairs`: server-side heuristics (same material, similar name,
    overlapping bounds) as a starting point.
  - `combine_parts`: merge operations of Part B into Part A, keeping both
    originals; result is a new Part, with the old two marked "combined into …".
- Claude proposes pairs; a mentor or student confirms each one; Claude combines;
  render the result to check holes land inside the profile.
- The same `combine_parts` action is also available in the UI for anyone doing it by
  hand.
- **Origins:** combining assumes both projects used the same origin. Where they
  didn't (the alignment problem students had), the render will show it; fix with an
  "offset operations by X/Y" action rather than guessing.

### Step 3: Switch over

- New editor and MCP work on Parts only.
- Old Project pages become read-only ("migrated to Part …" link) for a season, then
  get removed.

## 3. Versioning & change events

- Every write bumps the Part's `version`. Writes send the version they were based on;
  if it's stale, reject with the current Part so the client can merge or reload instead
  of overwriting (optimistic concurrency).
- Keep a **change log** per Part (who, when, what operation, before/after). That gives
  history and "undo Claude's last change".
- **Change events:** when a Part changes, open editors for that Part get notified and
  refresh the operation list and preview, with the change highlighted ("Claude added
  4 holes"). Server-Sent Events are a good fit for Flask; short polling is the simple
  fallback. Check what Heroku's router allows for long-lived connections.

## Identity without accounts

GPRO keeps the open/shared login for now. Change logs and comments still need a
"who":

- **Browser:** a "Your name" prompt (stored in a cookie), shown on comments and
  history. Not security, just attribution.
- **MCP:** each connection is labeled by its token (e.g. "Claude (robotics laptop 3)").
  Changes show as made by Claude via that label.
- When accounts come later, these fields map onto real users.

## 4. Comments

- Comments on a Part, optionally pinned to an operation (and later to a point on the
  drawing). Students comment in the editor; Claude reads and replies via MCP.
- Resolve/unresolve; show unresolved count on the Part.

## Tasks

- [ ] Pydantic Part/operation schema for existing operation types; JSON Schema export.
- [ ] Adapter: Part → current engine inputs per tool.
- [ ] DB: Part table, operation storage, `version`, change log,
      `migrated_from_project_id`. Flask-Migrate migration.
- [ ] Migration command (`--dry-run`, backup, report) with byte-identical G-code
      verification.
- [ ] `combine_parts` and `offset operations` services (+ UI action later).
- [ ] MCP-assisted pairing session with real team data; mentor confirms each pair.
- [ ] Service layer: Part CRUD with version checks; operation add/update/remove/reorder.
- [ ] REST API on the new services (old project endpoints read-only after switchover).
- [ ] Display-name attribution (cookie) and change log.
- [ ] Change events (SSE or polling) endpoint per Part.
- [ ] Comments model + service + API.
- [ ] Docs: update `docs/architecture/README-DATA.md` and `README-SERVER.md`.

## Open questions

- How many existing projects are there, and how many are worth keeping? (A dry run
  will tell us.)
- Did drill and cut projects for the same piece usually share an origin, or not? That
  decides how much offset fixing combining needs.

## Later: accounts

Individual student/mentor accounts, roles, and per-user MCP auth. Deferred by decision
(December 2026). Until then, the MCP action registry is the control on what AI can do.

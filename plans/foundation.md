# Plan: Foundation: Part Schema, Accounts, Versioning

**Status:** Ready to start · **Priority:** 1 for new work (G-code fixes run in parallel)

## Goal

Build the shared base that every other plan stands on, once, before building on top
of it:

1. **Part & operation schema:** one definition of a Part and its operations, used by
   the UI, REST API, MCP, DXF import and the G-code engine adapter.
2. **User accounts:** individual logins for students and mentors (replacing the shared
   `APP_PASSWORD`), needed for MCP tokens, comments, and roles.
3. **Versioning & change events:** every Part has a version; every change is an event
   others can subscribe to. This lets a student watch Claude edit a part live, and
   stops two editors from overwriting each other.

## Why first

| Consumer | Needs |
|----------|-------|
| Live editor ([ux-redo/01](ux-redo/01-live-editor.md)) | Schema to edit; change events to show MCP edits live |
| Part model ([ux-redo/03](ux-redo/03-part-model.md)) | This *is* the schema's data model |
| Shapes & fillets ([ux-redo/04](ux-redo/04-shapes-and-fillets.md)) | New operation types defined in the schema |
| MCP ([mcp-access.md](mcp-access.md)) | Tool input schemas generated from it; accounts for tokens; versions for safe edits |
| DXF import ([dxf-import.md](dxf-import.md)) | Output target |
| Comments | Accounts (who said it); Part ids/versions (what it's about) |

Building the editor first and the schema later would mean building the editor twice.

The G-code engine fixes ([gcode-fixes.md](gcode-fixes.md)) are independent: they're
inside `src/` and don't touch this. Do them in parallel.

## 1. Part & operation schema

### Shape

- **Part:** id, name, material, stock (sheet: width/height/thickness; tube: existing
  tube fields), origin convention, `version`, created/modified by and at.
- **Operations:** ordered list. Each has: `id` (stable, so the UI, comments and MCP can
  point at one), `type`, `tool_id`, geometry fields for its type, optional parameter
  overrides, optional `label` ("mounting holes", "outer profile").
- **Operation types:** start with what exists (drill point/pattern, circle, hexagon,
  line path with arcs) and add `rounded_rect`, `slot`, `bolt_circle` and per-vertex
  `fillet` as the shapes plan lands. Store **intent** (a rounded rect with radius),
  and expand to engine geometry at generate/preview time.

### One definition, many outputs

- Define the schema in Python (pydantic models are a good fit; they give validation
  and JSON Schema export). Pydantic would be a new dependency; plain dataclasses plus a
  hand-written JSON Schema is the alternative. Decide in the first task.
- From that one definition:
  - REST API request validation
  - MCP tool input schemas (generated, not hand-copied)
  - Front-end validation (JSON Schema shipped to the browser, or the same rules via
    the validate endpoint)
- An **adapter** turns a Part into the engine's current inputs (the existing
  `drill_holes` / `circular_cuts` / `hexagonal_cuts` / `line_cuts` dicts plus tool
  params), one call per tool. The engine stays as-is.

### Migration

- Existing drill and cut projects convert into Parts (one Part per project at first;
  students can merge a matching drill + cut pair with a "combine into one part"
  action), or are archived read-only. Decide based on how many are worth keeping.

## 2. User accounts

- Individual accounts (username + password; mentors create student accounts, no email
  required). Roles: **student**, **mentor**.
- Students can do everything with parts (create, edit, preview, generate, comment).
  Mentors also manage the material/tool library, settings, accounts, and deletes.
- Every change and comment records who made it, with Claude's edits shown as
  "Claude (via Sam's connection)" so it's clear what the AI did.
- Per-user API tokens / OAuth for MCP (details in [mcp-access.md](mcp-access.md)).
- Keep it simple: no self-signup, no password-reset email. Mentors reset passwords.

## 3. Versioning & change events

- Every write bumps the Part's `version`. Writes send the version they were based on;
  if it's stale, reject with the current Part, so the client can merge or reload
  instead of overwriting (optimistic concurrency).
- Keep a **change log** per Part (who, when, what operation, before/after). That gives
  history and "undo Claude's last change", plus material for comments.
- **Change events:** when a Part changes, open editors for that Part get notified and
  refresh the operation list and preview, with the change highlighted ("Claude added
  4 holes"). Server-Sent Events are a good fit for Flask; short polling is the simple
  fallback. Check what Heroku's router allows for long-lived connections.

## Comments (enabled by the above)

- Comments on a Part, optionally pinned to an operation (and later to a point on the
  drawing). Students comment in the editor; Claude reads and replies via MCP
  (`list_comments`, `add_comment`). This is the student ↔ AI review loop.
- Resolve/unresolve; show unresolved count on the Part.

## Tasks

- [ ] Choose pydantic vs dataclasses + JSON Schema; write the Part/operation schema for
      existing operation types.
- [ ] Adapter: Part → current engine inputs per tool; tests proving identical G-code
      to today's projects for the same geometry.
- [ ] DB: Part table (or evolved Project), operation storage, `version`, change log.
      Flask-Migrate migration.
- [ ] Convert/archive existing projects.
- [ ] Service layer: Part CRUD with version checks; operation add/update/remove/reorder.
- [ ] REST API on the new services (old project endpoints kept until UI moves over).
- [ ] User accounts + roles; replace `APP_PASSWORD` login; mentor account management.
- [ ] Change events (SSE or polling) endpoint per Part.
- [ ] Comments model + service + API.
- [ ] Docs: update `docs/architecture/README-DATA.md` and `README-SERVER.md`.

## Open questions

- How many existing projects are worth migrating vs. archiving?
- Account setup: do mentors create all student accounts at the start of season, or
  share a join code?
- Pydantic as a new dependency: fine?

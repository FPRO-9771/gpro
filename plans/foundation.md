# Plan: Foundation: Versioning, Live Updates, Comments

**Status:** After the part screen ([ux-redo/06-part-screen.md](ux-redo/06-part-screen.md)) · **Priority:** 3

## Goal

The shared base for more than one person, or a person and Claude, working on the same
Part:

1. **Versioning:** every Part has a version, and a write based on a stale version is
   rejected, so two editors can't overwrite each other.
2. **Change log and events:** every change is recorded and announced. A student can
   watch Claude edit a part live, and anyone can undo the last change.
3. **Comments:** on a Part, a job or one operation: the student ↔ Claude review
   channel.

**User accounts exist** (December 2026): everyone signs in as a user, with Google or
a username and password (`docs/architecture/README-SERVER.md`, "Signing in"). Nothing
records who changed what yet; that is this plan's change log (see "Identity" below).

## Background

- The data model is **Part → Job → operations → points**:
  - Part, Job, Category, Season, and the migration of existing projects:
    [ux-redo/05-parts-and-home.md](ux-redo/05-parts-and-home.md).
  - Typed operations (type + shared settings + list of points, each with a stable id)
    and the adapter to the engine's inputs:
    [ux-redo/06-part-screen.md](ux-redo/06-part-screen.md).
- That schema is defined once as pydantic models in `web/ops/`. It validates input
  from the browser, API and MCP with per-field errors, and exports the JSON Schema that
  MCP tool definitions use. DXF import and new shapes add to the same models.
- Every action is an op run through `run_op` (`web/ops/core.py`). Version checks,
  attribution and change events belong there, so every op gets them without each
  service method repeating it.
- The part screen saves a whole part's jobs with one op (`save_part_jobs`) behind an
  explicit Save. This plan adds the version check to that save, and the finer-grained
  ops MCP needs.

## Who needs this

| Consumer | Needs |
|----------|-------|
| Part screen ([ux-redo/06](ux-redo/06-part-screen.md)) | Show other people's and Claude's edits live; conflict handling on Save; comments panel |
| MCP ([mcp-access.md](mcp-access.md)) | Versions for safe edits; change log for undo; comments |
| Inline tool parameters ([ux-redo/02](ux-redo/02-inline-tool-params.md)) | Nothing new; overrides are part of the Job and versioned with it |

The G-code engine fixes are done (see "Done so far" in [README.md](README.md)) and
were independent.

## Approach

### Versioning

- `Part.version` (integer). Every write to the part, its jobs or their operations
  bumps it. Jobs don't have their own version: the part is the unit of concurrency.
- Writes send the version they were based on. If it's stale, the op fails with a
  conflict result carrying the current part, so the client can reload or merge.
- Checked once in `run_op` for ops marked as part writes.

### Change log

- One row per write: part, version, who, when, op name, and before/after for what
  changed (job, operation or point ids).
- Gives a history view on the part screen and `undo_last_change`.

### Change events and live updates

- When a Part changes, open part screens for it are told. Two ways:
  - **Short polling on `version`** (a tiny read op every few seconds while the screen
    is open). Nothing new on the server.
  - **Server-Sent Events.** Cloud Run allows streamed responses, and because there is
    exactly one instance and one worker (`docs/deploy.md`) events can be passed in
    memory with no message broker. But the app is served by gunicorn with 8 threads,
    and every open event stream holds one for as long as the screen is open, so a
    handful of open part screens would leave none for ordinary requests. It would
    need more threads or an async server, and streams are cut at Cloud Run's request
    timeout, so the browser must reconnect.
  - **Default: polling.** It fits the hosting as it is. Revisit if the MCP work moves
    the app to an async server anyway ([mcp-access.md](mcp-access.md)).
- **On the part screen:** if there are no unsaved edits, refresh the accordion and
  preview and highlight what changed ("Claude added 4 holes"). If there are unsaved
  edits, say that the part changed and offer reload or keep editing; Save then hits the
  version check instead of overwriting.

### Identity

Change logs and comments need a "who":

- **Browser:** the signed-in user. `run_web_op` already puts their id and name in
  `OpContext` (`user_id`, `actor`), so the change log reads them there.
- **MCP:** the user the connection signed in as, shown as made by Claude on their
  behalf (see [mcp-access.md](mcp-access.md), "Auth").

### Comments

- Comments on a Part, optionally pinned to a job or an operation (and later to a point
  on the drawing). Students comment on the part screen; Claude reads and replies via
  MCP.
- Resolve/unresolve; unresolved count on the part screen and on the home screen row.
- Part screen: a comments panel beside the validation list; a marker on rows that have
  unresolved comments.

## Tasks

- [ ] `Part.version`; version check and bump in `run_op` for part writes; conflict
      result.
- [ ] `save_part_jobs` and the part/job ops send and check the version.
- [ ] Fine-grained ops for MCP: `add_operation`, `update_operation`,
      `remove_operation`, `reorder_operations` (see [mcp-access.md](mcp-access.md)).
- [ ] Attribution: record `OpContext.user_id` / `actor` (already set for the web UI) with
      each change; MCP sets them for its user.
- [ ] Change log model and service; `get_part_history`, `undo_last_change` ops.
- [ ] Change events (SSE or polling) per Part.
- [ ] Part screen: live refresh with change highlight; conflict handling when dirty.
- [ ] Comments model, service and ops (`list_comments`, `add_comment`,
      `resolve_comment`); comments panel on the part screen.
- [ ] Docs: `docs/architecture/README-DATA.md`, `README-OPS.md`, `README-UI.md`.

## Open questions

- ~~SSE or polling?~~ Polling by default; see "Change events and live updates".
- How long to keep change log rows?
- Is undo "revert the last change by anyone" or "revert my last change"?

## Later: roles

Accounts are in (see the top of this plan). Still later: what students and mentors may
each do, beyond mentors managing users, and recording who created each part and job.
The MCP allow list remains the control on what AI can do.

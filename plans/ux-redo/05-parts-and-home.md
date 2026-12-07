# UX Sub-plan 5: Parts, Jobs and the Home Screen

**Status:** Done (7 December 2026) · **Next:** [06-part-screen.md](06-part-screen.md)

Two pieces of work, both built: the Part → Job data model with its migration and ops,
and the new home screen with a placeholder part page. Every existing project is now a
Job inside a Part. The placeholder part page built here has since been replaced by the
part screen, [06-part-screen.md](06-part-screen.md), which is where holes and cuts are
edited.

## Schema and backend: built (7 December 2026)

Decided on 3 December: get the schema and backend right first, then do the screens. The
schema was confirmed on 7 December and built as proposed.

### What was built

How it works is in `docs/architecture/README-DATA.md` (tables, operations shape),
`README-OPS.md` (the ops) and `README-SERVER.md` (the services).

- **Models:** `Season`, `Category`, `Part`, `Job` replace `Project`;
  `GeneralSettings.current_season_id`.
- **Operations schema:** `web/ops/operations.py`. A job's operations are an ordered
  list of type + shared settings + points, with ids on both.
- **Migration** `d41c7e05b9a2`: each project becomes a part with one job (named
  "Drill" or "Cut", keeping the project's id), in season "2026 Rebuilt" and category
  "Uncategorized". The downgrade turns each job back into a project.
- **Services:** `PartService`, `JobService`, `OperationService`; seasons and categories
  in `SettingsService`; `GCodeService` takes a job and adds `generate_part_download`.
  Services raise `NotFoundError` / `InvalidError` / `ConflictError`
  (`web/services/errors.py`) and `run_op` reports them.
- **Ops:** `web/ops/parts.py`, `web/ops/jobs.py`, job-based G-code ops, `download_part`;
  MCP allow list updated.
- **Seed data:** season "2027" and a sample part with a drill job and a cut job.
- **Tests:** ops, services, the migration (up and down, on SQLite), and that converted
  operations generate the same G-code.

### Decisions made, where they differ from the rest of this plan and from 06

1. Operations took the 06 shape now, not in 06 stage B: one data migration, not two.
2. One `tool_id` per job instead of `drill_tool_id` and `end_mill_tool_id`. The tool
   must match the job type.
3. `job_type` can't change after the job is created.
4. `part.version` exists and goes up on every write. The stale-write check stays in
   [../foundation.md](../foundation.md).
5. `hold_time` is on circles and hexagons as well as lines.
6. A line operation has an optional `pattern` (axis, spacing, count) that repeats the
   whole path.
7. Stored operation order equals run order: cut operations are sorted circles,
   hexagons, lines on save.
8. The migration creates the new tables and copies rows across, rather than renaming
   `project`.
9. `save_part_jobs` (from 06) is built. `preview_job` and `validate_job` accept unsaved
   operations. `preview_part` stays in 06.
10. Operation and point ids were generated fresh in the migration.
11. In the migration, neighbouring holes, circles and hexagons with the same settings
    were merged into one operation with several points (06 had one operation per
    hole). "Base Plate Holes" went from 29 operations to one with 29 points.
12. `save_part_jobs` and `reorder_jobs` must name every job of the part exactly once.
    They don't add or remove jobs.
13. Season and category ops are in `web/ops/parts.py`. `list_seasons` returns
    `current_season_id`; the current season is not part of `update_general_settings`.

Not built, because each can be added later without breaking anything: per-job parameter
overrides (02), per-vertex fillet radius (04), a `closed` flag on lines, change log and
comments tables.

### Local dev database

Migrated on 7 December. Every job generates the same G-code its project did, apart from
the output folder name. The parts were then given made-up categories through
`update_part`: Drivetrain (the six "Base Plate" parts), Feeder (the two "V Feed"
parts) and Test Pieces. Four of them were then combined with `move_job` into one part,
"Base Plate", with jobs Holes, Holes 2, Holes 3 and Cuts, as an example of a part with
several jobs; the four emptied parts were deleted. The G-code still matches.

Kept in `instance/schema-migration/` (not in git):

- `before.json`: G-code for all 10 projects, generated with the code at `921b440`.
- `compare_after.py`: compares each job's G-code with `before.json`
  (`PYTHONPATH=. python instance/schema-migration/compare_after.py instance/schema-migration/before.json`).
- `gcode_generator_before.sql` and `gcode_generator_before_upgrade_20261207.sql`:
  `pg_dump`s of the dev database before the migration.

### Before running the migration on the hosted instance

- Take a database backup.
- Every project lands in season "2026 Rebuilt", which becomes the current season, and
  category "Uncategorized". Add the 2027 season and re-file parts afterwards.
- The migration stops, changing nothing, if a project's operations don't fit the
  schema, and names the project.

## Goal

- A **Part** is one piece of stock. It has many **Jobs**. A Job is what a Project is
  today: one type (drill or cut), one tool, one G-code program.
- Parts are organised by **Category** (shooter, intake, ...) and **Season**.
- The home screen lists Parts for the selected season, grouped by category, compactly.

## Background

- Today: `Project` (`web/models.py`) is `drill` or `cut`, with a material, one tool,
  and operations as JSON. A plate with holes and a profile is two or more unrelated
  projects. Local data shows the shape already: "Base Plate Holes", "Base Plate
  Holes 2", "Base Plate Cuts", "Base Plate Cut Real" are jobs of one part.
- A Job is one setup: one tool, one program, named by the student. Because a Job is a
  Project with a parent, migration is a rename plus a parent row. The engine and its
  inputs don't change, so G-code is identical by construction.
- Projects that belong together are combined by hand with "move job to another part".
- Versioning, change events and comments come later and attach to Part
  ([../foundation.md](../foundation.md)).
- Every action is an op (`docs/architecture/README-OPS.md`). No new API routes.

## Scope

In: data model, migration, services, ops, MCP allow list, home screen, New/Edit Part
modal, season selector, a minimal part page so the app works end to end.

Out: the accordion editor, combined preview, inline editing, drag reordering (all in
06). Versioning, change events, comments.

## Approach

### Data model, migration, services and ops

Built; see "Schema and backend: built" above and the architecture docs. `preview_projects`
(the multi-project overlay) is gone; 06 adds `preview_part`.

### G-code output names

Built (`GCodeService.output_name`). The output folder and ZIP used to be named from the
project name, and M98 calls use the full absolute path. With jobs:

- One job: folder `<part>_<job>` (sanitised with the existing
  `sanitize_project_name`), e.g. `Base_Plate_Drill`.
- `download_part`: one ZIP named for the part, containing one such folder per job, in
  job order, with the position as a prefix on the folder so run order is obvious
  (`1_Base_Plate_Drill`, `2_Base_Plate_Cut`). The prefix must also be in the M98 paths.
- Subroutine file numbers can repeat across jobs because each job has its own folder.

### Home screen (`templates/index.html`, `web/routes/main.py`)

- Title "Parts". Button "New Part".
- **Season selector**, top right. Lists all seasons; defaults to the current season;
  the choice is remembered in a cookie. Route reads `?season=` then cookie then
  current.
- **One card per category**, each with a compact list of its parts in that season: name,
  material, job count, modified date. Per part: **Open** and **Download**
  (`download_part`). Nothing else.
- Removed from home: Duplicate and Delete (move to the part page), the multi-preview
  button, checkboxes and modal, and their JS.
- Keep the name filter box; it now filters part rows and hides empty cards.
- Empty state for a season with no parts: "No parts in 2027 yet" with New Part.

### New / Edit Part modal

One partial, `templates/partials/part_form_modal.html`, used on the home screen (new)
and the part page (edit). Replaces `templates/project/new.html`.

- Fields: name, category, material.
- Category is a text input with a `<datalist>` of existing categories. Picking one
  selects it; typing a new name creates it. No extra UI.
- New: calls `create_part` with the selected season, then goes to the part page.
- Edit: calls `update_part`, reloads.
- Errors and success go through `Notify` (`static/js/notify.js`).

### Minimal part page (placeholder until 06)

So this session ships something usable:

- Route `/parts/<part_id>`: name, category, material; Edit (the modal above),
  Duplicate, Delete (`data-confirm`), Download.
- A plain list of jobs: name, type, tool, operation count; Delete and "Move to
  part..." per job.
- **Jobs are read-only here** (decided 7 December). The plan was to relabel the old
  editor (`templates/project/edit.html`, `project-editor.js`) as the job editor, but it
  reads and writes the old four-list operations shape. Adapting it would be work that
  06 throws away, so the part page shows each job's operations, preview and validation,
  and editing waits for 06. The old editor's files are still in the repo, unrouted, as
  reference for 06, which removes them.
- "New Job": name, then either copy from an existing job in this part, or pick type
  (drill / cut) and tool.

06 replaces this page and retires the per-job editor.

## Tasks

Schema and backend (done)

- [x] Models: `Season`, `Category`, `Part`, `Job`; `current_season_id` on
      `GeneralSettings`.
- [x] Migration with data move and downgrade; G-code-unchanged test.
- [x] `PartService`, `JobService`, `OperationService`, season and category methods.
- [x] `GCodeService`: takes a job; material from part; output naming;
      `generate_part_download`.
- [x] Ops: `parts.py`, `jobs.py`, job-based G-code ops, `download_part`;
      `mcp_allowlist.py`.
- [x] `seed_data.py`: season, sample part with jobs.
- [x] Tests: ops, services, migration.
- [x] Docs: `README-DATA.md`, `README-SERVER.md`, `README-OPS.md`, `CLAUDE.md` file
      lists.

Screens (done)

- [x] Home screen: category cards, season selector, filter; multi-preview removed.
- [x] `part_form_modal.html` partial; `project/new.html` and the project routes removed.
- [x] Part page: part actions, jobs with operations, preview and validation; New Drill
      Job / New Cut Job, name and tool, duplicate, move, delete.
- [x] Settings: Seasons and Categories page (add season, make current, rename
      category).
- [x] Page tests for the new screens.
- [x] Docs: `README-UI.md`, `README-SERVER.md`, `docs/usage/README-PARTS.md` (replaces
      `README-PROJECTS.md`), `README-SETTINGS.md`, `README.md`, `CLAUDE.md`.

Built differently from the plan above:

- New Part, Edit Part and every job action are plain form posts with a flashed message,
  not `API.op` calls from JavaScript.
- New Job is two buttons (Drill Job, Cut Job), each with its own modal listing the
  tools that fit. Copying a job is "Duplicate" in the job's menu.
- The part form also has a tube length field, shown when the material is a tube.
- There is no way to change the run order of jobs on the part page (`reorder_jobs`
  exists; dragging is in 06). A moved or duplicated job goes last.
- Tube orientation, axis and void skip can't be set on the part page.

## Open questions

Defaults below are what gets built unless changed.

- **Copy a job from where?** Default: jobs in the same part only. Copying across parts
  is covered by "duplicate part" and "move job".
- **Reusing last year's part.** Default: a part belongs to one season; "Duplicate" on
  the part page offers the current season as the target.
- **Where to start a new season.** Default: Settings. The selector only switches.
- **How many projects are on the hosted instance?** With a handful, merging by hand
  with "move job" is fine. With many, add a helper that suggests groups by name and
  material.
- **Empty categories.** There is no op to delete a category. The home screen hides
  categories with no parts in the season, so "Uncategorized" disappears once it is
  empty. Add `delete_category` only if the list in the part form gets cluttered.
- **Categories per season or global?** Default: global.

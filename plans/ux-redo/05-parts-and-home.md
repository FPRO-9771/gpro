# UX Sub-plan 5: Parts, Jobs and the Home Screen

**Status:** Ready to start · **Do before:** [06-part-screen.md](06-part-screen.md)

This is one session's work: the Part → Job data model, its migration and ops, and the
new home screen. It ends with a working app in which every existing project is a Job
inside a Part. The big editor rework is the next session
([06-part-screen.md](06-part-screen.md)).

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

### Data model

| Model | Fields | Notes |
|-------|--------|-------|
| `Season` | id, name (unique, e.g. "2027") | Small table. Current season is a field on `GeneralSettings` (`current_season_id`). |
| `Category` | id, name (unique, case-insensitive) | Global, not per season: "Shooter" exists every year. |
| `Part` | id (UUID), name, `category_id`, `season_id`, `material_id`, `working_length` (tubes), created/modified | Material moves up from Project: one piece of stock, one material. |
| `Job` | the `project` table renamed; adds `part_id` (not null, cascade delete) and `position` (run order in the part); drops `material_id` | Keeps `project_type` (rename to `job_type`), both tool ids, `operations` JSON, `tube_void_skip`, `tube_orientation`, `tube_axis`. |

- Tube settings split: `working_length` describes the stock, so it goes on Part.
  Orientation, axis and void skip stay on Job, because the tube may be flipped between
  jobs.
- Empty categories are not deleted automatically; the home screen just doesn't show a
  category with no parts in the selected season.
- `Job.operations` keeps today's JSON shape in this plan. The operations-with-points
  change is in 06.

### Migration (Flask-Migrate, one revision)

1. Create `season`, `category`, `part`. Insert season "2026" and category
   "Uncategorized". Insert season "2027" and set it current.
2. Rename `project` → `job`; add `part_id`, `position`.
3. For each existing row: create a Part (same name, the project's material and
   `working_length`, "Uncategorized", season 2026) and point the job at it. Job name
   becomes "Drill" or "Cut"; position 0.
4. Drop `job.material_id` and `job.working_length`.
5. Downgrade restores the columns from the parent Part.

Check before and after on a copy of real data: generate G-code for every project
before, every job after, and require identical output. One test does this for seeded
data. Take a database backup before running on the hosted instance.

### Services

- `PartService` (new, `web/services/part_service.py`): list by season grouped by
  category, get, create, update, duplicate (deep, with jobs; optional target season),
  delete (cascades to jobs).
- `ProjectService` → `JobService`: same CRUD, scoped to a part. Adds create-from-copy,
  `move(job_id, part_id)`, `reorder(part_id, job_ids)`.
- `SettingsService`: seasons (list, create, set current) and categories (list,
  get-or-create by name, rename).
- `GCodeService`: everything that reads `project.material` reads `job.part.material`.
  Output folder and ZIP name: see "G-code output names" below.

### Ops (`web/ops/`)

Replace `web/ops/projects.py` with `parts.py` and `jobs.py`. Rename the project ops in
`gcode.py`.

| Op | Kind | MCP |
|----|------|-----|
| `list_seasons`, `list_categories` | read | allow |
| `create_season`, `set_current_season`, `rename_category` | write | deny (shop-wide) |
| `list_parts` (season, optional category), `get_part` (with its jobs) | read | allow |
| `create_part` (name, category name, material, season defaults to current) | write | allow |
| `update_part`, `duplicate_part` | write | allow |
| `delete_part` | destructive | deny |
| `get_job`, `create_job` (blank, or `copy_from_job_id`), `update_job`, `move_job`, `reorder_jobs` | read / write | allow |
| `delete_job` | destructive | deny |
| `preview_job`, `validate_job` | read | allow |
| `generate_gcode`, `download_gcode` (one job), `download_part` (all jobs, one ZIP) | output | unchanged: undecided |

`create_part` takes a category **name** and gets-or-creates it, so the UI and Claude
don't need a separate "create category" step. `preview_projects` (the multi-project
overlay) is removed; 06 adds `preview_part`.

### G-code output names

Today the output folder and ZIP are named from the project name, and M98 calls use the
full absolute path. With jobs:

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
- A plain list of jobs: name, type, tool, operation count; Open goes to today's editor
  at `/jobs/<job_id>` (the existing `templates/project/edit.html`, relabelled, with
  material shown read-only from the part and a "Back to <part>" link). Delete and
  "Move to part..." per job.
- "New Job": name, then either copy from an existing job in this part, or pick type
  (drill / cut) and tool.

06 replaces this page and retires the per-job editor.

## Tasks

- [ ] Models: `Season`, `Category`, `Part`; rename `Project` → `Job`; `current_season_id`
      on `GeneralSettings`.
- [ ] Migration with data move and downgrade; G-code-unchanged test.
- [ ] `PartService`, `JobService` (from `ProjectService`), season and category methods.
- [ ] `GCodeService`: material from part; output naming; `generate_part_download`.
- [ ] Ops: `parts.py`, `jobs.py`, renamed G-code ops, `download_part`; update
      `mcp_allowlist.py`.
- [ ] `seed_data.py`: seasons, a category, sample part with jobs.
- [ ] Home screen: category cards, season selector, filter; remove multi-preview.
- [ ] `part_form_modal.html` partial; remove `project/new.html` and its route.
- [ ] Minimal part page and New Job modal; relabel the existing editor as the job
      editor.
- [ ] Settings: a small "Seasons" section (add season, set current) and category
      rename.
- [ ] Tests: `tests/ops/` for every new op, services, pages, migration.
- [ ] Docs: `README-DATA.md`, `README-SERVER.md`, `README-OPS.md`, `README-UI.md`,
      `docs/usage/README-PROJECTS.md` (rename to parts/jobs), `CLAUDE.md` file lists.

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
- **Categories per season or global?** Default: global.

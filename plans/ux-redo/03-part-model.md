# UX Sub-plan 3: Part Model (Multiple Tools per Piece)

**Status:** Builds on [../foundation.md](../foundation.md), which defines the schema, DB model and migration. This sub-plan covers the Part-specific UX and output.

## Goal

One piece of stock = one Part, with a single origin and an ordered list of operations
that can each use a different tool. A plate that needs holes drilled and a profile
milled is one thing to design, preview, and download.

## Background

- `Project.project_type` is `'drill'` or `'cut'`, with one drill tool and one end-mill
  tool field (`web/models.py`). Operations are JSON grouped by type.
- The engine already generates drill and cut G-code separately; it just gets called per
  project today.
- The recent "multi-project preview overlay" commit was a first step toward seeing
  drill + cut together.

## Approach

### Data model

- `Part`: name, material, stock (sheet size or tube settings), origin convention,
  timestamps.
- Ordered `operations`, each with: type (drill, circle, hexagon, line, and later
  rounded-rect, etc.), its geometry, and a `tool_id`. Optional per-op parameter
  overrides (see sub-plan 2).
- Operations are grouped into **setups by tool** for output.
- Decide: new `Part` table + migration of existing projects, or evolve `Project`
  (drop `project_type`, make operations carry tools). Evolving is probably less churn.

### Output

- Default: one file per tool, run in a sensible order (drill → small end mill → large
  end mill / profile last so the part stays held until the end). Download as a ZIP
  with clearly numbered names (`1-drill-0.201.tap`, `2-mill-0.125.tap`).
- Optionally: a single file with an `M0`/`M6` pause for a manual tool change. Depends
  on how the team changes tools (open question).
- Every file uses the same origin, so lining them up is no longer the students' job.

### Editor

- The live editor (sub-plan 1) shows all operations for the Part on one preview,
  colored by tool, with a legend and per-tool visibility toggles.
- Operation order shown and adjustable; the profile cut is flagged if it's not last.

## Tasks

- [ ] Decide new table vs. evolve `Project`; write migration (Flask-Migrate).
- [ ] Migrate existing drill/cut projects (or archive them read-only).
- [ ] Service layer: Part CRUD, operation ordering, grouping by tool.
- [ ] G-code service: generate per-tool programs from one Part; ZIP naming.
- [ ] Subroutine numbering stays unique across all tools in a Part.
- [ ] Editor: operation list with tool per op; preview colors by tool.
- [ ] Order check: warn if the through-cut profile isn't the last operation.
- [ ] Tests: model, service, generation of a mixed drill + mill part.
- [ ] Update `docs/architecture/README-DATA.md` and `docs/usage/README-PROJECTS.md`.

## Open questions

- Manual tool change: one file per tool, or one file with a pause?
- Tubes: same model with tube stock, or keep tube projects separate for now?

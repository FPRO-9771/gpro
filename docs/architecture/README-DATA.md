# Data Layer Architecture

This document describes the database models, schemas, and data conventions in GPRO.

## Overview

GPRO uses SQLAlchemy ORM with Flask-Migrate for database management. The data layer includes:

- SQLAlchemy models: `Season`, `Project`, `Category`, `Part`, `Job`, `Material`, `Tool`,
  `MachineSettings`, `GeneralSettings`, `OnshapeLink`, `OnshapeCall`, `OnshapeAllowance`, `DeletedPart`
- JSON fields for nested data (a job's operations, a material's cutting parameters)
- Singleton pattern for settings
- UUID-based part and job identification

## Technology

- **ORM**: Flask-SQLAlchemy
- **Migrations**: Flask-Migrate (Alembic)
- **Database**: SQLite. In production the file is kept in a Cloud Storage bucket (see `docs/deploy.md`)

## Model Files

```
web/
├── extensions.py            # SQLAlchemy instance
├── models.py                # All model definitions
├── ops/operations.py        # The shape of a job's operations (pydantic models)
└── services/
    └── operation_service.py # Ids, ordering and the conversion to the G-code engine's input
```

## Database Models

### Part, Job, Season, Project and Category

A **Part** is one piece of stock and everything machined from it. It has ordered
**Jobs**. A Job is one setup: one type (drill or cut), one tool, one G-code program.
Parts are filed like tabs in Onshape: a **Season** holds **Projects** (a robot, or things made
together, like an Onshape document), and in a project each part has a **Category** (a robot
subsystem, like a folder of tabs). `PrintedPart` is filed the same way.

| Table | Columns | Notes |
|-------|---------|-------|
| `season` | `id`, `name` | Name is unique, e.g. "2027". The current season is `general_settings.current_season_id`. |
| `project` | `id`, `season_id`, `name`, `description`, `counting_since` | `counting_since` is when its build list was turned on, or null. Its links are in `project_link` (`position`, `name`, `url`, `note`). Name is unique in its season, ignoring case. Ids are never used again, so a deleted part can't be restored into another project. Only an empty one can be deleted. |
| `category` | `id`, `name` | Unique ignoring case (index on `lower(name)`). Shared by every project. Created on demand when a part names a new one. |
| `part` | `id` (UUID), `name`, `project_id`, `category_id`, `material_id`, `working_length`, `tube_sides`, `tube_axis`, `need`, `version`, `created_at`, `modified_at` | `need` is how many the project needs: changing it is not a new version. Project and category are required; material is optional. `part.season` is its project's. `working_length`, `tube_sides` and `tube_axis` are for tube stock. |
| `job` | `id` (UUID), `part_id`, `position`, `name`, `job_type`, `tool_id`, `operations`, `tube_side`, `created_at`, `modified_at` | Deleting a part deletes its jobs. `position` is the run order in the part, from 0. |

- **Material and `working_length` are on the part**: one piece of stock, one material.
- **A tube has four sides** (`web/services/tube_service.py`, `plans/tubes.md`). A job is
  on one of them: `job.tube_side`, 1 to 4, null off a tube. Sides 1 and 3 are the
  material's `outer_width` across, 2 and 4 its `outer_height`. X runs along the tube and
  Y across the side that is up; Y = 0 is the edge shared with the next side.
- **`part.tube_axis`** is the machine axis the tube lies along, `y` (the default) or `x`;
  it means nothing off a tube. Operations, checks, drawings and Onshape all have X along
  the tube either way. Only the finished G-code is turned (`src/utils/placement.py`).
- **Every side has an answer.** A side with jobs has its own cuts. For a side without,
  `part.tube_sides` holds what was decided, by side number: `{"2": "none", "3": "same"}`.
  `none` is no cuts; `same` is the opposite side's jobs, mirrored across the face
  (`OperationService.mirror`) each time they are drawn or generated, never stored. A side
  not in there and with no jobs is not decided yet. Putting a job on a side removes its
  entry (`PartService.settle_sides`).
- **A tube's jobs run side by side** (`TubeService.run_jobs`), in `position` order within
  a side.
- **One tool per job.** A drill job takes a drill, a cut job takes an end mill
  (`JobService` refuses anything else). A different tool means another job.
- **`job_type` is fixed** once the job is created.
- **`part.version`** starts at 1 and goes up on every change to the part or any of its
  jobs (`PartService.touch`). Nothing checks it yet; the stale-write check is in
  `plans/foundation.md`.

#### Operations

`job.operations` is an ordered JSON list. An operation is a type, the settings its
points share, and a list of points. The shape is defined once, as pydantic models, in
`web/ops/operations.py`; those models validate every write and export the schema MCP
uses.

```json
[
  {
    "id": "op_1a2b3c4d", "type": "circle", "label": "Bearing bores",
    "diameter": 1.125, "compensation": "interior", "hold_time": 0, "lead_in": null,
    "points": [
      {"id": "pt_5e6f7a8b", "type": "single", "x": 2.0, "y": 3.0},
      {"id": "pt_9c0d1e2f", "type": "linear", "x": 2.0, "y": 6.0,
       "axis": "x+", "spacing": 2.0, "count": 3}
    ]
  },
  {
    "id": "op_3a4b5c6d", "type": "line", "label": "Outline",
    "compensation": "exterior", "hold_time": 0,
    "lead_in": {"type": "ramp", "approach_angle": 270}, "pattern": null,
    "points": [
      {"id": "pt_7e8f9a0b", "type": "straight", "x": 0.5, "y": 0.5},
      {"id": "pt_1c2d3e4f", "type": "straight", "x": 4.5, "y": 0.5},
      {"id": "pt_5a6b7c8d", "type": "arc", "x": 4.5, "y": 3.5,
       "radius": 1.5, "direction": "ccw", "long_way": false}
    ]
  }
]
```

| Operation | Job type | Shared settings | Points |
|-----------|----------|-----------------|--------|
| `drill` | drill | `label` | `single`, `linear`, `grid` |
| `circle` | cut | `label`, `diameter`, `compensation`, `hold_time`, `depth`, `lead_in` | `single`, `linear` |
| `hexagon` | cut | `label`, `flat_to_flat`, `compensation`, `hold_time`, `depth`, `lead_in` | `single`, `linear` |
| `line` | cut | `label`, `compensation`, `hold_time`, `depth`, `lead_in`, `pattern` | `straight`, `arc` |

| Point | Fields |
|-------|--------|
| `single` | `x`, `y` |
| `linear` | `x`, `y` (the start), `axis`, `spacing`, `count` |
| `grid` | `x`, `y` (the start), `x_spacing`, `y_spacing`, `x_count`, `y_count` |
| `straight` | `x`, `y`, optional `corner_radius`. The first point of a path is its start. |
| `arc` | `x`, `y` (the end), `radius`, `direction`, `long_way` (or, as sent or as once stored, `center_x`, `center_y`, optional `direction`) |

- **`depth`** is how deep a cut goes, in inches, for a counterbore or pocket that stops
  part-way. `null` (or left out, as in operations saved before it existed) cuts through
  the material. Validation rejects a depth greater than the material's thickness.
- **`axis`** is `x+`, `x-`, `y+` or `y-`.
- **`compensation`** is `interior`, `exterior` or `none`.
- **`lead_in`** is `null` for the shop default (General Settings), otherwise
  `{type, approach_angle}`. Types: `trace`, `ramp`, `none`, for every cut type.
- **`pattern`** on a line (`{axis, spacing, count}`) repeats the whole path.
- **An arc** is stored by its `radius`, its `direction` (`cw` is G02, `ccw` is G03) and
  `long_way` (true for the arc that is more than half a circle). Its centre is worked
  out each time the path goes to the engine (`OperationService._rounded_path`,
  `arc_center_from_radius` in `src/utils/arc_utils.py`), so moving either end keeps the
  arc whole.
  - An arc may be sent with `center_x`, `center_y` and an optional `direction` instead.
    `OperationService.normalize` saves it by radius, and jobs saved before this are
    read by radius (the `Job` output model, `OperationService.arcs_by_radius`).
  - Two kinds of arc have no radius form and stay as a centre: one whose centre is
    not the same distance from both ends (validation reports it), and a half circle
    with no `direction` (which way it goes is not known; the engine cuts it clockwise).
- **`corner_radius`** on a `straight` point rounds the corner there. It is stored as
  what was asked for (the sharp corner and a radius), and worked out as an arc each
  time the path goes to the engine (`OperationService._rounded_path`,
  `src/utils/fillet.py`), so the radius can be changed later. `null`, `0` or left out
  (as in points saved before it existed) is a sharp corner. On a closed path the
  corner where it closes takes the radius of the first point, or else of the last.
- **Ids**: operations (`op_...`) and points (`pt_...`) each have a stable id. One sent
  without an id, or repeating another's, is given a new one when saved
  (`OperationService.normalize`).
- **Order**: the stored order is the run order. In a cut job the engine runs all
  circles, then hexagons, then lines, so operations are sorted that way on save.

#### What the G-code engine takes

The engine (`src/`) takes a different shape: four lists (`drill_holes`,
`circular_cuts`, `hexagonal_cuts`, `line_cuts`) in which every hole, circle and hexagon
is its own item. `OperationService.to_engine` flattens a job's operations into it;
`GCodeService` calls it wherever it hands operations to the engine. The engine itself
knows nothing about jobs.

That is also the shape projects were stored in before parts and jobs.
`OperationService.from_engine` converts the other way, and the migration
(`d41c7e05b9a2_parts_and_jobs.py`) uses the pair: each project became a part with one
job, and the downgrade turns each job back into a project.

### Material

Material definitions with G-code cutting parameters.

```python
class Material(db.Model):
    __tablename__ = 'material'

    id = db.Column(db.String(50), primary_key=True)  # e.g., 'aluminum_sheet_0125'
    display_name = db.Column(db.String(100), nullable=False)
    base_material = db.Column(db.String(50), nullable=False)  # 'aluminum', 'polycarbonate'
    form = db.Column(db.String(20), nullable=False)  # 'sheet' or 'tube'

    # Sheet dimensions
    thickness = db.Column(db.Float)  # inches (sheets only)

    # Tube dimensions
    outer_width = db.Column(db.Float)   # inches
    outer_height = db.Column(db.Float)  # inches
    wall_thickness = db.Column(db.Float)  # inches

    # G-code standards - nested JSON by tool type and size
    gcode_standards = db.Column(db.JSON, default=dict)
```

**Material Forms:**
- `sheet`: Uses `thickness` for depth
- `tube`: Uses `wall_thickness` for depth, `outer_width`/`outer_height` for bounds

**G-Code Standards JSON Schema:**

The parameter names, and which tool type has which, are defined once in
`src/constants.py` (`CUTTING_PARAMS`, `TOOL_TYPE_INFO`). Forms, ops and both materials
screens read that definition.

```json
{
  "drill": {
    "0.125": {
      "spindle_speed": 1000,
      "feed_rate": 5.0,
      "plunge_rate": 2.0,
      "pecking_depth": 0.05
    },
    "0.1875": {
      "spindle_speed": 900,
      "feed_rate": 4.5,
      "plunge_rate": 1.8,
      "pecking_depth": 0.06
    }
  },
  "end_mill_1flute": {
    "0.125": {
      "spindle_speed": 12000,
      "feed_rate": 20.0,
      "plunge_rate": 5.0,
      "pass_depth": 0.03
    }
  },
  "end_mill_2flute": {
    "0.125": {
      "spindle_speed": 10000,
      "feed_rate": 15.0,
      "plunge_rate": 4.0,
      "pass_depth": 0.025
    }
  }
}
```

**Parameter Units:**
- `spindle_speed`: RPM
- `feed_rate`: inches/minute
- `plunge_rate`: inches/minute (Z-axis)
- `pecking_depth`: inches (drill peck increment)
- `pass_depth`: inches (cutting pass increment)

### Tool

Drill bits and end mills available for jobs.

```python
class Tool(db.Model):
    __tablename__ = 'tool'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    tool_type = db.Column(db.String(30), nullable=False)
    size = db.Column(db.Float, nullable=False)  # Diameter
    size_unit = db.Column(db.String(5), default='in')  # 'in' or 'mm'
    description = db.Column(db.String(100))  # User-friendly label
```

**Tool Types:**
- `drill`: Standard drill bit
- `end_mill_1flute`: Single-flute end mill (better for plastics)
- `end_mill_2flute`: Two-flute end mill (general purpose)

**Common Sizes (inches):**
- 0.125 (1/8")
- 0.1875 (3/16")
- 0.25 (1/4")
- 0.375 (3/8")
- 0.5 (1/2")

### MachineSettings

Singleton model for CNC machine configuration. Always has `id=1`.

```python
class MachineSettings(db.Model):
    __tablename__ = 'machine_settings'

    id = db.Column(db.Integer, primary_key=True)  # Always 1
    name = db.Column(db.String(100), default='OMIO CNC')

    # Travel limits
    max_x = db.Column(db.Float, default=15.0)  # inches
    max_y = db.Column(db.Float, default=15.0)  # inches

    # Units
    units = db.Column(db.String(10), default='inches')  # 'inches' or 'mm'

    # Controller type
    controller_type = db.Column(db.String(20), default='mach3')
    # Options: 'mach3', 'mach4', 'grbl', 'linuxcnc'

    # Capabilities
    supports_subroutines = db.Column(db.Boolean, default=True)
    supports_canned_cycles = db.Column(db.Boolean, default=True)

    # Output path for G-code files
    gcode_base_path = db.Column(db.String(500), default='C:\\Mach3\\GCode')
```

**Singleton Pattern:**
The service layer auto-creates this row if missing:

```python
@staticmethod
def get_machine_settings():
    settings = MachineSettings.query.get(1)
    if not settings:
        settings = MachineSettings(id=1, ...)
        db.session.add(settings)
        db.session.commit()
    return settings
```

### GeneralSettings

Singleton model for G-code generation defaults. Always has `id=1`.

```python
class GeneralSettings(db.Model):
    __tablename__ = 'general_settings'

    id = db.Column(db.Integer, primary_key=True)  # Always 1

    # Z heights
    safety_height = db.Column(db.Float, default=0.5)   # inches
    travel_height = db.Column(db.Float, default=0.2)   # inches

    # Spindle warmup
    spindle_warmup_seconds = db.Column(db.Integer, default=2)

    # ... lead-in, feed reduction and bounds settings ...

    # The season new projects go into and the home screen opens on
    current_season_id = db.Column(db.Integer, db.ForeignKey('season.id'), nullable=True)
```

**Height Definitions:**
- `safety_height`: Z position for safe moves (clears all clamps/fixtures)
- `travel_height`: Z position during rapid moves between operations

### OnshapeLink

Which Onshape part a GPRO part is the same thing as, at most one each (`part_id` is
unique). Read and forgotten through `web/services/onshape_link_service.py`. An import
writes it once the part is made (`made_in` is `onshape`). An upload (`gpro`) writes it
before its first call to Onshape. Until the upload finishes, `onshape_part_id`, `microversion` and
`part_version` are empty, and for a new document its ids are too until Onshape has made it. Deleted with its part, and not copied with it. Why it is a table
of its own is in `plans/onshape-json/README.md`.

`sent` (JSON), `sent_name` and `sent_at` are what was last sent, to work out what has changed since
(`onshape_export/changes.py`, `plans/onshape-json/sync.md`). Empty for imports, and for uploads made before GPRO kept
this, until their first update.

### DeletedPart

A part someone deleted, so that it can be put back (`PartService.delete`, `restore`): its id, name, who and when,
and `data`, the columns of the part, its jobs, its Onshape link and its `build_change` rows. Restoring removes the row.

### OnshapeCall and OnshapeAllowance

Every call GPRO makes to Onshape, and how many there are to use. Only
`web/services/onshape_usage.py` reads or writes them.

`OnshapeCall` (`onshape_call`) is a row a call, never changed or deleted: `made_at`, `user_id` and
`who` (their id on fpro.team, and their name then: "Claude for Sam" if it came through Claude), `action` and `subject` (what for), `run` (shared by the calls of one press of a button),
`method`, `path`, `status`, and `counted` (Onshape charges for 2xx and 3xx answers only). It is saved
through a session of its own, so undoing the work it was part of doesn't undo the record.

`OnshapeAllowance` (singleton, id=1) has the plan's `yearly_calls` and the day it renews, the limits
`daily_per_person` and `daily_team`, and `onshape_said` / `onshape_said_at`: what a mentor read off
Onshape's own usage page. The count goes on from there until the year renews.

### PrintedPart

A part to be 3D printed (`printed_part`): name, project, category, where it is in Onshape or the `file_name` it
came from (one or the other), `original` (that file's id at fpro.team), `size_mm`, `model`, the hash that names its file, and
`tab_version`, the state of its Onshape tab the model came from. See `README-PRINTING.md`.

### PrintHelper

A lab Mac that can send prints (`print_helper`): `computer`, `key_hash`, `set_up_by`, `set_up_at` and
`last_seen`, to the hour. See `README-PRINTING.md`.

### PrintRun

One print sent to a printer (`print_run`): the part, printer and sender (names kept too, as it outlives
them), `file`, `spool`, `copies`, `seconds`, `grams`, `state`, `problem`, and `good`: how many came out well, once
someone has said (`PrintRun.ask_good`). Its progress is in memory, not
here. See `README-PRINTING.md`.

### Printer

One of the team's 3D printers (`printer`): a short unique `name`, and `ip_address`, `access_code` and
`serial_number`, each blank until a mentor fills it in.

### The build list

What a project needs, and has (`web/services/build_list_service.py`, which does all the arithmetic). A line of it is a
`Part`, a `PrintedPart` or a `BoughtItem`, each with a `need`.

| Table | Columns | Notes |
|-------|---------|-------|
| `bought_item` | `id` (UUID), `name`, `project_id`, `category_id`, `need`, `unit`, `url`, `store`, `note`, `asked_by`, `lab_checked`, `created_at` | Something bought. `lab_checked` is false until someone has looked if we have it. |
| `store_order` | `id`, `store`, `by`, `started_at`, `placed_at`, `number` | A cart while `placed_at` is null. A cart is for one project; one with no lines is deleted. |
| `order_line` | `id`, `order_id`, `item_id`, `quantity` | `quantity` is null in a cart. An item is in one cart at most. |
| `build_change` | `id`, one of `part_id`, `printed_part_id`, `item_id`; `what`, `change`, `by`, `at`, `made_from`, `order_line_id`, `ordered`, `print_id`, `undo` | What someone did to a line, in words. |

- **Have** is the sum of a line's `change`. It is kept nowhere else, so history and number can't disagree.
- **On order** is what placed lines ordered, less the `change` of rows with their `order_line_id`.
- **Undo** (`BuildListService.undo`) writes the opposite of a change, with the same `order_line_id` and `made_from`, so
  the sums come right by themselves. Nothing is deleted. `undo` says what else to put right (`UNDO_*` in the service) and
  is null for what can't be undone, or has been. `ordered` is what a change did to `order_line.quantity`: change that
  only with a row that says so. A count closes what was done to
  the bin before it, and a change to how many were ordered the ones before that, until it is undone itself.
- **`made_from`** is the `Part.version` or `PrintedPart.model` they were made from. Another one now means the part has
  changed since. A new name, project or category isn't a change of shape, so `PartService` carries it over
  (`BuildListService.refiled`).
- **Setting `need`** moves neither `Part.version` nor `modified_at`.
- SQLite doesn't enforce the foreign keys: whatever deletes a line deletes its history first (`forget`).

### People

There are none here. Who people are comes from fpro.team (`web/auth.py`, `README-SERVER.md`). What
someone did is kept with their name as it was: `OnshapeCall.who`, `PrintRun.sent_by`.

## Entity Relationships

```
Season ◀── Project ◀──┐
                      ├── Part ──────> Material ──> gcode_standards (JSON)
Category ◀────────────┘    │
                           └──< Job ─> Tool
                                 │
                                 └──> operations (JSON list)

MachineSettings (singleton, id=1)

GeneralSettings (singleton, id=1) ──> Season (current)
```

## Database Migrations

### Creating Migrations

```bash
# After modifying models
flask db migrate -m "Description of change"
```

### Applying Migrations

```bash
# Development
flask db upgrade

# Production: runs on startup of every deploy (see the Procfile)
```

### Migration Files

Stored in `migrations/versions/`:

```
migrations/
├── env.py
├── alembic.ini
└── versions/
    ├── abc123_initial.py
    ├── def456_add_tube_void.py
    └── ...
```

## Seed Data (`seed_data.py`)

Fills an empty database: machine and general settings, materials with cutting
parameters, tools, the season "2027" (as the current season) and a project with one sample part with a
drill job and a cut job. Each step is skipped if its data is already there, so it is
safe to run again.

```bash
python seed_data.py
```

## Data Validation

### Model-Level

Basic constraints via SQLAlchemy:

```python
name = db.Column(db.String(100), nullable=False)
```

### Operation Shape

`web/ops/operations.py` rejects anything that doesn't match the operations schema
(unknown fields, a point type the operation can't hold, a size of zero) before a
service sees it, with the path to the bad value, e.g.
`operations.0.circle.points.1.linear.axis`.

### Service-Level

Business rules are checked in services, which raise the errors in
`web/services/errors.py` (`NotFoundError`, `InvalidError`, `ConflictError`):

- `JobService`: the tool matches the job type; operations belong in the job's type;
  `save_part_jobs` and `reorder_jobs` name every job of the part exactly once.
- `PartService`: the material and project exist.
- `ProjectService`: the season exists, and has no other project by that name; a project is empty before it is deleted.
- `SettingsService`: season and category names are not already in use.
- `GCodeService.validate(job, operations=None)`: what generation needs (material, tool,
  at least one point, everything inside machine bounds). It can check unsaved
  operations in place of the saved ones.

## Key Conventions

1. **UUID Part and Job IDs**: Parts and jobs use UUID strings for unique identification across environments.

2. **String Material IDs**: Materials use descriptive string IDs like `aluminum_sheet_0125` for readability.

3. **Auto-Increment Tool IDs**: Tools use simple integer IDs since they're managed centrally.

4. **Singleton Settings**: Machine and General settings always use `id=1`, auto-created if missing.

5. **JSON for Nested Data**: Operations and G-code standards are stored as JSON. Operations have a fixed schema (`web/ops/operations.py`).

6. **UTC Timestamps**: All timestamps stored in UTC, converted for display.

7. **Inches as Base Unit**: All dimensions stored in inches; G-code output also uses inches (G20).

# Data Layer Architecture

This document describes the database models, schemas, and data conventions in GPRO.

## Overview

GPRO uses SQLAlchemy ORM with Flask-Migrate for database management. The data layer includes:

- Eight SQLAlchemy models: `Season`, `Category`, `Part`, `Job`, `Material`, `Tool`,
  `MachineSettings`, `GeneralSettings`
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

### Part, Job, Season and Category

A **Part** is one piece of stock and everything machined from it. It has ordered
**Jobs**. A Job is one setup: one type (drill or cut), one tool, one G-code program.
Parts are filed under a **Season** and a **Category** (a robot subsystem).

| Table | Columns | Notes |
|-------|---------|-------|
| `season` | `id`, `name` | Name is unique, e.g. "2027". The current season is `general_settings.current_season_id`. |
| `category` | `id`, `name` | Unique ignoring case (index on `lower(name)`). Shared by every season. Created on demand when a part names a new one. |
| `part` | `id` (UUID), `name`, `season_id`, `category_id`, `material_id`, `working_length`, `version`, `created_at`, `modified_at` | Season and category are required; material is optional. `working_length` is for tube stock. |
| `job` | `id` (UUID), `part_id`, `position`, `name`, `job_type`, `tool_id`, `operations`, `tube_void_skip`, `tube_orientation`, `tube_axis`, `created_at`, `modified_at` | Deleting a part deletes its jobs. `position` is the run order in the part, from 0. |

- **Material and `working_length` are on the part**: one piece of stock, one material.
  Tube orientation, axis and void skip are on the job, because the tube may be turned
  over or moved between jobs.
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
       "center_x": 4.5, "center_y": 2.0, "direction": "ccw"}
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
| `straight` | `x`, `y`. The first point of a path is its start. |
| `arc` | `x`, `y` (the end), `center_x`, `center_y`, optional `direction` |

- **`depth`** is how deep a cut goes, in inches, for a counterbore or pocket that stops
  part-way. `null` (or left out, as in operations saved before it existed) cuts through
  the material. Validation rejects a depth greater than the material's thickness.
- **`axis`** is `x+`, `x-`, `y+` or `y-`.
- **`compensation`** is `interior`, `exterior` or `none`.
- **`lead_in`** is `null` for the shop default (General Settings), otherwise
  `{type, approach_angle}`. Types: `trace`, `ramp`, `none`, for every cut type.
- **`pattern`** on a line (`{axis, spacing, count}`) repeats the whole path.
- **Arc `direction`** is `cw` (G02) or `ccw` (G03). Leave it out to work it out from the
  points by cross product. A half circle (180°) can't be worked out and needs it set.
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

    # Limits a job's program is checked against (null: not checked).
    # Placeholders until measured: SettingsService.MACHINE_PLACEHOLDERS
    max_z = db.Column(db.Float)            # Z travel, inches
    max_feed = db.Column(db.Float)         # Top speed, inches a minute
    spindle_min_rpm = db.Column(db.Float)
    spindle_max_rpm = db.Column(db.Float)
    probe_height = db.Column(db.Float)      # the puck; null until measured
    probe_max_travel = db.Column(db.Float)  # how far down to look for it

    # Units
    units = db.Column(db.String(10), default='inches')  # 'inches' or 'mm'

    # Controller type
    controller_type = db.Column(db.String(20), default='mach3')
    # Options: 'mach3', 'mach4', 'grblhal', 'grbl', 'linuxcnc'. It decides the
    # G-code dialect written: src/constants.py, CONTROLLERS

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

    # The season new parts go into and the home screen opens on
    current_season_id = db.Column(db.Integer, db.ForeignKey('season.id'), nullable=True)

    # How much of machine control anyone can see: 'off', 'status' or 'on'. Null is off
    machine_control = db.Column(db.String(10))
```

**Height Definitions:**
- `safety_height`: Z position for safe moves (clears all clamps/fixtures)
- `travel_height`: Z position during rapid moves between operations

### User

Someone who may sign in (`web/auth.py`, `README-SERVER.md`). The table is `users`,
because `user` is a reserved word in Postgres.

| Column | Notes |
|--------|-------|
| `id` | Integer. What the session cookie holds |
| `name` | Shown in the header and on the Users page |
| `email` | Google account address, lower case, unique. Blank for someone with no Google account |
| `username` | Lower case, unique. Blank for someone who only uses Google |
| `password_hash` | Werkzeug hash of the password that goes with `username`. Never sent anywhere |
| `is_mentor` | Mentors manage users. Nothing else depends on it yet |
| `created_at` | |

A user has an `email`, a `username` with a password, or both (`UserService.create`).
Nothing refers to a user yet: parts and jobs do not record who made or changed them.

### MachineRun

One job cut on the machine: a row of cut history (`MachineService`, `README-OPS.md`,
"The machine on the site"). Written by the machine agent at the start of a cut and at
its end.

| Column | Notes |
|--------|-------|
| `id` | Made by the agent (a UUID), so a start or an end received twice changes nothing |
| `part_id`, `job_id` | Null once the part or job is deleted (`ON DELETE SET NULL`); history outlives them |
| `part_name`, `job_name`, `tool` | As they were when cut |
| `agent_id` | Which agent cut it |
| `started_at`, `finished_at` | UTC, by the agent's clock. `finished_at` is null until the end is reported |
| `outcome` | The contract's: `finished`, `stopped` or `failed`. Null until the end is reported |

**Whether the machine is cutting is never read from this table.** A row with no end is
"cutting" only while the machine's status says it is on that job; otherwise its end
was never reported. The machine's live status is not in the database at all: the latest
report is kept in the server's memory.

`work_zero_id` points at the zero the cut was made at. Nothing fills it in until the
Cut button is built.

### WorkZero

Where work zero was set on the machine: one row each time any axis is zeroed, never
changed (`WorkZeroService`). Written by the agent; its shape is `WorkZero` in
`machine/report.py`.

| Column | Notes |
|--------|-------|
| `id` | Made by the agent, so a record received twice is kept once |
| `part_id`, `job_id` | The job that was loaded, if one was. Null once deleted |
| `x`, `y`, `z` | Machine positions, inches. Null for an axis with no zero |
| `xy_from`, `z_from` | Words: "by eye", "probe", or a place's name |
| `z_tool` | The tool Z was set with: Z is only right for that tool |
| `set_at`, `agent_id` | When, by the agent's clock (UTC); which agent |

**"The part's zero" is the newest row for the part, by `set_at`.** It is not a column
on `Part`: setting zero does not edit the part, so its version and modified date stay.

### MachinePlace

A named spot on the table, in machine coordinates: `name` (unique, whatever the case),
`kind`, `x`, `y`, `saved_at`, `saved_by` (a name, as it was), `agent_id`. Kinds: `zero`
(any number: the corner of a piece of stock sits here), `tool_change` and `check` (one
of each; saving again moves it).

## Entity Relationships

```
Season ◀──┐
          ├── Part ──────> Material ──> gcode_standards (JSON)
Category ◀┘    │
               └──< Job ─> Tool
                     │
                     └──> operations (JSON list)

MachineSettings (singleton, id=1)

GeneralSettings (singleton, id=1) ──> Season (current)

MachineRun ··> Part, Job, WorkZero (kept when they are deleted)
WorkZero ··> Part, Job (kept when they are deleted)

MachinePlace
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
parameters, tools, the season "2027" (as the current season) and one sample part with a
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
- `PartService`: the material and season exist.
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

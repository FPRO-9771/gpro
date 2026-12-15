# G-Code Generation Architecture

This document describes the G-code generation pipeline in GPRO, covering the core algorithms and modules in `src/`.

## Overview

The G-code generation system converts user-defined operations (drill holes, circular cuts, hexagonal cuts, line cuts) into machine-readable G-code for OMIO CNC machines. The pipeline handles:

- Pattern expansion (single points → linear/grid patterns)
- Geometry calculations (hexagon vertices, arc directions)
- Multi-pass depth management
- Tool radius compensation
- M98 subroutine generation for Mach3
- Tube void detection and filtering
- Two dialects of the same program: Mach3 and grblHAL (see "Dialects")
- Reading a program back to the path it traces (see "Reading G-Code Back")

## Module Structure

```
src/
├── constants.py          # Enums and type constants
├── models.py             # Dataclasses for Points, Cuts, Parameters
├── gcode_generator.py    # Main orchestrator (WebGCodeGenerator)
├── pattern_expander.py   # Pattern → coordinate expansion
├── hexagon_generator.py  # Hexagon vertex calculations
├── tube_void_checker.py  # Hollow tube center detection
└── utils/
    ├── units.py              # Unit conversion (in ↔ mm)
    ├── multipass.py          # Multi-pass depth calculations
    ├── tool_compensation.py  # Tool radius offset
    ├── arc_utils.py          # Arc direction & I/J offsets
    ├── gcode_format.py       # G-code command formatting
    ├── subroutine_generator.py  # M98 subroutine files
    ├── gcode_reader.py       # A program read back: its moves, time, extent
    ├── program_checks.py     # The one list of checks before a cut
    ├── lead_in.py            # Ramped lead-in geometry calculations
    ├── trace.py              # Trace lead-in: down along the cut's own line
    ├── validators.py         # Coordinate validation
    ├── file_manager.py       # Output file handling
    ├── config_writer.py      # Debug config file generation
    ├── svg_arc.py            # SVG arc parameter conversion
    └── corner_detection.py   # Corner analysis for feed reduction
```

## Dialects

One engine writes every program. A **dialect** is only how the program is written
down for a controller. The moves, feeds, speeds, depths and lead-ins are the same in
each, and `tests/src/test_proving_set.py` proves it for every kind of cut.

| | Mach3 (`DIALECT_MACH3`) | grblHAL (`DIALECT_GRBLHAL`) |
|---|---|---|
| Files | `main.nc` plus numbered subroutine files | One program |
| A repeat (passes of a cut, holes in a row) | `M98 (-path\1000.nc) L30`: the file, 30 times | The file's lines written out 30 times |
| A cut's hold time | `G04 P500` (milliseconds) | `G04 P0.500` (seconds) |
| The spindle's warm-up | `G04 P2` (seconds) | The same |

- **Which is written** follows the machine's controller: `MachineSettings.controller_type`
  through `dialect_for_controller` (`src/constants.py`). Mach3, Mach4 and LinuxCNC
  get Mach3's; grblHAL and GRBL get grblHAL's. `GCodeService.generate(job, dialect=...)`
  asks for one by name.
- **The loops are there for Mach3 alone.** They were a way round the 500-line limit
  of the shop's Mach3. They mean nothing else, so writing them out loses nothing,
  and grblHAL has no files to call: a program is sent to it a line at a time.
- **The grblHAL program is the Mach3 program with its loops written out,** not a
  different way of making the cut. So it is planned as loops whatever "Supports
  Subroutines" says (`WebGCodeGenerator.loops`), and the one place the two part is
  `WebGCodeGenerator._repeat`: an `M98` call, or the subroutine's lines `count` times.
  - The engine's older inline mode (Mach3 with subroutines off) is **not** the same
    path for a row of drilled holes: it lifts to the safety height after each peck,
    where the subroutine lifts to the surface. It is kept as it was, for Mach3.
- **The two kinds of dwell are named apart:** `generate_warmup_dwell` and
  `generate_hold_dwell(seconds, dialect)` write them, `dwell_seconds` reads them
  back. In a Mach3 program the wait straight after `M03` is the warm-up, in seconds;
  every other is a hold, in milliseconds.
- **A grblHAL program has no `N` words** (the agent numbers the lines it sends), no
  comments, and only the codes in `gcode_reader.ACCEPTED_CODES`.
- `GenerationResult.dialect` and the `generate_gcode` op's output name the dialect.
  A download says it in `config.txt`.

## What Wrote Each Line (`GenerationResult.sources`)

**Beside every program is a list, one entry per line of the main program: the
operation and point that wrote it.** It is never in the program: G-code has no
comments.

```python
Source(operation_id, point_id=None)        # src/models.py. A path names no point
result.sources: List[Optional[Source]]     # One per line of main_gcode, in order
result.source_at(line) → Optional[Source]  # line from 1, as gcode_reader numbers it
```

- **How the ids get there:** `OperationService.to_engine` puts `operation_id` (and
  `point_id`, but for a path) on every item. `pattern_expander` passes them on to
  each circle, hexagon and path it makes (`Source.keys`). A hole is only its
  (x, y), so it is matched back to its point by where it is.
- **How a line gets its source:** every cut's lines pass through
  `WebGCodeGenerator._wrote(source, lines)` as they are written, and `generate`
  lays those runs beside the program. **A new way of writing a cut must go through
  `_wrote`.** If the runs do not account for every line, the lines name nothing.
- The header and footer have no source. Nor has anything written from items with
  no ids (the engine called directly).
- For Mach3 a move in a subroutine has the line of the `M98` call that ran it
  (`gcode_reader`), so the main program's list is enough.
- A row or grid is one point: all its holes or cuts name that point. Copies of a
  patterned path all name the path's operation.
- What it is for: a fault found by a check is on a line; this says which operation
  to show it on. See "Checks Before a Cut".

## Checks Before a Cut (`src/utils/program_checks.py`)

**One list, in one place, run in both places a program can be stopped.**

```python
CHECKS: Tuple[Check, ...]     # The list. Check(name, purpose, find, about)
check_program(path, limits=ProgramLimits()) → List[ProgramIssue]   # Runs all of it
ProgramLimits(deepest_z, rapid_floor, spindle_range, max_feed, max_height, table, work_zero)
    # The numbers the checks hold a program to. One that is None is not known
    # here, and its check is skipped
```

| Check | A fault when | Needs |
|-------|--------------|-------|
| `readable` | A line could not be read, or uses a code the controller is not known to take | |
| `arcs close` | An arc does not end on its own circle: off by more than 0.005 mm and 0.1% of the radius, or by more than 0.5 mm (grblHAL's rule, held to for every controller) | |
| `feeds set` | A cut has no feed | |
| `spindle on` | A cut is made with the spindle off | |
| `spindle speed` | A speed is outside the machine's range | `spindle_range` |
| `feed` | A feed is above the machine's top speed | `max_feed` |
| `depth` | A move goes deeper than the stock and its allowance | `deepest_z` |
| `rapids` | A rapid goes down to below the rapid clearance, or sideways under it. Straight up out of a hole is fine | `rapid_floor` |
| `z travel` | The program's range of Z is more than the machine's | `max_height` |
| `on the table` | From this work zero, any of the program is off the table | `table`, `work_zero` |

| Where it runs | When | With the numbers it knows |
|---------------|------|---------------------------|
| The site: `GCodeService.program_issues`, part of `validate_issues` | A job is validated: on the part screen, and before any generate or download | The stock's thickness, the shop's settings, the machine's settings (`GCodeService.program_limits`) |
| The agent: `machine/precut.py`, called by every `Machine`'s `run_program` | A cut is about to start | The machine's own spindle range, top speed and Z travel and, once homed, where work zero is on the table (`precut.limits_of`) |

- **To add a check:** write a function in `program_checks.py` and add it to
  `CHECKS`. Nothing else changes; both places run it. If it needs a number, add a
  field to `ProgramLimits` and fill it in `program_limits` (site), `limits_of`
  (agent), or both. **Never add a check anywhere else.**
- **What is checked is the program itself,** read back, not the job's settings: on
  the site the job is generated first, so what is checked is what would be written.
- A fault found on many lines is reported once, at the first, with how many more
  (`ProgramIssue.more`). `str(issue)` says the line and the count, for the agent's
  command line; the site shows `issue.message` alone.
- **A fault says which operation it is in.** On the site the reader is given what
  wrote each line (`read_program(..., sources=...)`, from "What Wrote Each Line"),
  and puts it on every `Move` and `ProgramIssue` as `.source`. The checks do not
  look into it. `validate_issues` gives its `operation_id` to the part screen,
  which opens the row and marks it red.
  - A fault in several operations is reported once for each (`_once` groups by
    source). The site names operations, not points: a fault in every hole of an
    operation is said once.
  - A fault that is not about one operation is reported once and names none: the
    spindle speed and the feed (the material's and the tool's), Z travel, the
    table. A new check of that kind passes `by_operation=False` to `_once`.
  - The agent is given no sources: its faults are as they were, by line.
- **A message says what is wrong, in the part screen's words, and never where on
  the site to put it right.** The agent says it too, at the machine. Each check
  says what kind of thing it is about (`Check.about`), and `check_program` puts
  that and the check's name on every fault (`ProgramIssue.about`, `.check`):

  | `about` | Put right | The site adds (`GCodeService.WHERE_TO_PUT_RIGHT`) |
  |---------|-----------|------|
  | `operation` (the default) | In the operation it is in: `arcs close`, `depth` | Nothing: the fault opens the operation |
  | `parameters` | The material's cutting parameters: `spindle speed`, `feed` | "Change it for this material and tool in Settings > Materials" |
  | `settings` | The shop's heights: `z travel` | "Check the heights in Settings > General" |
  | `machine` | The machine, or where the stock is: `on the table` | "Check Settings > Machine" |
  | `program` | Nothing drawn: `readable`, `feeds set`, `spindle on`, `rapids` | "This should not happen: tell a mentor" |

  `validate_issues` passes `about` on; the `validate_part` op gives it out.
- **A fault with an arc names the arc's point.** The line a fault is on cannot say
  which arc of a path it is: for Mach3 the arcs are in a subroutine, and the
  program's arc is not the drawn one (compensation moves it; it may be a copy in a
  row). So the fault says where it is (`ProgramIssue.place`, the arc's end), and
  `GCodeService._arc_point` finds the drawn arc that does not close (by the
  check's own rule, `arc_closes`) whose end is nearest.
- The depth message says the stock's thickness where it is known
  (`ProgramLimits.stock_thickness`, the site). `deepest_z` is the limit.
- The checks are pure: no database, no machine.

**Arcs a little out are put right before they are checked.** An arc as drawn is
often a few thousandths out, because coordinates are typed to three places.
`arc_utils.close_path_arcs` moves the centre of such an arc the least it can be so
that it is the same distance from both ends, when the arc is out by no more than
0.005 inch (`ARC_REPAIR_TOLERANCE`). It runs on every path, in both dialects, before
compensation. An arc further out is a mistake in the drawing: it is left as drawn,
and `arcs close` refuses the job.

## Reading G-Code Back (`src/utils/gcode_reader.py`)

The reverse of the engine: it follows a program and gives back what it does. Pure.

```python
read_program(gcode, dialect, subroutines=None, start=(0, 0, 0)) → ProgramPath
    # Follows absolute and relative moves, arcs, dwells and, for Mach3,
    # M98 calls with their L count

ProgramPath.moves        # List[Move], in order
ProgramPath.issues       # List[ProgramIssue]: what could not be read, codes not accepted
ProgramPath.seconds(rapid_rate)   # Time, with no allowance for speeding up and slowing
ProgramPath.extent()     # ((min x, y, z), (max x, y, z))
ProgramPath.end          # Where the tool finishes

Move(kind, start, end, line, feed, centre, clockwise, dwell, spindle)
    # kind: RAPID, FEED, ARC or DWELL. line: the line of the main program
    # .length, .sweep, .seconds(rapid_rate), .point_at(share), .points(chord_error)

compare_paths(expected, other) → List[str]
    # A sentence for each difference; empty when two programs trace the same path
```

- **Issues** are what the reader itself could not make sense of: text that cannot
  be read, and a code or word the dialect's controller is not known to take
  (`ACCEPTED_CODES`, `ACCEPTED_LETTERS`). Everything else that can be wrong with a
  program is a check: see "Checks Before a Cut".
- Each `Move` keeps the line it was written as (`.text`), for messages.
- **An arc with no X or Y word is a full circle.** That is how a circle's flat lap
  is written, and how grblHAL's firmware cut it on a desk.
- It reads X, Y and Z only. The engine writes no other axis: a tube job is an
  ordinary program for one face.
- Used by: the proof on paper (`tests/src/test_proving_set.py`), and
  `machine/compare.py`, which holds a recorded run against the path expected
  (`README-MACHINE.md`).

### The proving set (`web/services/proving_service.py`)

Twenty small jobs that between them use everything the engine can write: drilled
rows and grids; circles, hexagons and open paths with each lead-in; a closed path
with arcs; sharp corners; inside and outside compensation; rows of the same cut; a
pocket; a hold; both faces of a tube. `ProvingService.jobs(material)` describes
them and the `create_proving_part` op makes them as an ordinary part, so what is
proved is the real pipeline.

## Data Models (`src/models.py`)

Core dataclasses used throughout the pipeline:

```python
@dataclass
class Point:
    x: float
    y: float

@dataclass
class GCodeParams:
    spindle_speed: int                  # RPM
    feed_rate: float                    # in/min
    plunge_rate: float                  # in/min (Z-axis feed)
    material_depth: float               # Total cut depth (inches)
    pecking_depth: Optional[float]      # Drill peck increment
    pass_depth: Optional[float]         # Cutting pass increment

@dataclass
class CircleCut:
    center: Point
    diameter: float

@dataclass
class HexCut:
    center: Point
    flat_to_flat: float     # Distance between parallel flats

@dataclass
class LineCutPoint:
    x: float
    y: float
    line_type: str              # 'start', 'straight', 'arc'
    arc_center_x: float         # For arc segments
    arc_center_y: float         # For arc segments
    arc_direction: str = None   # Optional: 'cw' or 'ccw' to override auto-detection

@dataclass
class LineCut:
    points: List[LineCutPoint]
```

For closed paths, include a final point returning to start. Closure is auto-detected.

**Tool Compensation Types (passed separately in operations):**
- `none`: Tool center follows the exact path (default)
- `interior`: Tool offsets inward (for pockets/windows - material stays outside)
- `exterior`: Tool offsets outward (for cutting out shapes - material stays inside)

Compensation is specified per-operation in the operations dict, not in the dataclass.

## Constants (`src/constants.py`)

Shared enumerations:

```python
# Tool types
TOOL_TYPE_DRILL = 'drill'
TOOL_TYPE_END_MILL_1FLUTE = 'end_mill_1flute'
TOOL_TYPE_END_MILL_2FLUTE = 'end_mill_2flute'

# Project types
PROJECT_TYPE_DRILL = 'drill'
PROJECT_TYPE_CUT = 'cut'

# Material forms
MATERIAL_FORM_SHEET = 'sheet'
MATERIAL_FORM_TUBE = 'tube'

# Operation pattern types
OP_TYPE_SINGLE = 'single'
OP_TYPE_PATTERN_LINEAR = 'pattern_linear'
OP_TYPE_PATTERN_GRID = 'pattern_grid'

# Line segment types
LINE_TYPE_START = 'start'
LINE_TYPE_STRAIGHT = 'straight'
LINE_TYPE_ARC = 'arc'
```

## Pattern Expansion (`src/pattern_expander.py`)

Converts pattern definitions to individual coordinates.

### Single Point
No expansion needed - returns as-is.

### Linear Pattern
```python
expand_linear_pattern(start_x, start_y, axis, spacing, count)
```
Generates `count` points along `axis` ('x' or 'y') with given `spacing`.

Example: `(0, 0, 'x', 0.5, 4)` → `[(0,0), (0.5,0), (1.0,0), (1.5,0)]`

### Grid Pattern
```python
expand_grid_pattern(start_x, start_y, x_spacing, y_spacing, x_count, y_count)
```
Generates a rectangular grid of points.

Example: `(0, 0, 1.0, 0.5, 3, 2)` → 6 points in a 3×2 grid

### Operation Expanders
```python
expand_drill_operations(operations) → List[Tuple[float, float]]
expand_circular_operations(operations) → List[Dict]
expand_hexagonal_operations(operations) → List[Dict]
expand_all_operations(operations) → Dict  # All types combined
```

## Hexagon Geometry (`src/hexagon_generator.py`)

Calculates vertices for **point-up** hexagons (vertices at top/bottom, flats on left/right sides).

### Key Formulas
```python
apothem = flat_to_flat / 2                    # Center to flat edge
circumradius = flat_to_flat / sqrt(3)         # Center to vertex
```

### Vertex Order (clockwise from top)
```
        1 (top)
       / \
      /   \
   6 /     \ 2
     \     /
      \   /
   5   \ / 3
        4 (bottom)
```

### Functions
```python
calculate_hexagon_vertices(center_x, center_y, flat_to_flat)
    → List[Tuple[float, float]]  # 6 vertices

calculate_compensated_vertices(center_x, center_y, flat_to_flat, tool_diameter, compensation='interior')
    → List[Tuple[float, float]]  # Vertices offset based on compensation type

get_hexagon_start_position(vertices) → Tuple[float, float]

calculate_hexagon_bounds(center_x, center_y, flat_to_flat)
    → Tuple[min_x, min_y, max_x, max_y]
```

### Tool Compensation
Vertices are offset by `tool_radius * 2 / sqrt(3)` along the angle bisector:
- `interior` (default): Offset inward - resulting hexagon matches flat_to_flat
- `exterior`: Offset outward - cuts out a hexagon of flat_to_flat size
- `none`: No compensation - tool center follows exact vertices

The canonical implementation is in `src/utils/tool_compensation.py`; `hexagon_generator.py` re-exports it for backward compatibility.

## Tube Void Detection (`src/tube_void_checker.py`)

For hollow tube stock, operations entirely within the void are skipped.

### Void Calculation
```python
calculate_void_bounds(outer_width, outer_height, wall_thickness)
    → (void_x_min, void_y_min, void_x_max, void_y_max)
```

The void is the rectangular hollow area inside the tube walls.

### Containment Checks
```python
point_in_void(x, y, void_bounds, tool_radius) → bool
circle_in_void(center_x, center_y, diameter, void_bounds, tool_diameter) → bool
hexagon_in_void(center_x, center_y, flat_to_flat, void_bounds, tool_diameter) → bool
```

### Filtering
```python
filter_operations_for_tube(operations, material, tube_void_skip, tool_diameter)
    → Dict  # Filtered operations with void items removed
```

Only applies when `material.form == 'tube'` and `tube_void_skip == True`.

## Utility Modules (`src/utils/`)

### units.py
```python
inches_to_mm(value) → float  # value * 25.4
mm_to_inches(value) → float  # value / 25.4
```

### multipass.py
```python
calculate_num_passes(total_depth, pass_depth) → int
calculate_pass_depths(total_depth, pass_depth) → List[float]  # Cumulative depths

get_material_depth(material) → float
    # Returns thickness (sheet) or wall_thickness (tube)
```

### tool_compensation.py

This module provides the core tool compensation logic for all shape types.

#### Core Compensation Functions
```python
get_compensation_offset(tool_diameter, compensation) → float
    # Core abstraction for all compensation
    # Returns: 0 (none), -tool_radius (interior), +tool_radius (exterior)

calculate_cut_radius(feature_diameter, tool_diameter, compensation='interior') → float
    # Calculate toolpath radius for circular cuts
    # Returns: feature_radius + get_compensation_offset(tool_diameter, compensation)

offset_point_inward(point, center, offset_distance) → Tuple[float, float]
    # Moves point toward center by offset_distance
    # Positive = toward center, Negative = away from center
```

#### Hexagon Compensation
```python
calculate_hexagon_compensated_vertices(center_x, center_y, flat_to_flat, tool_diameter, compensation='interior')
    → List[Tuple[float, float]]
    # Canonical implementation for hexagon vertex compensation
    # Each vertex offset by tool_radius * 2 / sqrt(3) along angle bisector
    # Re-exported by hexagon_generator.py as calculate_compensated_vertices()
```

#### Line Path Compensation
For line cuts, tool compensation offsets the entire path by the tool radius to achieve precise dimensions.

```python
calculate_line_normal(p1, p2) → Tuple[float, float]
    # Unit vector perpendicular to line segment (points left of direction)

offset_line_segment(p1, p2, offset) → Tuple[Tuple, Tuple]
    # Offset both endpoints perpendicular to segment
    # Positive offset = left, Negative offset = right

calculate_line_intersection(l1_p1, l1_p2, l2_p1, l2_p2) → Optional[Tuple]
    # Find where two infinite lines cross (for corner handling)
    # Returns None for parallel lines

calculate_path_winding(path) → float
    # Signed area: Positive = CCW, Negative = CW
    # Used to determine inside vs outside of path

compensate_line_path(path, tool_diameter, compensation_type) → List[Dict]
    # Main entry point for line path compensation
    # compensation_type: "none", "interior", or "exterior"
    # Closed paths are auto-detected (first == last point)
```

#### Arc Segment Compensation
```python
offset_arc_segment(start, end, offset, is_exterior) → Tuple[Dict, Tuple]
    # Adjust arc radius for compensation
    # Exterior: radius increases (tool outside arc)
    # Interior: radius decreases (tool inside arc)
    # Raises ValueError if interior compensation would make radius negative
```

#### Helper Functions
```python
_is_path_closed(path, tolerance=0.0001) → bool
    # Check if first and last points match within tolerance
```

**Compensation Algorithm:**
1. Auto-detect if path is closed (first and last points match)
2. Calculate path winding (CCW or CW) to determine inside/outside
3. Determine offset direction based on compensation type:
   - **Exterior**: Tool stays outside path (shape being cut out)
   - **Interior**: Tool stays inside path (pocket/window cut)
4. For each segment:
   - **Straight segments**: Offset parallel to segment direction
   - **Arc segments**: Adjust arc radius (increase for exterior, decrease for interior)
5. Calculate corner intersections between adjacent offset segments
6. Return compensated path with adjusted coordinates

**Example:**
```python
# 1" square at origin, CCW, with 0.25" tool
path = [
    {'x': 0, 'y': 0, 'line_type': 'start'},
    {'x': 1, 'y': 0, 'line_type': 'straight'},
    {'x': 1, 'y': 1, 'line_type': 'straight'},
    {'x': 0, 'y': 1, 'line_type': 'straight'}
]

# Exterior: expands to ~1.125" square (corners at -0.125, 1.125)
exterior = compensate_line_path(path, 0.25, 'exterior')

# Interior: shrinks to ~0.875" square (corners at 0.125, 0.875)
interior = compensate_line_path(path, 0.25, 'interior')
```

### arc_utils.py
```python
calculate_arc_direction(current, destination, center, direction_hint=None) → str
    # Returns "G02" (CW) or "G03" (CCW)
    # Uses cross product for automatic detection
    # direction_hint: Optional 'cw' or 'ccw' to override (case insensitive)

calculate_ij_offsets(current, center) → Tuple[float, float]
    # I = center_x - current_x, J = center_y - current_y

close_arc_center(start, end, center, tolerance=0.005) → Tuple[float, float]
    # The centre moved the least it can be to be the same distance from both
    # ends; unchanged if the arc is out by more than the tolerance
close_path_arcs(path) → List[Dict]
    # A copy of a line path with each arc put right where it is a little out
```

**Arc Direction Override:**

For semicircles (180° arcs), the cross product equals zero and the algorithm cannot determine direction. It defaults to G02 (clockwise). Use `arc_direction` in the path point to override:

```python
# Semicircle from (1, 16) to (3, 16), center at (2, 16)
# Without arc_direction: defaults to G02 (curves DOWN below Y=16)
# With arc_direction='ccw': returns G03 (curves UP above Y=16)
{
    'x': 3.0,
    'y': 16.0,
    'line_type': 'arc',
    'arc_center_x': 2.0,
    'arc_center_y': 16.0,
    'arc_direction': 'ccw'  # Forces counter-clockwise (G03)
}
```

### gcode_format.py
**Critical: No comments in output** (breaks Mach3 M98 parsing).

```python
format_coordinate(value, precision=4) → str
generate_header(spindle_speed, warmup_seconds, safety_height, rapid_clearance=0) → List[str]
generate_surface_approach(rapid_clearance, plunge_rate) → List[str]
    # Down to the surface: one rapid, or a rapid to the clearance and a feed from there
generate_warmup_dwell(seconds) → str      # G04 P2: seconds in every dialect
generate_hold_dwell(seconds, dialect) → str  # G04 P500 for Mach3, G04 P0.500 for grblHAL
dwell_seconds(p_value, dialect, is_warmup) → float  # Either, read back
generate_footer(safety_height) → List[str]
generate_rapid_move(x, y, z) → str        # G00 X... Y... Z...
generate_linear_move(x, y, z, feed) → str # G01 X... Y... F...
generate_arc_move(direction, x, y, i, j, feed) → str  # G02/G03 X... Y... I... J...
generate_subroutine_call(file_path, loop_count) → str
    # M98 (-C:\Mach3\GCode\Project\1000.nc) L31
generate_subroutine_end() → List[str]     # ["M99", "%"]
sanitize_project_name(name) → str         # Safe filename
```

### subroutine_generator.py
Generates M98 subroutine files for Mach3.

```python
get_next_subroutine_number(operation_type, existing) → int
    # Drill: 1000-1099, Circle: 1100-1199, Hex: 1200-1299, Line: 1300-1399

generate_subroutine_file(commands) → str  # Content with M99 + %
subroutine_body(content) → List[str]      # The reverse: what grblHAL gets written out

build_subroutine_path(base_path, project_name, subroutine_number) → str

generate_peck_drill_subroutine(pecks, plunge_rate, travel_height, axis, spacing)
generate_circle_pass_subroutine(cut_radius, pass_depth, plunge_rate, feed_rate, lead_in_distance=None)
generate_hexagon_pass_subroutine(vertices, pass_depth, plunge_rate, feed_rate, lead_in_point=None)
```

### trace.py
The trace lead-in: the tool goes down while it traces the line of the cut itself, then makes one flat lap at full depth. It works on any path, given as `TraceSegment`s. A closed path is lapped round and round; an open path is traced there and back. See `README-GCODE-SAFETY.md`.

```python
TraceSegment(start, end, center=None, direction=None, corner_feed_factor=1.0)
    # One move: a straight line, or an arc ('G02'/'G03') when it has a center.
    # .length, .is_arc, .is_full_circle, .reversed()

trace_length(segments) → float            # Length of one lap
reverse_trace(segments) → List[TraceSegment]  # The path from its end back to its start

calculate_trace_laps(lap_length, pass_depth, ramp_angle, closed=True) → int
    # Laps needed for one pass depth without exceeding the ramp angle.
    # An open path takes at least two (there and back)

calculate_descent_feed(length, drop, feed_rate, plunge_rate) → float
    # Cutting feed, held back so the descent never exceeds the plunge rate

generate_trace_pass(segments, pass_depth, laps, feed_for, plunge_rate, closed=True, from_end=False)
    → List[str]
    # One pass as relative moves (G91): used inline and as the M98 subroutine

generate_flat_lap(segments, feed_for, depth=None) → List[str]
    # One lap at the depth the tool is at, in absolute coordinates.
    # With depth, its first move takes the tool to exactly that depth

polygon_start_at_angle(vertices, center, approach_angle) → (start, vertices in cutting order)
    # Where a hexagon's trace starts

generate_circle_lap(cut_radius, feed_rate, approach_angle=90) → str
    # One flat lap of a circle, for the ramp and plunge circle cuts
```

### lead_in.py
Calculates lead-in geometry for ramped entry to profile cuts. Ramped entry eliminates the shock loading that occurs when transitioning from vertical plunge to lateral cut, which can snap end mills.

```python
calculate_circle_lead_in_point(center_x, center_y, cut_radius, lead_in_distance)
    → Tuple[float, float]
    # Returns point radially outward from 3 o'clock position

calculate_hexagon_lead_in_point(vertices, lead_in_distance)
    → Tuple[float, float]
    # Returns point extending first edge (v0→v1) backwards

calculate_line_lead_in_point(path, lead_in_distance)
    → Tuple[float, float]
    # Returns point extending initial cut direction backwards

is_closed_path(path, tolerance=0.0001) → bool
    # Checks if first and last points coincide
```

**Lead-In Geometry by Shape:**

| Shape | Profile Start | Lead-In Point |
|-------|---------------|---------------|
| Circle | 3 o'clock `(cx + cut_radius, cy)` | Radially outward `(cx + cut_radius + distance, cy)` |
| Hexagon | First vertex `v0` | Extend `v0→v1` backwards by distance |
| Line | First point `p0` | Extend `p0→p1` backwards by distance |

**Ramp Entry vs Vertical Plunge:**

Without lead-in (vertical plunge):
```gcode
G00 Z0              ← Rapid to surface
G91                 ← Relative mode
G01 Z-0.0625 F8     ← Vertical plunge
G90                 ← Absolute mode
G01 X... F45        ← Immediate lateral cut (shock load!)
```

With ramped lead-in:
```gcode
G00 Z0              ← Rapid to surface (at lead-in point)
G91                 ← Relative mode
G01 X-0.25 Z-0.0625 F8  ← Ramp: simultaneous XY/Z movement
G90                 ← Absolute mode
G01 X... F45        ← Continue profile cut (smooth transition)
```

**Lead-Out:**
For closed profiles (circles, hexagons, closed line paths), after completing the cut the tool returns to the lead-in point at cutting depth before the next pass. Open line paths simply retract at the endpoint.

### validators.py
```python
validate_bounds(x, y, max_x, max_y) → bool
validate_all_points(points, max_x, max_y) → List[str]  # Error messages
validate_tool_in_standards(tool_type, size, gcode_standards) → bool
```

### file_manager.py
```python
create_output_directory(base_path, project_name) → str
write_main_file(directory, content) → str
write_subroutine_file(directory, number, content) → str
package_directories(directories) → bytes  # ZIP archive, one folder per directory
```

## Main Generator (`src/gcode_generator.py`)

### GenerationSettings
```python
@dataclass
class GenerationSettings:
    safety_height: float           # Z height for safe moves (0.5")
    travel_height: float           # Z height during rapids (0.2")
    spindle_warmup_seconds: int    # Dwell after spindle start
    supports_subroutines: bool     # Machine capability
    supports_canned_cycles: bool   # Machine capability
    gcode_base_path: str           # e.g., "C:\Mach3\GCode"
    max_x: float                   # Machine travel limit
    max_y: float                   # Machine travel limit
    circle_lead_in_type: str = 'trace'   # 'none', 'ramp' or 'trace'
    hexagon_lead_in_type: str = 'trace'  # 'none', 'ramp' or 'trace'
    line_lead_in_type: str = 'trace'     # 'none', 'ramp' or 'trace'
    ramp_angle: float = 3.0              # Ramp entry angle; steepest slope of a trace
    dialect: str = 'mach3'               # 'mach3' or 'grblhal': see "Dialects"
    rapid_clearance: float = 0.0         # How far above the surface every rapid stays
```

**Rapid clearance.** With `rapid_clearance` above 0, no rapid ends nearer the surface
than that. Wherever the tool comes down to the surface (`_to_surface`, and the start
of the peck-drill subroutine) it rapids to the clearance and is fed to Z0 at the
plunge rate, and the header lifts to the safety height before it moves over work
zero. At 0 the program is exactly as it always was: a rapid to `Z0`, and a header
that begins `G00 X0 Y0 Z0`.

### ToolParams
```python
@dataclass
class ToolParams:
    spindle_speed: int              # RPM
    feed_rate: float                # in/min
    plunge_rate: float              # in/min (Z-axis feed)
    pecking_depth: Optional[float]  # For drills - peck increment
    pass_depth: Optional[float]     # For end mills - depth per pass
    tool_diameter: float = 0.125    # Tool diameter for compensation
```

### WebGCodeGenerator
Main orchestrator class:

```python
class WebGCodeGenerator:
    def __init__(self, settings: GenerationSettings, project_name: str, material_depth: float):
        ...

    def generate_drill_gcode(self, drill_points, params: ToolParams, operations) → List[str]
    def generate_circular_gcode(self, circles, params: ToolParams) → List[str]
    def generate_hexagonal_gcode(self, hexagons, params: ToolParams) → List[str]
    def generate_line_gcode(self, line_cuts, params: ToolParams) → List[str]

    def generate(self, expanded_ops: Dict[str, List],
                 drill_params: Optional[ToolParams] = None,
                 cut_params: Optional[ToolParams] = None,
                 original_operations: Optional[Dict] = None) → GenerationResult
```

**Operation Dicts with Compensation:**

Circular and hexagonal operations support a `compensation` field:
```python
circle = {
    'center_x': 2.0,
    'center_y': 3.0,
    'diameter': 0.5,
    'compensation': 'interior'  # 'none', 'interior', or 'exterior'
}

hexagon = {
    'center_x': 4.0,
    'center_y': 5.0,
    'flat_to_flat': 1.0,
    'compensation': 'interior'  # 'none', 'interior', or 'exterior'
}
```

Line cuts pass compensation separately:
```python
line_cut = {
    'points': [...],
    'compensation': 'exterior'  # 'none', 'interior', or 'exterior'
}
```

### GenerationResult
```python
@dataclass
class GenerationResult:
    main_gcode: str                  # Contents of main.nc
    subroutines: Dict[int, str]      # {1000: "...", 1100: "...", ...}; empty for grblHAL
    project_name: str                # Sanitized name
    warnings: List[str]              # Non-fatal issues
    dialect: str                     # The dialect it is written in
```

## Generation Pipeline

1. **Validate** operations within machine bounds
2. **Filter** tube void operations (if applicable)
3. **Expand** patterns to coordinates
4. **Generate** G-code for each operation type:
   - Calculate multi-pass depths: to a cut's own `depth` if it has one (a counterbore or
     pocket, `_cut_depth`), else through the material plus the cut-through buffer
   - Create subroutine files and M98 calls (Mach3), or write each repeat out in
     full (grblHAL): `_repeat`
5. **Assemble** main.nc + subroutine files
6. **Package** as ZIP for download

## Output File Structure

```
ProjectName.zip
├── main.nc          # Main program with M98 calls
├── 1000.nc          # Drill subroutine
├── 1100.nc          # Circle subroutine
├── 1200.nc          # Hexagon subroutine
└── 1300.nc          # Line subroutine
```

### M98 Subroutine Syntax (Mach3)
```gcode
M98 (-C:\Mach3\GCode\ProjectName\1000.nc) L31
```
- Full absolute path in parentheses with leading hyphen
- `L` specifies loop count (repetitions)
- No comments allowed in G-code (breaks parsing)

## Key Design Decisions

1. **No Comments**: G-code output omits comments because parentheses break M98 parsing in Mach3. The grblHAL dialect has none either.

2. **Inches Throughout**: UI and G-code use inches (G20). Tool sizes stored with unit for conversion.

3. **Point-Up Hexagons**: Industry standard orientation with flats parallel to X-axis.

4. **Automatic Arc Direction**: Uses cross product to determine CW (G02) vs CCW (G03). For semicircles where cross product is zero, use `arc_direction` field to override.

5. **Subroutine Architecture**: Loops keep a Mach3 program under the 500-line limit of the shop's Mach3. That is their only purpose; the grblHAL dialect writes them out (see "Dialects").

6. **Static Utility Functions**: All utilities are stateless for testability.

7. **Gradual Lead-In**: Profile cuts (circles, hexagons, lines) enter the material gradually to eliminate shock loading, instead of plunging vertically then immediately cutting laterally. By default every cut traces its own line (the tool goes down along the cut itself); a ramp in from beside the cut can be chosen instead. See `README-GCODE-SAFETY.md`.

8. **Lead-In Not For Drills**: Drilling operations use vertical plunge with optional peck cycles. Lead-in is only applied to profile cuts where the tool will move laterally at depth.

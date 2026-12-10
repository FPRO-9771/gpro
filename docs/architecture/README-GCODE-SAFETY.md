# G-Code Safety Features

This document describes the safety features implemented to prevent end mill breakage during G-code generation.

## Overview

End mills can break due to several factors:
- **Shock loading**: Vertical plunge followed by immediate lateral cut
- **Aggressive stepdown**: Pass depth too deep relative to tool diameter
- **High feed at corners**: Sharp direction changes stress the tool
- **First pass stress**: Initial engagement with material is most demanding
- **Arc dynamics**: Curved toolpaths have different cutting dynamics than straight lines

The safety features address each of these risks through configurable settings in the General Settings page.

## Feature Summary

| Feature | Default | Purpose |
|---------|---------|---------|
| Trace lead-in | Enabled | Going down along the cut itself eliminates shock loading |
| First pass feed reduction | 70% | Reduces stress during initial engagement |
| Stepdown validation | 50% of tool diameter | Warns about aggressive pass depths |
| Corner slowdown | Enabled, 50% | Reduces feed at sharp direction changes |
| Arc slowdown | Enabled, 80% | Reduces feed on curved toolpaths |
| Input validation | Enabled | Warns about risky configurations |

---

## Modular Architecture

Safety features are implemented as a modular, composable system in `src/utils/safety/`. This architecture allows:

- **Independent testing**: Each feature has its own tests
- **Easy extension**: New safety features can be added without modifying core generator code
- **Settings-driven**: Each feature reads its own configuration
- **Composable**: Features chain together through a coordinator

### Module Structure

```
src/utils/safety/
├── __init__.py              # Public exports
├── base.py                  # FeedAdjuster protocol, FeedContext, SafetyCoordinator
├── first_pass.py            # First pass feed reduction
├── corner_slowdown.py       # Corner detection & slowdown
└── arc_slowdown.py          # Arc feed reduction
```

### FeedAdjuster Protocol

Each safety feature implements the `FeedAdjuster` protocol:

```python
class FeedAdjuster(Protocol):
    def adjust_feed(self, feed: float, context: FeedContext) -> float:
        """Return adjusted feed rate."""
        ...

    def is_enabled(self) -> bool:
        """Check if this adjuster is enabled."""
        ...
```

### FeedContext

All adjusters receive a `FeedContext` with information for their decision:

```python
@dataclass
class FeedContext:
    base_feed: float      # Original feed rate
    pass_num: int         # Zero-indexed pass number
    is_arc: bool = False  # True for G02/G03 moves
    corner_factor: float = 1.0  # Pre-calculated corner severity
```

### SafetyCoordinator

The coordinator chains adjusters and applies them in sequence:

```python
coordinator = create_safety_coordinator(settings)
context = FeedContext(base_feed=45.0, pass_num=0, is_arc=True)
adjusted_feed = coordinator.get_adjusted_feed(45.0, context)
```

Adjusters are applied in order: First Pass → Corner → Arc. Only enabled adjusters apply their reduction.

---

## Lead-In

### What It Does

Instead of plunging vertically into the material, the tool goes down gradually while it moves. This distributes the cutting forces and eliminates the shock of transitioning from vertical to lateral movement.

### Lead-In Types

| Type | Description |
|------|-------------|
| **Trace** | The tool goes down while it traces the line of the cut itself. Works on every cut type. The default |
| **Ramp** | Straight ramp from a point beside the cut to where the cut starts, with simultaneous XY and Z |
| **None** | Vertical plunge (highest risk) |

### How Trace Works

The tool positions on the cut itself, where the cut starts, and never leaves the
channel it is cutting:

1. Each pass is laps of the cut's own path that descend one pass depth in all
2. After the last pass, one flat lap at full depth removes the slope that pass left.
   Its first move also takes the tool to exactly full depth: the relative moves of
   the laps are each rounded to four places and can add up a few ten-thousandths out

What a lap is depends on the path:

- **A closed shape** (a circle, a hexagon, a line path that ends where it starts)
  is lapped round and round, a continuous spiral down.
- **An open line path** is traced there and back: down along the path to its end,
  then further down on the way back. The tool never lifts between passes. The
  flat lap runs once along the path from whichever end the tool finished at.
  A pass is at least two traverses (there and back), each going down half a pass
  depth or less. Where the tool turns round it is cutting what two traverses have
  gone down between them, so this keeps the deepest bite, at the ends, to one
  pass depth. (With one traverse a pass, as it was until 8 December 2026, the ends
  of a long path were cut two pass depths at once.)

Because the tool stays on the cut, the entry is the same for interior and exterior
cuts, there is no move to or from the profile, and nothing beside the cut can be
hit.

The slope is never steeper than the ramp angle. A lap of a long path takes a whole
pass depth at a very shallow angle; a short path or small shape takes several laps
per pass. Z falls steadily along the whole lap, shared between its moves by their
length. The tool moves at the cutting feed with the usual safety adjustments
(first pass, arcs, corners), held back only where needed so that it never descends
faster than the plunge rate.

**Where the cut starts:**

| Cut | Start |
|-----|-------|
| Circle | On the circle at the approach angle (3 o'clock by default) |
| Hexagon | Where the approach angle meets the hexagon: the middle of the right-hand flat by default, a corner at 0° |
| Line path | The path's first point. The approach angle is not used |

**Subroutines:** descending laps are relative moves (G91), so one subroutine
serves every pass (M98 with L), and every cut that makes the same moves shares
it: circles or hexagons of one size, or copies of a path, anywhere on the part.
The first pass is inline when its feed is reduced. An open path whose passes
alternate direction (an odd number of laps per pass, so a short path) puts two
passes in the subroutine.

### G-Code Output Examples (Trace)

A 2" hole through 0.265" with a 3/16" end mill, four passes (comments are for
this document only; generated files have none):

```gcode
G00 X2.9062 Y2.0000 Z0.2000                  ; Rapid to the cut circle
G00 Z0.0000                                  ; To surface
G91
G02 X0 Y0 Z-0.0663 I-0.9062 J0.0000 F25.2    ; Pass 1: one lap going down, first-pass feed
G90
M98 (-...\1100.nc) L3                        ; Passes 2-4: the same lap at full feed
G02 Z-0.2650 I-0.9062 J0.0000 F36.0          ; Flat lap, to exactly full depth
G00 Z0.5000
```

An open path (1, 1) to (4, 1) to (4, 2), same material and tool (shown with corner
slowdown off; with it on, each leg is split 0.05" from the corner):

```gcode
G00 X1.0000 Y1.0000 Z0.2000                  ; Rapid to the path's first point
G00 Z0.0000
G91
G01 X3.0000 Y0.0000 Z-0.0248 F...            ; Pass 1: there, down half a pass depth
G01 X0.0000 Y1.0000 Z-0.0083 F...
G01 X0.0000 Y-1.0000 Z-0.0083 F...           ; ...and back, down the other half
G01 X-3.0000 Y0.0000 Z-0.0249 F...
G90
M98 (-...\1300.nc) L3                        ; Passes 2-4: the same, at full feed
G01 X4.0000 Y1.0000 Z-0.2650 F...            ; Flat traverse, to exactly full depth
G01 X4.0000 Y2.0000 F...
G00 Z0.5000
```

### How Ramp Works

The tool starts at a lead-in point beside the cut, one ramp length away (pass depth
/ tan(ramp angle)), and moves in a straight line to the profile start while
descending one pass depth. After a closed shape's lap it returns to the lead-in
point for the next pass.

Known problem, left as it is by decision (8 December 2026): a circle's or hexagon's
lead-in point is always outside the shape, whichever side is kept
(`calculate_circle_lead_in_point` and `calculate_hexagon_lead_in_point` in
`src/utils/lead_in.py` take no compensation). So on an interior cut the ramp crosses
material that is kept, on every pass: a 2" hole cut with a 3/16" end mill at a
0.0675" pass and 3 degrees starts its ramp 2.19" from the centre. The preview draws
the ramp in orange; nothing else warns. Prefer Trace.

Validation refuses a ramp whose lead-in point is outside the machine's travel.

### Passes of a Ramp or Plunge Cut

Every pass is made the same way: down one pass depth at the entry (along the ramp,
or straight down at the profile start for a plunge), then along the path from start
to end. Between passes the tool gets back to the entry without lifting:

- **A closed path** ends where it starts. After a ramp the tool goes back out to
  the lead-in point, at depth.
- **An open path** ends away from its start. Before each pass after the first, the
  tool goes back along the channel it has just cut, at the depth it cut it, and on
  to the lead-in point for a ramp. Going back is not slowed for corners, since
  nothing is being cut. The last pass ends at the end of the path.

An open path (1, 1) to (4, 1) to (4, 2) with a plunge, four passes (shown with
corner slowdown off; with it on, each leg is split 0.05" from the corner):

```gcode
G00 X1.0000 Y1.0000 Z0.2000                  ; Rapid to the path's first point
G00 Z0.0000
G91
G01 Z-0.0663 F8.0                            ; Pass 1: down
G90
G01 X4.0000 Y1.0000 F...                     ; ...and along the path, first-pass feed
G01 X4.0000 Y2.0000 F...
M98 (-...\1300.nc) L3                        ; Passes 2-4
G00 Z0.5000
```

and the subroutine:

```gcode
G01 X4.0000 Y1.0000 F45.0                    ; Back along the channel to the start
G01 X1.0000 Y1.0000 F45.0
G91
G01 Z-0.0663 F8.0                            ; Down
G90
G01 X4.0000 Y1.0000 F...                     ; Along the path
G01 X4.0000 Y2.0000 F...
```

Line paths, and circles and hexagons that are cut inline, are made this way by
`_generate_path_cut`. The first pass is inline when it differs from the rest; the
passes after it are one subroutine. A dwell (hold time) happens once, before
cutting.

### Settings

| Setting | Default | Description |
|---------|---------|-------------|
| `circle_lead_in_type`, `hexagon_lead_in_type`, `line_lead_in_type` | `trace` | Entry strategy: 'trace', 'ramp', or 'none' |
| `ramp_angle` | 3° | Entry angle of a ramp, and the steepest slope of a trace |

### Fallback Behavior

A circle or hexagon of any size can trace its own line. Only an interior one no
bigger than the tool has nothing to follow; it is plunged, with a warning.

### Per-Operation Lead-In Settings

Individual operations can override the global lead-in settings.

**Available Fields:**

| Field | Values | Description |
|-------|--------|-------------|
| `lead_in_mode` | `auto` / `manual` | Use global settings or override |
| `lead_in_type` | `trace` / `ramp` / `none` | Entry strategy (manual only) |
| `lead_in_approach_angle` | 0-360° | Direction tool approaches from (manual only) |

**Approach Angle Convention:**

| Angle | Position | Clock Position |
|-------|----------|----------------|
| 0° | Top | 12 o'clock |
| 90° | Right | 3 o'clock (default) |
| 180° | Bottom | 6 o'clock |
| 270° | Left | 9 o'clock |

**Use Cases:**

- Avoid clamping: Set approach angle to avoid collision with clamps or fixtures
- Material grain: Approach from a specific direction for better surface finish
- Obstruction avoidance: Route lead-in away from other features

**How It Works:**

When `lead_in_mode` is `manual`:
- A trace starts where the approach angle meets the circle or hexagon (see
  "Where the cut starts" above); a traced line path ignores the angle
- A ramp's lead-in point is calculated from the angle; for a line path the angle
  **fully overrides** the automatic path-based direction
- I/J offsets for G02/G03 arcs are adjusted accordingly

### Implementation Files

- `src/utils/trace.py` - The trace: segments of a path, laps per pass, feed, the G-code of a pass and of the flat lap, where a polygon starts
- `src/gcode_generator.py` - `_generate_trace_cut` (one flow for circles, hexagons and lines, subroutine and inline); `_generate_path_cut` (ramp and plunge: every line path, and circles and hexagons cut inline) and the circle and hexagon subroutine flows for ramp and plunge; `_generate_passes` (first pass inline, the rest a shared subroutine) serves both
- `src/utils/lead_in.py` - Ramp lead-in points, angle conversion
- `tests/src/test_trace.py` - Runs generated circle, hexagon and line cuts and checks every cutting move stays on the cut
- `tests/src/test_path_cut.py` - Runs generated ramp and plunge paths and checks every pass cuts the whole path, the tool stays on the path and its lead-in, and it only goes down at the entry
- `tests/src/test_lead_in_angle.py` - Unit tests for angle calculations

---

## First Pass Feed Reduction

### What It Does

Reduces the cutting feed rate on the first pass of each operation. The first pass encounters the most resistance as the tool initially engages the material.

### How It Works

The `FirstPassAdjuster` checks if `pass_num == 0` and applies the reduction factor:

```python
class FirstPassAdjuster:
    def adjust_feed(self, feed: float, context: FeedContext) -> float:
        if context.pass_num == 0:
            return feed * self.settings.first_pass_feed_factor
        return feed
```

### Settings

| Setting | Default | Range | Description |
|---------|---------|-------|-------------|
| `first_pass_feed_factor` | 0.7 | 0.3-1.0 | Multiply feed by this on first pass |

### Applies To

- Circle cuts (inline and subroutine)
- Hexagon cuts (inline and subroutine)
- Line cuts (inline and subroutine)

### Implementation

- `src/utils/safety/first_pass.py` - FirstPassAdjuster class

---

## Stepdown Validation

### What It Does

Validates that the pass depth (stepdown) isn't dangerously aggressive relative to the tool diameter. Aggressive stepdowns can snap end mills.

### Validation Rules

| Condition | Result | Action |
|-----------|--------|--------|
| `pass_depth > tool_diameter` | **ERROR** | Blocks G-code generation |
| `pass_depth > tool_diameter * max_stepdown_factor` | **WARNING** | Allows generation with warning |
| `pass_depth <= tool_diameter * max_stepdown_factor` | OK | No message |

### Example

With a 0.125" end mill and `max_stepdown_factor = 0.5`:
- Pass depth 0.05" → OK (40% of tool diameter)
- Pass depth 0.08" → WARNING (64% of tool diameter)
- Pass depth 0.15" → ERROR (120% of tool diameter)

### Settings

| Setting | Default | Range | Description |
|---------|---------|-------|-------------|
| `max_stepdown_factor` | 0.5 | 0.25-1.0 | Warn if pass_depth exceeds this × tool_diameter |

### Implementation

- `src/utils/validators.py` - `validate_stepdown()` function
- `web/services/gcode_service.py` - Called during validation

---

## Corner Feed Reduction

### What It Does

Automatically reduces feed rate at sharp corners in line cuts. Sharp direction changes stress the tool and can cause deflection or breakage.

### How Corners Are Detected

A corner's angle is the angle between the two segments that meet at a point: 180° where the path goes straight on, 90° at a right angle, 0° where it doubles back. A point is a corner when its angle is below the threshold (default 120°).

For each point in the path:
1. Calculate incoming direction (line or arc tangent)
2. Calculate outgoing direction (line or arc tangent)
3. The corner's angle is 180° less the turn between them
4. If angle < 120°, mark as corner with severity-based feed factor

An arc that carries on in the direction the line before it was going (the end of a slot, a rounded corner) is not a corner.

### Where the Tool Slows

Only next to the corner: the last 0.05" into it and the first 0.05" out of it. `generate_corner_slowdown_points` splits the moves either side of a corner there (an arc is split into arcs about the same centre), and the rest of each move is cut at the normal feed. A move too short to hold a normal stretch is slow throughout. A move that goes back along a channel already cut (a ramp or plunge path returning to its start) is not slowed.

### Corner Severity and Feed Factors

| Angle Range | Severity | Feed Factor |
|-------------|----------|-------------|
| 90-120° | Mild | 75% |
| 60-90° | Moderate | 50% |
| 30-60° | Sharp | 40% |
| < 30° | Very sharp | 30% |

The `CornerSlowdownAdjuster` applies: `feed × corner_feed_factor × severity_factor`

### Example

With `corner_feed_factor = 0.5` and a 60° corner (moderate, factor=0.5):
- Base feed: 45 in/min
- Corner feed: 45 × 0.5 × 0.5 = 11.25 in/min

A right angle (mild, 0.75) is cut at 45 × 0.5 × 0.75 = 16.9 in/min.

### Settings

| Setting | Default | Description |
|---------|---------|-------------|
| `corner_slowdown_enabled` | true | Enable/disable corner detection |
| `corner_feed_factor` | 0.5 | Base feed reduction at corners |

### Applies To

- Line cuts with multiple segments
- Both straight-to-straight and arc-to-line transitions

### Note on Hexagons

Hexagons have fixed 120° internal angles (60° direction changes at each vertex). With the default threshold of 120°, hexagon corners are at the boundary and may not trigger slowdown. If needed, adjust settings for your specific use case.

### Implementation

- `src/utils/corner_detection.py` - Corner analysis functions
- `src/utils/safety/corner_slowdown.py` - CornerSlowdownAdjuster class

---

## Arc Feed Reduction

### What It Does

Automatically reduces feed rate on arc moves (G02/G03) to account for different cutting dynamics on curved toolpaths.

### Why Arcs Need Different Feed

Arcs have different cutting dynamics than straight lines:
- **Curved path**: The tool direction constantly changes
- **Chip load variation**: On interior cuts, the effective feed at the cutting edge can be higher
- **Engagement differences**: On exterior cuts, the tool may engage more material on one side
- **Machine dynamics**: Some machines handle rapid direction changes better at lower speeds

### How It Works

The `ArcSlowdownAdjuster` checks if the move is an arc and applies the reduction:

```python
class ArcSlowdownAdjuster:
    def adjust_feed(self, feed: float, context: FeedContext) -> float:
        if context.is_arc:
            return feed * self.settings.arc_feed_factor
        return feed
```

### Example

With `arc_feed_factor = 0.8`:
- Base feed: 45 in/min
- Arc feed: 45 × 0.8 = 36 in/min

### Settings

| Setting | Default | Range | Description |
|---------|---------|-------|-------------|
| `arc_slowdown_enabled` | true | - | Enable/disable arc slowdown |
| `arc_feed_factor` | 0.8 | 0.5-1.0 | Feed reduction on arcs (0.8 = 80% of normal) |

### Applies To

- Arc segments in line cuts (line_type='arc')
- Both G02 (CW) and G03 (CCW) arcs

### Combined with Other Safety Features

Arc slowdown combines with other safety features. For a first-pass arc at a corner:

```
base_feed × first_pass_factor × corner_factor × arc_factor
45 × 0.7 × 0.5 × 0.8 = 12.6 in/min
```

### Implementation

- `src/utils/safety/arc_slowdown.py` - ArcSlowdownAdjuster class

---

## Input Validation Warnings

### What It Does

Provides warnings for configurations that may be risky but don't prevent generation.

### Warnings Generated

| Condition | Warning Message |
|-----------|-----------------|
| Lead-in disabled for profile cuts | "Lead-in is disabled... increases risk of end mill breakage" |
| Plunge rate > feed rate | "Plunge rate exceeds feed rate - verify this is intentional" |
| Stepdown > 50% of tool diameter | "Pass depth is X% of tool diameter. Consider reducing." |

### When Warnings Appear

Warnings are collected during G-code generation and returned in the `GenerationResult.warnings` list. They're displayed to the user but don't block generation.

### Implementation

- `src/utils/validators.py` - `validate_feed_rates()` function
- `web/services/gcode_service.py` - `get_validation_warnings()` method

---

## UI Settings

All safety features are configurable in **Settings → General Settings**.

### Lead-In Settings Section

- **Lead-In Type**: Dropdown (Trace/Ramp/None) per cut type
- **Ramp Angle**: Entry angle of a ramp, and the steepest slope of a trace

### Feed Rate Safety Section

- **First Pass Feed Reduction**: Factor input (0.3-1.0)
- **Max Stepdown Factor**: Factor input (0.25-1.0)

### Corner Slowdown Section

- **Enable Corner Slowdown**: Toggle switch
- **Corner Feed Factor**: Factor input (0.2-1.0)

### Arc Slowdown Section

- **Enable Arc Slowdown**: Toggle switch
- **Arc Feed Factor**: Factor input (0.5-1.0)

---

## Database Schema

Columns in `GeneralSettings` model:

```python
# Lead-in settings (per cut type)
circle_lead_in_type = db.Column(db.String(20))   # 'trace' if not set
hexagon_lead_in_type = db.Column(db.String(20))  # 'trace' if not set
line_lead_in_type = db.Column(db.String(20))     # 'trace' if not set
ramp_angle = db.Column(db.Float)                 # 3.0 if not set

# First pass feed reduction
first_pass_feed_factor = db.Column(db.Float, default=0.7)

# Stepdown validation
max_stepdown_factor = db.Column(db.Float, default=0.5)

# Corner slowdown
corner_slowdown_enabled = db.Column(db.Boolean, default=True)
corner_feed_factor = db.Column(db.Float, default=0.5)

# Arc slowdown
arc_slowdown_enabled = db.Column(db.Boolean, default=True)
arc_feed_factor = db.Column(db.Float, default=0.8)
```

---

## Testing

Safety modules have comprehensive tests in `tests/src/test_safety/`:

```bash
# Run all safety tests
pytest tests/src/test_safety/ -v

# Run individual adjuster tests
pytest tests/src/test_safety/test_first_pass.py -v
pytest tests/src/test_safety/test_corner_slowdown.py -v
pytest tests/src/test_safety/test_arc_slowdown.py -v
pytest tests/src/test_safety/test_coordinator.py -v
```

---

## Best Practices

1. **Always use the trace lead-in** for circles and hexagons
2. **Start with conservative settings** (defaults are good)
3. **Monitor warnings** - they indicate potential issues
4. **Test with air cuts** before cutting material
5. **Reduce stepdown** if you hear unusual sounds during cutting
6. **Enable arc slowdown** for paths with many arc segments

## Troubleshooting

| Issue | Possible Cause | Solution |
|-------|---------------|----------|
| "No bigger than the tool: plunging" warning | Circle diameter or hexagon flat-to-flat <= tool diameter | Use a smaller tool, or a drill |
| Excessive pass warnings | Aggressive material settings | Reduce pass_depth in material G-code standards |
| Slow cutting at corners | Corner slowdown too aggressive | Increase `corner_feed_factor` |
| Tool chatter on first pass | First pass still too fast | Decrease `first_pass_feed_factor` |
| Poor arc finish quality | Arc feed too high | Decrease `arc_feed_factor` |
| Arcs cutting too slowly | Arc feed too conservative | Increase `arc_feed_factor` |

## Extending Safety Features

To add a new safety feature:

1. Create a new file in `src/utils/safety/` (e.g., `new_feature.py`)
2. Implement the `FeedAdjuster` protocol with `adjust_feed()` and `is_enabled()` methods
3. Add the corresponding settings to `GeneralSettings` model and `GenerationSettings` dataclass
4. Register the adjuster in `create_safety_coordinator()` in `base.py`
5. Add UI controls to `templates/settings/general.html`
6. Write tests in `tests/src/test_safety/`

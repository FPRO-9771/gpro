# UX Sub-plan 4: Shapes and Corner Fillets

**Status:** Corner fillets built; rounded rectangle, slot and bolt circle not started

## Goal

Students describe intent — "rectangle, 6 × 4, 0.25 corner radius" or "round this corner
by 0.125" — and the system does the geometry. No hand math, no guess-and-check.

## Background

- Line cuts already support arc segments (`line_type: 'arc'`) with automatic G02/G03
  direction (`src/utils/arc_utils.py`), tool compensation
  (`src/utils/tool_compensation.py`), and corner slowdown.
- So new shapes can be **compiled down to existing line/arc paths** before they reach the
  engine. No engine changes needed.

## Approach

### Rounded rectangle (new operation type)

- Inputs: position (corner or center), width, height, corner radius, compensation
  (interior = pocket outline / exterior = cut out the plate).
- Compiles to a closed line path: 4 lines + 4 tangent 90° arcs.
- This alone covers most FRC plates.

### Corner fillets on any line path

- Each vertex in a line path gets an optional "fillet radius" field.
- For a corner with incoming direction **u**, outgoing **v**, interior angle θ and
  fillet radius r: trim distance `d = r / tan(θ/2)` along each segment; arc center is
  at distance `r / sin(θ/2)` along the angle bisector; replace the vertex with
  line-to-trim-point + tangent arc.
- Validate: trim distance must fit within both adjacent segments (otherwise error
  "radius too large for this corner"); radius must be ≥ tool radius for interior
  corners (warn otherwise, since the tool can't cut a tighter inside corner).
- "Apply to all corners" shortcut.

### Other shapes worth considering

- Slot (obround): two semicircles + two lines. Common for adjustment slots.
- Bolt circle: N holes on a radius, as a drill pattern type (extends
  `src/pattern_expander.py`).

## Tasks

- [x] `src/utils/fillet.py`: fillet a polyline vertex; tests for 90°, acute, obtuse,
      too-large radius, collinear points.
- [ ] Rounded-rectangle operation → line path compiler; tests.
- [x] Per-vertex fillet field in the line editor + "apply to all" ("Round every corner").
- [x] Preview shows the filleted geometry live.
- [ ] Arcs that aren't corners: ask for a radius and which side it bulges, not a centre.
- [ ] A corner radius no bigger than the tool's, cut from the inside, is an error today
      (as for any arc). Cut it as sharp as the tool allows, with a warning, as planned above.
- [ ] Slot and bolt-circle (if time).
- [x] Docs: `docs/usage/README-PARTS.md` (corner radius).

## Open questions

- Should fillets be stored as intent (vertex + radius) and expanded at generate time,
  or expanded into arcs when saved? **Stored as intent** (`corner_radius` on a
  straight point), so students can change the radius later.

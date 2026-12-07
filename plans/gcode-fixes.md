# Plan: G-code Engine Fixes

**Status:** Ready to start · **Priority:** 1 (do before cutting metal this season)

## Goal

Make the helical lead-in safe and predictable at every size, and fix the other engine
issues found in the December 2026 survey.

## Background — what students saw

- Helical lead-in was "unpredictably aggressive" and broke bits.
- Small circles worked, big circles failed.

## Root cause (confirmed by generating real output)

### Bug 1: The helix-to-profile transition arc is geometrically invalid

After the helix descends near the circle's center, the code arcs out to the cut
circle (`generate_helical_entry(..., transition='arc')` in `src/utils/lead_in.py`).
That arc starts at `helix_radius` from the center and ends at `cut_radius` from the
center. An arc can't do that: both ends must be the same distance from its center.

Actual output from `generate_circle_pass_subroutine` (1/8" end mill):

```
0.5" circle:  G02 X0.1000 Y0 I-0.0875 J0   start r=0.0875, end r=0.1875  (off by 0.10")
3.0" circle:  G02 X1.3500 Y0 I-0.0875 J0   start r=0.0875, end r=1.4375  (off by 1.35")
```

The lead-out arc back to the helix has the same problem in reverse
(`src/utils/subroutine_generator.py`, `generate_circle_pass_subroutine`, and
`_generate_circle_first_pass_inline` in `src/gcode_generator.py`).

- **Small circles:** the error is ~0.1", so Mach3 guesses its way through and it
  mostly works.
- **Big circles:** the error is over an inch. A strict controller would refuse the
  line. Mach3 appears to accept it and improvise a path (exact behavior not yet
  confirmed).
- **Broken bits:** whatever path Mach3 picks, the tool crosses solid material at the
  full width of the bit at ~80% cutting feed, **every pass**, both in and out.

### Bug 2: Exterior circles/hexagons put the helix inside the part

For exterior compensation (cutting out a disc or boss), the helix is still centered
on the feature center (`calculate_helix_radius_for_circle` takes no compensation
argument; helix start is computed from `cx, cy`). The helix bores down into the
middle of the part you're keeping, then the transition travels through it.
See `_circle_to_path_config` (~`src/gcode_generator.py:410`) and
`generate_circular_gcode`. `calculate_helix_radius_for_hexagon` has an explicit
"exterior → larger helix centered on the hexagon" branch with the same problem.

### Bug 3: Hexagon helical transition is a straight slot through solid material

Hexagons spiral down at the center, then `G01` straight to the first vertex. Not an
invalid move, but it's a full-width slot through uncut material on every pass, and it
gets longer as the hexagon gets bigger. Same "big = bad" pattern.

### Bug 4: A ramp lead-in to a circle or hexagon starts outside it, whichever side is kept

Found 7 December 2026, when the part screen's preview started drawing lead-ins from
the engine's own plan (`WebGCodeGenerator.plan_cut`).

`calculate_circle_lead_in_point` (`src/utils/lead_in.py`) puts the start of the ramp
radially **outward** from the cut circle by the ramp length, and the ramp length is
pass depth / tan(ramp angle): 1.29" for a 0.0675" pass at 3 degrees. It takes no
compensation argument. For an interior circle (a hole), that is a slot ramping down
through the material around the hole, on every pass. `calculate_hexagon_lead_in_point`
with an approach angle does the same.

Actual output, 2" interior circle at (2, 2), 3/16" end mill, ramp from 45 degrees:

```
G00 X3.5516 Y3.5516 Z0.2000      start is 2.19" from the centre; the hole's radius is 1"
G01 X2.6408 Y2.6408 Z-0.0625     ramps in through 1.29" of the part that is kept
G02 I-0.6408 J-0.6408
G01 X3.5516 Y3.5516              and back out the same way, every pass
```

Seen on a real part (two flywheels: a 2" centre opening inside a 3.25" disc): the ramp
starts outside the disc and crosses the whole ring. On the same part the exterior
circle's default helical lead-in (Bug 2) crosses the ring from the centre outwards.

The approach below (descend along the cut path itself) removes this too.

**Until this is fixed, the preview is the check:** an orange lead-in line that crosses
material being kept will be cut as drawn.

## Approach

**Helix along the cut path itself.** Instead of spiraling down somewhere else and
then traveling to the profile, descend *while cutting the profile*:

- **Circles:** `G02 I.. J.. Z..` — full revolutions on the cut circle, Z dropping by
  the helix pitch each revolution until pass depth, then one flat revolution at depth
  to clean up the ramp. This is how commercial CAM does circular pockets/profiles.
  - Never cuts outside the channel being cut anyway.
  - Works identically for interior and exterior compensation.
  - Gets *gentler* as circles get bigger (same pitch over a longer circumference =
    shallower ramp angle).
  - No transition or lead-out arcs at all.
- **Hexagons / closed line paths:** ramp along the profile — descend across the first
  segment(s) at the ramp angle while moving along the path, complete the loop at
  depth, then re-cut the ramped portion flat. Same principle, linear moves.
- **Very small circles** (cut_radius below a minimum): fall back to ramp/plunge with
  a warning, as today.

Keep the existing feed ramping (`calculate_ramped_helix_feed`) and safety adjusters;
they apply cleanly to the new moves.

## Tasks

- [ ] Add a G-code arc validator for tests: parse G02/G03 lines (absolute and G91
      relative), check start-radius == end-radius within tolerance. Run it over
      generated output for circles/hexagons at sizes 0.25"–6", interior/exterior,
      subroutine and inline, auto and manual approach angles. **Write this first** —
      it should fail on current code.
- [ ] Add a "no travel through uncut material" check where practical (e.g. all
      feed moves at depth stay within the cut channel ± tool radius).
- [x] Replace circle helical entry with on-profile helix (`src/utils/profile_ramp.py`;
      one flow for subroutine and inline). Slope comes from the ramp angle, not the
      helix pitch. Tests replay the generated G-code and check every cutting move stays
      on the cut circle (`tests/src/test_profile_ramp.py`). Circles are also now cut in
      the order given; before, a circle with its own lead-in went first.
- [ ] Replace hexagon helical entry with on-profile ramp.
- [ ] Remove the center-helix code paths and the `transition='arc'`/`'linear'`
      branches once unused. Update `calculate_helix_radius_*` or delete.
- [ ] Update the SVG preview (`web/services/preview_service.py` `_draw_lead_in`) so the
      preview matches the new entry.
- [ ] Update `docs/architecture/README-GCODE-SAFETY.md` (helical section, example
      G-code, troubleshooting table).
- [ ] Air-cut test on the machine: one small (0.5") and one big (3"+) circle, interior
      and exterior, before cutting material.

### Housekeeping found during survey

- [ ] Tests write output to a literal `C:\Mach3\GCode\...` directory inside the repo
      when run on Mac/Linux. Point them at `tmp_path`, and add a `.gitignore` guard.
- [ ] 2 failing tests in `tests/services/test_settings_service.py`
      (`test_get_machine_settings_creates_default`,
      `test_get_general_settings_creates_default`): auto-created singletons come back
      with `None` instead of defaults. Fix the defaults or the tests.
- [ ] Pass count rounding. `calculate_num_passes` (`src/utils/multipass.py`) is
      `ceil(depth / pass_depth)` with no tolerance, so a depth that divides exactly can
      round up to an extra pass. Real case: Aluminum Sheet 1/4" with the 1/8" 2-flute is
      0.25 + 0.02 buffer = 0.27 at 0.045 per pass, which is 6 passes but comes out as
      6.000000000000001 and runs 7. Harmless (one extra shallow pass) but surprising;
      subtract a small epsilon before `ceil`. The Compare Materials screen repeats this
      one line in `static/js/materials-compare.js` and must be changed with it.
- [ ] A material with no thickness stored is cut as 0.125" deep without warning
      (`get_material_depth` falls back to `DEFAULT_MATERIAL_DEPTH`). Validation should
      refuse to generate, or at least warn. Compare Materials already flags it.

## Open questions

- What exactly did a "failed" big circle look like — controller error, wrong path,
  broken bit? Roughly what diameter? A `.nc` file that broke a bit would be ideal.
- ~~Confirm the controller is Mach3.~~ Confirmed: Mach3. (Version still useful.)
- Is the helix pitch (0.04"/rev) right for the tools in use? With the on-profile
  helix, pitch could instead be derived from a ramp angle setting so it scales with
  circle size.

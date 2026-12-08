# Plan: G-code Engine Fixes

**Status:** On hold for a decision (7 December 2026): the approach is agreed in
outline, but the questions under "To decide before starting" are open. Nothing is
built. · **Priority:** 1 (do before cutting metal this season)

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

**Done for circles on 7 December 2026** (`src/utils/profile_ramp.py`, deployed): a
circle's "helical" lead-in now descends along the cut circle. That fixes Bug 1 and
Bug 2 for circles. Hexagons still use the centre helix (Bugs 2 and 3), and the Ramp
type is untouched for every shape (Bug 4). What follows is the original approach, with
notes where the circle work settled something.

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
  a warning, as today. *As built: no fallback is needed. The slope is capped by the
  ramp angle, so a small circle takes several laps per pass. Only a circle no bigger
  than the tool is plunged, with a warning.*

Keep the existing feed ramping (`calculate_ramped_helix_feed`) and safety adjusters;
they apply cleanly to the new moves. *As built for circles: laps are cut at the
safety-adjusted arc feed (first pass reduced), held back so the tool never descends
faster than the plunge rate. The stepped feed ramping is not used.*

In the preview, the orange lead-in would then lie on the cut line itself and never
cross material that is kept.

### To decide before starting

Raised on 7 December 2026 and left to think about. The recommendation in each is
Claude's, not yet agreed.

1. **What "Ramp" means for a circle or hexagon once the helical entry is on the
   profile.** The approach above replaces the helical entry; it does not say what the
   Ramp lead-in type becomes, and Ramp is where Bug 4 is.
   - *a. Ramp along the profile too.* Ramp and Helical become the same kind of entry,
     differing only in how steeply the tool descends (ramp angle against helix pitch).
     Removes Bug 4 outright. **Recommended.**
   - *b. Keep a straight ramp, but start it on the waste side:* inward for an interior
     cut, outward for an exterior one. Smaller change, but a long ramp may not fit
     inside a small hole (1.29" of ramp at a 0.0675" pass and 3 degrees), so it needs a
     fallback, and it still leaves a scar where it meets the profile.
   - If (a): is one lead-in type enough for closed shapes? The choice left would be
     "descend along the cut" or "plunge".
0. **The name.** On a circle "Helical" now means "descend along the cut"; on a hexagon
   it still means "spiral down at the centre". Raised by the user on 7 December 2026
   and put off: one name should not mean two things. It goes away if hexagons get the
   same entry, or the circle's type is renamed (with a migration of stored values).
2. **What the approach angle is for.** With an on-profile entry there is no separate
   place the tool comes down from, so the angle would only choose where on the circle
   or hexagon the cut starts (and so where any witness mark is left). Keep it with
   that meaning, or drop it? **Recommended: keep it**, relabelled "Start at", since
   students use it to keep the start away from clamps.
3. **Open paths.** A path that does not close cannot loop back to clean up its ramp.
   Options: ramp down along the first stretch, run to the end, then come back over the
   ramped stretch at depth (a reversal); or keep today's ramp from outside the start,
   in line with the path. **Recommended: keep today's behaviour for open paths** and
   fix closed shapes first; an open path's lead-in is already in line with the cut.
4. **Shapes too small to descend along.** Below some size a circle cannot hold a
   gentle on-profile descent. Today the fallback is a ramp, which is Bug 4. The
   fallback should be a plunge at plunge feed with a warning, or a refusal to
   generate. **Recommended: plunge with a warning**, and show the warning in the part
   screen's validation list against the operation. *Settled for circles: see "Very
   small circles" above. Still open for hexagons.*
5. **Until the fix lands: warn, or block?** The preview now shows the lead-in, but
   nothing stops a student downloading a part whose lead-in crosses material that is
   kept. A check that the lead-in stays out of kept material could be added to
   validation on its own, ahead of the engine change: as a warning, or as an error
   that blocks download. **Recommended: a warning now**, since it is small and
   independent; it becomes moot once the fix lands.

### What is safe today

Worked out on the flywheel part (a 2" centre opening inside a 3.25" disc, 3/16" end
mill), by looking at the preview:

- **Circle, helical lead-in, interior or exterior:** safe. The tool stays on the cut
  circle (since 7 December 2026).
- **Interior hexagon, default helical lead-in:** the spiral and the move out to the
  profile are inside the hole, in waste.
- **Interior circle or hexagon, ramp lead-in:** not safe (Bug 4).
- **Exterior hexagon, helical lead-in:** not safe (Bug 2).
- **Exterior circle or hexagon, ramp lead-in:** the ramp starts outside the shape,
  which is waste for an exterior cut, so it is safe if nothing else that is kept lies
  within the ramp's length of the edge.
- **Lead-in "none" (plunge):** crosses nothing, but plunges straight down, which is
  what the lead-ins exist to avoid.

## Tasks

- [ ] Add a G-code arc validator for tests: parse G02/G03 lines (absolute and G91
      relative), check start-radius == end-radius within tolerance. Run it over
      generated output for circles/hexagons at sizes 0.25"–6", interior/exterior,
      subroutine and inline, auto and manual approach angles. **Write this first** —
      it should fail on current code. *Circles: done as a replay of the generated
      program in `tests/src/test_profile_ramp.py`. Hexagons: still to do.*
- [ ] Add a "no travel through uncut material" check where practical (e.g. all
      feed moves at depth stay within the cut channel ± tool radius).
- [x] Replace circle helical entry with on-profile helix (`src/utils/profile_ramp.py`;
      one flow for subroutine and inline). Slope comes from the ramp angle, not the
      helix pitch. Tests replay the generated G-code and check every cutting move stays
      on the cut circle (`tests/src/test_profile_ramp.py`). Circles are also now cut in
      the order given; before, a circle with its own lead-in went first.
- [ ] Replace hexagon helical entry with on-profile ramp.
- [ ] Remove the center-helix code paths and the `transition='arc'`/`'linear'`
      branches once unused. Update `calculate_helix_radius_*` or delete. *Circles: done
      (`transition='arc'` and `calculate_helix_radius_for_circle` are gone). The
      hexagon's helix and `'linear'` transition remain.*
- [ ] The preview needs no change of its own: it draws whatever
      `WebGCodeGenerator.plan_cut` reports (`GCodeService._lead_in_planner`). Make sure
      `plan_cut`'s `LeadInConfig` describes the new entry, and add a way to draw a
      lead-in that lies along the profile (today it draws a dot, a line and, for a
      helix, a circle). *A helical circle now reports no helix centre, so the preview
      draws nothing for its lead-in.*
- [ ] The part screen's lead-in fields (`static/js/part-editor-tree.js`,
      `LEAD_IN_LABELS`) and the `LeadIn` models in `web/ops/operations.py` follow
      whatever is decided in "To decide before starting" (types offered, what the
      angle means).
- [ ] Update `docs/architecture/README-GCODE-SAFETY.md` (helical section, example
      G-code, troubleshooting table). *Circles: done. Hexagons: with their fix.*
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
- ~~Is the helix pitch (0.04"/rev) right for the tools in use?~~ For circles the
  descent now comes from the ramp angle setting, so it scales with circle size. Helix
  pitch applies to hexagons only.

# Plan: G-code Engine Fixes

**Status:** The trace lead-in is built for every cut type (8 December 2026; not yet
deployed or air-cut). It replaces Helical and is the default for every cut type. Ramp
is kept as it was, with Bug 4. Bug 5 (open paths with Ramp or Plunge) is fixed (8
December 2026; not yet deployed or air-cut). · **Priority:** 1 (do before cutting metal this season)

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

The Trace lead-in does not have this problem. Ramp was kept as it is by decision (8
December 2026), so the bug is still there for anyone who chooses Ramp.

**Until this is fixed, the preview is the check:** an orange lead-in line that crosses
material being kept will be cut as drawn.

### Bug 5: An open path cut with Ramp or Plunge is wrong after its first pass

Found 8 December 2026 while building the trace. An open line path ends each pass at
its far end, and nothing takes the tool back to the start for the next pass. Actual
output for the path (1, 1) to (4, 1) to (4, 2), three passes, from the code as
deployed on 7 December:

- **Plunge, subroutines on or off:** passes 2 and 3 plunge at the far end (4, 2), move
  back to (4, 1) and return. The first leg, (1, 1) to (4, 1), is cut on pass 1 only,
  so it is left one pass deep. A straight two-point slot is cut one pass deep, then
  the tool plunges the remaining depth at its far end.
- **Ramp, subroutines on:** each later pass makes its ramp move (a relative move the
  length of the ramp, 1.29") from the far end, so it cuts down and out to (5.288, 2),
  off the path, then across to (4, 1). The first leg is again cut on pass 1 only.
- **Ramp, subroutines off:** each later pass cuts in a straight line from the far end
  back to the start while descending, through whatever lies between.

Lines defaulted to Ramp, so this is what an open path did until 8 December 2026, when
the line default became Trace (below). It is still what an open path does if Ramp or
Plunge is chosen for it. A closed path is not affected.

**Fixed 8 December 2026** (Claude's choice of the two options, open to change): before
each pass after the first, the tool goes back along the channel it has just cut, at
depth, to where the pass starts (and on to the lead-in point for a ramp). It never
lifts and never leaves the path and its lead-in. Going there and back while cutting
is what Trace does; returning keeps Ramp and Plunge what they are, with every pass
cut the same way. The line flows became one: `_generate_path_cut` now makes every
ramp or plunge line path, with or without subroutines (three copies before), and
shares `_generate_passes` with the trace. With that:

- Corner and arc slowdown now apply to a ramp or plunge path's subroutine passes
  (before, only when subroutines were off).
- Hold time dwells once before cutting (before: every pass, once, or never,
  depending on the settings).
- Validation refuses a ramp whose lead-in point is outside the machine's travel
  (the example above rapids to X-0.288).

Tests replay the programs: `tests/src/test_path_cut.py`.

### Bug 6: Corner slowdown slowed the wrong moves (fixed 8 December 2026)

Found with Bug 5, in the deployed code, on every line path (Trace included). Three
things were wrong in `src/utils/corner_detection.py`; the user asked for the fix.

- **The whole leg into a corner was slow, not just the corner.** The factor was put
  on the corner point and applied to the whole move that ends there. Now the moves
  either side of a corner are split 0.05" from it and only those stretches are slow.
- **The shop's corner factor was applied twice.** A 3" leg into a right angle was cut
  at 19% of the feed (8.4 in/min for 45). Now the corner is cut at 37.5% (16.9), as
  documented, and the rest of the leg at the full feed.
- **The corner's angle was measured backwards.** A point where the path went straight
  on, or an arc that left a line smoothly (the end of a slot), counted as the sharpest
  corner; a path that doubled back was not a corner at all. Right angles came out the
  same either way.

**This makes line paths cut faster than they have on the machine**: legs into corners
at the full feed, where they were at about a fifth of it, and slots with round ends
at the full feed throughout. Air-cut a path with corners before cutting material.

### Bug 7: A row of drilled holes ended with a stray move (fixed 8 December 2026)

Seen on the machine cutting the flywheel part: after drilling, the tool ran off to
the right before going home. The drill subroutine drills a hole and moves on to the
next, and it was called once per hole, so after the last hole of a row (or of each
row of a grid) the tool went one more spacing along, at the travel height. Now the
subroutine is called for every hole but the last, and the last is drilled in the
main program (`_drill_row` in `src/gcode_generator.py`). The subroutine file itself
is unchanged.

### Bug 8: A traced open path cut two pass depths at its ends (fixed 8 December 2026)

Found by an audit of generated G-code. A path long enough to go down a whole pass
depth in one traverse (1.27" or more at 3 degrees and a 0.066" pass) went down one
pass depth on the way out and another on the way back. Where the tool turns round
it cuts what both traverses went down: 0.133", 71% of a 3/16" tool, against the 50%
stepdown limit. Shorter paths were not affected (they already took several shallow
traverses a pass), nor closed shapes. Now an open path takes at least two traverses
a pass (`calculate_trace_laps(..., closed=False)`), so the deepest bite is one pass
depth. A long open path takes twice as many traverses as before.

### Bug 9: Many laps left the depth a little out (fixed 8 December 2026)

Same audit: a short open slot came out at 0.264" for 0.265", a 0.001" skin on a cut
that should go through. Each lap's drop was rounded to four places on its own, and
the error added up over many laps. Now the laps of a pass add up to the rounded pass
depth (`generate_trace_pass`), and the first move of the flat lap takes the tool to
exactly full depth (`generate_flat_lap(..., depth)`). A ramp or plunge cut can still
end up to 0.00005" out per pass (0.0002" on the flywheel part); not changed.

## Approach

**Built on 8 December 2026 as the Trace lead-in** (`src/utils/trace.py`): the tool
goes down along the line of the cut itself, on any cut type. It replaces Helical
(stored `helical` values become `trace` in migration `b7e41f0a93c5`, which also drops
the helix pitch setting). The centre helix is gone, and with it Bugs 1, 2 and 3. The
Ramp type is untouched for every shape (Bug 4). Circles had been done on their own
the day before (deployed 7 December); the trace is the same entry made general, and
a circle's G-code is unchanged by it.

How it was built, where the outline below left a choice:

- **Closed shapes spiral, they don't ramp one stretch.** A hexagon or closed path goes
  down steadily all the way round, like a circle, not across its first segment with a
  re-cut. Fewer moves, a gentler slope, and one behaviour for every closed shape.
- **Open paths go there and back** (decision 3 below).
- **Subroutines are shared by what they cut.** Laps are relative moves, so hexagons of
  one size, or copies of a path, share one subroutine wherever they are.
- **A hexagon's trace starts where the approach angle meets it** (the middle of the
  right-hand flat by default), so the angle means the same as on a circle.

What follows is the original approach, with notes where the work settled something.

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

### Decided on 8 December 2026 (by the user)

- **The name (question 0):** Helical is dropped. The entry is called **Trace**, stored
  as `trace`, and every cut type can use it.
- **Ramp (question 1):** kept everywhere, as it is. Only Helical was replaced. So Bug 4
  stays until Ramp is looked at separately.
- **Open paths (question 3):** traced there and back. Each traverse goes down; the
  tool never lifts between passes; one flat traverse finishes.
- **Lines default to Trace**, like circles and hexagons, because of Bug 5. The
  migration changes a shop setting of Ramp for lines to Trace; an operation's own
  Ramp lead-in is left alone.

Settled in building it (Claude's choices, open to change):

- **The approach angle (question 2):** kept. For a trace it chooses where on a circle
  or hexagon the cut starts. A traced path starts at its first point, so the part
  screen hides the angle for it.
- **Too small to trace (question 4):** an interior circle or hexagon no bigger than
  the tool is plunged, with a warning. Anything bigger takes more laps per pass.

### Still to decide

1. *Bug 5: settled, see above.*
2. *Corner slowdown: settled, see Bug 6 above.*
3. **A line's own Ramp comes from the right by default.** An operation's lead-in has
   an approach angle (90, right, unless changed), and for a ramp on a path it
   overrides the in-line direction the shop setting uses. Should a path's own ramp
   default to in line with the path?
4. **Bug 4: Ramp on circles and hexagons.** Leave it with the preview as the check,
   start the ramp on the waste side, or warn in validation when a ramp crosses
   material that is kept (question 5 below)?

### The questions as they were raised (7 December 2026)

Kept for the reasoning. The recommendation in each was Claude's.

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

- **Circle, trace lead-in (called helical on 7 December), interior or exterior:** safe. The tool stays on the cut
  circle (since 7 December 2026).
- **Any cut, trace lead-in (from 8 December 2026):** safe in the same way. The tool
  stays on the cut.
- **Interior circle or hexagon, ramp lead-in:** not safe (Bug 4).
- **Open path of more than one pass, ramp or plunge:** cut correctly once the Bug 5
  fix is deployed. A ramp still cuts its own length beside the start of the path.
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
- [x] Replace hexagon helical entry with a trace, and give lines one too (8 December
      2026: `_generate_trace_cut` in `src/gcode_generator.py`, one flow for all three
      shapes). Tests replay hexagon and line programs the same way.
- [x] Remove the center-helix code paths (`generate_helical_entry` and the rest of the
      helix functions in `lead_in.py`, the hexagon helix preamble, the helix pitch
      setting and its column).
- [x] Bug 5: open paths with Ramp or Plunge. Air-cut an open path with Ramp and one
      with Plunge before cutting material.
- [x] Corner slowdown slowed the wrong moves (Bug 6). Air-cut a path with corners.
- [x] A row of drilled holes ended with a stray move (Bug 7).
- [x] A traced open path cut two pass depths at its ends (Bug 8); many laps left the
      depth a little out (Bug 9). The flat lap's first move now has a Z word: on a
      circle that is `G02 Z.. I.. J..` in absolute mode, which has not run on the
      machine.
- [ ] Bug 4: Ramp on circles and hexagons (see "Still to decide").
- [ ] The preview needs no change of its own: it draws whatever
      `WebGCodeGenerator.plan_cut` reports (`GCodeService._lead_in_planner`). Make sure
      `plan_cut`'s `LeadInConfig` describes the new entry, and add a way to draw a
      lead-in that lies along the profile (today it draws a dot, a line and, for a
      helix, a circle). *Done: a trace is drawn as a dot on the tool path where the
      cut starts, as a plunge is.*
- [x] The part screen's lead-in fields (`static/js/part-editor-tree.js`,
      `LEAD_IN_LABELS`) and the `LeadIn` model in `web/ops/operations.py`: Trace, Ramp
      or Plunge for every cut type; the angle is hidden for a traced path.
- [x] Update `docs/architecture/README-GCODE-SAFETY.md` (lead-in section, example
      G-code, troubleshooting table).
- [ ] Deploy (the migration runs on start).
- [ ] Air-cut test on the machine before cutting material: circles as before (one
      small, one big, interior and exterior), **and now a hexagon and an open path
      with Trace**, which have not run on the machine. Watch that Mach3 takes the
      relative G01 moves with Z and, on a path with arcs, relative G02/G03 with Z.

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

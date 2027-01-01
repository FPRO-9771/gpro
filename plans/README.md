# GPRO Plans

What we want GPRO to do, why, and what is left. How it works now is in `docs/`.

## Direction

**Keep the G-code engine, rebuild the UX.**

The engine (`src/` — path generation, tool compensation, M98 subroutines, safety feed
adjusters) is mostly sound. Its problems are specific,
fixable bugs, not design flaws. The user-facing side — the data model and the editor —
is where the students struggle, and that's what gets rebuilt.

## The plans

Each plan's checklist says what is left of it.

| Plan | What |
|------|------|
| [ux-redo/](ux-redo/README.md) | Parts with jobs, categories and seasons; the home screen; the part screen (accordion editor with live combined preview); inline tool settings; shapes & fillets |
| [foundation.md](foundation.md) | Part versioning, change log, live change events, comments |
| [mcp-access.md](mcp-access.md) | Full MCP access for everyone: Claude can design, render, validate, generate and discuss parts |
| [onshape-import.md](onshape-import.md) | From an Onshape link to G-code: read the part through the Onshape API, map it to jobs, ask only what GPRO can't decide. **The only plan for Onshape to G-code** |
| [onshape-json/](onshape-json/README.md) | The other direction: making parts, drawings and assemblies in Onshape, from JSON, by hand in Chrome, or from a GPRO part (`onshape_export/`) |
| [tubes.md](tubes.md) | A tube has four sides, each cut by itself: no cuts, its own, or the same as the opposite side. Onshape tubes in and out |
| [part-projects/](part-projects/README.md) | Projects: the level between a season and a category |
| [project-home/](project-home/README.md) | A project's page: description, links, and what is left to make and to buy |
| [cad-guide/](cad-guide/README.md) | One set of guides for everyone and their Claude, at `/guides`: which way to make a part, shop standards, saving Onshape calls |
| [dxf-import.md](dxf-import.md) | Import flat parts from an uploaded DXF. The fallback, only if needed |
| [machine-control/](machine-control/README.md) | GPRO talks to the CNC through a small agent on the shop laptop: bring-up diagnostics, a CNC screen for manual control, live status on every computer, later one-click cutting |
| [3d-printing/](3d-printing/README.md) | From an Onshape part to the team's Bambu A1 with one button, from any lab computer and with no Bambu sign-in |

## Engine: what is left

Fixes and additions to the G-code engine that have no plan of their own.

- **Clear out a pocket.** A cut with a `depth` follows the outline only, so a pocket
  wider than the tool's path keeps an island in the middle. Add passes that clear the
  inside, for circles, hexagons and closed paths, with the preview showing them. Wanted
  for [onshape-import.md](onshape-import.md), but doesn't block it.
- **Pointed corners between two arcs are cut a little too deep.** Where two arcs meet at
  a point, the tool goes straight from the end of one to the start of the next
  (`compensate_line_path`, "Arc to arc"). With a 1/4" tool that takes about 0.04" off
  the points of the Baseplate's cutouts, and 0.09" at the ends of a lens-shaped hole.
  Go round the point on an arc of the tool's radius, or stop where the two offset arcs
  cross, whichever the corner needs. Arcs that meet smoothly are not affected.
- **Validation does not check which side the tool is on.** A cutout made of two arcs was
  cut 1/8" outside its line for a clockwise path (since fixed) and nothing
  flagged it. Compare the tool path with the outline: right side, and one radius away.
- **Ramp on an interior circle or hexagon still crosses material that is kept.** The
  ramp starts outside the shape whichever side is kept, one ramp length away (1.29" at
  a 0.0675" pass and 3 degrees). Ramp was kept as it is by decision;
  Trace is the default and does not have the problem. The preview draws the ramp in
  orange, and that is the only check: nothing warns or blocks.
- **A path's own Ramp comes from the right by default.** An operation's lead-in has an
  approach angle (90 unless changed), which for a ramp on a path overrides the
  in-line direction the shop setting uses.
- **Air-cut before cutting material,** if not already done: a hexagon and an open path
  with Trace (relative `G01` with Z; on a path with arcs, relative `G02`/`G03` with
  Z), a circle's flat lap (`G02 Z.. I.. J..` in absolute mode), an open path with Ramp
  and one with Plunge, and a path with corners, which now cuts faster than it has on
  the machine (legs into corners at full feed, where they were at about a fifth).
- **Tests not written:** a replay check that a hexagon's arcs and moves stay on its
  cut line at a range of sizes (circles have one), and a general "no feed move
  through uncut material" check.
- **A material with no thickness stored is cut 0.125" deep without warning**
  (`get_material_depth` falls back to `DEFAULT_MATERIAL_DEPTH`). Validation should
  refuse or warn. Compare Materials already flags it.

## Loose ends

Small things to fix.

- **Hold time on circles and hexagons does nothing.** It is stored, and the generator
  reads it, but `src/pattern_expander.py` drops it when expanding circles and hexagons,
  so only lines dwell. Left as it is so the parts-and-jobs migration changed no G-code.
- **Generated files are written under the working directory.** Downloading G-code
  writes to `gcode_base_path` on the server, which on a Mac or on Cloud Run is a
  folder literally named `C:\Mach3\GCode` in the app directory. Files from earlier
  runs stay there and are included in later ZIPs for the same folder name. On Cloud
  Run they last only until the next restart, but its disk is held in memory, so
  until then they count against the service's memory.
- **Editor.** The problems recorded in
  [ux-redo/06-part-screen.md](ux-redo/06-part-screen.md) under "Problems in today's
  editor to design out" are designed out, except two: validation does not notice a path
  crossing another cut, and a path has no "closed" setting ("Close the path" adds the
  closing point for you).

## Conventions for these docs

- Each plan has: Goal, Background, Scope, Approach, Tasks (checkboxes), Open questions.
- Take tasks out as they land.
- No dates, counts or status notes. When a plan is done, move how it works into `docs/` and keep only the
  decisions and what is left.

# GPRO Plans — 2027 Season

Written December 2026, about a month before the FRC season starts. GPRO hadn't been
touched since March 2026.

## Direction

**Keep the G-code engine, rebuild the UX.**

The engine (`src/` — path generation, tool compensation, M98 subroutines, safety feed
adjusters; ~4k lines, well covered by tests) is mostly sound. Its problems are specific,
fixable bugs, not design flaws. The user-facing side — the data model and the editor —
is where the students struggle, and that's what gets rebuilt.

A full rewrite a month before season would risk shipping a v2 nobody trusts yet while
v1 still has a bit-breaking bug.

## The plans

| Plan | What | Status | Priority |
|------|------|--------|----------|
| [ux-redo/](ux-redo/README.md) | Parts with jobs, categories and seasons; new home screen; the part screen (accordion editor with live combined preview); inline tool settings; shapes & fillets | **05 and 06 built**; inline tool panel and shapes & fillets still to do | **1, first new work** |
| [foundation.md](foundation.md) | Part versioning, change log, live change events, comments | Next on the app track | 2 |
| [mcp-access.md](mcp-access.md) | Full MCP access for everyone: Claude can design, render, validate, generate and discuss parts | **Op registry done** (`web/ops/`); server and auth still to do; Part and Job ops arrive with ux-redo | 3 |
| [onshape-import.md](onshape-import.md) | From an Onshape link to G-code: read the part through the Onshape API, map it to jobs, ask only what GPRO can't decide. Later, an Onshape tab. **The only plan for Onshape to G-code** | **Rough test works** 22 December 2026: real plates go from an Onshape Library page, browsed by folder, to G-code, locally | 4 |
| [onshape-json/](onshape-json/README.md) | The other direction: making parts, drawings and assemblies in Onshape, from JSON, by hand in Chrome, or from a flat GPRO part (`onshape_export/`) | **All three work by script** 23 December 2026; made the 2027 test chassis. A flat part uploads from a button on the part screen, and stays linked | As needed |
| [tubes.md](tubes.md) | A tube has four sides, each cut by itself: no cuts, its own, or the same as the opposite side. Onshape tubes in and out | **Built** 23 December 2026, both ways with Onshape. Not cut | With Onshape import |
| [dxf-import.md](dxf-import.md) | Import flat parts from an uploaded DXF | On hold: the fallback if the Onshape API doesn't work out, and for parts not from Onshape | Only if needed |
| [machine-control/](machine-control/README.md) | GPRO talks to the CNC through a small agent on the shop laptop: bring-up diagnostics, a CNC screen for manual control, live status on every computer, later one-click cutting | **Designed** 13 December 2026; parts ordered (PicoBOB, grblHAL). 01 can start before the board arrives | 5 |

The engine track (lead-ins that cut through material being kept) is done and its plan
removed; see "Done so far" and "Engine: what is left".

## Suggested order

- **App track:**
  1. **Parts, jobs and the home screen**
     ([ux-redo/05](ux-redo/05-parts-and-home.md)). A Part has many Jobs; a Job is what
     a Project is today (one tool, one program). Categories, seasons, migration of
     existing projects, new home screen.
  2. **The part screen** ([ux-redo/06](ux-redo/06-part-screen.md)). Jobs, operations
     and points in an accordion, one live preview of the whole part, drag reordering.
  3. **Foundation.** Part versioning, change log and events, comments, so the part
     screen shows changes (including Claude's) live.
  4. **MCP access.** The Part and Job ops exist after step 1 and the allow list
     already controls them; this adds the server, auth and render-for-review. Can start
     any time after step 1.
  5. **UX: inline tool panel, shapes & fillets.** Build on the part screen.
  6. **Import from Onshape.** The rough test in
     [onshape-import.md](onshape-import.md) works on flat plates. Cut one in scrap and
     try pockets, tubes and splines, then build it properly. The fallback is
     [DXF import](dxf-import.md).
  7. **Machine control** ([machine-control/](machine-control/README.md)). 01 (the core
     and simulator) can start now; it is what we bring to the first power-on.

## Done so far

- **Engine fixes (7 and 8 December 2026).** The lead-in that broke bits is gone. Every
  cut type now has **Trace**: the tool goes down along the line of the cut itself
  (`src/utils/trace.py`), so it never crosses material that is kept. Trace replaced
  Helical and is the default for circles, hexagons and paths. Ramp and Plunge are
  kept as choices. Also fixed: open paths cut with Ramp or Plunge after their first
  pass, corner slowdown slowing the wrong moves, a stray move after a row of drilled
  holes, and two depth errors in traced cuts. How it works is in
  `docs/architecture/README-GCODE-SAFETY.md`; the plan (`gcode-fixes.md`) was removed
  on 9 December 2026 and is in git history (last at `55461a0`).

- **Op registry (December 2026).** Every action in the current app is an op in
  `web/ops/`, run through one funnel, with an MCP allow list. All routes and the editor
  use it. New work in any plan adds ops, not routes. See
  `docs/architecture/README-OPS.md`.

- **Compare Materials (December 2026).** Settings > Materials > Compare All: every
  material's cutting parameters in one editable table, grouped by tool size or by
  material, with pass counts, "differs from similar materials" flags and one save for
  all edits. Built on two ops, `get_cutting_params_table` and `update_cutting_params`.
  Along the way:
  - The cutting parameter fields are defined once (`CUTTING_PARAMS`, `TOOL_TYPE_INFO`
    in `src/constants.py`); the per-material page reads the same definition.
  - `GCodeService.get_cut_depth` is the one place that works out how deep a tool goes
    (thickness plus cut-through buffer, or plus drill tip). Generation and the pass
    counts on screen both use it.
- **Notifications and confirmations (December 2026).** `static/js/notify.js` is the one
  way to tell or ask the user anything: toasts (`Notify.success/error/...`, also used
  for server-flashed messages) and one confirm modal (`Notify.confirm`, or
  `data-confirm` on a form). No `alert()`, `confirm()` or inline alert banners remain.
  Download links with `data-download` report failures as a toast.
- **Shared editor pieces (December 2026).** The floating Unsaved changes box is a
  partial (`partials/unsaved_indicator.html`); `UnsavedChanges.markFieldsSaved` fixes
  the editor losing track of what was saved after a rename.

## In progress

- **Parts and Jobs (7 December 2026).**
  [ux-redo/05-parts-and-home.md](ux-redo/05-parts-and-home.md) is done: schema,
  migration, services, ops, the parts home screen, a part page and the Seasons and
  Categories settings page.
- **The part screen (7 December 2026).**
  [ux-redo/06-part-screen.md](ux-redo/06-part-screen.md) is built: one screen per part,
  with jobs, operations and points edited in place beside one live drawing of the
  whole part, drag reordering, and validation that points at the row. The old project
  editor is gone. Not yet tried by students or on a tablet. Next on
  the app track: [foundation.md](foundation.md).

## Engine: what is left

Carried over from the engine plan when it was removed, plus pocket clearing. None of it
is being worked on.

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
  cut 1/8" outside its line for a clockwise path (fixed 23 December 2026) and nothing
  flagged it. Compare the tool path with the outline: right side, and one radius away.
- **Ramp on an interior circle or hexagon still crosses material that is kept.** The
  ramp starts outside the shape whichever side is kept, one ramp length away (1.29" at
  a 0.0675" pass and 3 degrees). Ramp was kept as it is by decision (8 December 2026);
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
- **Tests write to a literal `C:\Mach3\GCode\...` folder inside the repo** on a Mac
  or Linux. Point them at `tmp_path`.

## Loose ends found (December 2026)

Small things noticed while building the above. None are fixed yet.

- **Library data.** Polycarbonate Sheet 1/8" has no thickness stored (0.125" is assumed
  silently) and parameters for only one tool. Four materials hold parameters for a 1/4"
  single-flute end mill that is not in the tool library; saving one of them from its own
  page drops those values. The 0.14" drill is described as "9/16 bit".
- **Pass count rounding.** `calculate_num_passes` (`src/utils/multipass.py`) is
  `ceil(depth / pass_depth)` with no tolerance, so a depth that divides exactly can
  round up to an extra pass: 0.27" at 0.045" is 6 passes but runs 7. Harmless but
  surprising; subtract a small epsilon before `ceil`. `materials-compare.js` repeats
  the line and must change with it.
- **Hold time on circles and hexagons does nothing.** It is stored, and the generator
  reads it, but `src/pattern_expander.py` drops it when expanding circles and hexagons,
  so only lines dwell. Left as it is so the parts-and-jobs migration changed no G-code.
- **Two settings tests fail,** and did before the parts work:
  `test_get_machine_settings_creates_default` and
  `test_get_general_settings_creates_default` in
  `tests/services/test_settings_service.py` expect defaults the models don't set.
- **Generated files are written under the working directory.** Downloading G-code
  writes to `gcode_base_path` on the server, which on a Mac or on Cloud Run is a
  folder literally named `C:\Mach3\GCode` in the app directory. Files from earlier
  runs stay there and are included in later ZIPs for the same folder name. On Cloud
  Run they last only until the next restart, but its disk is held in memory, so
  until then they count against the service's 512 MiB.
- **Editor.** The problems recorded in
  [ux-redo/06-part-screen.md](ux-redo/06-part-screen.md) under "Problems in today's
  editor to design out" are designed out, except two: validation does not notice a path
  crossing another cut, and a path has no "closed" setting ("Close the path" adds the
  closing point for you).

## Conventions for these docs

- Each plan has: Goal, Background, Scope, Approach, Tasks (checkboxes), Open questions.
- Check off tasks as they land; note the PR next to the task.
- When a plan is done, mark its status here rather than deleting it. (The engine plan
  was removed at the user's request once its work was done; what was left of it is
  under "Engine: what is left".)

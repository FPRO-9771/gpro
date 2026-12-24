# Plan: DXF Import (the fallback)

**Status:** On hold. Built only if needed.

The fallback for [onshape-import.md](onshape-import.md), which reads parts straight from
Onshape's API, with depths. This is for when that doesn't work out, for parts not from
Onshape, and for when Onshape's yearly call limit runs out. It feeds the same mapping
service and import wizard, described there; only getting the data differs (steps 1 to 4
below).

## Goal

Design the part in Onshape, export it, import into GPRO, and get a Part with a drill job
and a cut job already set up, ready to check in the live preview and download.

This is the practical path to the "STEP → G-code" holy grail.

## Why DXF, not STEP (for now)

- Nearly every FRC router/CNC part is a **flat plate** (2.5D): a profile plus holes and
  pockets at known depths. A 2D outline captures it fully.
- Onshape can export a **face** or a **sketch** as DXF/DWG directly (right-click a face
  → Export as DXF/DWG), and sheet-metal flat patterns export as DXF too.
- Reading DXF needs a small pure-Python library (`ezdxf`), which is one line in
  `requirements.txt` and nothing more: Cloud Run builds the app from source with no
  Dockerfile (`docs/deploy.md`).
- Reading STEP means a full solid-modeling kernel (OpenCascade, via `pythonocc` or
  CadQuery): a large binary dependency that would likely mean writing a Dockerfile
  and raising the service's 512 MiB of memory, and much more code (find
  the flat face, project, classify features by depth). Worth revisiting later, likely
  with the Onshape API instead of STEP files.

## Approach

1. **Upload** a DXF on a new Part (or "New Part from DXF").
2. **Parse** with `ezdxf`: LINE, ARC, CIRCLE, LWPOLYLINE/POLYLINE (with bulges), and
   possibly SPLINE (approximate to arcs/lines, or reject with a clear message).
3. **Units:** read `$INSUNITS`; convert mm → in. Ask the user if missing.
4. **Chain** loose lines/arcs into closed loops (endpoint matching with tolerance).
5. **Classify:**
   - Largest outer loop → exterior profile cut.
   - Loops inside it → interior cuts.
   - Circles whose diameter matches an available drill (within tolerance) → drill
     operations; otherwise → circle cuts.
   - Circles too small for any end mill and no matching drill → flag.
6. **Place:** move geometry so the chosen origin (e.g. bottom-left of the bounding box)
   is at GPRO's origin; check it fits the stock and machine limits.
7. **Review screen:** live preview of the classified result with a per-feature list
   where the student can change classification or tool before accepting.
8. **Output:** a Part with one job per tool (a drill job per drill size, a cut job for
   the end mill), using existing operation types: line paths with arcs, circles, drill
   points. Reuse fillet/arc utilities from the UX plan.

## Tasks

- [ ] Add `ezdxf` dependency; spike: parse an Onshape face export and print the
      entities. Collect 5–10 real team parts as test fixtures.
- [ ] Entity → internal geometry (lines, arcs, circles, bulge polylines).
- [ ] Loop chaining with tolerance; tests with gaps/overlaps.
- [ ] Classification rules; tests per rule.
- [ ] Unit handling and origin placement.
- [ ] Review/confirm UI (reuses the part screen's preview).
- [ ] Create Part + jobs + operations from accepted import.
- [ ] Docs: how to export from Onshape (screenshots), what's supported.

## Open questions

- Are pockets (partial-depth features) common in team parts, or mostly through-cuts +
  holes? Pockets would need depth info that a 2D DXF doesn't carry (could use layers or
  a per-loop depth field in the review screen).

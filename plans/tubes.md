# Plan: Tubes

**Status:** Built 23 December 2026, both ways with Onshape. Merged to main; not cut or deployed. Tried on the three chassis tubes read from Onshape and one test part.

## Goal

A rectangular tube is a part with **four sides**. Each side is cut by itself, one wall
deep, then the tube is rolled to the next. Every side has an answer (no cuts, its own
cuts, or the same as the opposite side), so a tube from Onshape maps onto a GPRO part
without guessing, and a GPRO tube can go to Onshape.

## Background

### GPRO today

- A tube part has a length (`part.working_length`); its section and wall come from the
  material.
- Each job says which face is up, `wide` or `narrow` (`job.tube_orientation`). That is
  two faces, not four: the two wide sides can't be told apart.
- Depth is one wall thickness (`get_material_depth`).
- `job.tube_axis` ("Lies along X/Y") is stored and written to the config file. It
  changes nothing in the G-code.
- `job.tube_void_skip` ("Skip the hollow", `src/tube_void_checker.py`) is left from
  cutting a whole tube in one go with an end mill, which never worked well. It compares
  positions with the tube's section, not its length.
- The drawing shows one face at a time.

### Onshape today

- **Import** takes a part's largest flat face and looks for a sheet of that thickness. A
  2 x 1 tube reads as a 1" plate with 0.125" pockets, and no sheet matches.
- **Upload** refuses tubes (`onshape_export/guards.py`).

### The team's tubes (read 23 December 2026)

The two chassis tubes of `Robot 2026` and the 2027 long tube, all 2 x 1 x 1/8":

| Tube | Wide sides | Narrow sides |
|---|---|---|
| 2026 long, 21.5" | 129 holes each | 43 holes each |
| 2026 short, 16" | 96 holes each | 32 holes each |
| 2027 long, 21.5" | 129 holes each | 43 holes each, two sizes |

- **Opposite sides match,** hole for hole (checked by position on the 2026 tubes).
- **Each side reads as its own face,** with its holes at wall depth.
- Three tubes is a small sample. Part names don't find tubes: "Rail" is a flat plate.

## Decisions (23 December 2026)

| Question | Decision |
|---|---|
| How many sides? | Always four. |
| What can a side be? | No cuts, its own cuts, or same as the opposite side. |
| How is the tube held? | Against a fence, one end on a stop. The same end stays on the stop for every side. |
| Through both walls at once? | Never. One side at a time, one wall deep. |
| Cutting a whole tube in one go | Dropped, with "Skip the hollow". |
| Z zero | The top of the side that is up. It moves when the tube is rolled (1" on a 2 x 1), so it is set again for each side. Depths are measured down from it, so the G-code doesn't change. |
| Does the fence get in the tool's way? | Assume not: the tool can run off both edges of a face. |
| Bed size | The dev setting (15") is wrong; the bed is about 30". Not part of this. |
| Which way does it lie? (28 December 2026) | Along the machine's Y or X, chosen for each part. Y unless it says: better for long tubes. See "Along Y". |
| Ends, mitres | Saw work. Out, except "Cut the tube at X" below. |

## How a tube is described

```
        far edge (shared with the side before)
   ┌───────────────────────────────────────────┐
   │  side n, seen from above                  │  Y
stop│                                           │  ↑
   └───────────────────────────────────────────┘  └→ X
        fence, Y = 0 (shared with the side after)
```

- **X** runs along the tube from the end on the stop. **Y** runs across the face from
  the fence. The same on every side.
- **Sides 1 and 3** are `outer_width` across; **2 and 4** are `outer_height`. Today's
  `wide` is side 1 and `narrow` is side 2.
- **Rolling:** the side that was against the fence comes up next. So on every side Y = 0
  is the edge shared with the next side.
- **Opposite sides are mirrored in Y.** A hole 0.5" from the fence on side 1 is 0.5"
  from the far edge on side 3. X is the same.

### Along Y

The drawing above is a tube along X. Along Y the same cuts are turned a quarter turn, as
the last step of making the G-code (`src/utils/placement.py`). Nothing else knows.

- The fence is on the left and the stop at the front. X0 Y0 is still the tube's front left
  corner, with everything in +X and +Y.
- The far edge is now the one at the fence, so the side **away from** the fence comes up
  next. The part screen says so.
- The folder's name says which way the tube has to lie: `3_Rail_Side2_AlongY_Drill`.

## Approach

### Data

- `part.tube_sides`: JSON, one answer a side: `cuts`, `none`, `same` or not answered.
  Tube parts only.
- `job.tube_side`: 1 to 4. Replaces `tube_orientation`.
- A side that is `same` has no jobs of its own. Its jobs are the opposite side's,
  mirrored when they are drawn, checked, generated or sent to Onshape. A side can't be
  `same` if the opposite one is `same` or `none`.
- Removed: `job.tube_void_skip`, `job.tube_axis`, `job.tube_orientation`,
  `src/tube_void_checker.py` and what calls it.
- Migration: `wide` to side 1, `narrow` to side 2; those sides become `cuts`, the others
  not answered.

### Mirroring

One function in `web/services/operation_service.py`: operations and a face width in,
mirrored operations out. Everything else uses it.

- Points: `y` becomes width minus `y`. Rows and grids keep their count; their Y step
  changes sign.
- Arcs: direction swaps. Rounded corners are unchanged.
- Hexagons stay point-up.
- A lead-in's approach angle is mirrored.

### Checks

- Nothing past the tube's length in X or the face's width in Y.
- A cut that comes within a wall thickness of an edge also cuts the next side's wall:
  a warning.
- A side with no answer: a warning, on the part. It doesn't stop G-code for the others.

### The part screen

- Four fixed sections, Side 1 to Side 4, each with its answer and its jobs.
- "Same as side N" shows the mirrored jobs, read-only, with a link to the side they
  come from.
- The drawing is four strips, one above another, each with its own Y = 0.
- A download has every side's programs in run order, the folder named for the side.
  Each side starts with a reminder to roll the tube and set Z.

### Cut the tube at X

A shortcut, not a new kind of thing. It asks where, and which piece is kept, then adds
one straight cut across the face to a cut job on each of the four sides, with one shared
label. After that they are ordinary operations.

- The cut runs from Y = 0 to the far edge, one wall deep, with the tool on the waste
  side.
- The tool's centre reaches both edges, so half the tool goes past each. That is what
  frees the corners.

### Onshape to GPRO

- **Is it a tube?** Its box matches a tube material's section, and it has inner flat
  faces a wall thickness in.
- **Which side is which?** X is the long way. Side 1 is the wide face with the most cut
  into it; the rest follow from the rolling rule. `read_face` takes the X direction so
  all four are read the same way round.
- **Opposite sides that match** when mirrored come in as `same`. A face with nothing in
  it is `none`.
- The rules for holes, drills and end mills are the flat part's, a side at a time.
- The length comes from the part. Features on the ends are reported, not imported.

### GPRO to Onshape

- The tube's section and one extrude, then one sketch and one cut for each side with
  cuts: `plans/onshape-json/make_tubes.py` does this by hand, through both walls.
- A `same` side is sent as its own mirrored sketch.
- The guard that refuses tubes goes; guards for tubes take its place (length set, every
  side answered, nothing off a face).

## Tasks

- [x] Schema, migration and ops: `tube_sides`, `tube_side`; remove the void skip, axis
      and orientation
- [x] Mirroring (`OperationService.mirror`)
- [x] Checks: off the side or the end, over a side wall, a side not decided
- [x] Part screen: four sections, four-strip drawing
- [x] Download: a folder for each job, named for its side, in side order
- [ ] Download: the roll and Z reminder (see open questions)
- [x] Cut the tube at X (`cut_off_tube`, the Cut Off button)
- [x] Onshape import of a tube
- [x] Onshape upload of a tube
- [x] Import asks whether to cut the tube to length
- [x] Made a tube over MCP, uploaded it, and read it back
- [x] Docs: `README-DATA.md`, `README-GCODE.md`, `README-PARTS.md`, `README-UI.md`
- [x] Lie along Y or X (28 December 2026)
- [ ] Cut a tube from it in scrap, along Y: check the way it is rolled, and that side 1's holes
      are not mirrored

### Onshape, both ways (23 December 2026)

- **A tube made over MCP** ("Intake Pivot Arm": a bearing bore, a hexagon, two slots and
  a rivet grid on side 1, side 3 the same, a bolt row on side 2, two holes and a shallow
  pocket on side 4, cut off at 18") **went to Onshape in 15 calls** and read back the
  same on all four sides: 64 shapes, each the right size, place and depth.
- **How a tube is laid out in Onshape:** along X from the Right plane, with its middle on
  the Top and Front planes. A cut from either plane to half the tube's size goes through
  one wall and stops in the hollow, so no extra planes are needed. Side 1 is the top;
  2 faces -Y, 3 -Z, 4 +Y.
- **A pocket** starts at the outside by giving the cut a start offset (`startOffset`,
  `startOffsetBound` `BLIND`, `startOffsetDistance`, `startOffsetOppositeDirection` the
  same as the cut's own direction). Worked first time.
- **The end of the tube.** In the shop the stock has one cut end, on the stop, and is
  longer than the part. So:
  - *Onshape to GPRO:* the import page has "Cut it to length", ticked to start with. It
    adds a Cut Off at the part's length, with the end mill already in use or else the
    biggest that has settings. Untick it for stock that is already the right length.
  - *GPRO to Onshape:* a cut straight across all four sides is where the tube ends, and
    one with the kept piece beyond it is where it starts. With none, the tube is its
    length. A cut across fewer than four sides is refused as a path that isn't closed.
    The tool's width is not taken off.
- **A pocket's floor was taken for the hollow's wall,** so the uploaded tube was not seen
  as a tube when read back. Fixed: the hollow's sides are the biggest face in each half.

### What was found building it

- **The import reads the three chassis tubes right** from their saved geometry: side 1 a
  43 x 3 grid (32 x 3 on the short one), side 2 a row, sides 3 and 4 the same as their
  opposites. None of the 28 flat parts saved is taken for a tube.
- **A tube is recognised by its shape,** at any angle: four flat outside faces round a
  hollow that runs most of its length, with walls the same all round
  (`tube_shape` in `src/onshape_geometry.py`). Then it has to match a tube material's
  section and wall.
- **A side with jobs always has its own cuts.** Only `none` and `same` are stored, for
  sides without jobs, so the two can't disagree.
- **A straight cut has the tool to one side of the way it travels,** not inside or
  outside. `exterior` is to its right. Mirroring swaps the two for such a path, so the
  tool stays on the same piece.
- **A path may put the tool one tool width past the tube's length,** so a cut-off at the
  very end is allowed.
- **Neither shop drill has settings for the tube** in the dev data (0.156", 0.201"), so
  an imported chassis tube won't generate until they are added.

## Open questions

- **Where the reminder goes.** G-code files can't have comments. In the folder name, a
  text file in the ZIP, or only on screen?
- **A tube that isn't in the materials list** (1 x 1, 2 x 2): import says so and offers
  to add it?
- **Square tube.** Any side could be side 1. Does that matter to anyone?

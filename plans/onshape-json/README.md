# Making Onshape Parts

**Status:** All three ways work, 23 December 2026. A flat GPRO part goes to Onshape from a
button on the part screen, and GPRO remembers the link. Merged to main; not deployed

Getting shapes **into** Onshape. The other direction, Onshape to G-code, is
[onshape-import.md](../onshape-import.md).

## Which way to use

| Way | Best for | API calls |
|---|---|---|
| **A. JSON through the API** | Exact or repeated geometry: many holes, tubes, brackets | 1 a feature |
| **B. By hand in Chrome** | Looking, measuring, naming, folders, drawings, checking fit | 0 |
| **C. From a GPRO part** | Flat plates that also have to be cut | 3 for a plate with holes, 2 more for each depth of pocket |

**For a flat plate, start in GPRO** (or send JSON): see "The comparison" below. They mix
well. The chassis below used A for the holes and B for nearly everything else.

## The comparison

The same plate made twice by Claude on 23 December 2026: 6 x 4 x 1/4 in, rounded
corners, nine 0.201 holes, a bore with a step round it, a hexagon and a slot. Read back
from Onshape, the two are identical: 13 shapes, same sizes, places and depths. Figures
are from the session's own log.

| | GPRO, then upload | By hand in Chrome |
|---|---|---|
| Time | **13 seconds** | 7 min 55 s |
| Tokens written | **1,005** | 27,773 |
| New tokens read | **352** | 88,866 |
| Turns | **1** | 30 |
| API calls | 6 | **0** |
| Also gives | The CNC jobs | A sketch with every dimension |

What the figures leave out:

- **Chrome could do better.** It was the first plate drawn that way, and roughly a third to
  a half of it went on mistakes: a document in millimetres, letters taken as shortcuts,
  finding the right zoom. Even at half the cost it is far behind.
- **GPRO had help.** The exporter took a morning to build, and Claude already knew GPRO's
  format. An AI meeting it fresh first reads the tool descriptions, an estimated 29,000 tokens,
  once a session.
- **One plate, one try each.** More holes widen the gap: a row or grid is one line in
  GPRO, however many it has.
- **6 calls a plate** is about 400 plates from a 2,500-call year.

**When Chrome is still the way:** anything not flat, drawings, assemblies, measuring,
small changes to a part already in Onshape, or when a person will go on editing the
sketch by its dimensions.

## What we built

- **Test plate:** a 6 x 4 x 1/4 in plate with rounded corners, holes, a bore and a
  hexagon. Read back through GPRO's Onshape import, every size and position matched.
- **2027 test chassis:** two 21.5 in and two 16 in tubes (300 holes in one of each, all
  through both walls), a dimensioned drawing of each, and an assembly with four WCP X2St swerve
  modules. It keeps the 2026 robot's 30 x 24.5 in frame so its bumpers can be reused.
  Not cut or built.

How the chassis went, as a pattern to follow:

1. **Measure the old robot in Chrome.** Click an edge and Onshape shows its length at
   the bottom right. Nothing is changed.
2. **Read the maker's drawing.** WCP's 4.500 in dimension runs to the centre of the
   first bolt hole, not to the end of the tube. Reading it wrong would have made every
   tube 1/2 in short.
3. **Make the folder, document and tabs in Chrome.**
4. **Send the tubes as JSON:** 6 calls each.
5. **Name parts and make drawings in Chrome.**
6. **Place everything in an assembly with one API call,** the modules linked from WCP's
   public document.
7. **Run Check interference in Chrome.** It found the Kraken X60 just touching the short
   tubes, by about 0.002 in, which nobody would have seen.

That is 12 calls for the tubes and 3 for the assembly.

## Setting up

The key in `.env` (`ONSHAPE_ACCESS_KEY`, `ONSHAPE_SECRET_KEY`) **can write**, not only
read. GPRO uses the same one, so make a read-only key before GPRO's Onshape import is
deployed. **This repository is public: never commit a key or a link to one of our
documents.**

Put test shapes in FPro's **Claude Test** folder, not in anyone's personal documents.

## A. JSON through the API

Onshape has no "upload JSON" menu item. The JSON is the body of an API request, one a
feature, and the result is an ordinary sketch and extrude in the feature list.

| File | What |
|---|---|
| `onshape_export/features.py` | Lines, arcs, circles, polygons, sketches and extrudes, in inches |
| `make_plate.py`, `make_tubes.py` | The shapes above. Copy one to start a new shape |
| `make_chassis.py` | Places the tubes and modules in an assembly |
| `send.py` | Sends any of their files, using `onshape_export/sender.py` |

```bash
cd plans/onshape-json
python make_tubes.py
python send.py long_tube.json --to "<Part Studio URL>"
```

- Make an empty tab for each part in Chrome and copy its URL for `--to`.
- Each send **adds** features. Sending twice makes the part twice, so delete the first
  ones before sending again.
- Sending stops at the first feature that is not `OK`. That feature stays in the tab.
- `--check` compares the volume of everything in the tab, so it needs the tab to itself.

### The format

A part is a list of features in order. `name`, `features`, `expected_volume_in3` and
`{{Feature name}}` are ours, for `send.py`; the rest is Onshape's.

- **A sketch** (`BTMSketch-151`) is a plane and `entities`. Plane ids: `JDC` Top, `JCC`
  Front, `JEC` Right.
- **Sketch geometry is in metres**, angles in radians. An extrude's `depth` is text with
  a unit, such as `"0.25 in"`.
- **An outline** is separate lines and arcs whose ends meet exactly. Arcs run
  counterclockwise.
- **An extrude** (`BTMFeature-134`) names its sketch by the id Onshape gave it, so the
  file says `{{Plate sketch}}` and `send.py` fills it in.
- **Holes come free:** with `filterInnerLoops` on, shapes inside the outline are left as
  holes. A plate and its through holes are one sketch and one extrude.
- **To cut,** use `operationType` `REMOVE` with `defaultScope` true, and
  `filterInnerLoops` off.
- **Which way an extrude goes:** Top +Z, Front **-Y**, Right +X. `oppositeDirection`
  turns it round.
- **A tube** is a section on the Right plane, then holes sketched on Top and Front. Put
  it at Y -1 to 0 so the Front plane's extrude goes through it.
- **For any other feature, don't guess.** Make it by hand, read it back with
  `GET /partstudios/d/{did}/w/{wid}/e/{eid}/features` (one call), and copy its shape.

### Placing parts in an assembly

`POST /assemblies/d/{did}/w/{wid}/e/{eid}/transformedinstances` places any number of
parts, each at an exact position, in **one call**.

- The position is a 4 x 4 matrix by rows, in metres.
- A part from another document needs a **version** id, and that document must have one.
- A part with options takes a `configuration` string. Two calls find what goes in it:
  `/documents/d/{did}/versions`, then `/elements/d/{did}/v/{vid}/e/{eid}/configuration`.
- Makers such as WCP link their public Onshape model from the product page, so there is
  no STEP file to download.
- Placed parts are loose. **Group fails** when a module has its own moving joints; use
  right-click, **Fix**, on each loose part.

## B. By hand in Chrome

No API calls at all, but slow: the two drawings took far longer than the parts. Use it
for what a person would do by clicking.

**Works well:** folders, documents, tabs and names; measuring; Create Drawing with
suggested views; Check interference (tick **Show top level only** to leave out clashes
inside bought modules).

**Doesn't:** placing many exact holes, or anything drawn freehand.

What an AI needs to know to drive it:

- **Shortcuts:** `shift+1` front, `shift+4` right, `shift+5` top, `shift+6` bottom,
  `shift+7` isometric, `f` fit. Click empty space first. In a drawing, `shift+d` is the
  diameter tool.
- **Clearing a selection:** click empty space. Escape doesn't always do it.
- **Drawing dimensions:** move the pointer **onto** the edge and wait a second before
  clicking. Pick outside corners for overall sizes. Near a hole the pointer snaps to its
  centre, so zoom in, pick the centre, then the edge. Use the diameter tool for sizes.
- **Drawing notes:** text typed all at once is lost. Send **under 20 characters at a
  time** with a pause, use `shift+Return` for a new line, and finish with the green tick.
- **View scale:** right-click a view, View properties, and type it (`1:2`). The other
  views follow.
- **Check the units first.** A document may be in millimetres; "6" is then 6 mm. Type the
  unit every time: `6 in`.
- **Only type into an open box.** With none open, letters are shortcuts: "in" turns the
  view round. Onshape opens a size box by itself for the first shape of a sketch only.
  After that use `d`, click the shape, click a place, wait 2 seconds, type.
- **Sketching that works:** draw everything roughly, make like holes equal (`e`), then
  dimension. Hide the default planes (`p`) so that `f` fits the part.
- **Read the screen after each step.** One missed click puts every later one out.

## C. From a GPRO part

Design the plate in GPRO as if for the CNC, by hand or through its MCP. Its jobs already
hold the holes, rows, grids, bores, hexagons and outline, and its material the
thickness, so `onshape_export/` turns them into the JSON above.

```bash
python -m onshape_export part.json                        # check only, sends nothing
python -m onshape_export part.json --to "<document URL>"  # into a new tab
```

The file is what three ops return: `{"part": get_part, "material": get_material,
"tools": list_tools}`.

**Tried 23 December 2026:** an 8 x 4 plate made through MCP, with drilled grids and rows,
two drill sizes, a bore with a step round it, hexagons, a slot, and rounded and angled
corners. It took 5 calls and 4 seconds, and every loop read back the same size, in the
same place and at the same depth.

### How a part is read

- **The outline** is the one closed cut that goes all the way through with the tool on
  the outside. Every other cut is a hole, or a pocket if it stops part-way.
- **Shapes are sent as designed.** Tool size, lead-ins and passes play no part, so a
  corner the tool leaves rounded is sharp in Onshape.
- **The plate's bottom left corner is at 0,0,** wherever it was in GPRO, and its top face
  is on the Top plane.
- **A mark** is a cut on the line that stops part-way, open or closed, such as an etched "BL".
  Each edge of its line is sent as a pocket: the slot with round ends that the tool leaves.
  They overlap where the edges meet, so a letter takes two or three sketches. Onshape's own
  thin extrude would take one, but it offsets the whole line at once, and by its source a line
  that meets itself or doubles back, as a B does, is likely to fail there (not tried). A line
  that goes all the way through is still blocked.
- **Cuts that overlap** go in separate sketches, because in one they would leave pieces
  standing.

### Guards

`onshape_export/guards.py` is the list of what a part must pass, and it is meant to grow:
write a function, mark it `@guard`, and test it. All of them run each time, so everything
there is to fix is shown at once. They are **about Onshape only** and never stop anyone
getting G-code. Problems have the same fields as GPRO's validation issues.

They block: no material or thickness, no outline or several (flat parts), an outside cut that
stops part-way, no drill chosen, an open or self-crossing path, a cut on the line, an arc
or corner that can't be drawn, and a cut that touches or is outside the outline. Cuts that
overlap are only a warning.

A mark with no tool is blocked too, since its width isn't known.

On the first try they caught a hole placed exactly on the plate's edge, which GPRO's own
validation had passed.

### The link

Table `onshape_link`, one row a part at most. It holds the document, workspace, tab and
part ids, Onshape's state and the GPRO part's version at the upload, who and when. It is
kept off the part's own table, so nothing about parts depends on Onshape.

| Op | What |
|---|---|
| `check_onshape_upload` | Everything in the way, and the link if there is one. No calls |
| `get_onshape_link` | The link, if there is one. No calls |
| `upload_part_to_onshape` | Uploads into a new tab, of a document in the library or a new one, and saves the link. 6 calls for a plate with one pocket depth |
| `check_onshape_update` | What sending a linked part again would change. No calls |
| `update_onshape_part` | Sends the changes into the same tab: [sync.md](sync.md) |
| `unlink_onshape_part` | Forgets the link. Changes nothing in Onshape |

Uploading and updating are offered over MCP, with a person's yes each time: [sync.md](sync.md). Unlinking isn't.

- **No duplicates.** A linked part is refused before any call. The link is taken *before*
  Onshape is asked for anything, so a double click is refused too.
- **A failed upload** leaves no link, and the message names the unfinished tab to delete.
  If GPRO itself is stopped half-way, the link stays, marked unfinished, until someone
  unlinks the part.
- **Copying** a part doesn't copy its link. **Deleting** one forgets it and leaves
  Onshape alone.

Tried for real on 23 December 2026, from the button too: linked on the first upload,
refused on the second.

An **imported** part is linked too, to the part it came from, so it doesn't offer to
upload itself again. The Onshape Library uses the links the other way: a document
lists the GPRO parts linked to it, even before its parts are loaded, and a part that is
already in GPRO says so before it is imported again. Parts imported before this have no link.

### The button

**Onshape,** on the part screen after Download (`templates/part/_onshape.html`,
`_onshape_modal.html`, `static/js/part-onshape.js`).

- **Not linked:** opens a window with what to fix, or else a picker of FPro's documents.
  Anything in the way shows only there: the part may be fine to cut.
- **New document here,** at the top of each folder's list, makes a document for the part
  in that folder: FPro's, not public, one call more. It is added to GPRO's saved copy, so
  it is listed at once. Onshape also puts an empty Part Studio and Assembly in it. If the
  upload fails, the message says to delete the document.
- **Linked:** a menu with who and when, Open in Onshape, and Unlink.
- **An upload that didn't finish:** says what to do about it.
- It uploads the saved part, so it asks to save first.
- **The picker reads GPRO's saved copy** of the folders, which only ever holds FPro's own
  documents and respects hidden folders. The op takes an id from that copy, not a link, so
  nothing can go into a personal document. A document made in Onshape since the last
  copy needs a mentor to refresh the folders.

### The wall

The exporter is kept apart so that it can't disturb the rest of GPRO.
`tests/onshape_export/test_wall.py` enforces it:

- It may use GPRO's code. Nothing in `src/` or `web/` may import it, except one doorway,
  `web/services/onshape_export_service.py`, and that only when an upload is asked for, so
  a fault in the exporter can't stop GPRO from starting.
- It is handed plain data and never touches the database.
- Only `sender.py` talks to Onshape.

It does use GPRO's own code for rows, grids, arcs and rounded corners, on purpose, so the
Onshape part and the G-code can't disagree.

### Next

- [x] Name the Onshape part after the GPRO part.
- [ ] Set the part's material in Onshape.
- [x] Tubes: a side at a time, the tube ending where it is cut off. See [tubes.md](../tubes.md).

A part that is changed afterwards is sent again into the same tab: [sync.md](sync.md).

Placing it in an assembly is left to the person: GPRO doesn't know where it belongs.

## Keeping API calls down

The yearly allowance is in [onshape-import.md](../onshape-import.md). `send.py` logs each
call in `output/onshape/calls.log`; uploads from GPRO are on its Onshape Usage page. A made shape is cheap; the calls add
up when something is sent again and again to see if it works, so check loops and volume
locally first, and look at the result in Chrome.

## Tasks

- [x] Send a hand-made plate and confirm it renders
- [x] Repeat it from a local machine, and read it back through GPRO
- [x] Rectangular tube, with holes in its faces
- [x] Drawings, and an assembly with parts from another document
- [x] A GPRO part made through MCP, turned into JSON and sent
- [x] Partial-depth pocket
- [x] Change a sent part in place, and see whether an assembly mate survives

## Open questions

- The sketches have no dimensions or constraints: exact, but their lines can be dragged
  in Onshape. Do we need to add them?
- Can several features go in one request?

## References

- [Onshape: features](https://onshape-public.github.io/docs/api-adv/featureaccess/)
- [Onshape: Part Studios](https://onshape-public.github.io/docs/api-adv/partstudios/)
- [WCP: X2St](https://wcproducts.com/products/swerve-x2st) and its
  [layout drawing](https://docs.wcproducts.com/welcome/gearboxes/wcp-swerve-x2s/overview-and-features/general-specs)

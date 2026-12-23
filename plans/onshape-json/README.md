# Making Onshape Parts

**Status:** JSON through the API and by hand in Chrome both work, 23 December 2026 ·
Next: try starting from a GPRO part

Getting shapes **into** Onshape. The other direction, Onshape to G-code, is
[onshape-import.md](../onshape-import.md).

## Which way to use

| Way | Best for | API calls |
|---|---|---|
| **A. JSON through the API** | Exact or repeated geometry: many holes, tubes, brackets | 1 a feature |
| **B. By hand in Chrome** | Looking, measuring, naming, folders, drawings, checking fit | 0 |
| **C. From a GPRO part** | **Not tried.** Perhaps flat plates that also have to be cut | 1 a feature, probably |

A and B mix well. The chassis below used A for the holes and B for nearly everything else.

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
| `shapes.py` | Lines, arcs, circles, polygons, sketches and extrudes, in inches |
| `make_plate.py`, `make_tubes.py` | The shapes above. Copy one to start a new shape |
| `make_chassis.py` | Places the tubes and modules in an assembly |
| `send.py` | Sends any of their files, and logs each call with GPRO's |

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
- **Read the screen after each step.** One missed click puts every later one out.

## C. From a GPRO part (idea, not tried)

Make the shape in GPRO through its MCP, turn the part's data into the JSON above, and
send it. It might be quicker for plates that will be cut anyway, because GPRO's
operations already describe holes, rows, grids, bores, hexagons and rounded outlines.

Already there to build on: `OperationService.to_engine` and `expand_all_operations`
flatten a job's operations into plain points, circles and arcs, with rounded corners
worked out. To settle: how to tell the outline from the cutouts, how to show a cut that
stops part-way, and what to do with open paths.

## Keeping API calls down

The yearly allowance is in [onshape-import.md](../onshape-import.md). `send.py` logs each
call in `output/onshape/calls.log` with GPRO's own. A made shape is cheap; the calls add
up when something is sent again and again to see if it works, so check loops and volume
locally first, and look at the result in Chrome.

## Tasks

- [x] Send a hand-made plate and confirm it renders
- [x] Repeat it from a local machine, and read it back through GPRO
- [x] Rectangular tube, with holes in its faces
- [x] Drawings, and an assembly with parts from another document
- [ ] A GPRO part made through MCP, turned into JSON and sent
- [ ] Partial-depth pocket
- [ ] Change a sent part in place, and see whether an assembly mate survives

## Open questions

- The sketches have no dimensions or constraints: exact, but their lines can be dragged
  in Onshape. Do we need to add them?
- Can several features go in one request?

## References

- [Onshape: features](https://onshape-public.github.io/docs/api-adv/featureaccess/)
- [Onshape: Part Studios](https://onshape-public.github.io/docs/api-adv/partstudios/)
- [WCP: X2St](https://wcproducts.com/products/swerve-x2st) and its
  [layout drawing](https://docs.wcproducts.com/welcome/gearboxes/wcp-swerve-x2s/overview-and-features/general-specs)

# Parts and Jobs Usage Guide

This guide explains how parts and jobs are organised in GPRO and what each screen does.

## Overview

- A **part** is one piece of stock: a plate, a length of tube. It has a name, a
  material, a project and a category.
- A part has **jobs**. A job is one setup on the machine: one tool, one G-code program.
  A plate with drilled holes and a milled outline is one part with two jobs.
- A job has **operations**: groups of holes, circles, hexagons or paths.
- Parts are filed as in Onshape: a **season** has **projects** (a robot, or things made together,
  such as Shop), and a project has a folder for each **category** (a robot subsystem such as
  Shooter or Drivetrain).

## Job Types

| Type | Tool | Operations |
|------|------|------------|
| **Drill** | A drill bit | Drilled holes: single points, rows and grids |
| **Cut** | An end mill | Circles, hexagons and paths (lines and arcs) |

A job has one tool. Anything that needs a different tool is another job. A job's type
can't be changed once it is created.

Jobs run in the order they are listed on the part. Inside a cut job, all circles run
first, then hexagons, then paths.

## The Parts Page

The home page has every part, in two tabs. Purple is GPRO, green is Onshape.

**Search** looks in both at once, and in every season, and says where each part is filed. A part
that is in both is listed once, under GPRO.

### In GPRO

The projects of one season. Open one to see its parts, in a folder for each category. A wrench
marks a part to cut on the CNC, and a printer one to 3D print.

- **Season selector**: switches season. Your choice is remembered. It starts on the
  current season.
- **New Project**: a robot, or a set of things made together. Use the same name as its Onshape
  document: then GPRO offers that project for parts you import from there.
- **Select**, in a project: tick parts, then **Move** them to another project or category.
- **The ... menu**, in a project: rename it, move it and all its parts to another season, check its
  prints for changes in Onshape, edit its description and links, or delete it once it is empty.
- **Open**: goes to the part's page.
- **Download**: the G-code for every job of the part, as one ZIP.
- **New Part**: name, project, category, material. For the category, pick one from the list or
  type a new name to create it.
- The **Onshape logo** by a part's name opens it in Onshape. **Out of date** beside it: the part has been
  changed in GPRO since it was sent.
- **Deleted parts**, at the bottom: parts anyone deleted, Claude included, each with a button to restore it.

### A Project's Page

**Edit Description and Links**, in the ... menu, puts a few sentences and links at the top: build guides, calculators,
stores. Share Google Drive documents with the students, or the link only leads to "Request access".

**Documents** holds the project's finished files: PDFs of drawings, plans, instructions, CAD. fpro.team keeps them, and they
are at https://fpro.team/documents too.

- **Add a Document**, up to 30 MB. GPRO asks first about one over 10 MB, as it is slow to open on a phone.
- **Changed a drawing?** Use **Add a Newer Version**, in the document's ... menu, instead of adding another. Its link then
  opens the new one, and the older ones are kept: open **older** under its name to see one or go back to it.
- **Remove** takes one off the page. **Removed documents** puts it back.
- **Nothing private.** Everyone who can sign in to fpro.team can open, change and remove them, parents too.
- Something people are still writing stays in Google Drive, as a link.

### The Build List

**Start Counting Parts** makes a project's page the list of everything it needs, in the same folders: parts to cut, to 3D
print and to buy. Each line says how many are **in the bin**, of how many are needed. Press the numbers to change how
many are needed, and to see who did what.

**The one rule: it counts when it is in the bin.** Not when it is made, delivered or seen on a shelf. Each folder has
a bin with its name on it. That way two mechanisms can't count on the same gear, and GPRO needs no list of what the lab
has. Something big or shared, such as tube or a roll of tape, counts once it is set aside for the project.

- **Something to Buy** adds an item: the link to the exact product page, its store, and what to know before ordering.
  Whoever orders it is often not who asked. The link fills in the store. Name a store once and GPRO remembers it.
- **Folders fold.** Your choice is remembered on that computer or phone. Each says how many of its lines are done.
- **Check the lab** comes first, unless you say we don't have it. It is a checklist to walk round the lab with: put what
  you find in the bins, say how many, tick it if there are none, and save them together. If someone else checked one a
  moment before, theirs stands and GPRO says so.
- **To buy** is a list for each store. Anyone can order from any of them:
  1. **Start this order** puts what is on that list now in your name, so nobody else buys it too.
  2. Open each product page and fill the store's own cart. **×** takes something off, and **Cancel** everything.
  3. **I placed it**: the order number, and how many of each. What you didn't order goes back to To buy.
- **Take over** makes someone else's order yours, if they are away.
- **On order**: when **A box came**, say how many of each went in its bin. What didn't come stays on order. **Not
  coming** is for what was canceled or sold out: it goes back to To buy. **Edit** puts a wrong order number, store or
  amount right.
  The steps for students, and for their Claude, are in `guides/project-list.md` and
  `guides/project-list-for-claude.md`: change them together.
- **3D prints** sent from GPRO ask how many are good when they are done. Everything else that is made, **Put in the bin**.
- **Count This Bin**, at the end of a folder, is the same kind of list, and corrects its numbers. Do it before a build: people take things and forget to say.
- **Made a mistake?** Press a line's numbers. **How many are in the bin?** takes the right number, and **Undo** in its
  history takes back what was done: a lab check is to be checked again, what came is on order again, a print is asked
  about again. Anyone can undo anyone's, and the history says who did.
- **Not sure which line it was?** **Recent Changes and Undo**, in the ... menu, lists the last things done in the project.
- Once a bin has been counted, what was done to it before can't be undone, as the count is right whatever came first. Undo
  the count, or put in the right number.
- **From before the last change**: the part was changed after those were made. If they are still fine, press the numbers and
  say so. If not, take them out and count the bin.
- **Print List** is everything on paper: a box to tick (ticked already for what is in the bin), how many, how each stands, and room to write a count. It can also
  be only what isn't in a bin, to check in the lab, or to make.
- **On a phone** press a line for all about it and what to do next. Links and documents are behind buttons at the top, and
  **New Part** is in the ... menu.
- A folder says **Ready to build** when everything in it is in the bin.
- Not needed any more: set how many are needed to 0. Its orders stay in view, to return.

### In Onshape

The team's Onshape folders, from a copy GPRO keeps.

- A document with several parts is a card: click it to see them. Parts that look bought
  (WCP, REV, AndyMark) are hidden at the bottom of the card.
- **A part's name** or **Import**: shows its size, its flat faces, and the holes in them with the
  drill in GPRO that suits. If GPRO can import it, this is where you do. If not, it says why.
- **A rectangular tube** is read a side at a time: the page says what each of the four
  sides will be (its own cuts, no cuts, or the same as the opposite side), and offers only
  tube materials of its size. The part comes in with its length and every side answered.
  **Cut it to length** adds a cut across the far end, for stock that is longer than the
  part; untick it if the stock is already the right length.
  Cuts on the ends of a tube are not read.
- **Onshape's logo** on a button opens that part, document or folder in Onshape.
- **Open** and the GPRO logo: the part is in GPRO already.
- **Get Pictures**: pictures of a document's parts. Each uses one of the team's Onshape calls, so
  they come only when someone asks, and not for bought parts.
- **The line at the top** says how many Onshape calls the team has left this year, and how many are
  yours today. Loading parts, opening a part for the first time, getting pictures and uploading use
  them. If you run out, ask a mentor or wait until tomorrow.
- **Load Parts**: a document GPRO hasn't looked inside yet. Its parts can't be found by
  searching until someone loads it.
- **Tabs in a folder in Onshape** are under one row that opens, with the folder's name. Sort tabs into folders in
  Onshape, then press **Refresh This Document**. A document copied before GPRO kept folders shows none until then.
- **Refresh This Document**, at the top of an open document, copies its tabs, folders and parts again: 2 calls.
  **Refresh Document List**, at the top of the page, copies only the list of folders and documents.
- **Add by Link**, beside it, is for a document made since that list was copied: paste its address from Onshape.
  It adds that document and its parts, for 3 or 4 calls, where the whole list takes 11 or more. Anyone can use it,
  for documents FPro owns.
- **Refresh This Document**, **Refresh Document List**, and hiding a folder from students, are for mentors.

## 3D Printing

1. In **In Onshape**, open the part. Under **3D print it**, check the project and category
   and press **Download to GPRO**.
2. Choose the filament, the strength and how many. The first of each is the usual choice.
3. **Get it ready** says how long it prints and how much filament it takes.
4. **Send to 3D Printer** (beta): choose the printer and the filament in it, tick that you looked at the bed,
   and press **Print it now**. The window shows the part, how far along it is, and what is wrong if it stops.
   **Print another** sends it to a second printer.

   Close the window whenever you like. **3D Printer**, at the top of every page, says how your print is going;
   press it to see every printer. A message pops up when yours is done or needs help.

   This needs one lab Mac awake, any of those set up in Settings. If GPRO can't reach the printer, the window
   says how to get it back.

**Download print file** gets the file alone. Mentors add printers under **Settings > 3D Printers**.

**A file someone sent:** press **3D Print a File** on the Parts page and choose the STL or STEP file. Check its size,
name and project, and press **Upload to GPRO**. Then go on from step 2. It uses no Onshape calls, and it stays in
GPRO to print again. If a corrected file comes, open the part and press **Replace the file**. Claude can upload one too.
**Original File** downloads it as it was sent, such as to import it in Onshape. fpro.team keeps it, and everyone who can sign in
there can open it.

**Several parts of one tab:** open the tab in **In Onshape** and press **3D Print Several**. Tick the parts
and check their names. All of them together use about 2 Onshape calls, the same as one part. Parts already
in GPRO this season get their latest shape and keep their name and page, so this is also the cheap way to
update several after a change.

Supports are added where the part needs them. **Turn it the best way up** lets GPRO choose which side
goes on the bed. **Get the latest** fetches the part again after it changes in Onshape.
Printed parts are in the same folders as the CNC parts in **In GPRO**.

The steps for students, and for their Claude, are in `guides/printing-parts.md`: change both together.

## The Part Screen

One screen for the whole part. On the left, its jobs in run order; open a job to see
its operations, and an operation to see its points. On the right, one drawing of every
job, each in its own colour, with the origin marked in red.

**Nothing is saved until you press Save.** While there are unsaved changes a box at the
bottom left offers **Save** and **Discard**. The drawing and the checks under it always
show what is on screen, saved or not. Anything that works from the saved part (a
download, adding, copying, moving or deleting a job, editing the part) offers to save
first.

**Part actions** (top right)

- **Edit**: change the name, project, category or material. For tube stock, set the length of
  the piece.
- **Download**: every job, one ZIP (see "Downloading G-Code").
- **Duplicate** (in the "..." menu): copies the part and all of its jobs. **Duplicate
  into Another Project** copies it into any project, such as one of this season's.
- **Delete**: deletes the part and all of its jobs. It can be restored from **Deleted parts** on the
  Parts page. Nothing in Onshape is deleted.
- **Onshape**: sends the part there. Once it is there, the button is red when the part has been changed since,
  and its menu says what changed. **Update in Onshape** shows what will change and the calls it uses, then
  changes the same part there, so assemblies in that document follow. If someone has changed the part in
  Onshape, it asks before undoing that.
- **+ Drill Job** / **+ Cut Job**: add an empty job with a name and a tool.

**A job**

- Its row shows the run-order number in the job's colour, its name, type, tool and how
  much is in it, and whether it is ready: a green tick, an amber warning or a red
  error. Hover the icon to read why.
- Open it to change its **name** and **tool**, and to add operations: **+ Holes** on a
  drill job; **+ Circles**, **+ Hexagons** and **+ Path** on a cut job.
- The "..." menu: **Run earlier** / **Run later**, **Download this job**,
  **Duplicate**, **Move to part...** (to another part in the same season: use it to
  bring together jobs cut from the same piece of stock; the job then uses that part's
  material) and **Delete**.

**An operation**

- Type its name straight into the row ("Mounting holes").
- Open it to edit its points. Each point is a row: type X and Y, and the drawing
  follows. **Enter** moves down the column, and on the last row adds a row like it. A
  new row starts as a copy of the one above.
- **+ Hole / + Place**, **+ Row** and **+ Grid** add points; a path has **+ Point**,
  **+ Arc**, **Close the path** and **Round every corner**.
- A cut's size and **Tool runs** (inside, outside or on the line) are above its
  points. The **gear** holds what is rarely changed: depth, hold time, lead-in and,
  for a path, repeat. The gear is filled in when any of them is set.
- The **x** on the row deletes the operation; the small x on a point deletes the point.

**Changing the order**

- Drag a row by the grip at its left: jobs, operations, or points.
- A point can be dragged into another operation of the same type, and an operation into
  another job of the same type. Open the one you are dragging into first.
- From the keyboard, **Alt+Up** and **Alt+Down** move the row the cursor is in.
- Inside a cut job circles always run first, then hexagons, then paths, so an operation
  can't be moved past one of another type.

**Seeing what is what**

- The **eye** on a job or operation hides it in the drawing.
- Point at a row and its shapes are picked out in the drawing, with the rest dimmed.
  Point at a shape and its row is marked; click the shape to open its row.
- Scroll to zoom, drag to pan, **Fit** to see the whole part again.
- **Coords** labels positions as designed, or where the tool actually runs. **Cut
  order numbers** can be switched off; they also hide when zoomed too far out to read.
- Which rows are open and what is hidden is remembered for each part in your browser.

## Operations

An operation is a type, settings shared by all of its points, and a list of points.

### Drill

Points are holes:

- **Single**: one hole at X, Y.
- **Row**: a start point, a direction (X+, X-, Y+ or Y-), a spacing and a count.
- **Grid**: a start point, X and Y spacing, and X and Y counts. A 3 x 2 grid makes 6
  holes.

### Circle

- **Diameter**: finished size.
- **Points**: the centres. Single points or rows.

### Hexagon

- **Flat-to-flat**: distance between parallel sides.
- **Points**: the centres. Single points or rows.
- Hexagons are **point-up**: vertices at top and bottom, flats on the sides.

### Line

One path. The first point is where it starts; each point after it is reached by a
straight move or an arc. To close the path, end on the start point.

- **Round** rounds a corner. Type the corner as if it were sharp (the X and Y where
  the two lines would meet) and type the radius in **round** beside it: GPRO works out where
  the arc starts and ends and where its centre is, and the drawing shows it. Leave it
  empty for a sharp corner.
  - It works where two straight lines meet. To round the corner where a closed path
    closes, set it on the last point.
  - **Round every corner** (below the points) gives every corner one radius; `0` makes
    them all sharp again. A rounded rectangle is its four sharp corners, **Close the
    path**, and one radius typed there.
  - Validation says so if a radius is too big for the lines beside its corner, and the
    corner is drawn sharp until it fits.
- **Arc** points are for curves that aren't rounded corners. An arc has the point it
  ends on, a **radius**, and the way it goes round (**clockwise** or
  **counter-clockwise**); GPRO works out its centre, and the drawing shows the arc.
  - The radius must be at least half the distance between the arc's two ends (that
    is a half circle). Validation gives the smallest that will do, and the arc is
    drawn as a straight line until the radius is big enough.
  - Changing **Line to** into **Arc to** starts with that half circle.
  - **Long way** takes the arc that is more than half a circle.
  - An arc saved before this by its centre is shown by its radius. Two kinds still
    show a centre: one whose centre isn't the same distance from both ends, and a
    half circle with no direction set.
- **Pattern**: repeats the whole path at an even spacing.

### Tool Compensation

Circles, hexagons and lines each have a compensation setting:

| Option | Description | Use When |
|--------|-------------|----------|
| **None** | Tool centre follows the exact path | The path already accounts for tool radius |
| **Interior** | Tool offsets inward | Cutting holes, pockets and windows |
| **Exterior** | Tool offsets outward | Cutting out a shape that you keep |

Example: to cut out a 1" square with a 1/4" end mill, draw a 1" x 1" path and choose
**Exterior**. The finished piece is exactly 1" x 1".

The tool can't cut an inside corner tighter than its own radius:

- A **rounded corner** whose radius is no bigger than the tool's, with the tool on its
  inside, is cut as tight as the tool allows: the tool turns on the spot and leaves
  its own radius. The job still runs, with a warning that names the point.
- An **arc** too small for the tool to run inside it is an error.

### Depth

A cut goes through the material unless its **Depth** (behind the gear) is set. Set it
to stop part-way: a counterbore for a screw head, or a hexagon pocket that holds a nut.
The cut is made in the usual passes down to that depth, with no cut-through buffer. A
depth greater than the material's thickness is an error and the job is not generated.

A circle or hexagon removes a ring one tool wide, not everything inside it. A recess
is cleared to its middle only when it is no wider than twice the tool (plus the hole
already drilled there, if any).

### Lead-In

By default an operation enters the material the way General Settings says for its
shape. An operation can override that with its own type and approach angle. The types:

- **Trace**: the tool goes down while it traces the line of the cut itself. A circle,
  hexagon or closed path is lapped round and round; an open path is traced there and
  back. The tool never leaves the cut, so nothing beside it can be hit.
- **Ramp**: a straight ramp down from a point beside the cut to where the cut starts.
- **Plunge**: straight down where the cut starts.

For a trace, the angle chooses where on a circle or hexagon the cut starts (a traced
path always starts at its first point, so it has no angle). For a ramp, it is the side
the ramp comes in from:

| Angle | Direction | Clock Position |
|-------|-----------|----------------|
| 0° | From top | 12 o'clock |
| 90° | From right | 3 o'clock (default) |
| 180° | From bottom | 6 o'clock |
| 270° | From left | 9 o'clock |

Change the approach angle to keep clear of clamps, or to throw chips away from a
feature.

## Preview

| Element | How it is drawn |
|---------|-----------------|
| Each job | Its own colour, the same as the number on its row |
| Drill holes | Filled circles, the size of the drill |
| Circles, hexagons, paths | A solid line for the shape as designed, a dashed line for where the tool runs. A cut that stops part-way (it has a depth) is tinted |
| Lead-in of any cut | Orange: a dot where the tool comes down from and a dashed line to where the cut starts. A cut that traces its own line, and any cut that is plunged, has the dot alone, on the dashed tool path where the cut starts. This is what the G-code will do, so check that the orange line does not cross material you are keeping |
| Origin (X0 Y0) | Red dot |
| Stock | For a tube, its outline and hollow. A sheet has no size of its own, so the gray outline is the machine bed |

Numbers on the drawing show the order things are machined in within each job.

## Validation

A job must pass validation before its G-code can be downloaded. The part screen checks
every job as you edit and lists the results under the drawing. Click a problem to open
the row it is about; the row is marked in red.

| Error | Fix |
|-------|-----|
| "No material selected" | Edit the part and choose a material |
| "No drill tool selected" / "No end mill tool selected" | Open the job and choose a tool |
| "... has no speeds and feeds for ..." | A mentor adds them for that tool and material under Settings. Or choose another tool |
| "Job has no operations" | The job needs at least one point |
| "... exceeds machine bounds" | Move the point inside the machine's travel |
| "... negative coordinate" / "... extends past zero" | Move it, or allow negative coordinates in General Settings |
| Arc too small for compensation | Use a larger arc, or a smaller tool |
| "... a corner radius of ... is too big" | Use a smaller radius, or move the points beside the corner further away |
| "... the arc can't be drawn: its radius must be at least ..." | Type a radius at least that big, or move the arc's ends closer together |
| "... can't be rounded" | A corner radius works only where two straight lines meet at an angle |
| "... is an end of the path" | Close the path, or clear that point's corner radius |

Downloading a whole part is refused if any one of its jobs fails, and the message names
the job.

## Downloading G-Code

**One job** downloads as `<Part>_<Job>.zip`:

```
Base_Plate_Holes.zip
└── Base_Plate_Holes/
    ├── main.tap         # Main program
    ├── 1000.nc          # Subroutines, if the job uses any
    └── config.txt       # The settings the files were generated with
```

**A whole part** downloads as `<Part>.zip`, with one folder per job, numbered in run
order:

```
Base_Plate.zip
├── 1_Base_Plate_Holes/
│   └── ...
└── 2_Base_Plate_Profile/
    └── ...
```

### Using the G-Code

1. Extract the ZIP into the controller's G-code folder (for Mach3,
   `C:\Mach3\GCode\`), keeping the folder names exactly as they are. The main program
   calls its subroutines by full path, and the folder name is part of that path.
2. Open `main.tap` from the job's folder and run it.
3. For a whole part, run the folders in number order, changing tool between them.

A job downloaded on its own and the same job downloaded with its part are in
differently named folders (`Base_Plate_Holes` and `1_Base_Plate_Holes`), and each set
of files only works from its own folder.

## Tube Stock

A tube has **four sides**. Each is cut by itself, one wall deep, then the tube is rolled
to the next. Nothing is ever cut through the whole tube.

**On the machine**

- A tube lies along the machine's **Y** or its **X**: **Tube Lies Along**, on the part. Y
  is what a new tube gets, and suits long ones. All four sides are cut the same way.
- The tube lies against the fence with one end on the stop. **The same end stays on the
  stop** for every side.

  | | Along Y | Along X |
  |---|---|---|
  | Fence | On the left | At the front |
  | Stop | At the front | On the left |
  | X0 Y0 | The tube's front left corner | The tube's front left corner |
  | Next side: roll up the side | **away from** the fence | **against** the fence |

- Side 2 follows side 1, and so on. The part screen says all this for the way the tube lies.
- **Don't run a file with the tube lying the other way.** The folder's name says which way
  it is for.
- **Set Z again for each side.** Z0 is the top of the side that is up, and that moves when
  the tube is rolled: an inch, on a 2 x 1.
- Sides 1 and 3 are the wide ones.

**In GPRO**

- Set the **tube length** on the part, and which way it lies.
- **X is along the tube** from the stop, and **Y across the side** that is up, whichever
  way it lies. Only the G-code is turned, so for a tube along Y the machine shows other
  numbers than the drawing. Y0 is the edge shared with the next side: at the fence along
  X, away from it along Y.
- The part screen lists Side 1 to Side 4, each with its jobs. A job's **Side** is beside
  its name and tool; dragging a job to another side moves it there.
- **Every side needs an answer.** A side with a job has its own cuts. For a side with
  none, choose **No cuts** or **Same as side N** (the opposite one). Until then the side
  is marked and the part has a warning. It does not stop a download.
- **Same as** the opposite side is for holes that line up through the tube. The side
  gets the opposite side's jobs, mirrored across the face: a hole 0.5" from Y0 on
  side 1 is 0.5" from the far edge on side 3. They follow every change to the side they
  come from, and can't be edited by themselves.
- The drawing shows the four sides one above another, each from its own X0 Y0. The gray
  band is the hollow; the lighter strips beside it are over the side walls.
- A hole or cut over a side wall gets a warning: it would cut into the next side.
- **Cut Off** adds a straight cut across each of the four sides at one distance along the
  tube, with the tool on the piece you are not keeping. Run all four and the tube is cut
  through. They are ordinary cuts afterwards.
- **Download** has a folder for each job, numbered in the order to run them, a side at a
  time: `3_Rail_Side2_AlongY_Drill`. A side that is the same as its opposite has folders of its
  own.
- A tube from Onshape comes in with all four sides answered (see "In Onshape").
- A tube goes **to Onshape** once every side is answered. It ends where it is cut off:
  at a cut across all four sides, or else at its length.

## Seasons and Categories

**Settings → Seasons and Categories**

- **Add Season**: adds a season, e.g. "2027".
- **Make Current**: the Parts page opens on the current season.
- **Rename** a category: changes it for every part in it, in every project.

Categories are shared by all projects. To reuse last year's part, open it and use
**Duplicate into Another Project**. To carry on with a whole project, move it to the new season.

## Best Practices

- Name the part for what it is ("Base Plate"), and jobs for what they do ("Mounting
  Holes", "Profile").
- Put the job that cuts the part free of the stock last.
- Use rows and grids for repeated holes.
- Before cutting, check the preview, the tool and the material.

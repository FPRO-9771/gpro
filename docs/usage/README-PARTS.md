# Parts and Jobs Usage Guide

This guide explains how parts and jobs are organised in GPRO and what each screen does.

## Overview

- A **part** is one piece of stock: a plate, a length of tube. It has a name, a
  material, a category and a season.
- A part has **jobs**. A job is one setup on the machine: one tool, one G-code program.
  A plate with drilled holes and a milled outline is one part with two jobs.
- A job has **operations**: groups of holes, circles, hexagons or paths.
- Parts are grouped by **category** (a robot subsystem such as Shooter or Drivetrain)
  and filed under a **season**.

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

The home page lists the parts of one season, with a card for each category.

- **Season selector** (top right): switches season. Your choice is remembered. It
  starts on the current season.
- **Filter box**: type part of a name to narrow the list. Categories with no matching
  part are hidden.
- **Open**: goes to the part's page.
- **Download**: the G-code for every job of the part, as one ZIP.
- **New Part**: name, category, material. For the category, pick one from the list or
  type a new name to create it. The part is created in the season being shown.

A category only appears when it has parts in the season being shown.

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

- **Edit**: change the name, category or material. For tube stock, set the length of
  the piece.
- **Download**: every job, one ZIP (see "Downloading G-Code").
- **Duplicate** (in the "..." menu): copies the part and all of its jobs. When you are
  looking at a part from an earlier season, **Duplicate into <current season>** copies
  it into this year's parts.
- **Delete**: deletes the part and all of its jobs.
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
  **+ Arc** and **Close the path**.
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

- **Arc** points need the arc's centre. The direction (clockwise or counterclockwise)
  is worked out from the points, except for a half circle, which needs it set.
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

If an arc is too small for interior compensation with the chosen tool, validation
reports it.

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
the row it is about; the row is marked in red. An operation with an error is pink in the
list of jobs, open or closed.

| Error | Fix |
|-------|-----|
| "No material selected" | Edit the part and choose a material |
| "No drill tool selected" / "No end mill tool selected" | Open the job and choose a tool |
| "Job has no operations" | The job needs at least one point |
| "... exceeds machine bounds" | Move the point inside the machine's travel |
| "... negative coordinate" / "... extends past zero" | Move it, or allow negative coordinates in General Settings |
| Arc too small for compensation | Use a larger arc or a smaller tool |
| "This arc's centre is not the same distance from both its ends (out by ...)" | The centre, or one of the arc's two points, is wrong. Click the message: it opens the arc. Correct it. (An arc out by 0.005" or less is put right for you) |
| "This cut goes ... deep. The stock is ... thick, and ... below it is the most allowed" | The cut would go too far below the stock. Check the operation's depth, the material's thickness, the cut-through buffer and the drill's tip compensation, or raise the depth allowance in General Settings |
| "A rapid at Z ...: rapids must stay at or above ..." | Should not happen: GPRO writes its rapids to obey the rapid clearance. Tell a mentor |
| "A cut with the spindle off" | Should not happen. Tell a mentor |
| "The spindle speed is ... RPM. The machine runs from ... to ..." | Change the speed for this material and tool in Settings > Materials, or correct the spindle's range in Machine Settings |
| "The feed is ... inches a minute. The machine's top speed is ..." | Lower the feed for this material and tool, or correct the top speed in Machine Settings |
| "The tool rises and falls ... in all. The machine's Z travel is ..." | Lower the safety height in General Settings, or correct Max Z Travel in Machine Settings |

The last seven are checks of the G-code itself: the job is written, read back, and held
against the stock and the machine's limits before it can be downloaded.

- **A fault that is in an operation opens that operation,** like any other problem: an
  arc whose centre is wrong, a cut too deep. If several operations have it, each is
  listed. A fault with an arc opens the arc's own row in the path.
- **A fault with the material's speeds or the machine's limits opens no row.** It is
  listed under the job, and ends with where to go: "Change it for this material and
  tool in Settings > Materials".
- **"This should not happen: tell a mentor"** ends a fault that nothing drawn can
  cause: GPRO wrote something it should not have.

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

With the machine's controller set to grblHAL (Settings > Machine), a job is one
program: `main.tap` with no subroutine files beside it. The cut is the same.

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

- Set the **tube length** on the part.
- Which face is up, which machine axis the tube lies along, and **tube void skip**
  (leaving out moves that would only cut air inside the tube) are settings of each job,
  because the tube may be turned over between jobs. They are beside the job's name and
  tool.
- The drawing shows one face at a time. A job on the other face says "other face:
  show" on its row; click it to draw that face.

## Seasons and Categories

**Settings → Seasons and Categories**

- **Add Season**: adds a season, e.g. "2027".
- **Make Current**: new parts go into the current season, and the Parts page opens on
  it.
- **Rename** a category: changes it for every part in it, in every season.

Categories are shared by all seasons. To reuse last year's part, open it and use
**Duplicate into <current season>**.

## Best Practices

- Name the part for what it is ("Base Plate"), and jobs for what they do ("Mounting
  Holes", "Profile").
- Put the job that cuts the part free of the stock last.
- Use rows and grids for repeated holes.
- Before cutting, check the preview, the tool and the material.

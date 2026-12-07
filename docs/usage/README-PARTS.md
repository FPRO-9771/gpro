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

## The Part Page

Shows the part's material, category and season, and its jobs in run order.

**Part actions**

- **Edit**: change the name, category or material. For tube stock, set the length of
  the piece.
- **Download**: every job, one ZIP (see "Downloading G-Code").
- **Duplicate** (in the "..." menu): copies the part and all of its jobs. When you are
  looking at a part from an earlier season, **Duplicate into <current season>** copies
  it into this year's parts.
- **Delete**: deletes the part and all of its jobs.

**Jobs**

- **+ Drill Job** / **+ Cut Job**: add an empty job with a name and a tool.
- Each job shows its tool, its operations, a preview and whether it is ready to
  generate. Problems that block generation are listed in red, warnings in amber.
- **Download** (on the job): the G-code for that job alone.
- **Name and tool**: rename the job or change its tool.
- **Duplicate**: copies the job, with its operations, to the end of the part.
- **Move to part...**: moves the job to another part in the same season. Use this to
  bring together jobs that are cut from the same piece of stock. The job then uses that
  part's material.
- **Delete**: deletes the job.

> **Holes and cuts can't be edited on this page yet.** The editor for operations and
> points is being rebuilt as part of the part screen. Until then, operations can be
> changed through the API (`update_job`, `save_part_jobs`; see
> `docs/architecture/README-OPS.md`).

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

### Lead-In

By default an operation enters the material the way General Settings says for its
shape. An operation can override that with its own type (helical, ramp or none; lines
can't use helical) and approach angle:

| Angle | Direction | Clock Position |
|-------|-----------|----------------|
| 0° | From top | 12 o'clock |
| 90° | From right | 3 o'clock (default) |
| 180° | From bottom | 6 o'clock |
| 270° | From left | 9 o'clock |

Change the approach angle to keep clear of clamps, or to throw chips away from a
feature.

## Preview

| Element | Color |
|---------|-------|
| Drill holes | Purple dots |
| Circles | Teal circles |
| Hexagons | Amber hexagons |
| Lines | Green paths |
| Machine bounds | Gray rectangle |

Numbers on the drawing show the order things are machined in.

## Validation

A job must pass validation before its G-code can be downloaded.

| Error | Fix |
|-------|-----|
| "No material selected" | Edit the part and choose a material |
| "No drill tool selected" / "No end mill tool selected" | Choose a tool under **Name and tool** |
| "Job has no operations" | The job needs at least one point |
| "... exceeds machine bounds" | Move the point inside the machine's travel |
| "... negative coordinate" / "... extends past zero" | Move it, or allow negative coordinates in General Settings |
| Arc too small for compensation | Use a larger arc or a smaller tool |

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

- Set the **tube length** on the part.
- Which face is up, which machine axis the tube lies along, and **tube void skip**
  (leaving out moves that would only cut air inside the tube) are settings of each job,
  because the tube may be turned over between jobs. They can't be changed on the part
  page yet.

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

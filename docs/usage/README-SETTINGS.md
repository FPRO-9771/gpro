# Settings Usage Guide

This guide explains how to configure GPRO's settings for your CNC machine and materials.

## Overview

GPRO settings are organized into four categories:

1. **Materials**: Define stock materials and cutting parameters
2. **Tools**: Manage drill bits and end mills
3. **Machine Settings**: Configure your CNC machine limits
4. **General Settings**: Set G-code generation defaults

Access settings from the **Settings** link in the navigation bar.

## Materials

Materials define the stock you're cutting and the G-code parameters for each tool combination.

### Material Properties

**Basic Info:**
- **ID**: Unique identifier (auto-generated or custom)
- **Display Name**: Human-readable name shown in dropdowns
- **Base Material**: Category (aluminum, polycarbonate, etc.)

**Form:**
- **Sheet**: Flat material with a thickness
- **Tube**: Hollow rectangular material

**Dimensions (Sheet):**
- **Thickness**: Material depth in inches

**Dimensions (Tube):**
- **Outer Width**: External width in inches
- **Outer Height**: External height in inches
- **Wall Thickness**: Tube wall thickness in inches

### G-Code Standards

Each material has cutting parameters for each tool type and size combination.

**Parameters:**
| Parameter | Description | Unit |
|-----------|-------------|------|
| Spindle Speed | RPM for the spindle | RPM |
| Feed Rate | Cutting speed (X/Y movement) | inches/min |
| Plunge Rate | Z-axis feed for plunging | inches/min |
| Pecking Depth | Depth per peck cycle (drill) | inches |
| Pass Depth | Depth per cutting pass (end mill) | inches |

**Tool Types:**
- `drill`: Standard drill bits
- `end_mill_1flute`: Single-flute end mills
- `end_mill_2flute`: Two-flute end mills

### Adding a Material

1. Go to **Settings > Materials**
2. Click **Add Material**
3. Fill in the form:
   - ID (lowercase, underscores, no spaces)
   - Display name
   - Base material
   - Form (sheet or tube)
   - Dimensions
4. Click **Create**
5. Edit the material to add G-code standards

### Editing G-Code Standards

1. Go to **Settings > Materials**
2. Click **Edit** on a material
3. Scroll to the **G-Code Standards** section
4. For each tool type and size combination:
   - Enter spindle speed, feed rate, plunge rate
   - For drills: enter pecking depth
   - For end mills: enter pass depth
5. Click **Save**

### Comparing and Editing All Materials at Once

**Settings > Materials > Compare All** shows every material's cutting parameters in one
table, one tab per tool type.

- **Group by Tool size** (default) lists the materials under each tool, so the same
  parameter for different materials sits in one column. **Group by Material** flips it.
- The grey figures on each group row are the range across the rows beneath it.
- **Passes / Pecks** is the number the machine will run: material thickness plus the
  cut-through buffer (end mills) or the drill's tip compensation (drills), divided by
  the depth per pass. A warning triangle means the material has no thickness set and
  0.125" is assumed.
- An amber edge marks a value that differs from every other material of the same base
  material. Hover to see the others. Turn it off with the switch above the table.
- Dashed rows are material and tool pairs with no parameters; G-code can't be generated
  for them. A pair needs all four values or none.
- Type in any cell. Edited cells are highlighted, each tab shows how many edits it
  holds, and **Save** in the bottom corner saves every change on every tab together.
  If any value is rejected, nothing is saved and the rejected cells are marked.

Only values you edit are changed. Editing one material on its own page still works as
before.

### Example: Aluminum Sheet 1/8"

```
ID: aluminum_sheet_0125
Display Name: Aluminum Sheet 1/8"
Base Material: aluminum
Form: sheet
Thickness: 0.125

G-Code Standards:
  drill:
    0.125" (1/8"):
      Spindle: 1000 RPM
      Feed: 5 in/min
      Plunge: 2 in/min
      Pecking: 0.05"

    0.1875" (3/16"):
      Spindle: 900 RPM
      Feed: 4.5 in/min
      Plunge: 1.8 in/min
      Pecking: 0.06"

  end_mill_1flute:
    0.125" (1/8"):
      Spindle: 12000 RPM
      Feed: 20 in/min
      Plunge: 5 in/min
      Pass Depth: 0.03"
```

### Deleting a Material

1. Go to **Settings > Materials**
2. Click **Delete** on the material
3. Confirm deletion

**Note:** A material used by any part cannot be deleted. Change those parts to another material first.

## Tools

Tools are the drill bits and end mills available for jobs.

### Tool Properties

- **Type**: drill, end_mill_1flute, or end_mill_2flute
- **Size**: Tool diameter
- **Size Unit**: inches (in) or millimeters (mm)
- **Description**: User-friendly label

### Adding a Tool

1. Go to **Settings > Tools**
2. Click **Add Tool**
3. Select the tool type
4. Enter the size and unit
5. Add a description (optional)
6. Click **Create**

### Common Tool Sizes

| Size (inches) | Fraction | Common Use |
|---------------|----------|------------|
| 0.125 | 1/8" | Small holes, fine detail |
| 0.1875 | 3/16" | Medium holes |
| 0.25 | 1/4" | Large holes, structural |
| 0.375 | 3/8" | Very large holes |
| 0.5 | 1/2" | Maximum for OMIO |

### Tool Type Selection

| Type | Best For |
|------|----------|
| drill | Making holes (faster than end mill) |
| end_mill_1flute | Cutting plastics (better chip evacuation) |
| end_mill_2flute | Cutting metals (general purpose) |

### Deleting a Tool

1. Go to **Settings > Tools**
2. Click **Delete** on the tool
3. Confirm deletion

**Note:** Ensure no jobs are using this tool before deletion.

## Machine Settings

Configure your CNC machine's capabilities and limits.

### Settings

| Setting | Description | Default |
|---------|-------------|---------|
| Machine Name | Identifier for your machine | OMIO CNC |
| Max X Travel | Maximum X-axis movement | 12.0" |
| Max Y Travel | Maximum Y-axis movement | 8.0" |
| Max Z Travel | The most the tool may rise and fall in one job | 4.0" (placeholder) |
| Top Speed | No feed may be above it | 200 in/min (placeholder) |
| Slowest / Fastest Spindle Speed | The range the spindle runs at | 0 / 24000 RPM (placeholder) |
| Probe: Puck Height | Mentors only. Measured with the probe at the machine. Z cannot be probed until it is set; a wrong height is a wrong depth on every cut | Not set |
| Probe: Reach | Mentors only. How far down to go looking for the puck | 1.0 in |
| Units | Working units | inches |
| Controller Type | CNC controller software | mach3 |
| Supports Subroutines | M98 support | Yes |
| Supports Canned Cycles | G81/G83 support | Yes |
| G-Code Base Path | Output directory | C:\Mach3\GCode |

### Limits

Max Z Travel, Top Speed and the spindle's range are what a job's G-code is checked
against before it can be downloaded: a job that would go past one is refused, with
the reason, in the part screen's validation list. They start as placeholders, wide
enough to catch only a gross mistake, and are measured when the controller is set up
(`plans/machine-control/09-bring-up.md`, "Numbers GPRO is waiting for"). A limit left
empty is not checked.

### Controller Types

| Type | Description |
|------|-------------|
| mach3 | Mach3 CNC controller |
| mach4 | Mach4 CNC controller |
| grblhal | grblHAL controllers (the PicoBOB) |
| grbl | GRBL-based controllers |
| linuxcnc | LinuxCNC |

The controller decides how G-code is written down. The cut itself is the same
either way: the same moves, feeds, speeds, depths and lead-ins.

| Controller | What a job downloads as |
|------------|-------------------------|
| mach3, mach4, linuxcnc | A main program plus numbered subroutine files, called with Mach3's M98 |
| grblhal, grbl | One program with every repeat written out in full, and no subroutine files. "Supports Subroutines" makes no difference |

Changing the setting changes what is written from then on. Set it back to Mach3 and
the files are exactly as they were.

### G-Code Base Path

The base path is put in front of each job's folder name in subroutine file references.
The folder is named for the part and the job.

**Example:**
- Base path: `C:\Mach3\GCode`
- Part "Gusset", job "Holes": folder `Gusset_Holes`
- Subroutine path: `C:\Mach3\GCode\Gusset_Holes\1000.nc`

**Important:** This must match where you actually place the G-code files on your CNC computer.

### Editing Machine Settings

1. Go to **Settings > Machine**
2. Modify settings as needed
3. Click **Save**

Machine settings are global and affect all parts.

## General Settings

Configure G-code generation defaults.

### Settings

| Setting | Description | Default |
|---------|-------------|---------|
| Safety Height | Z height for safe moves | 0.5" |
| Travel Height | Z height during rapids | 0.2" |
| Cut-Through Buffer | Extra depth below the stock on cut jobs | 0.01" |
| Rapid Clearance | How far above the surface every rapid stays; the tool is fed the rest of the way down | 0 (rapids go to the surface) |
| Depth Allowance | How far below the underside of the stock a job may go before it is refused | 0.1" |
| Spindle Warmup | Dwell after spindle start | 3 seconds |
| Lead-In Type | Entry method for profile cuts, per cut type | Trace |
| Ramp Angle | Entry angle of a ramp; steepest slope of a trace | 3° |

### Rapid Clearance and Depth Allowance

- **Rapid Clearance.** At 0, the tool rapids down to the surface of the stock (Z0)
  before each cut, as it always has. Set to, say, 0.05", it rapids to 0.05" above
  the surface and is fed the rest of the way, so a work zero set a little low cannot
  drive a rapid into the stock. It changes every program: two more lines per cut,
  and the program lifts to the safety height before it moves over work zero.
- **Depth Allowance.** A job that would cut deeper than the stock's thickness plus
  this is refused. It must be more than the cut-through buffer and the longest drill
  tip, and less than what is under the stock (the spoilboard).

### Height Definitions

**Safety Height:**
The Z position used when moving to a completely safe location (start of program, between major operations). Should clear all clamps, fixtures, and workholding.

**Travel Height:**
The Z position used when moving between nearby operations. Should clear the material surface and any chips but can be lower than safety height for efficiency.

### Spindle Warmup

A G4 dwell command is inserted after the spindle starts (M03) to allow it to reach full speed before cutting begins.

**Recommendation:** 2-5 seconds for most spindles.

### Lead-In Settings

Lead-in controls how the tool enters profile cuts. Circles, hexagons and line cuts each have their own setting, and an operation can override it on the part screen. This setting does **not** affect drill operations.

**Lead-In Type:**

| Type | Description |
|------|-------------|
| **Trace** (recommended; the default) | The tool goes down while it traces the line of the cut itself: round and round a circle, hexagon or closed path, there and back along an open path. It never leaves the cut, so it cannot hit clamps or material beside the cut. |
| **Ramp** | The tool starts at a point beside the cut and descends in a straight line to where the cut starts. Check the orange lead-in line in the part preview: on a circle or hexagon the ramp starts outside the shape, whichever side is kept. |
| **None** | Traditional vertical plunge followed by immediate lateral cut. May cause tool breakage with aggressive parameters. |

**Ramp Angle:**
The entry angle of a ramp, and the steepest slope of a trace (a short cut takes several laps per pass to stay under it). 2-5° is recommended for aluminum; the default is 3°. A ramp's length follows from it: pass depth / tan(angle).

**Note:** A ramp lead-in adds to the cutting area. Ensure there's material (not void or clamps) at its lead-in point. A trace adds nothing.

### Editing General Settings

1. Go to **Settings > General**
2. Modify settings as needed
3. Click **Save**

## Seasons and Categories

**Settings > Seasons and Categories** controls how parts are filed.

- **Seasons**: every part belongs to one season. **Add Season** creates one. **Make
  Current** chooses the season new parts go into and the Parts page opens on.
- **Categories**: the robot subsystems parts are grouped by, shared by every season. A
  category is created when a part is given a category name that doesn't exist yet.
  **Rename** changes it for every part in it.

See the [Parts and Jobs Guide](README-PARTS.md).

## Users

Only mentors see **Settings > Users**. It lists everyone who can sign in to GPRO.

- **Add someone with a Google account:** their name and the address they sign in to
  Google with. Any domain works. They then use "Sign in with Google".
- **Add someone with a username and password:** for a person without a Google account.
  You choose the password (at least 8 characters) and tell them what it is. They can
  change it under their name > Account.
- **Forgotten password:** type a new one beside their username and press Set Password.
  GPRO sends no email.
- **Make Mentor / Remove Mentor:** mentors can manage users. That is all the role does.
- **Remove:** the person is signed out at once and can no longer sign in.

You can't remove yourself or stop being a mentor yourself; ask another mentor.

## Setting Relationships

### Material + Tool = G-Code Parameters

When a job uses a specific material and tool combination, the G-code parameters come from:

```
Material.gcode_standards[tool_type][tool_size]
```

If this combination doesn't exist, validation will fail with "Tool size not in standards."

### Example Flow

1. The part's material is "Aluminum Sheet 1/8""
2. The job's tool is the 1/8" drill
3. System looks up: `aluminum_sheet_0125.gcode_standards.drill["0.125"]`
4. Returns: spindle_speed=1000, feed_rate=5, plunge_rate=2, pecking_depth=0.05

## Initial Setup Checklist

When setting up GPRO for a new machine:

1. **Machine Settings**
   - [ ] Set correct X and Y travel limits
   - [ ] Set controller type
   - [ ] Set G-code base path for your system
   - [ ] Enable/disable subroutine support

2. **Tools**
   - [ ] Add all drill bits you have
   - [ ] Add all end mills you have
   - [ ] Verify sizes are in correct units

3. **Materials**
   - [ ] Add each material type you use
   - [ ] For each material, add G-code standards for each tool
   - [ ] Use conservative parameters initially, optimize later

4. **General Settings**
   - [ ] Set appropriate safety and travel heights
   - [ ] Set spindle warmup time
   - [ ] Enable ramped lead-in (recommended for end mills)
   - [ ] Set appropriate lead-in distance for your workholding

## Troubleshooting

### "Tool size not in standards"

**Cause:** The selected tool size doesn't have parameters defined for the selected material.

**Fix:**
1. Go to Settings > Materials
2. Edit the material
3. Add G-code standards for the missing tool type/size combination

### "Point exceeds X/Y limit"

**Cause:** An operation's coordinates exceed machine travel limits.

**Fix:**
1. Check Machine Settings > Max X/Y values
2. Adjust operation coordinates to fit within limits
3. Or adjust machine limits if they were set incorrectly

### Subroutines Not Working

**Possible causes:**
1. Controller doesn't support M98 (disable in Machine Settings)
2. G-code base path doesn't match actual file location
3. Controller type mismatch

**Fix:**
1. Verify Machine Settings > Supports Subroutines
2. Check G-code base path matches where files are copied
3. Ensure controller type is correct

### Preview Not Updating

**Possible causes:**
1. Browser cache issue
2. JavaScript error

**Fix:**
1. Hard refresh the page (Ctrl+Shift+R / Cmd+Shift+R)
2. Check browser console for errors

### Lead-In Cutting Into Clamps/Void

**Cause:** The lead-in point extends beyond the material or into an area occupied by clamps.

**Fix:**
1. Reduce lead-in distance in General Settings
2. Reposition the operation to allow clearance for lead-in
3. If cutting near edge, disable lead-in (`None`) for that operation

### End Mill Breaking on Plunge

**Cause:** Vertical plunge with immediate lateral cut creates shock loading.

**Fix:**
1. Use the Trace lead-in (General Settings, or the operation's own lead-in)
2. Reduce feed rate or pass depth in material G-code standards
3. Ensure proper chip evacuation

## Best Practices

### Material Parameters

- Start with conservative (slower) parameters
- Test on scrap material first
- Increase speeds gradually
- Document what works for your setup

### Tool Management

- Use consistent naming conventions
- Remove tools you don't use
- Keep size units consistent (prefer inches for US)

### Machine Settings

- Measure actual travel limits, don't guess
- Leave a safety margin on limits
- Test G-code path on your actual CNC computer

### Backup

Periodically export your database or note your settings. If the database is reset, you'll need to re-enter all materials and G-code standards.

```bash
# SQLite backup (development)
cp instance/gcode.db instance/gcode_backup.db

# Production backup (see docs/deploy.md)
gcloud storage cp gs://fpro-web-gpro-db/gpro.db gs://fpro-web-gpro-db/backups/gpro-$(date +%Y%m%d-%H%M).db \
  --account admin@fpro.team --project fpro-web
```

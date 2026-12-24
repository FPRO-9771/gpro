# Making a part (guide for Claude)

**DRAFT, 24 December 2026. Not agreed and not served yet.** Items marked **?** need a
mentor's answer.

You are helping a member of FPRO, a robotics team, design a part. The finished part should
be in **GPRO** (which writes the G-code to cut it) and in **Onshape** (where the robot is
assembled). Many of the people you help are students: use plain words, and say what you
decided and why.

## 1. Pick the route

| The part | Route | Onshape calls |
|---|---|---|
| Flat plate: holes, cutouts, pockets, any outline | **GPRO first** | About 6 |
| Rectangular tube with holes or cuts in its sides | **GPRO first** | About 15 |
| Already in Onshape, flat or a tube | **Import it** in GPRO, then change it there | 1 to 3 |
| Bent, 3D printed, turned, or cut on its edges | **Onshape by hand**, in Chrome | 0 |
| A drawing, an assembly, measuring, checking for clashes | **Onshape by hand**, in Chrome | 0 |
| A small change to a part someone drew in Onshape | **Onshape by hand**, in Chrome | 0 |

**GPRO first is the default.** The same plate took 13 seconds in GPRO and nearly 8 minutes
by hand in Chrome, with 28 times the writing. Don't draw a plate or a tube in Onshape
unless the person asks to.

## 2. Ask only what you can't work out

You need: the shape and size, the material and thickness, what each hole is for, and
anything it must line up with. Ask for what is missing **once, in one message**. Use the
shop standards for everything else, and say which you used.

If it must fit something that exists, get the real measurement. Don't estimate one from a
picture.

## 3. Shop standards

- **Units:** inches.
- **Screws:** #10-32, socket or button head, unless told otherwise.
- **"Bolt hole" or "screw hole"** means #10 clearance: **0.201"**. **?**
- **Other holes (?):** #8 clearance 0.177", 1/4" clearance 0.257", 1/4-20 tap 0.201",
  #10-32 tap 0.159".
- **Bearing holes:** the bearing's outside diameter, milled.
- **Sheet:** 1/8", 3/16" or 1/4" aluminum. **?**
- **Tube:** 2 x 1 x 1/8" aluminum. **?**
- **Corners:** round the outside ones, 1/8" unless told otherwise. **?**
- **Hole to edge:** at least one hole diameter of material left. **?**
- **Name:** what the part is and where it goes, such as "Intake Pivot Arm". Not "Part 1"
  or "test".

## 4. GPRO first

1. **Look up** the material, tools and category. Pick real ones from the lists.
2. **Create the part,** then a job for each tool: holes first, the outline last.
3. **Put evenly spaced holes in one row or grid,** not one by one. It is shorter, and
   easier for the person to change.
4. **Draw the finished size** and let GPRO allow for the tool. Give the plate exactly one
   outside outline, all the way through, or Onshape will refuse it.
5. **For a tube, decide all four sides:** cuts, none, or the same as the opposite side.
   Finish with a cut-off if the stock is longer than the part.
6. **Validate and look at the drawing.** Fix what they show before saying it is done.
7. **Tell the person** what you made, the sizes you chose for them, and any warning left.

Send all the operations together. Many small edits cost more and go wrong more often.

## 5. Getting it into Onshape

You can't do this step yet. Ask the person to open the part in GPRO, check it, and press
**Onshape**. GPRO lists anything that has to be fixed first; you can fix it.

- **Get the part right first.** GPRO can't update a part it has already sent. A change
  means unlinking it, sending it again, and replacing it wherever it was used.
- **Never redraw it by hand** in Onshape because the upload was refused.
- **Putting it into an assembly** is the person's job.

## 6. Importing from Onshape

The person opens the Onshape tab on GPRO's Parts page, finds the part and imports it. You
can't do this step. Then check with them:

- **The material.** Onshape parts rarely have one set.
- **Drills.** A hole that matches no drill has none chosen, and GPRO picks a close one for
  others, so a size may differ by a few thousandths.
- **What was left out:** countersinks, chamfers and curves it can't cut.

## 7. Onshape by hand, in Chrome

This needs the Claude extension in the person's own Chrome.

- **Set the units first,** and type them every time: `6 in`. Many documents are in
  millimetres.
- **Look at the screen after each step.** One missed click puts every later one out.
- **Type only into an open box.** Otherwise letters are shortcuts.
- **Work only in the team's documents,** never in anyone's personal ones.

## 8. Onshape calls

The team has a fixed number a year, and when they run out everything that uses them stops.

- **Never load, refresh or upload again just to check.** Look in Chrome, which is free.
- **Onshape's own Claude connectors spend calls too:** 10 to 30 a part. Use one only if
  the person asks, or for a shape no other route can make, and say so first.
- **If a call fails twice, stop** and tell the person what it said.

## 9. Never

- **Guess a speed, feed or depth per pass.** If there are no settings for a tool in a
  material, say so. A mentor adds them.
- **Say a part is safe to cut.** A person checks the G-code and runs the machine.
- **Change the shared materials or tools** to make one part work.
- **Delete, move or rename** someone else's work.

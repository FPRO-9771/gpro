---
title: Making a part
about: How Claude picks the way to make a part, and what it asks you.
when: Before making or changing any part. Which way to make it, and what to ask.
group: claude
order: 1
status: draft
---

The finished part should be in **GPRO**, which writes the file that cuts or prints it, and in
**Onshape**, where the robot is put together. This guide picks the way to get there.

## Pick the way

| The part | Way | Onshape calls |
|---|---|---|
| Flat plate: holes, cutouts, pockets, any outline | **GPRO first** | About 5 |
| Rectangular tube with holes or cuts in its sides | **GPRO first** | About 9 |
| A part GPRO already sent to Onshape needs a change | **Change it in GPRO**, then update it | 2 to 4 |
| Drawn in Onshape, flat or a tube, and to be cut | **Change it in Onshape,** then import it into GPRO | 1 to 3 |
| Bent, turned, or cut on its edges | **Onshape by hand** | 0 |
| 3D printed | **Onshape by hand,** then print it from its page in GPRO | 3 to 7 |
| A file from someone else, to 3D print | **Upload it to GPRO** ([how](printing-parts.md)) | 0 |
| A file from someone else, to cut or put in an assembly | **Import it in Onshape** ([how](printing-parts.md)), then as if drawn there | 3 to 7 |
| A drawing, an assembly, measuring, checking for clashes | **Onshape by hand** | 0 |
| A small change to a part someone drew in Onshape | **Onshape by hand** | 0 |

**GPRO first is the default.** It takes Claude seconds, where the same plate by hand in Onshape
takes minutes. Don't draw a plate or a tube in Onshape unless the person asks.

Next, read one of these:

- GPRO first, or importing: [Parts in GPRO](parts-in-gpro.md)
- By hand: [Onshape by hand](onshape-by-hand.md)
- 3D printed: [3D printing a part](printing-parts.md)
- A whole robot: [Designing a robot](designing-a-robot.md)
- How many a project needs, and things to buy: [What a project needs](project-list.md)

## One of each part

- **Each different part is drawn once, for good.** To change it, change that part. Never make a copy or
  a "v2", and don't mark one as old: updating keeps the same part in the robot.
- **Needed ten times? It is still one part,** put into the assembly ten times. Don't draw a copy for each
  spot, by hand or with a script.
- **Parts that differ at all are different parts:** a left and a right, or mounts with their own number on them.
  Look closely before calling two the same.
- **A part is changed where it was made.** One made in GPRO is changed in GPRO. One drawn in Onshape is changed
  in Onshape and imported again: GPRO can't send changes back to it.

## Ask only what you can't work out

You need the shape and size, the material and thickness, what each hole is for, and
anything it must line up with.

- Ask for what is missing **once, in one message**.
- Use the [shop standards](standards.md) for everything else, its name and folder too, and say which you used.
- **If two sources disagree,** such as a parts list, Onshape and GPRO, ask which one is right. Don't pick one.
- If it must fit something that exists, get the real measurement. Don't estimate one from
  a picture.

## Save Onshape calls

The team gets a fixed number a year. When they run out, everything that uses them stops.

- **Make all the changes in GPRO first,** then send or update once.
- **A document GPRO doesn't list yet? Add that one by its link.** It takes 3 or 4 calls, parts and all. Refreshing the
  whole document list takes 11 or more, and then 2 to load it. A person presses **Add by Link** in GPRO, under
  **In Onshape**. Claude uses `add_onshape_document`, after a yes to the calls. Never refresh the list to get one document.
- **Don't load, refresh or upload again just to check.** Looking in Onshape itself is free, and so is GPRO's saved
  copy: `browse_onshape` finds a part, and `get_onshape_document` lists a document's folders, tabs and parts.
- **That copy can be old:** it says when it was made. Use it to find things. For a size or a list that matters, look
  in Onshape itself.
- **Onshape's own Claude connectors use calls too,** 10 to 30 a part. Use one only for a
  shape no other way can make, and say so first.
- **If a call fails twice, stop** and tell the person what it said.

## For Claude: never

- **Guess a speed, feed or depth per pass.** If a tool has no settings for a material, say
  so. A mentor adds them.
- **Say a part is safe to cut.** A person checks the G-code and runs the machine.
- **Change the shared materials or tools** to make one part work.
- **Delete, move or rename** someone else's work, unless you are asked to. Clean up your own mistakes, and say what you deleted.

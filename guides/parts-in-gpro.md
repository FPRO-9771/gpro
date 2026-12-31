---
title: Parts in GPRO
about: Plates and tubes: making them, sending them to Onshape, changing them later.
when: Making a plate or tube in GPRO, sending it to Onshape, or importing one from Onshape.
group: claude
order: 2
status: draft
---

Read [Making a part](making-parts.md) first: it says when this is the right way.

## Make it

1. **Look up** the project, category, material and tools. Pick real ones from GPRO's lists. If you can't
   tell which project it is for, ask.
2. **Create the part,** then a job for each tool: holes first, the outline last. **Bolt and screw holes go in a drill
   job,** never a cut job: [Hole sizes](hole-sizes.md) says which few holes are milled.
3. **Put evenly spaced holes in one row or grid,** not one by one. It is shorter, and easier
   to change later.
4. **Give finished sizes** and let GPRO allow for the tool.
5. **Give a plate exactly one outside outline,** all the way through. Onshape refuses it
   otherwise.
   - **To etch a label,** put letters in a cut job before the outline: a path **on the line**, with a
     shallow depth. Its strokes are as wide as the tool, and show in Onshape too.
6. **For a tube, decide all four sides:** cuts, none, or the same as the opposite side. If
   the stock is longer than the part, finish with a cut-off.
   - **It lies along the machine's Y** unless you say X. In GPRO, X is along the tube either way.
7. **Validate it and look at the drawing.** Fix what they show before saying it is done.
8. **Tell the person** what you made, the sizes you chose for them, and any warning left.

Claude: send all the operations together. Many small edits cost more and go wrong more often.

## Send it to Onshape

A person presses **Onshape** in GPRO, or asks Claude to do it. GPRO lists anything to fix first.

**Claude: ask every time.** Calls to Onshape are few, and the whole team shares them.

1. Run `check_onshape_upload`. It is free.
2. Tell the person the calls it uses, and ask which document it goes in.
3. Send it only after a yes. One yes is for one part, once: not for the next part, or for trying again.

- **If the upload is refused, fix the part.** Don't redraw it by hand in Onshape.
- **Putting it into an assembly** is done in Onshape, by a person, as many times as the robot needs it.

## Change it later

1. **Change the same part in GPRO.** GPRO marks it **Out of date**, and says what changed.
2. A person opens it and presses **Onshape**, then **Update in Onshape**, or asks Claude to do it.

**Claude:** run `check_onshape_update`, tell the person what will change, every warning it gives and the calls it
uses, and update only after a yes. Finish all the changes first, so that one update covers them.

The part keeps its place in Onshape, so assemblies in the same document follow by themselves, and mates
stay on their holes. An assembly in another document needs a new version there, as for any part.

- **Keep the ids** of operations and points you don't mean to change: that is how a hole that moves is
  known to be the same hole.
- **Removing a hole that something is mated to** breaks that mate, and Onshape shows an error on it. Say so
  first.
- **If someone has changed the part in Onshape,** the update is refused, and GPRO says which steps they changed.
  Updating would destroy that work. Claude: tell the person and let them decide. Steps added after GPRO's, such
  as a fillet, are kept.
- **Wrong project?** Move the part: press **Edit** and change its project. Don't copy it.
- **Many to sort?** Open the project, press **Select**, and move them together. Claude can do it too, and make or
  rename projects, but only when someone asks. A person deletes a project, once it is empty.

## Delete a mistake

Claude can delete a part or a job it made by mistake, or one the person asks it to. A deleted part can be put
back: **Deleted parts**, at the bottom of the Parts page. A deleted job can't. Nothing in Onshape is deleted.

## Import one from Onshape

Claude can find the part, but a person imports it. On GPRO's Parts page, open **In Onshape** and find the document.

- **Not listed?** **Add by Link** adds it and its parts from its address in Onshape (3 or 4 calls). Claude can do that
  too, once the person agrees to the calls. Don't refresh the whole list for one document.
- **Not loaded?** **Load Parts** lists its parts (2 calls) without adding them to GPRO.
- **Changed since?** A mentor presses **Refresh This Document** (2 calls).

Then press **Import** on the part, and check:

- **The material.** Onshape parts rarely have one set.
- **The drills.** GPRO picks a close one, so a size may differ by a few thousandths. A hole that
  suits none has no drill chosen.
- **What was left out:** countersinks, chamfers, and curves GPRO can't cut. The import page
  lists them.

**Onshape stays in charge of its shape.** Change it there and import it again. What you change in GPRO is only
for cutting it, and can't be sent back.

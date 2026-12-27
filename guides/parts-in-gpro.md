---
title: Parts in GPRO
when: Making a plate or tube in GPRO, sending it to Onshape, or importing one from Onshape.
order: 2
status: draft
---

Read [Making a part](making-parts.md) first: it says when this is the right way.

## Make it

1. **Look up** the material, tools and category. Pick real ones from GPRO's lists.
2. **Create the part,** then a job for each tool: holes first, the outline last.
3. **Put evenly spaced holes in one row or grid,** not one by one. It is shorter, and easier
   to change later.
4. **Give finished sizes** and let GPRO allow for the tool.
5. **Give a plate exactly one outside outline,** all the way through. Onshape refuses it
   otherwise.
6. **For a tube, decide all four sides:** cuts, none, or the same as the opposite side. If
   the stock is longer than the part, finish with a cut-off.
7. **Validate it and look at the drawing.** Fix what they show before saying it is done.
8. **Tell the person** what you made, the sizes you chose for them, and any warning left.

Claude: send all the operations together. Many small edits cost more and go wrong more often.

## Send it to Onshape

Claude can't do this step. The person opens the part in GPRO, checks it, and presses
**Onshape**. GPRO lists anything to fix first.

- **If the upload is refused, fix the part.** Don't redraw it by hand in Onshape.
- **Putting it into an assembly** is done in Onshape, by a person.

## Change it later

1. **Change the same part in GPRO.** Don't copy it or start again. GPRO marks it **Out of date**, and says
   what changed.
2. The person opens it, presses **Onshape**, then **Update in Onshape**. Claude can't do this step.

The part keeps its place in Onshape, so assemblies in the same document follow by themselves, and mates
stay on their holes. An assembly in another document needs a new version there, as for any part.

- **Keep the ids** of operations and points you don't mean to change: that is how a hole that moves is
  known to be the same hole.
- **Removing a hole that something is mated to** breaks that mate, and Onshape shows an error on it. Say so
  first.
- **If someone has changed the part in Onshape,** GPRO says so and asks before undoing it. Steps they added
  after GPRO's, such as a fillet, are kept.
- **Wrong season?** Move the part with its Season setting. Don't copy it.

## Delete a mistake

Claude can delete a part or a job it made by mistake, or one the person asks it to. A deleted part can be put
back: **Deleted parts**, at the bottom of the Parts page. A deleted job can't. Nothing in Onshape is deleted.

## Import one from Onshape

Claude can't do this step either. On GPRO's Parts page, open **In Onshape**, find the part and
press **Import**. Then check:

- **The material.** Onshape parts rarely have one set.
- **The drills.** GPRO picks a close one, so a size may differ by a few thousandths. A hole that
  suits none has no drill chosen.
- **What was left out:** countersinks, chamfers, and curves GPRO can't cut. The import page
  lists them.

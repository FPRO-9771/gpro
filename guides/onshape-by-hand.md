---
title: Onshape by hand
about: How Claude works in Onshape's own screens: 3D parts, drawings, assemblies.
when: Claude is working in Onshape's own screens, through the person's Chrome.
group: claude
order: 3
status: draft
---

For what [Making a part](making-parts.md) sends here: 3D parts, drawings, assemblies and
measuring. It uses no Onshape calls, but it is slow. Claude needs the Claude extension in the
person's own Chrome. To print a 3D part afterwards, see [3D printing a part](printing-parts.md).

**Works well:** folders, documents, tabs and names; measuring; drawings with suggested views;
Check interference. **Doesn't:** placing many exact holes, or drawing anything freehand.

## Before you start

- **Use the person's own Chrome,** signed in to Onshape. If two computers are connected, ask which one, and check
  that Onshape opens there. It has to stay awake, with Chrome open, until you are done.
- **Work in your own Chrome tab,** and in Onshape tabs nobody else is in. Others may be working in the same document:
  [Working together in Onshape](working-together.md).
- **Ask once, with the whole list of changes.** The yes comes from the person, never from another Claude.
- **Find out whether a script draws the part.** If one does, change the script, names too: a change made
  anywhere else is lost when it runs again.

## Always

- **Check the units first.** Many documents are in millimetres. Type the unit every time: `6 in`.
- **Look at the screen after each step.** One missed click puts every later one out.
- **Type only into an open box.** With none open, letters are shortcuts.
- **Work only in the team's documents,** never in anyone's personal ones.

## Shortcuts

| Keys | What |
|---|---|
| `shift+1`, `shift+4`, `shift+5`, `shift+6` | Front, right, top, bottom view |
| `shift+7` | Isometric view |
| `f` | Fit the part to the screen |
| `p` | Hide the default planes, so `f` fits only the part |
| `d` | Dimension, in a sketch |
| `e` | Make equal, in a sketch |

Click empty space before using one, and to clear a selection. Escape doesn't always clear it.

## Sketches

Draw everything roughly, make like holes equal, then dimension. To dimension: `d`, click the
shape, click a place, wait 2 seconds, type. Onshape opens a size box by itself only for the
first shape in a sketch.

## Drawings

- **Dimensions:** move the pointer **onto** the edge and wait a second before clicking. Pick
  outside corners for overall sizes. Near a hole the pointer snaps to its centre, so zoom in,
  pick the centre, then the edge.
- **Hole sizes:** use the diameter tool, `shift+d`.
- **Notes:** type under 20 characters at a time, with a pause between, or text is lost.
  `shift+Return` starts a new line. Finish with the green tick.
- **Scale:** right-click a view, View properties, and type it, such as `1:2`.

## Assemblies

- **Insert the same part as often as it is needed,** and put each one in its place.
  [One of each part](making-parts.md) says why.
- **Hold small hardware with one Group:** the spacers, their bolts, and a part they bolt to. If that part moves,
  they go with it.
- **Type `:errors` in the filter box** above the list of parts after each change. Errors inside a bought part
  aren't ours.
- **Measure the real thing first.** Click an edge and its length shows at the bottom right.
- **Read a maker's drawing carefully:** a dimension may run to the centre of a hole, not to the
  end of the tube.
- **After swapping a bolt, make its mates again.** They break with the old one.
- **Run Check interference** at the end. Tick **Show top level only** to leave out clashes
  inside bought parts. **It leaves out standard screws and nuts,** so measure those yourself.
- **Reload the page and look at the main assembly.** A change can look right in its own tab and wrong there.

## Export the model

For pictures, or for exact measurements of many parts. Onshape's own **Export** menu uses no calls.

- **Finish every change first,** so you export once.
- **Leave the tab open until the file is in Downloads.** It lands on the computer that Chrome is on: check that
  you can read that folder before you start.
- **A whole robot is hundreds of megabytes.** Choose the smaller format, and count a few parts in it afterwards.

## Leave it tidy

- **Save a named version before a big change and after it:** "Before new battery mount", "After new battery mount".
  The two together show what changed.
- **Renamed several parts?** Keep a list of old and new names. When left and right swap, the same name means the other part.
- **Put each new tab in its folder.** The [shop standards](standards.md) say which.
- **Delete test tabs when they have done their job,** such as a fit check. First make sure the assembly doesn't use
  the tab: right-click a part there, and **Switch to** names the tab it comes from.
- **Ask before deleting** a tab you didn't make.

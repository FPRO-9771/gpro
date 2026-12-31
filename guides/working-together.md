---
title: Working together in Onshape
about: How several people, and their Claudes, change one robot at the same time without losing work.
when: More than one person or Claude is working in the same Onshape document, or someone wants a branch, a merge or to go back to an old version.
group: robot
order: 9
status: draft
---

**Work in the same document, at the same time, each in your own tab.** Onshape is made for this: everyone sees each
change as it happens. Don't make a copy of the document, and don't wait for each other.

## One person to a tab

- **Look who is there first.** Onshape shows who is in each tab. If someone is, talk to them or choose another.
- **Why:** if two people change the same sketch or feature, the one who finishes last wins, and the other's change
  is lost.
- **A Claude counts as a person.** Tell it which tabs are its own, and tell it which are taken. It works in its own
  Chrome tab.
- **A script tab is one person's,** and so are all the parts it draws. One edit can change every one of them.

## Split the robot so tabs don't clash

- **One part to a tab,** or a few that belong together. The [shop standards](standards.md) say how tabs are filed.
- **Give each area its own assembly,** such as Chassis or Intake, in that area's folder. One person looks after each.
- **The main assembly only puts the areas together.** One person changes it at a time.
- **Agree on what the areas share** before splitting up: where they bolt together, and the space each one gets.

## When to use a branch

A branch is a second copy of the whole document to work in, which can be merged back. Most work doesn't need one. Use it for:

- an idea you may throw away, or
- a big change that would leave the robot broken for the others while you do it.

1. **Save a named version** in Main, such as "Before new intake".
2. In **Versions and history**, right-click that version and choose **Branch to create workspace**. Name it for the
   job: "New intake".
3. **Say which tabs you will change.** Nobody else changes those in Main until you have merged.
4. **Merge it back soon,** in days, not weeks. Ask everyone to close the document: Onshape won't merge while
   someone else has it open.
5. Open Main, right-click your branch and choose **Merge into current workspace**. Look at **Compare with base**. Then
   choose for each tab: take yours for the ones you changed, and **keep** Main's for the rest.
6. **Check the main assembly,** type `:errors` in its filter box, and save a version: "After new intake".

- **Drawings can't be merged:** one side's is kept whole and the other's is lost. Change a drawing in Main only.
- **Merged by mistake?** Use the link Onshape shows straight after to undo it, before anyone changes anything else.

## GPRO sees only Main

GPRO reads parts from Main and updates them there. Merge a branch before you import, print or update its parts.

## Going back

**Restoring an old version takes everyone's work back,** not only yours. Before you do, ask the others. If
only one thing went wrong, open the old version to look, and fix that thing in Main.

## Parts kept in another document

A part can be put in from another document, such as a gearbox used on two robots. It changes only when someone saves
a version there and then presses **Update** in the robot. That is safe but easy to forget, so keep one
robot in one document unless a part really is shared.

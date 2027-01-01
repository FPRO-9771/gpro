---
title: Writing a build guide
about: How to organize and write the guide the build team works from: sections, steps, detail and tone.
when: Writing, planning or checking a build guide or assembly instructions for a robot.
group: robot
order: 10
status: draft
---

Write for a student with a part in one hand: one small job at a time, plain words, exact numbers, and a picture for
every step. They read it on paper, in the shop. They know the CNC router and GPRO, and get lost when too
much comes at once. **(?)** marks a line a mentor still has to confirm.

## Before you write

1. **The design is frozen** and has passed its [design check](designing-a-robot.md).
2. **Agree on the outline** with the person who owns the project, before drafting.
3. **Finish one assembly completely,** and get it approved. Then it is the pattern for the rest. **(?)**
4. **Mark where pictures go:** "[Image: the four eye bolts on the side rails]". [Make them last](build-guide-pictures.md).
5. **Give circuit boards and soldering their own document,** and link to it. **(?)**

## The sections, in order

| Section | What it holds |
|---|---|
| **Cover** | Project, team, version, date, one strong picture |
| **Mission Objective** | Why we are building it and what it wins us. About 4 pages |
| **Document Overview** | A line on each section. Write it last |
| **Suggested Order of Work** | A bar chart with no dates: what can start now, and what follows what |
| **Print Colors** | A row for each color family, with a blank for the filament |
| **Assemblies, numbered** | Metal, then electronics, then wiring |
| **Experimental assemblies** | Numbered apart (S1, S2), so the main build never waits |
| **What the team decides** | Things left open on purpose |
| **Readiness Review** | The build, power off, first power-on, first drive |
| **Appendix** | The tools, and a link to the project's page in GPRO |

**The full parts list is in GPRO,** not in the guide: [What a project needs](project-list.md). Two lists soon disagree, and
then something is missed or bought twice. Put the assembly in each item's note there, and link the guide on the project's page. Each assembly still has its own short
list, for picking things up. If a count changes, change both.

## Every assembly has five parts

1. **Goals:** what it does, what "done" looks like, and a labeled picture.
2. **Parts List:** to cut, to print, to gather, and screws, with exact sizes and counts. Give the stock for cut parts.
3. **Fabrication:** for each piece, how many, the material or color, and its GPRO link.
4. **Assembly:** numbered steps.
5. **Readiness Check:** boxes to tick for things they can see or feel, then a Go / No-Go line.

Fabrication can start on day one for every assembly, by different people.

## What a step looks like

> **Step 4: Close the caps**
>
> **Parts:** 4 caps, 8 #10-32 x 2 socket head screws, 8 #10-32 lock nuts
>
> 1. Lay the matching cap on top of the camera.
> 2. Drop a screw through each end of the cap and the mount.
> 3. Put the lock nuts on underneath and tighten until the camera can't move. Don't squeeze it any harder than that.

- **The title starts with a verb,** and names one job.
- **The parts line** has everything to pick up, before the first action.
- **Three to five short actions.** More means two steps.
- **One picture,** on the same page.
- **Say how tight, how far, which hole:** "the 5th hole from each end", not "install securely".

## Detail and tone

- **Give the reason** when a step looks odd. Leave out what they know already.
- **Trust our own parts:** no "make sure it fits" for what we cut.
- **Mark what isn't known:** "[To verify: try this on one camera first]". Never guess, and never hide it.
- **Link to steps that change,** such as [3D printing a part](printing-parts.md). Don't copy them.
- **Plain, short and sure.** Explain a technical word the first time.
- **A light space-mission flavor** in headings only. The clear word wins. Don't name NASA.
- **Suggest, don't manage:** the team decides who does what.
- **Names, left and right, and sizes** are as in the [shop standards](standards.md). Say at the start of each Assembly
  that left and right are the robot's own, and have them tape FRONT, BACK, LEFT and RIGHT on the frame.

## Versions

Until sign-off it is 0.1, with "PRELIMINARY - NOT FOR BUILD" on every page. With each review copy, say which pages changed.

## Before you call it done

- Counts in the steps add up to the parts lists, and those to the project's list in GPRO.
- Every GPRO link opens the part it names. Every picture matches its step.
- No "[Image]" is left. Each "[To verify]" says who can settle it.
- Someone who didn't write it has read it all, next to the design.

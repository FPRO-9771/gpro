---
title: Shop standards
about: The sizes, screws, stock, names and folders we use unless someone says otherwise.
when: Choosing any size, material, screw, corner or name that the person didn't give, or organizing an Onshape document.
group: shop
order: 4
status: draft
---

What we use unless someone says otherwise. Using the same few sizes means the drill, the
screw and the stock are already in the shop.

**(?)** marks a value a mentor still has to confirm.

| | We use |
|---|---|
| Units | Inches |
| Screws | #10-32, socket or button head |
| A "bolt hole" or "screw hole" | 0.201", which clears a #10 **(?)** [Not settled](hole-sizes.md) |
| How bolt and screw holes are made | Always drilled, never milled. See [Hole sizes](hole-sizes.md) |
| Other holes | [Hole sizes](hole-sizes.md) |
| Bearing holes | The bearing's outside diameter, milled |
| Sheet | Aluminum: 1/8", 3/16" or 1/4" **(?)** |
| Tube | Aluminum, 2 x 1, 1/8" wall **(?)** |
| Outside corners | Rounded, 1/8" radius **(?)** |
| Hole to edge | At least one hole diameter of material left **(?)** |

**What is really in the shop** is in GPRO, under Settings: materials, drills and end mills,
with their speeds and feeds. If this page and GPRO disagree, go by GPRO and tell a mentor.

## Which way is front

- **Draw the robot with its front at the top** of the screen in Onshape's Top view.
- **Left and right are the robot's own,** as if you stand behind it and look forward.
- Swerve modules are front left, front right, back left and back right.

Set this on the first day. Everything named left or right depends on it.

## Names and folders

- **Say what it is and where it goes:** "Intake Pivot Arm", "Shooter Side Plate". Not "Part 1"
  or "test".
- **Use the same name** in GPRO and in Onshape.
- **No "v2", "old" or "draft".** Onshape keeps the history: save a named version there before a big change.
- **File it** in its robot's project in GPRO, which has the same name as the robot's Onshape document.
  In there, file it under the mechanism it belongs to: its category in GPRO, and a folder of tabs in Onshape.
- **Things that aren't for a robot,** such as a spoil board, go in a project of their own, such as Shop.

**Every robot's Onshape document is laid out the same way,** so anyone can find a part. GPRO shows the same folders.

| Where | What is in it |
|---|---|
| At the top, in no folder | The main assembly |
| A folder for each area, such as **Chassis**, **Battery**, **Cameras**, **Sensors**, **Raceways and cables**, **Intake** | Its parts and their drawings. Each part is in one tab only |
| **Scripts and imports** | Scripts, and files from other makers |

Use the same folder names for the parts listed in the assembly. When several people work on one robot, see
[Working together in Onshape](working-together.md).

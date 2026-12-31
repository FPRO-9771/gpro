---
title: Shop standards
about: The sizes, screws, stock, names and folders we use unless someone says otherwise.
when: Choosing any size, material, screw, corner or name that the person didn't give, or filing parts in GPRO or Onshape.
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

**GPRO and Onshape are filed the same way,** so a part is in the same place in both. Give a project and its
categories the names they have in Onshape:

| In GPRO | In Onshape | Example |
|---|---|---|
| Season | The folder the document is in | 2027 Pre-Season |
| Project | The robot's document | Sensor Validation Platform |
| Category | A folder of tabs in it | Raceways and cables |
| Part, to cut or to 3D print | A tab, or a part in one | R04 Front branch |

- **One project for each robot.** Things that aren't for a robot, such as the spoil board, go in **Shop**.
- **File a part by the area it is on,** not by how it is made or what it is made of.
- **Use a category that is there** before making a new one. Every project shares them, so renaming one renames it
  everywhere.

**Share folders, not documents,** so everyone on the team can open everything:

- **Made a new folder on the main FPro page?** Share it that day: **Share**, then **Classrooms**, **FPro**,
  **Can edit**. For a finished season, choose **Can view**.
- **Put every document in a shared folder.** It is then shared by itself. One left loose on the main FPro page
  can be opened only by the person who made it, until they share it.

**Every robot's Onshape document is laid out the same way,** so anyone can find a part:

| Where | What is in it |
|---|---|
| At the top, in no folder | The main assembly |
| A folder for each area, such as **Chassis**, **Battery**, **Cameras**, **Sensors**, **Raceways and cables**, **Intake** | Its parts and their drawings. Each part is in one tab only |
| **Scripts and imports** | Scripts, and files from other makers |

Use the same folder names for the parts listed in the assembly. When several people work on one robot, see
[Working together in Onshape](working-together.md).

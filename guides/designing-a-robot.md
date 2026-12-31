---
title: Designing a robot
about: The order to design in, the wire list, and the check to pass before anyone writes a build guide.
when: Planning or designing a whole robot or a large mechanism, routing wires, or deciding whether a design is finished.
group: robot
order: 8
status: draft
---

**Finish and check the whole design before anyone writes the build guide or makes a picture.** Every change after that
is made three times: in the design, the words and the pictures. **(?)** marks a line a mentor still has to confirm.

Several people on it? Read [Working together in Onshape](working-together.md) first.

## Order of work

1. **Set the directions and names,** as the [shop standards](standards.md) say. Changing left and right later means
   renaming everything. Make its Onshape document and its project in GPRO, with the same name.
2. **Place the big parts and leave space** for what comes later: bumpers, lifting points, the battery going in and out
   with its strap, hands and tools.
3. **List every wire,** as below, before drawing any raceway.
4. **Draw the raceways around the wires.** Every wire has a path from end to end, and every lid comes off.
5. **Put in every bolt with its nut.** Choose its length from what it clamps.
6. **Settle the choices that change parts:** screw sizes, connectors, fuses.
7. **Do the design check** below, with someone who didn't do the design.
8. **Freeze it.** Save a named version, "Design frozen for build guide". In its GPRO project, press **⋯**,
   then **Check Prints for Changes**, and get the latest of any that changed.
9. **Then [write the build guide](writing-a-build-guide.md),** and make its [pictures](build-guide-pictures.md) last.

**Keep experiments beside the main build,** so the robot can be built and driven without them.

## The wire list

One row for each wire. Count real wires: a red and black pair drawn as one cable is two to plug in.

| Column | Example |
|---|---|
| Wire | CAN cable 2 |
| From, and its connector | Front right module, 22 AWG inline connector |
| To, and its connector | Back right module, 22 AWG inline connector |
| Gauge and number of wires | 22 AWG, 2 wires |
| Raceways and openings, in order | R01, R21, R22, R14 |
| Length, with some to spare | Measured in Onshape, plus 6 in |
| Drawn from end to end? | Yes |

Add up the lengths for each gauge, and compare them with the rolls you will buy.

## Design check

If any line is a no, the design isn't finished.

**Layout**

- The front is at the top in Top view, and every left and right is the robot's own.
- Names match in Onshape, in GPRO and in any script that draws parts.
- There is a way to lift the robot, carry it and set it on blocks. Lifting hardware is rated for the load **at the angle
  it is pulled**: an eye bolt holds far less sideways than straight up.
- Bumpers fit on all four sides. The battery and its strap go in and out with everything else on.

**Wiring**

- Every wire is on the list and drawn from end to end, with a connector named at both ends and every join.
- Fingers and plugs fit at every connector. Every lid comes off, in build order, with nothing hanging over it.
- Cables clear screw heads and screw ends, not only parts.
- Power cables that cross metal are protected. Battery and breaker terminals have covers.
- Spare cable has a place to coil, away from the wheels.

**Fasteners**

- Every bolt is in the model with its nut, and ends no more than 1/4 in past it.
- A wrench or socket fits on every nut. No two parts use the same hole.
- Screws match the holes in bought parts. Check the maker's drawing.

**Finish**

- Small screws (M3 or #4-40) and fuses are chosen. **(?)**
- There is a list of the tools for each step.
- Check interference is clean, and screws and nuts were measured apart: it leaves out standard ones.
- Every part to be cut passes **Validate** in GPRO, which finds any without a drill or its speeds.
- Someone who didn't design it has compared the parts list, the wire list and Onshape.

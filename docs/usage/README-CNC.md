# The CNC Screen

How to work the CNC machine by hand from GPRO: move it, set zero, run the spindle.
Cutting a part's jobs from the screen comes later.

**The red E-stop on the machine is the safety system.** The Stop button on the screen
is a convenience. If anything looks wrong, hit the E-stop.

## Where it is

The **CNC** item at the top right of every page, beside your name. Its dot is green
when the machine is ready, blue while it cuts, amber when paused, red in an alarm
and grey when the shop laptop has not been heard from.

- **On the shop laptop** the CNC page has the controls.
- **On every other computer** it shows what the machine is doing, read-only. Nothing
  on another computer can move the machine.

If the shop laptop's page has no controls, it has not been set up: follow the link
on the page, or ask a mentor.

## The status bar

One big word says what the machine is doing: READY, MOVING, RUNNING, PAUSED, ALARM
or DISCONNECTED. Beside it is what is wrong, when something is, and one button for
what to do next (Unlock, Home, Resume).

**STOP** is always there and always works: it stops everything as gently as it can
and turns the spindle off.

A button that is greyed out cannot be used right now. Hold the mouse over it and it
says why ("Home first", "Clear the alarm first").

## Before you move anything

1. **Home** the machine if the bar says "Not homed". It goes to its corner and finds
   its switches. Until then the numbers are greyed out and marked "Position not
   trusted", and it only moves slowly.
2. Check the stock is clamped and nothing is in the way.

## Position

Each axis shows where the tool is, measured from work zero, in large numbers; the
small number under it is measured from the machine's own corner. X, Y and Z are in
inches, A in degrees.

**Zero X** (or Y, Z, A) says "the tool is at zero on this axis, right here". Jog the
tool to the corner of your stock, then zero X and Y; touch the top of the stock and
zero Z. A new tool needs a new Z zero.

## Jog

Pick a step (0.001, 0.01, 0.1 or 1 inch) and press an arrow: the machine moves that
far, once. Use small steps when the tool is near the stock.

**Hold to move** moves for as long as you hold the button and stops when you let go.

Jogging from the keyboard is off until you tick the box: the arrow keys move X and
Y, Page Up and Page Down move Z.

## Spindle

On and Off, at the speed in the box. **A pause does not stop the spindle.** The bar
says "Paused. The spindle is still on." Never reach in on a pause.

## Inputs

A light for each switch on the machine. Press a switch and its light comes on: that
is how to check one is working.

## If something goes wrong

| The screen says | What to do |
|-----------------|------------|
| ALARM, a limit switch was hit | Unlock, then Home. The machine has lost its place |
| ALARM, the E-stop is pressed | Find out why it was pressed. Twist the E-stop to release it, then Unlock and Home |
| DISCONNECTED | The control box is off or its cable is out. **The machine may still be moving: use the E-stop** |
| NO AGENT | The program on the laptop that talks to the machine has stopped. Use the E-stop if anything is moving, then tell a mentor |
| "Another tab is controlling the machine" | The CNC page is open twice. Use the other tab, or press Take control |

For a mentor helping from somewhere else: the Diagnostics tab has **Copy
diagnostics**. Paste what it copies into a message.

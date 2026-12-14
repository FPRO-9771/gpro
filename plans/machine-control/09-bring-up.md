# Plan 09: Bring-Up

**Status:** Not started. Stage A can begin when the PicoBOB arrives; the rest follows
the swap ([00-hardware.md](00-hardware.md)) · Part of [machine-control](README.md) ·
Done by Brian, at the machine. No students

## Where this sits

| | |
|---|---|
| What it tests | Everything below the contract, against the real board for the first time: the CNC half ([02](02-cnc-half.md)) and the mapper ([03](03-mapper.md)) |
| Where its fixes go | **Below the contract only:** `machine/grbl/` (parser, link, simulator) and `machine/mapper/` (translation, profile). Never `machine/server/`, the screen or the site |
| What says a fix was safe | The contract tests, run after every fix. Passing means everything above the line sees the same machine as before |
| If a fix will not fit below the line | Stop. It is a contract change: write down what was found and decide it on purpose ([contract.md](contract.md), rule 7). Then the fake machine, the contract tests and whatever above the line is affected change together |

## Goal

Find out how this board, wired into this machine, actually behaves; change the code
below the contract, and the simulator, until they match it; and tune the machine until
it homes, moves the right distance in the right direction on every axis, and runs its
spindle at the speed asked for. All from the command line, until the last stage.

**While the agent is not installed, or is stopped** (`python -m machine.server stop`):
only one program can have the USB port.

**Two command lines, used in this order at every stage:**

1. `python -m machine.grbl …` (the kit: `console`, `capture`, `replay`). Below the
   contract. Assumes nothing; shows what the board really says.
2. `python -m machine …` (`status`, `home`, `jog`…). Through the contract. Shows what
   GPRO will be told. Each stage's exit test is stated this way, because that is the
   view everything else was built on.

## Expect this to be harder than it looks

Budget several sessions, not an afternoon. Each of these is likely enough to plan for:

- **The board says things we did not predict.** Different status fields, different
  alarm and error numbers, extra messages, another welcome line. Certain, in some
  form. This is what the captures are for.
- **The wiring is wrong somewhere.** An adapter with two pins swapped, an input that
  never changes, a limit switch that reads backwards (`$5`), a motor that runs the
  wrong way (`$3`) or stutters (`$2`, pulse timing).
- **The switches do not work,** or X and Z sharing an input makes homing awkward.
- **The firmware build is wrong:** XYYZ instead of XYZA, or missing an option.
- **USB is fragile.** Noise from the VFD or the motors drops the connection when the
  spindle starts. Common on CNC machines; the cure is in cabling and grounding, and
  the mapper must report a dropped link as `disconnected` and recover either way.
- **The spindle's 0-10 V does not match the VFD:** wrong top speed, or it will not
  start at all.
- **Tuning takes time:** steps per unit, top speed and acceleration that the old
  drivers and motors will actually follow without losing steps.
- **Our own code is wrong** in ways the simulator could not show, because the
  simulator was written by the same hand from the same guesses.
- **The contract itself missed something.** The least likely and the most expensive,
  which is why it has its own rule.

## A second opinion

Our code and our simulator were written by the same hand from the same guesses.
Two things at the bench were not:

- **A stock sender on the laptop** (gSender or Universal G-code Sender; both run on
  a Mac). When the board does something odd, do the same thing from the stock
  sender. If it is odd there too, it is the board, the firmware build or the
  wiring; if not, it is our code. It is also a way to cut with GPRO's downloaded
  grblHAL programs if the season arrives before unit 10 is done. Only one program
  can have the port: stop the agent first.
- **grblHAL's own simulator** ([02](02-cnc-half.md)): the same firmware core with no
  hardware. If the real board and it disagree, the difference is in the build
  options or the hardware, not in grblHAL.

## The loop

Every stage is the same loop, and the plan is to go round it many times:

1. Run a step at the machine with the kit (`capture`, or `console` for anything odd).
2. Look at the same thing through the contract (`python -m machine status --watch`).
   If the kit shows the board did the right thing and the contract reports it
   correctly, next step.
3. If not: save the capture and the traffic log. Away from the machine, replay it
   (`python -m machine.grbl replay` for what was parsed, `python -m machine.mapper
   replay` for what the contract would have reported), and work out which it is:
   - **The parser did not understand the board** → fix `machine/grbl/`.
   - **The parser understood, but the contract reported it wrongly** (wrong state,
     wrong input name, wrong problem kind, position trusted when it should not be) →
     fix `machine/mapper/`, usually the profile.
   - **An action did not do what the contract says it does** → fix the mapper's
     translation down.
   - In every case **make the simulator behave the same way**, with the capture as a
     test, and run the contract tests: they must still pass.
   - **If it cannot be fixed in those places, stop** (see "Where this sits").

   Note the finding in [00-hardware.md](00-hardware.md) under "What was found".
4. Go back and run the step again.

A stage is finished when its exit test passes, not when its steps have been tried.

## Stages

### A. The bare board, on the bench (before the swap)

The PicoBOB on a USB cable, nothing else connected. grblHAL should run and answer; it
should even "move" (it counts steps with no motors there), so far more can be learned
here than it seems.

- Flash the XYZA build. `python -m machine.grbl ports`: note the USB identity.
- `console`: does it answer at all? Reset, `$I`, `?`.
- `capture`: all the "nothing moves" steps.
- Inputs: touch a jumper wire from each input pin to ground and capture it as that
  switch. This shows what a limit, an E-stop and a probe look like in the status
  report and as alarms, before any switch is wired.
- With nothing attached, the motion steps too: jog, jog cancel, feed hold, reset
  during a move, soft limits, homing against a jumper wire, and the program steps.
- Settings: write one, read it back, power-cycle, read it again (does it keep them?).
- The steps added on 14 December 2026: line numbers in the status report (`$10`);
  how far the lines taken in run ahead of the line carried out; silence during
  homing; closing the port mid-move with the cable left in; `$376` and an A move
  under `G20`.
- **On the shop laptop itself:** does its USB port keep its power when the laptop
  sleeps, and when the lid closes? Watch the PicoBOB's light. If it goes out, a
  closed lid mid-cut switches the controller off.

**Exit:** `replay` of the bench capture shows no line the parser does not understand;
through the contract, `status --watch` shows each jumpered input by its name, and each
alarm as the right problem kind, live. The simulator matches the capture.

### B. In the machine, motor supply off

After the swap. Logic powered, motors dead.

- `capture` the input steps again with the real switches: each limit by hand, then the
  E-stop. One press on X or Z shows as both.
- Is each switch normally open or closed? Set `$5` so that "not pressed" reads clear.
- Does the connection hold with the control box powered?
- **Box powered, PicoBOB dead.** With the breakout board on its 24 V and the VFD
  unplugged from the mains: pull the USB cable, and put a meter across the spindle
  relay's contacts. Open, or closed? Plug it back in and watch the relay while the
  PicoBOB starts. This is the everyday state of the machine (box on, laptop away
  or asleep), and the spindle must not be able to start in it. If the relay closes,
  it is a wiring fix before stage E.

**Exit:** through the contract, every switch and the E-stop shows under its name in
`status --watch`, and reads clear at rest. The profile's input names are final.

### C. The E-stop

The check in [00-hardware.md](00-hardware.md), "Before anything moves": what does the
button physically cut? It needs no motion from GPRO: a shaft turned by hand with the
motors holding, and the spindle started from the VFD's own keypad, both with the
USB cable out. The answer should already be known from the old card
([00-hardware.md](00-hardware.md), "Before swap day"). Recorded in the capture file. **Nothing in D or E is run, and
the kit will not offer its motion steps, until this is confirmed.** If the button only
signals the board, stop here and fix the wiring.

### D. Motion

Motor supply on. One axis at a time, starting slow, a hand on the E-stop.

- Enter the settings taken from Mach3 (steps per unit, top speed, acceleration,
  travel), converted to millimetres.
- A 0.1 inch jog: does it move, smoothly, and in the plus direction? If backwards,
  `$3`. If rough, `$2` and the pulse settings.
- A 1.000 inch jog measured with a rule, then a long one measured with a tape: steps
  per unit.
- Raise the speed in stages to the top speed; listen for missed steps. Then
  acceleration.
- **Stop the agent's process dead during a long move, cable left in** (`kill -9`, or
  the kit's "close the port" step). This, not the pulled cable, is where the
  machine carries on by itself. How far does it go? Does opening the port again
  reset the board?
- Jog cancel, feed hold, reset during a move: capture each. Where does it stop, and
  does the board still trust its position afterwards? This settles how the mapper
  does `stop`, and when it must report the position as not trusted.
- Limits: hard limits on, a slow move onto each switch. Capture the alarm.
- **Pull the USB cable during a long move** (and later, in stage E, with the spindle
  on). The contract says the machine may carry on; find out how far it goes and
  whether the spindle stays on. Write it in [00-hardware.md](00-hardware.md): it is
  what a student needs to be told about a dropped connection.
- Homing, one axis at a time (Z, then X, then Y), then soft limits on and a move past
  the edge.
- The A axis: direction, degrees per turn, and that homing does not wait for it.
  Mark it rotary (`$376`) and check that `G20` then `G0 A90` turns a quarter turn,
  not 25.4 times that.

**Exit:** through the contract, from power-on: `home`, then `jog` on each axis, ends
where it should, measured. Repeat ten times; home again; the position repeats. Each
of the contract's problems that can be made to happen safely (a limit, off the table,
the E-stop, a pulled cable) has been made to happen and was reported as itself.

**If the switches cannot be made to work,** homing is not going to happen this
week, and this stage must still be able to end. Then the exit is: the profile says
the machine cannot home; from power-on, `jog` on each axis ends where it should,
measured, ten times; work zero set by eye, then a square jogged out and back,
returns to zero. The policy's starting values were chosen for exactly this
machine, and nothing stops a move at the end of travel: say so in
[00-hardware.md](00-hardware.md).

### E. Spindle

- On at a low speed: does the relay close and the VFD start?
- At three or four speeds, compare what was asked for with what the VFD shows. Set
  `$30`/`$31` (and the VFD's own scaling) until they agree.
- **Does the USB link survive the spindle starting and running?** Leave it running,
  jog while it runs.
- Off; a stop turns it off; the E-stop turns it off.

**Exit:** asked-for speed and shown speed agree within a few percent across the range,
and the link has stayed up through a ten-minute run with motion.

### F. Settle

- `python -m machine settings --save`: the known-good set, committed
  (`machine/known_good_settings.json`). From now on `settings` lists anything that has
  drifted.
- The profile ([03](03-mapper.md)) holds what was learned: input names, the table of
  alarms and errors to problem kinds, and the capabilities this machine turned out to
  have (can it home, one axis at a time, a probe, the A axis, travel, top speeds).
- **Set the policy values** ([contract.md](contract.md), "Policy") from how the
  machine was to use: does a program need homing first, how far an untrusted jog may
  go. These are one-line changes and touch nothing above the line.
- Copy travel and top speeds into GPRO's machine settings. **Travel has one source:**
  what is measured here goes into both the agent's profile and GPRO's machine
  settings (X, Y, and Z), the same numbers ([README](README.md), "The table check").
- Decide whether a program should need the machine homed. If homing proved
  reliable, that policy value is what makes the table check possible for every cut.
- Replace the "first guess" tables in [03-mapper.md](03-mapper.md) with what is true.
- All captures committed; all tests green, the contract tests among them; the
  simulator behaves like the board for every step captured.
- Fill in "What was found" in [00-hardware.md](00-hardware.md).
- **The provisional amendments** ([contract.md](contract.md), "Provisional") each
  marked confirmed, changed or dropped, from what the captures showed.
- **A list of every contract change that was needed,** if any, and why. None is the
  hope; the list is how we learn whether the line was drawn in the right place.

### G. The screen meets the machine

The first time anything above the contract runs on the real board. Brian alone.

- Turn the site's machine-control setting to "on" ([05](05-gpro-site.md)) for this,
  and back afterwards if students are not ready for it.
- Install the agent on the shop laptop by the how-to page, as a student would, so the
  install line, the browser's permission prompt and "This is the shop laptop" are
  tried for real. Then open the CNC page on cnc.fpro.team.
- Do by screen everything that was done by command line in D and E: home, jog each
  axis by step and by holding, zero, spindle, stop. Press the E-stop; trip a limit;
  pull the cable.
- **Nothing in `machine/server/`, the screen or the site should need to change.** If
  something does, it is either a bug the fake machine should have shown (fix the fake
  too, so it cannot hide again), or the contract missed something (rule 7).
- Tune how hold-to-jog feels. That is the one thing expected to change above the line.

**Exit:** the screen and `python -m machine status` agree at every moment, and a
person can do a full manual session from the screen.

## Done when

- A cold start to a homed, correctly positioned machine works every time, from the
  command line.
- Every event we care about (each limit, E-stop, soft limit, each alarm, a dropped
  cable, a reset in motion) has been captured, is reported correctly through the
  contract, and is reproduced by the simulator.
- The spindle runs at the asked-for speed without disturbing the link.
- The CNC screen drives the real machine with no change above the contract, or the
  changes that were needed are written down.

Only then does [10-proving-gcode.md](10-proving-gcode.md) start.

## Tasks

- [ ] Stage A: bench capture; fixes; simulator matches
- [ ] Stage B: real inputs
- [ ] Stage C: E-stop confirmed, recorded
- [ ] Stage D: motion tuned, events captured, homing works
- [ ] Stage E: spindle
- [ ] Stage F: known-good settings, profile final, findings and any contract changes
      written
- [ ] Stage G: the screen on the real machine

## Open questions

- If the E-stop turns out only to signal the board, what is the fix: a relay on the
  motor supply?
- Do we keep hard limits on in normal use, given X and Z share an input (an alarm
  cannot say which)?

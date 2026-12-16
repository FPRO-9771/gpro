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

## One step for each guess

The code below the contract was written before the board was driven, so it holds
guesses. **Each has one small, separate step that asks the board that one thing,**
so that a surprise points at one place in the code. Run with the kit, and recorded:

```bash
python -m machine.grbl capture --list                 # every step, and which are done
python -m machine.grbl capture --only spindle_waits_for_moves
python -m machine.mapper replay <capture> --step spindle_waits_for_moves
```

"Desk" is what grblHAL's own firmware did (14 December 2026). It is the firmware's
core, not the PicoBOB's build, so every row is still run on the board.

| The guess | Step | Stage | Desk | If the board differs, change |
|-----------|------|-------|------|------------------------------|
| One bad line refuses every line after it, until an empty line | `wrong_line`, `program_bad_line` | A | Seen | `machine.py`, `_clear_error` |
| The line reached is `Ln:`, for lines sent with `N` | `line_numbers`, `program_many_short_moves` | A | Seen | `run.py`; `status.py`, `_line_reached`; `$10` |
| Leaving check mode restarts the board and keeps work zero | `check_mode` | A | Restart seen. Zero: to check | `machine.py`, `leave_check` |
| A dwell reports `Idle` and holds back its `ok` | `dwell` | A | Seen | `run.py`: when a program is finished |
| A hold during a dwell | `hold_during_dwell` | A | Held, and the dwell waited | `machine.py`, `pause`: it could send a hold there too |
| The board does not go quiet | `status_for_a_minute`: idle (A), motors on (D), spindle running (E) | A, D, E | Longest gap 0.19 s | Whether to build a "no reply" timer, and how long |
| Opening the port does not reset the board; the first reports give `WCO:` and `H:` | `status_after_opening` | A; again homed (D) | No reset; `WCO:` in the third report; `H:` not shown (homing off) | `status.py`: when the board's "homed" is believed |
| Each pin letter is the input the profile says | `input_x_limit`, `input_z_limit`, `input_y_limit`, `input_estop`, `input_probe` | A (jumper), B (switches) | Could not be tried | `profile.py`, `inputs` |
| The E-stop is alarm 10 with pin `E`; `$X` unlocks once it is released, or after a reset | `input_estop` | A, B | Could not be tried | `profile.py`, `alarms`; `machine.py`, `unlock` |
| A limit with hard limits on is alarm 1, position lost | `hard_limit_alarm`, `onto_limit_switch` | A, D | Could not be tried | `profile.py`, `alarms` |
| A hold is ignored during a jog; jog cancel ends it | `hold_during_jog`, `jog_cancel` | A, D | Seen | The `pause` rule stands either way |
| The stop byte slows to a stop, keeps the position, no alarm | `stop_byte_during_move` | A, D | Seen | `machine.py`, `stop` |
| A reset while moving loses the position, alarm or not | `reset_during_move` | A, D | Seen (alarm 3 once, none once) | `status.py`, `_restarted` |
| Feed override slows cutting moves, not rapids | `feed_override` | A, D | Seen | `run.py`, `override_bytes` |
| Homing one axis is `$HX`; the board is silent meanwhile; its `ok` comes at the end | `home_x`, `home_z`, `home_y`, `home_all` | D | Could not be tried | `machine.py`, `_home`; `profile.py`, `homing_order` |
| After homing Z, machine Z reads minus the pull-off: that is the top, for `raise_z` | `home_z` (its last report) | D | Could not be tried | `machine.py`, `raise_z` |
| A reset is what stops a homing; the stop byte may not | `homing_hold_and_reset`, `stop_byte_during_homing` | D | Could not be tried | `machine.py`, `stop` |
| Homing that fails is alarm 9; one that is reset, alarm 6 | `homing_fails`, `homing_hold_and_reset` | D | Could not be tried | `profile.py`, `alarms` |
| A jog past travel is error 15; a program line past it, alarm 2, position kept | `soft_limit` | D | Could not be tried | `profile.py`, `errors`, `alarms` |
| With the agent stopped and the cable in, the machine carries on | `close_port_during_move` | D | Carried on (a network port) | The `link_lost` sentence; [00](00-hardware.md) |
| A pulled cable switches the board off: motion ends, position lost | By hand | D, E | Cannot be tried | `sim.py`, `power_off`; the `link_lost` sentence |
| `A:S` in the report means the spindle is on; `S` is held to `$30` | `spindle` | E | Seen | `status.py`, the spindle; `$30` |
| A spindle command waits for the moves before it | `spindle_waits_for_moves` | E | Seen | `sim.py`; nothing in the mapper depends on it |
| The stop byte turns the spindle off | `stop_byte_with_spindle`, `stop_byte_move_and_spindle` | E | Seen, both | `machine.py`, `come_to_rest` (its `M5` is the fallback) |
| The spindle can be stopped during a pause and comes back on resume | `spindle_off_while_held` | E | Seen: `[MSG:Restoring spindle]`, on before the move | The `spindle_off` question ([03](03-mapper.md), "To settle at the machine") |
| In an alarm the board has stopped the spindle, and takes no `M5` | `spindle_in_alarm` | E | Could not be tried | `machine.py`, `spindle_off` |
| **Unit [11](11-places-and-probe.md):** a zero set at a machine position (`G10 L2`) reads back as that position | `zero_at_position` (it leaves X and Y zero at 0) | A; again homed (H) | Seen, 16 December 2026 | `protocol.py`; `machine.py`, `set_work_zero_at` |
| A probing move that touches stops there and says where | `probe_touches` (by hand) | H | Could not be tried: nothing to touch | `machine.py`, `probe_z_zero` |
| A probing move that touches nothing ends with no alarm (`G38.3`) | `probe_no_touch` | A (nothing wired), H | Seen, and its `ok` waits for the end | `machine.py`, `probe_z_zero`; `profile.py`, `alarms` |
| A probing move is refused when the probe is already touching | `probe_already_touching` (by hand) | A (jumper), H | Could not be tried | `machine.py`, `probe_z_zero` |
| The stop byte stops a probing move like any other | `stop_during_probe` | H | Seen | `machine.py`, `stop` |

**Not a question for the board,** so not a capture step: how slow the careful
speed feels on the A axis. Try `python -m machine jog a 90` at stage D, before
homing.

**A step that surprises** is handled by the loop below: save the capture, replay
it away from the machine, fix the one place named in its row, make `sim.py`
match, and put the capture in `tests/machine/captures/` so it stays a test.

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
- Every row marked stage A in "One step for each guess" above.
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
- **Every row of "Numbers GPRO is waiting for" (below) filled in and ticked:**
  travel, top speed, the spindle's range, the depth allowance, the rapid clearance,
  the edges of the table. **Travel has one source:** what is measured here goes
  into both the board's settings and GPRO's machine settings (X, Y, and Z), the
  same numbers ([README](README.md), "The table check").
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

### H. Work zero: places, the record and the probe

Added 15 December 2026, for [11](11-places-and-probe.md). After G, and only once
homing works. Stage D's exit asks only that home repeats; this is where it is
measured. Everything in unit 11 rests on one number, found first.

- **How well does home repeat?** Fix a dial indicator to the table against the
  spindle, in X. Home, `go_to` a spot against the indicator, note the reading.
  Home again, go there again. Ten times; then the same in Y and in Z. The spread
  is how exactly a saved place or a recorded zero comes back. Write it in
  [00-hardware.md](00-hardware.md). A few thousandths is good. Much more, and the
  switches are the thing to fix before students rely on this.
- **The same, across a power cycle** of the control box, and again the next day.
- **The probe's input.** Before this stage, at B: the capture's `input_probe` step,
  with the real probe plugged in. Is it lit when touched, or when not (the board's
  probe-invert setting)? Set `has_probe` in the profile.
- **The capture steps for unit 11's guesses,** the last five rows of "One step
  for each guess".
- **The first probing move is made onto something soft,** with a hand on the
  E-stop: the puck on a block of foam. Then on the table.
- **How well does the probe repeat?** Probe the same spot ten times; note the
  spread in the Z it sets.
- **The puck's height.** Probe on the bare spoilboard with a height of 0 entered.
  Without moving X or Y, take the puck away and jog Z down until the bit just
  grips a sheet of paper on the spoilboard. The work Z shown, less the paper
  (0.004 in), is the puck's height as a negative number. Enter it; probe again;
  the bit should now grip the paper at Z 0.004.
- **Probing speeds:** raise the first touch from the placeholder only if the probe
  has travel to spare (a puck with a switch does; a solid plate does not).
- **Save the places:** the tool change place; each fence position, with a piece of
  stock against the fence; the check mark, if one is drilled.
- **The whole story, once:** pick a place, probe, cut a proving program in air;
  press the E-stop part way; unlock, home, choose the last zero, probe, and run it
  again. It must trace the same path (`compare`).

**Exit:** the spread of homing and of the probe are written down, the puck's
height is entered, the places are saved, and a cut interrupted by the E-stop has
been started again on the same zero.

## Numbers GPRO is waiting for

Built with placeholders on 14 December 2026, so the checks could be made before the
machine could be reached ([07](07-gcode.md), "Checks before a cut"). Each is a
setting on the site; a job whose program goes past one is refused, with the reason,
before it is written. **Until these are measured the checks only catch a gross
mistake.** Fill them in at the stage named, then tick the row.

| | Setting (where) | Placeholder | Stage | How to find the real value |
|---|---------|-------------|-------|----------------------------|
| [ ] | **Max X, Max Y travel** (Settings > Machine) | As they are today | D | Home. `python -m machine settings` lists `$130` and `$131` in millimetres: divide by 25.4. Check them against the machine: `jog x <distance>` towards the far end in small steps until the soft limit refuses the next one, and read the machine position from `status`. Enter the smaller of the two numbers. If the board's own `$130`/`$131` are wrong, fix those first (`raw '$130=...'`), then `settings --save` |
| [ ] | **Max Z travel** (Settings > Machine) | 4.0 in | D | With **no tool in the spindle**: home, then `jog z -0.5` repeatedly towards the table until the soft limit refuses, or the spindle nose is an inch above the table, whichever comes first. The machine Z in `status` (as a positive number) is the travel. `$132` should say the same in millimetres |
| [ ] | **Top speed** (Settings > Machine) | 200 in/min | D | `python -m machine settings`: `$110`, `$111`, `$112` are each axis's top speed in mm a minute. Divide by 25.4 and enter the lowest of X and Y. (Z is slower, but nothing GPRO writes feeds Z fast; if a plunge rate in the library is ever above Z's top speed, validation will not catch it, so look once at the library's highest plunge rate against `$112`) |
| [ ] | **Slowest and fastest spindle speed** (Settings > Machine) | 0 and 24000 RPM | E | Fastest: `$30` on the board, and what the VFD's display shows at `spindle 24000`. Slowest: step down (`spindle 8000`, `6000`, `5000`, ...) and note the lowest speed the VFD holds steadily; `$31` should be set to it. **The library has drill speeds as low as 5000 RPM.** If the spindle's slowest is above that, every job that uses such a speed will now be refused by name: change those speeds in Settings > Materials |
| [ ] | **Depth allowance** (Settings > General) | 0.1 in | B or D | It is how far below the underside of the stock a tool may go. Measure what is under the stock: the spoilboard's thickness, less what is already cut into it. The allowance must be less than that, and more than the cut-through buffer plus the longest drill tip in the tool library (Settings > Tools, "tip compensation"), or drill jobs will be refused |
| [ ] | **Rapid clearance** (Settings > General) | 0 (rapids go to the surface, as today) | Before unit 10's air runs | Not measured, chosen: how far above the surface every rapid stops, the tool being fed the rest of the way. 0.05 in is a sensible value. **Setting it changes every program, in both dialects** (two more lines per cut, and the header lifts before it moves over work zero), so set it before the proving set is air-cut, and the programs proved are the programs cut |
| [ ] | **The edges of the table** (`machine/mapper/status.py`, `table`; no site setting) | A guess: machine positions run from minus the travel up to 0 on each axis | D | After homing, `python -m machine status` and read the **machine** line. Then jog each axis to its far end and read it again. If home is not 0, or travel does not run negative from it, change `table` in `StatusFolder` and its test. Then try the table check: `zero x y z` an inch from the right-hand end of X, and `run` any proving program wider than an inch. It must be refused, naming the right edge and by how much, with nothing moving |
| [ ] | **The puck's height** (Settings > Machine; unit [11](11-places-and-probe.md)) | Not set: Probe Z is refused until it is | H | Stage H, "The puck's height" |
| [ ] | **Longest distance down when probing** (Settings > Machine; unit 11) | 1.0 in | H | Chosen, not measured: far enough that a student need not jog close, short enough that a missed puck stops well above the table |
| [ ] | **Probing speeds and lifts** (`machine/mapper/profile.py`; unit 11) | 3 then 1 in/min; lifts of 0.08 and 0.5 in | H | Stage H, "Probing speeds" |
| [ ] | **Mach3's dwell unit** (nothing to set) | | Before the swap | In Mach3: Config > General Config, "Dwell in ms". If it is ticked, every spindle warm-up has been 2 milliseconds, not 2 seconds ([07](07-gcode.md), "Background") |

- **The agent makes the same checks with the board's own numbers** when a cut
  starts (`machine/precut.py`): top speed from `$110` to `$112`, the spindle's
  range from `$30`, `$31` and `spindle_range` in `machine/mapper/profile.py`
  (6000 to 24000, a guess). **A board with its settings as shipped refuses
  everything:** grblHAL's own simulator came with a top speed of 500 mm a minute
  and a spindle maximum of 1000 RPM, and the agent refused every proving program
  until they were raised. So set the board's speeds and spindle range (stages D
  and E) before the first program, and put the spindle's measured lowest speed in
  the profile as well as on the site.
- **One source for travel.** The numbers entered on the site are the ones the board
  holds in `$130` to `$132`. If they differ, the site refuses a part the machine
  would cut, or passes one it would not.
- After entering them, open the proving part on the site and check every job still
  validates.

## Done when

- A cold start to a homed, correctly positioned machine works every time, from the
  command line.
- Every event we care about (each limit, E-stop, soft limit, each alarm, a dropped
  cable, a reset in motion) has been captured, is reported correctly through the
  contract, and is reproduced by the simulator.
- The spindle runs at the asked-for speed without disturbing the link.
- The CNC screen drives the real machine with no change above the contract, or the
  changes that were needed are written down.

Only then does [10-proving-gcode.md](10-proving-gcode.md) start. **Stage H does
not hold it up:** proving the G-code needs none of unit 11, and H can be done
before, during or after it.

## Tasks

- [ ] Stage A: bench capture; fixes; simulator matches
- [ ] Stage B: real inputs
- [ ] Stage C: E-stop confirmed, recorded
- [ ] Stage D: motion tuned, events captured, homing works
- [ ] Stage E: spindle
- [ ] Stage F: known-good settings, profile final, findings and any contract changes
      written
- [ ] Every row of "Numbers GPRO is waiting for" measured and entered
- [ ] Stage G: the screen on the real machine
- [ ] Stage H: homing's spread measured, the probe proven, the puck's height
      entered, the places saved ([11](11-places-and-probe.md))

## Open questions

- If the E-stop turns out only to signal the board, what is the fix: a relay on the
  motor supply?
- Do we keep hard limits on in normal use, given X and Z share an input (an alarm
  cannot say which)?

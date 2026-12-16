# Plan: Machine Control

**Status:** Designed 13 December 2026; reworked the same day around the contract
below; reviewed 14 December 2026 (see "Review, 14 December 2026"). Units 01 to 03
and 07 are built (14 December 2026): the contract, the rules, the fake machine, the
contract tests and the command line (01); the CNC half and the bring-up kit (02;
grblHAL's own firmware runs on a desk, and what it showed is in
[02](02-cnc-half.md), "Found on the firmware on a desk"); the mapper (03); G-code
for the new board, proven on paper (07). The GPRO half (04) is built too: the local
API, and the install line that keeps it running on the laptop. **What bring-up and
proving the G-code cannot start without is now built.** On 15 December 2026 the
GPRO site (05) and the manual CNC screen (06) were built against made-up reports
and the fake machine. Of the eight build units only 08, the Cut button, is not
started; a ninth, 11 (work zero: saved places, the record of zeros, the probe),
was designed on 15 December 2026 and is built before it; two of its three
sessions are done (16 December 2026). Nothing has met the board. Parts are arriving; the swap is about a week
away. · **Priority:** 5

## Goal

GPRO talks to the CNC directly. First as a **bring-up tool** for the day the new
controller is wired in, then as the lasting **CNC screen**: manual control (jog, home,
zero, spindle) and, last, cutting a part's jobs with one Cut button, like a 3D printer.

## Where we are (16 December 2026)

**Picking this up again.** Everything built is committed and pushed on
`machine-control-plans`. Nothing is half done.

1. **Next to build: session 3 of [11](11-places-and-probe.md), the screen.** It starts
   with sketches of the Zero panel and the probe dialogue, for Brian to agree before
   either is built. Draw them to match the mockup's "CNC screen, manual controls"
   artboard, which has neither. Then [08](08-cut-button.md), the Cut button.
2. **Brian to say, whenever:** where the tool change place is; whether a tube fence has
   one zero or one for each end. Neither holds up the sketches.
3. **At the machine, when Brian is next there:** the puck (is there a clip or a second
   wire; does the button press down) and what is behind the Probe port
   ([00](00-hardware.md), "Before swap day"); and the three no-code tasks in the table.
   **Of those the browser trial matters most:** it decides whether the page these
   controls are on can be on the site at all.
4. **Before a local site is run from this branch:** `flask db upgrade`. The migration
   of 16 December (`e5b2c8d4f611`) has only been run on throwaway databases.

| Unit | State |
|------|-------|
| 01 The contract and the fake machine | **Built.** Eight small points settled in code wait for Brian's yes ([contract.md](contract.md), "Settled in building unit 01") |
| 02 The CNC half and the bring-up kit | **Built,** against our simulator and grblHAL's own firmware on a desk. Not yet against the board |
| 03 The mapper | **Built.** Passes every contract test on our simulator; driven by hand against grblHAL's own firmware. Not yet against the board ([03](03-mapper.md), "Built: what it found") |
| Waiting on Brian | Seventy-eight points across the contract and units 04, 05 and 06 ("Things to know", below); whether every cut is checked first |
| Checks before a cut | **Built** (agreed 14 December 2026): depth, rapids, spindle, feeds and Z travel on the site when a job is validated; the table check in the agent. The machine's numbers are placeholders until measured ([09](09-bring-up.md), "Numbers GPRO is waiting for") |
| To settle at the machine | Every guess the mapper made has one small step to run against the board ([09](09-bring-up.md), "One step for each guess"). Three questions wait for what those show: `spindle_off` while a program runs, the careful speed on the rotary axis, a board that goes quiet ([03](03-mapper.md), "To settle at the machine") |
| 07 G-code for the new board | **Built.** GPRO writes a grblHAL program for any job; all twenty proving programs are proven on paper to trace the Mach3 path, and each has been run on the fake machine, our simulated board and grblHAL's own firmware with `compare` passing ([07](07-gcode.md), "Built: what it found"). The proof was also run on all 219 real jobs: the same path in both dialects for every one, and 17 refused for an arc that is wrong as drawn |
| 04 The GPRO half | **Built,** both sessions: the local API on the fake machine, joined to the mapper on the simulated board; and living on the laptop (install line, start at login, kept awake, published under `/agent/`). The fifteen points of the first session are confirmed; fifteen of the second wait for Brian's yes ([04](04-gpro-half.md), "Built: living on the laptop"). The install line has run in a sandbox, **not yet on the shop laptop** |
| 05 The GPRO site | **Built** (15 December 2026): the machine-control switch, the machine key, the ops that receive status and cut history, the CNC menu item and pop-ups, the read-only CNC page, marking the shop laptop's browser, the how-to page, last cut on the part screen, a script of made-up reports. The real agent's reports reach a local copy of the site. Two things wait on others: the job's drawing on the CNC page (unit 08) and the how-to page's pictures and the browser's exact words (the trial). Thirty-four points wait for Brian's yes ([05](05-gpro-site.md), "Built so far") |
| 06 The CNC screen, manual | **Built** (15 December 2026) against the fake machine: the status bar with Stop, position and zeroing, jogging by steps, by a held button and by keyboard, the map, the spindle, the inputs, and the Diagnostics, Settings, Log and Console tabs. About half the states have been walked through in a browser; the rest, and twenty-one points for Brian's yes, are listed in [06](06-cnc-screen.md), "Built: what it found" |
| 11 Work zero: saved places, the record and the probe | **Sessions 1 and 2 of three built** (16 December 2026): the three contract actions on the fake machine, the mapper and grblHAL's own firmware on a desk; the record of zeros, from the agent to the site, and saved places. Next: session 3, the screen, which starts with sketches to agree. **The one home for everything about work zero.** Named fence positions and a tool change place in machine coordinates; every zero recorded against its part and offered again after an E-stop and a home; Z zero by a guided probe. Three new contract actions, and a short list of shared pieces each built once. Three sessions. Needs a machine that homes ([11](11-places-and-probe.md)) |
| 08 | Not started. **Next: the rest of 11, then 08,** the Cut button, whose Prepare step is made of 11 |
| The three no-code tasks ("Order", step 0) | Still to do, by Brian: the browser trial, what the E-stop cuts, and the simulator on the shop laptop (`scripts/grblhal_sim.sh build`) |

### Things to know (from building 05 and 06, 15 December 2026)

What came up in building 05 and 06 that is easy to miss. Each unit's own plan has
the full list under "Built".

**Changed outside the unit being built:**

- **A report's part and job ids are text now.** `ReportJob.part_id` and `job_id`
  were numbers; the site's ids are UUIDs. Changed in `machine/report.py`. No agent
  was installed anywhere, so nothing had to stay compatible.
- **The agent gained an op, `get_status_report`:** the report it sends the site, on
  request, so a page on the laptop draws the same shape live. The sixth op about the
  page; nothing about the machine.
- **A race in the agent was fixed** (`machine/server/agent.py`): a machine found
  busy was remembered as "being stopped" before the thread that stops it had
  started. One test in `test_joined.py` failed about one run in six for it.
- **All three change the agent's package, so its version.**

**Decided in a way that might surprise:**

- **The machine-control switch is its own mentors-only op,** not a field of
  `update_general_settings`: that op is open to every user, so a student's save
  could have turned control on.
- **The CNC status in the header is quiet, and at the right beside the user's
  name:** a small dot and a few words, no filled pill (Brian, 15 December 2026).
  **The mockup's own header shows a pill between Parts and Settings. The mockup is
  wrong there;** what Brian says overrides it.
- **"Go to work zero", in the mockup of the manual screen, is left out.** The
  contract has no such action; adding it is a contract change. (Now planned:
  [11](11-places-and-probe.md).)
- **The Console, and saving the board's settings, show only to mentors. That is a
  courtesy of the page, not a lock:** the agent does not know who is signed in.

**True now that was not:**

- **The real agent's reports reach a local copy of the site** with the machine key
  (unit 04's "Done when"). Tried with the agent on a fake machine.

**Not done, and it matters:**

- **`MACHINE_KEY` is not set on the Cloud Run service.** Until it is, every key is
  refused and no report is received.
- **The browser trial is still to do,** and it is worth more now: 06 put the
  controls on a page of the site. If a page on `https://` cannot call the agent,
  that page moves to the agent ([04](04-gpro-half.md), "First: the trial").
  Everything so far was tried from `http://localhost`, where no browser asks.
- **Not every state of the manual screen has been seen working:** paused and
  running, a limit switch, a failed homing, the spindle on, a second tab taking
  control, the Console, a jog button held with a real mouse
  ([06](06-cnc-screen.md), "Built: what it found").
- **The CNC page has no drawing of the job yet.** The report does not say which
  operation a program line belongs to; that comes with unit 08.
- **The how-to page has no pictures and not the browser's exact words.** After the
  trial.
- **Seventy-eight points wait for Brian's yes:** eight in
  [contract.md](contract.md), fifteen in [04](04-gpro-half.md) (the second
  session), thirty-four in [05](05-gpro-site.md), twenty-one in
  [06](06-cnc-screen.md).

**For whoever runs it next:**

- **Running the agent from a checkout writes to the real log folder**
  (`~/Library/Logs/GPRO Machine Agent/agent.log`) even with `--config` pointed
  elsewhere: only its settings move.
- **To see the site's pages with no agent:** `scripts/fake_machine_reports.py`.
  **To see the controls with a machine that misbehaves:** `scripts/fake_agent.py`.
  Both are described in `docs/architecture/README-OPS.md` and `README-UI.md`.
- **Flask keeps templates in memory** outside debug mode: restart the local site
  after changing one.

- **Where the work lives:** branch `machine-control-plans`, in its own worktree
  (`../generate-g-code-machine-control`), apart from everyday work on the site. It
  is not merged to `main` until it has been proven on the machine.
- **Tests:** `pytest tests/machine` (about 45 seconds: the mapper's run on
  real time); the site's side of the machine is in `tests/ops/test_machine_site_ops.py`
  and `tests/routes/test_machine_pages.py`; the proof on paper is `pytest tests/src/test_proving_set.py`. Two older tests in
  `tests/services/test_settings_service.py` fail for reasons that have nothing to
  do with this work.
- **To see the local API run:** `python -m machine.server --fake --site
  http://localhost:5000` (it refuses any request without that `Origin`).
- **To see it run:** `python -m machine --fake shell` (the fake machine, through the
  contract); `python -m machine --sim shell` (the mapper on our simulated board:
  every layer below the contract); `scripts/grblhal_sim.sh run`, then
  `python -m machine --port tcp://localhost:23230 shell` (the same, on grblHAL's
  own firmware) or `python -m machine.grbl console --port tcp://localhost:23230`
  (the raw console). In a shell: `zero x y z`, then `run job.nc`; afterwards
  `python -m machine compare job.run.jsonl job.nc`.
- How the code is built: `docs/architecture/README-MACHINE.md`.

### What the firmware on a desk changed

Running grblHAL's own firmware showed things the documentation did not
([02](02-cnc-half.md), "Found on the firmware on a desk"). Each has to be accounted
for somewhere. **The rows that name [03](03-mapper.md) are built** (14 December
2026) and each has a test; the rows for 07, 08 and 09 are still the list to work
from.

| Finding | Accounted for in | How |
|---------|------------------|-----|
| One bad line refuses every line after it; moves already taken in still run | **Before the run:** see "Catching a bad program before it runs". **During it:** [03](03-mapper.md), "Sending a program": stop, then send the empty line that clears the error | |
| 100 moves are taken in ahead of the tool | [03](03-mapper.md): the line reached comes from `Ln:`, never from the line sent. [08](08-cut-button.md): progress and time remaining use the line reached | |
| `Ln:` only for lines sent with an `N` number | [03](03-mapper.md): every program line is sent with its own line number as `N`. [07](07-gcode.md): the engine's grblHAL output must not use `N` words of its own | |
| A feed hold is ignored during a jog, and holds an idle board | [03](03-mapper.md): `pause` sends a hold only when the board says it is running; the rules already refuse it otherwise | |
| The stop byte stops gently with no alarm | [03](03-mapper.md): `stop` is the stop byte, not hold-then-reset. Simpler than the plan's first guess | |
| A reset mid-move sometimes alarms, sometimes not | [03](03-mapper.md): any reset during motion clears `position_trusted`, alarm or no alarm | |
| The board says `Idle` during a dwell | [03](03-mapper.md): a program is finished when its last line has been answered **and** the board is idle, never on idle alone | |
| Leaving check mode resets the board | [03](03-mapper.md): after a check, confirm work zero and the homed flag survived; bring-up measures it on the board | |
| The spindle maximum quietly caps `S` | [09](09-bring-up.md): read `$30` in the settings check; the profile's spindle range comes from it | |
| Switches, the E-stop and homing could not be tried | [09](09-bring-up.md), stages B to D: the capture's input and homing steps. `sim.py` is a guess there until then | |

### Catching a bad program before it runs

Asked by Brian, 14 December 2026: if one bad line refuses everything after it, with
the tool already in the stock, should something catch it before the program runs?
**Yes, and there are three places to catch it, each cheaper than a ruined part.**
The first two are already in the plan; the third is proposed.

1. **When the program is written** ([07](07-gcode.md)): the accepted-codes check
   (built: one of the checks before a cut) names any code not on the list the board is
   known to take, and the proving set has been checked by the firmware's own parser
   on a desk (in check mode on grblHAL's simulator; `grblHAL_validator` crashes).
2. **By the machine, moving nothing:** the contract's `check_program`. The board
   reads every line in check mode and reports the first it refuses, with its line
   number. On the firmware on a desk it caught a malformed line, an arc that does
   not close, and a cut with no feed.
3. **Proposed: the Cut button always checks first** ([08](08-cut-button.md)). Start
   means: check the whole program on the machine, and only if it passes, run it. A
   check takes seconds. To settle: it adds a wait to every cut, and leaving check
   mode resets the board, so it must be shown at bring-up that a check does not
   lose work zero.

4. **Does this cut, from this work zero, stay on the table?** (Brian,
   14 December 2026; **built**.) See "The table check" below. This one grblHAL's
   check mode does not do for us in a useful way, and only the agent can.

What none of these can catch, because it is not about the program at all: a limit
switch, a lost link, a work zero set in the wrong place on stock that is on the
table. For those the answer stays the same: the air run
([10](10-proving-gcode.md)) and the E-stop.

### The table check

**Agreed and built, 14 December 2026.** Two different questions, often confused:

| Question | Measured in | Who answers | When |
|----------|-------------|-------------|------|
| Is the part bigger than the machine? | The part's own coordinates, from work zero | The GPRO site: it has the program and the table's size | When a job is validated |
| Will this run, from this work zero, stay on the table? | **Machine coordinates:** where work zero is on the table, plus each point of the program | Only the agent: it alone knows where work zero is | At the moment of the cut |

- **The site answers the first.** Machine settings hold `max_x`, `max_y` and now
  `max_z`, and validation refuses a job outside them. That passes any part that
  fits the table, wherever the stock is clamped: a 10 inch part is fine with zero
  at the left edge of a 22 inch axis, and off the table with zero 15 inches in.
- **The agent answers the second,** before anything moves: the program's reach,
  added to where work zero is, against the edges of the table. Refused with the
  reason: "This cut would go 1.20 inches past the right edge of the table". It is
  part of the rule for `run_program` ([contract.md](contract.md), "The table
  check"), so the screen shows the reason like any other.
- **It only means anything once the machine has been homed.** Machine coordinates
  are measured from the home switches. Not homed, "machine X = 0" is wherever the
  axis was at power-on, and the sum says nothing about where the edges are.

| Machine | What is checked before a cut |
|---------|------------------------------|
| Homed, position trusted | The whole program's reach in machine coordinates against the table. Refused, with the edge and the distance |
| Not homed | Only the part's size against the table (on the site). The command line says how far the cut reaches from zero ("X 0 to 14, Y 0 to 9, Z -0.26 to 0.5") for a person to check by eye |

- **This is an argument for the stricter policy** on what a program needs ("homed as
  well", [contract.md](contract.md), "Policy"), if the limit switches prove to work
  at bring-up. grblHAL then guards the edges itself (soft limits), but line by line
  as the program runs, which is a failure in the middle of a cut. Checking the
  whole program first is the improvement.
- **One source for the table's size.** Bring-up measures travel
  ([09](09-bring-up.md), "Numbers GPRO is waiting for"). GPRO's machine settings and
  the board's own settings must carry the same numbers, not two copies that drift.

**The other checks the reader makes** ([07](07-gcode.md), "Checks before a cut"),
all beyond what grblHAL's parser looks at, and all made on the site when a job is
validated:

- the deepest Z against the stock's thickness plus an allowance, so a typo cannot
  drive the tool into the table;
- no rapid below the surface plus a clearance (a setting), except straight up out
  of a hole; with a clearance set, the engine feeds the last part of the way down;
- the spindle is on for every cut, and every `S` is inside the machine's range (the
  firmware quietly capped a speed that was too high, it did not refuse it);
- no feed above the machine's top speed;
- the program's whole range of Z inside the machine's Z travel.

## Read this first: the contract

**[contract.md](contract.md) is the centre of this plan.** It describes the machine in
GPRO's words, and it is the line between the code that knows GPRO and the code that
knows the controller board. Every unit below is on one side of it or the other, and
says which. Read it before building anything here.

```
   GPRO site · CNC screen
        │
   GPRO half      machine/server/      unit 04     knows GPRO; knows nothing of grblHAL
   ═════╪═════    THE CONTRACT         unit 01     machine/contract.py, machine/fake.py
   mapper         machine/mapper/      unit 03     translates
   CNC half       machine/grbl/        unit 02     knows grblHAL; knows nothing of GPRO
        │
     PicoBOB
```

## How this is planned

Nobody here has driven this board. We do not know for certain what it sends when a
limit switch closes, how it reports an E-stop, or whether every program GPRO writes
will run on it. And the machine cannot be reached for about a week. So:

- **All the code is built first,** in that week: above the contract against a fake
  machine, below it against a simulated board.
- **Then the machine is verified** by Brian alone, from the command line, and what
  that finds is fixed. Expect it to be harder than it looks: several sessions, and
  real changes to the code.
- **Those fixes land below the contract.** That is the whole point of it. The GPRO
  half, the site and the screen were built against the contract, not the board, so
  they should not need to change. Where a finding cannot be handled below the line,
  the contract changes, and that is a decision made on purpose
  ([contract.md](contract.md), rule 7).
- **What the board actually says is captured to files,** so the fixing can be done
  away from the machine, and every surprise becomes a test.
- **Students come in last,** when units 09 and 10 are done.

## The units

Numbered in the order they are done. Each is about one working session (01 and 04
are nearer two, and say where they divide), and each plan opens with **where it sits**: which side of the contract, what it may import,
what it is tested against, and whether verification is expected to change it.

### Build: this week, no machine

| Unit | Plan | What | Side of the contract | Tested against | Changes after verification? |
|------|------|------|----------------------|----------------|-----------------------------|
| 01 | [01-contract.md](01-contract.md) | **The contract and the fake machine.** `contract.py`, the rules for what is allowed, the fake, the contract tests, a command line | It is the line | Itself | Only by decision |
| 02 | [02-cnc-half.md](02-cnc-half.md) | **The CNC half and the bring-up kit.** Serial port, grblHAL protocol, simulator; a raw console and a guided capture of everything the board says | Below | The simulator | **Yes, expected** |
| 03 | [03-mapper.md](03-mapper.md) | **The mapper.** The contract implemented for a grblHAL board, with this machine's profile and the code that sends a program | Below (implements it) | The contract tests, on the simulator | **Yes, expected** |
| 04 | [04-gpro-half.md](04-gpro-half.md) | **The GPRO half.** The local API on the shop laptop, status reports to the site, install | Above | The fake machine | No |
| 05 | [05-gpro-site.md](05-gpro-site.md) | **The GPRO site.** Status on every page, a read-only CNC page, cut history, the set-up how-to | Above (sees only reports) | Made-up reports | No |
| 06 | [06-cnc-screen.md](06-cnc-screen.md) | **The CNC screen, manual.** Position, jog, home, zero, spindle, inputs | Above | The fake machine | Feel only |
| 07 | [07-gcode.md](07-gcode.md) | **G-code for the new board.** The engine's grblHAL output, a G-code reader, the proof on paper that it traces the same path as the Mach3 output, the proving set | Beside it: GPRO's engine | Tests in `tests/src/` | Yes, in the engine |
| 11 | [11-places-and-probe.md](11-places-and-probe.md) | **Work zero: saved places, the record and the probe.** Added 15 December 2026, so numbered last; **built before 08** | All three: three new actions, both implementations, and the screen | The contract tests; the fake machine | Below the line, yes: probing is a guess |
| 08 | [08-cut-button.md](08-cut-button.md) | **The Cut button.** Job mode on the screen | Above | The fake machine | No |

One more test joins the two sides before the machine is ever involved: the whole
agent, GPRO half on top of the mapper on top of the simulator, driven through its
local API (in unit 04's tasks, once 03 exists).

### Verify: at the machine, Brian

| Unit | Plan | What |
|------|------|------|
| 00 | [00-hardware.md](00-hardware.md) | **The swap.** New controller in the box, no wire cut |
| 09 | [09-bring-up.md](09-bring-up.md) | **Bring-up.** The kit from 02 against the real board: bare on the bench, then in the machine. Find out what it really does; fix below the contract; tune until it homes, jogs and spins correctly. Ends with the screen driving the real machine for the first time, then (stage H) with how well homing and the probe repeat, and the places saved |
| 10 | [10-proving-gcode.md](10-proving-gcode.md) | **Proving the G-code.** Every kind of cut from 07: checked by the board without moving, cut in air with its path recorded and compared, then cut in scrap. Ends with a cut from the Cut button |

### Order

0. **Before anything: the one-hour browser trial** ([04](04-gpro-half.md), "First: the
   trial"). It needs none of the code, and it decides where the CNC page lives, so
   it is better known now than after three units are built.
   Two more things belong here, because they need no code either and each can
   change the week:
   - **What the E-stop cuts,** found out on the machine as it is today
     ([00](00-hardware.md), "Before swap day"). If it only signals the card, a part
     has to be ordered before anything may move.
   - **Build the real grblHAL simulator** ([02](02-cnc-half.md), "The real grblHAL,
     on a desk"), so the CNC half is written against the firmware's own code and
     not only our reading of its documentation.
1. **01 first.** Everything stands on it. (The contract's shape was agreed on 13
   December 2026.)
2. 02, then 03. (04-08 do not need them: they need only 01.)
3. 04, 05, 06, 11, 08 in that order; 07 any time, since it touches only GPRO's
   engine.
4. If the PicoBOB arrives during the week: flash it and run stage A of 09 with the
   bare board on a USB cable. It should answer with nothing wired to it.
5. The swap, 09, then 10.

**If the week runs short,** this is a lot for one week. What bring-up cannot start
without is 01, 02 and 03; what proving the G-code cannot start without is 07. Those
four come first. 04, 05, 06, 11 and 08 are for students, who come last anyway, and can be
finished while bring-up is under way: the contract is what lets that happen without
the two getting in each other's way.

**Nothing students can see is switched on by a deploy.** The site has one setting for
machine control: off, status only, or on ([05](05-gpro-site.md)). It stays off until
Brian turns it.

## Background

- **Machine:** OMIO X8-2200L, 4 axes (XYZ plus the A rotary chuck), Jingrui VFD
  spindle, front-panel E-stop. Until now driven by Mach3 through OMIO's own USB card.
- **New controller:** an Expatria PicoBOB (RP2040) running grblHAL, on a DAOKI breakout
  board. Everything about it is in [00-hardware.md](00-hardware.md).
- grblHAL does all the timing-critical work (acceleration, arcs, step pulses, soft
  limits, homing). GPRO only sends plain-text G-code lines and reads the replies.
- GPRO runs on Google Cloud Run (`docs/deploy.md`); the machine is on a USB cable in the
  shop. A cloud server can't reach a USB device, so something must run on the shop
  laptop.

## Decisions

Made 13 December 2026 with Brian. Those marked **(open)** are still being decided.

1. **A Python program on the shop computer owns the USB port.** Not the browser's Web
   Serial.
   - The machine code is Python, tested with pytest.
   - A cut keeps running if the browser tab closes or the screen sleeps.
   - It works from a command line, before any screen exists.
   - The shop laptop is likely an older Mac on macOS Monterey 12.7, where Chrome no
     longer updates.
2. **The agent is its own package and depends on nothing in GPRO's web side.**
   `machine/` imports no `web/` and no Flask. It has its own errors. The GPRO half
   (04) is where it meets GPRO's op shapes.
3. **The site's own pages call the agent directly (agreed 13 December 2026).**
   - Students use cnc.fpro.team on the shop laptop like on any other computer. One
     address. The CNC screen is an ordinary GPRO page; its script calls the agent's
     local API at `http://localhost:8765`. **The agent serves no pages,** only that
     API, and answers only to cnc.fpro.team.
   - Browsers allow this through a permission, like the camera's: the first time, the
     browser asks whether cnc.fpro.team may connect to apps on this device (Chrome
     from version 142, Firefox from 151). Only the shop laptop ever needs it, and we
     choose its browser: **Chrome or Firefox. Safari is not supported there.** Prefer
     whichever still gets updates on that Mac. **On macOS Monterey that is Firefox:**
     current Chrome needs macOS 13, current Firefox runs on macOS 10.15 and later
     (checked 14 December 2026). A browser older than those versions does not ask;
     it simply allows the call.
   - **To be proven first:** a one-hour trial on the shop laptop's own browser is the
     first task of unit 04. If it fails, the fallback is the agent serving the CNC
     screen itself at `localhost:8765`, with links to and from the site.
   - Motion never goes through the cloud. A command from the page reaches the agent in
     about a millisecond and does not depend on the network.
   - **Working with no internet is a version 2 goal, not a promise of version 1.** The
     page comes from the site, so it needs the site to load. A cut in progress keeps
     running regardless, because the agent runs it, not the browser.
   - Earlier ideas, set aside: the agent passing the whole site through at one local
     address; the agent serving a self-contained screen.
4. **macOS first, but nothing may assume it (agreed 13 December 2026).** Only the
   macOS version is built now. Everything that differs by operating system sits
   behind one small interface ([04](04-gpro-half.md), "Operating systems"), and a
   test keeps it there, so that moving to Windows or Linux later is one new file and
   one install script, not a search through the code.
5. **Only the shop laptop controls the machine.** Every other computer sees live
   status read-only. The cloud site has no way to send a command to the machine, by
   design. No remote Pause or Stop.
6. **Live status is kept in server memory, not the database.** The database only gets
   one row per cut.
7. **One CNC screen, two ways in:** the CNC menu item (manual) and a Cut button on a
   part's job (job loaded). The same components, read-only on other computers.
8. **The red E-stop at the machine is the safety system.** On-screen Stop is a
   convenience. **Nothing moves under GPRO's control until it is known what the E-stop
   cuts** ([00-hardware.md](00-hardware.md), "Before anything moves").
9. **AI never moves the machine.** Machine actions never go on the MCP allow list
   (`plans/mcp-access.md`); reading status may, later.
10. **No automatic updates of machine code (agreed).** The agent says when a newer
    version exists; a person updates it by running the install line again, with the
    machine idle.
11. **A contract between the two halves of the agent** ([contract.md](contract.md)),
    so that what is learned at the machine changes only the code below it.

## Review, 14 December 2026

The plans were read through for gaps and the doubtful points checked against
grblHAL's source and wiki, the PicoBOB's firmware pin map, and the browsers' own
pages. What was found is written into the units; this is the index.

**None of it has been tested on the board.** What the review changed in the
contract is provisional: proposed from documentation, to be confirmed, changed or
dropped at bring-up ([contract.md](contract.md), "Provisional").

| Finding | Where it now lives |
|---------|--------------------|
| The E-stop probably only signals the card; and the check could not be done as written (it needed motion, which it forbade) | [00](00-hardware.md), "Before swap day" and "Before anything moves"; [09](09-bring-up.md), stage C |
| The PicoBOB is powered by the laptop's USB: a pulled cable or a sleeping laptop kills the controller. The machine carries on only when the agent dies with USB still powered | [00](00-hardware.md), "What this choice means"; [contract.md](contract.md), "How actions behave"; [09](09-bring-up.md), stages B and D |
| Holding a jog button must not be one long jog: if the agent died, the board would finish it | [contract.md](contract.md), `jog`; [04](04-gpro-half.md), "Who may call it" |
| A program that fails must leave the spindle off and nothing still moving | [contract.md](contract.md), "Running a program"; [03](03-mapper.md) |
| The board's `ok` means "queued", not "done": the line reached, and "finished", need care | [contract.md](contract.md), "Running a program"; [03](03-mapper.md), "Sending a program" |
| A hold cancels a jog and is ignored during homing, so `pause` is for programs and plain moves only | [contract.md](contract.md), the actions table |
| The board answers no status request while homing | [contract.md](contract.md), "The status"; [03](03-mapper.md) |
| Work zero is per axis; a new tool needs a new Z zero; what the flags are after the agent restarts | [contract.md](contract.md), "The status"; [08](08-cut-button.md), "Prepare" |
| A board state outside the six | [contract.md](contract.md), "States" |
| The warm-up dwell is already written in seconds; only hold times are in milliseconds | [07](07-gcode.md), "Background" |
| The A axis in inch mode (`$376`); arc end points | [07](07-gcode.md); [09](09-bring-up.md), stage D |
| The real grblHAL core runs on a desk, and has a program validator | [02](02-cnc-half.md); [10](10-proving-gcode.md), level 2 |
| A stock sender on the laptop, as a second opinion and a way to cut | [09](09-bring-up.md), "A second opinion" |
| Bring-up's exit assumed homing works | [09](09-bring-up.md), stage D |
| What the agent package holds; the installer's question; routes without a login; a cut that ends with no internet | [04](04-gpro-half.md); [05](05-gpro-site.md) |
| A pause leaves the spindle running | [06](06-cnc-screen.md); [08](08-cut-button.md) |

Sources: [grblHAL/Simulator](https://github.com/grblHAL/Simulator); grblHAL core
(`gcode.c`, `settings.h`, `alarms.h`, `errors.h`) and its wiki
([Report extensions](https://github.com/grblHAL/core/wiki/Report-extensions),
[For sender developers](https://github.com/grblHAL/core/wiki/For-sender-developers));
the grbl 1.1 wiki ([Interface](https://github.com/gnea/grbl/wiki/Grbl-v1.1-Interface),
[Commands](https://github.com/gnea/grbl/wiki/Grbl-v1.1-Commands),
[Jogging](https://github.com/gnea/grbl/wiki/Grbl-v1.1-Jogging));
`boards/picobob_map.h` in [grblHAL/RP2040](https://github.com/grblHAL/RP2040);
Chrome's [Local Network Access](https://developer.chrome.com/blog/local-network-access)
page.

## Related material

- Architecture proposal with diagrams (Claude Doc):
  https://claude.ai/artifact/CR52dQ4DURUKXBkmz8bApS
- Clickable mockup of every screen: https://claude.ai/artifact/YBZKcfAd2zYtTqrHEcVPe6

Both were drawn before the revisions above.

## Open questions

Each unit lists its own.

- **Shop laptop:** which Mac model? USB-C, or only USB-A (the ordered cables are USB-C
  to USB-C)? Brian has the likely laptop to hand (14 December 2026), so the trial,
  the simulator build and the install line can all be tried on it before the swap.
- **If the season starts before unit 10 is done,** how are parts cut: back to Mach3
  (the 15-minute revert), or a stock sender with GPRO's downloaded G-code
  ([09](09-bring-up.md), "A second opinion")?
- **Who may use the CNC screen:** anyone signed in, or mentors only at first? The
  site has had users and mentors since 14 December 2026 (`web/auth.py`), so
  "mentors only" is now one check on the page.
- **A phone or tablet pendant someday?** It would mean the agent listens beyond
  `localhost`. Not in scope.

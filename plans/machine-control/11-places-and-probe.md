# Plan 11: Work Zero: Saved Places, the Record and the Probe

**Status:** Designed with Brian, 15 December 2026; reorganised the same day so
that everything about work zero is in this one plan, built from a few shared
pieces ("One of each"). Sessions 1 and 2 of three are built (16 December 2026). **Numbered 11 because it was added after the
others; it is built before [08](08-cut-button.md),** whose Prepare step is made of
it · Part of [machine-control](README.md) · Builds on 01, 03, 04, 05 and 06

## Where this sits

| | |
|---|---|
| Side of the contract | **All three.** Three new actions in the contract (a change made on purpose, rule 7); the mapper and the fake machine implement them; places, the record of zeros and the screens are above |
| Tested against | The contract tests, on the fake machine and on the simulator; the screens on the fake machine |
| After verification at the machine | **Yes, below the line:** what the board says when a probe touches, or does not, is a guess until bring-up. Above the line, only numbers (the puck's height, probing speeds) |
| Needs | **A machine that homes.** Everything here except probing is measured from the home switches. On a machine that cannot home, none of it is offered, and zero is set by eye as today |

**This plan is the one home for work zero.** Other plans say only where they use
it:

| Plan | What it keeps |
|------|---------------|
| [contract.md](contract.md) | The actions and their rules, once built. Until then, a pointer here |
| [06](06-cnc-screen.md) | The manual screen as built. This unit adds its Zero panel |
| [08](08-cut-button.md) | Prepare, as a list of this unit's pieces in order; a cut record points at the zero it was cut at |
| [09](09-bring-up.md) | Stage H: the measuring |

## Goal

Setting zero stops being a thing a student does by eye and by feel every time.

- **Saved places:** named spots on the table (each fence position, the tool change
  place), kept in machine coordinates. Setting X and Y zero is picking one.
- **The record:** every zero that is set is written down, against the part. After
  a bump, an E-stop or a stalled cut, the answer is: home, "Use this part's zero",
  start again. The same record carries X and Y from a part's drill job to its cut
  job.
- **The tool change place:** one button lifts the spindle and brings it to where a
  bit is easy to change.
- **The probe:** Z zero is found by the machine, through a short guided dialogue,
  before any cut.

Together: a part with three tools is clamped once and zeroed once in X and Y. For
each tool: Change tool, probe, Cut.

## Background

- Students bump things, click things and hit the E-stop. "Let's just start again"
  must be quick and must land on exactly the same zero.
- A work zero is, to the board, a distance from the machine's home. **After
  homing, the same numbers mean the same spot on the table,** to within how well
  the home switches repeat. That number is the precision of everything here, and
  bring-up measures it ([09](09-bring-up.md), stage H).
- The board keeps its own work offset through a power cut. The contract does not
  trust it, on purpose ([contract.md](contract.md), "What the flags are when the
  agent starts"): a number that survived says nothing about whether the stock is
  still there. What is added here is a record with a time and a part beside it,
  offered to a person, who decides.
- **X and Y are about the stock. Z is about the stock and the bit.** A different
  bit sticks out of the collet by a different amount, so Z is found again for
  every tool, and after a crash (a bit that hit something may have slid up the
  collet). X and Y carry over.
- **The probe is a puck:** a black base with a silver button on top (Brian, 15
  December 2026). It is put on top of the stock. It has never been used here. What
  the makers' pages say of the one supplied with this machine (found 16 December
  2026, read as search extracts, not yet checked against ours):
  - It plugs into the **Probe port on the front of the control box**.
  - **It has a clip that goes on the bit.** The bit touching the puck completes a
    circuit. Brian thinks the button also presses down; if so that is only give,
    and the clip is still needed.
  - "DO NOT use the probe" unless touching the clip to the puck lights the input
    first: without the circuit the machine does not stop.
  - Start about 0.75 in or less above it. Measure its thickness yourself.
  - A machine that is not grounded can make the probe misbehave, and one team
    reported random stops from it.
  - Sources: [WCP, Setting A Zero](https://docs.wcproducts.com/omio-cnc-router-x8-usb/basic-operation/basic-operation/setting-a-zero);
    [OMIO, Z-probe guide](https://www.omiocnc.com/updates-guides/z-probe-auto-tool-zero-guide.html);
    [OMIO, FAQ](https://www.omiocnc.com/tech-faq.html).
- The mockup was drawn before any of this. It shows "Go to work zero" on the
  manual screen (left out of 06 for want of an action). It has no artboard for
  places or probing: sketch those and agree them before building the screens.

## One of each

The features look like five. They are made of two ideas and a handful of pieces,
each built once. **This table is the design; the tasks below build it in this
order.**

**Idea 1: a zero is a machine position, wherever it came from.** A fence place,
the part's zero from Tuesday, and the last zero before the E-stop are all "X and Y
zero are at these machine coordinates". One action sets any of them.

**Idea 2: going somewhere is going to a machine position, whatever is there.**
The tool change place, work zero and the check mark are all one move.

| Piece | Where | Built once, used by |
|-------|-------|---------------------|
| **Where work zero is** (machine position less work position, per axis; nothing unless homed and trusted) | `MachineStatus.work_zero()`. The status report carries its answer | The table check (`machine/precut.py` works it out for itself today), the record of zeros, the map (`controls.js` works it out for itself today), Go to work zero |
| **"The machine knows where it is"** (homed and position trusted) | `MachineStatus.knows_position` | `raise_z`, `go_to`, `set_work_zero_at`, the stricter program policy, the table check, the fake's edge guard. Written out in four places today |
| **"On the table"** (a machine position inside `capabilities.table`) | `past_edge` in `machine/rules.py` | `go_to`, `set_work_zero_at`, the fake machine's edge guard. The table check keeps its own sum: it is in `src/utils/program_checks.py`, which the site uses too and which may not import `machine/` |
| **`set_work_zero_at`** | Contract action | Picking a place; using the part's zero; using the last zero |
| **`go_to`** (lift, then travel) | Contract action; in the mapper it is `raise_z` followed by one move | Change tool; Go to work zero; the check mark; later, a fixed probe |
| **`probe_z_zero`** | Contract action | The probe dialogue, on the manual screen and in Prepare |
| **A zero record** (`WorkZero`): where zero is, when, how it was set, for which part and tool | One shape in `machine/report.py`; one table on the site | The part's zero, the last zero, the zero a cut was made at, "New tool: set Z again". Four separate stores in the first draft of this plan |
| **The zero recorder** | One function in the GPRO half that every way of setting zero ends in: do the action, read where zero now is, make the record, keep it, send it | Zero by eye, at a position, by probe. So no way of setting zero can forget to record it |
| **The outbox** | One small store in the GPRO half for records the site has not yet taken, sent again until it has | Zero records now; cut history in [08](08-cut-button.md), which planned its own |
| **`MachinePlace`** | One table on the site, with a kind | Fence zeros, the tool change place, the check mark; later, a fixed probe |
| **The Zero panel** | One JS module in `static/js/machine/` | The manual screen; Prepare in 08, which hands it one more choice (the part's zero) |
| **A place button** ("go to this place", gated by `go_to`) | One small JS piece | Change tool, Go to work zero, Check mark |
| **The stepper** (one step on screen, each with words, what the status must show to go on, and a confirm) | One JS module | The probe dialogue; the steps rail and Prepare in 08 |

What this rules out:

- **No "restore" action or op.** Using a remembered zero is `set_work_zero_at`
  with the remembered numbers. The page has the numbers (from the site, or from
  the status report) and passes them with a few words on where they came from.
- **The agent does not know what a place is,** or which place is for tool changes.
  It is handed coordinates. Places are the site's.
- **No setup id.** Jobs cut from one clamping have the same X and Y in their zero
  records, because the numbers were carried, not measured again.
- **No memory in the GPRO half of "which tool Z was zeroed for"** apart from the
  current zero record, which says.

## Scope

In: the pieces above; all of it working on the manual screen.

Out:

- Prepare, and pointing each cut record at its zero: [08](08-cut-button.md).
- **A probe fixed to the table:** see "Later".
- Finding X and Y by probing an edge of the stock.
- A zero for the A axis.

## Approach

### The contract: three actions

Additions, not changes to anything that exists. `CONTRACT_VERSION` goes up.

| Action | Does | Allowed when |
|--------|------|--------------|
| `set_work_zero_at` (axis and machine position, for one or more axes) | Zero is **there**, wherever the tool is now. Nothing moves | `ready`; the machine knows where it is; each position on the table |
| `go_to` (machine X and Y) | Lifts Z to the top, then travels to that X and Y. Z stays at the top | `ready`; the machine knows where it is; the spindle off; the place on the table |
| `probe_z_zero` (height of the puck, longest distance down) | Feeds Z down until the probe touches, backs off, touches again slowly, sets Z work zero that height below the touch, then lifts clear of the puck | `ready`; the machine has a probe; the probe not already touching; the spindle off |

- **`set_work_zero_at` and `go_to` need homing as a fact, not as policy,** like
  `raise_z`: a machine position means nothing otherwise.
- **`probe_z_zero` does not need homing.** It works from where the tool is. So a
  machine whose switches never work still gets a probed Z.
- **`probe_z_zero` is one action, not "probe" then "set zero".** If the agent dies
  half way there is no touch waiting to be used. If nothing is touched, nothing is
  set, and Z's `work_zero_set` is as it was. The puck's height is passed in: the
  machine does not know what a puck is.
- `go_to` and `probe_z_zero` are plain moves: `moving`, then `ready`; `pause` and
  `stop` apply. `set_work_zero_at` sets `work_zero_set` for its axes, as
  `set_work_zero` does.
- Two new problems: `probe_no_touch` ("The probe touched nothing in 1.00 inch.
  Nothing was set") and `probe_touching` ("The probe is already touching").
- **No new field in the contract's status.** Where work zero is can be worked out
  from it (the first row of "One of each").
- **The fake machine** gains a probe that can be made to touch at a height, never
  to touch, or to be touching already. **The mapper:** `G10 L2` for
  `set_work_zero_at`; `raise_z` then a move in machine coordinates for `go_to`; a
  probing move (`G38.3`, believed not to alarm when nothing is touched) for
  `probe_z_zero`. Each of those is a guess with its own capture step
  ([09](09-bring-up.md), "One step for each guess").

### A zero record

Decided with Brian, 15 December 2026: **the zero is written against the part, in
the database.** Whoever cuts the part's next job chooses to use it or ignore it.

- **One shape, `WorkZero`:** an id; the machine position of zero in X, Y and Z
  (each only if set); when; how X and Y were set (a place's name, by eye, or
  carried from an earlier record); how Z was set (probe or by eye) and with which
  tool; the part and job, if a job was loaded; which agent.
- **One table on the site of the same name. A row is never changed.** Setting any
  axis makes a new record that carries the other axes over from the one before.
- **"The part's zero" is the newest record for that part.** So the history comes
  free, and the part itself is not edited: no new version, no "modified" date.
- **A cut record points at the zero it was cut at** (`MachineRun.work_zero_id`,
  filled in by [08](08-cut-button.md)).
- **A zero set with no job loaded is a record with no part.** It is sent like any
  other. "The last zero" on the manual screen is the newest record the agent
  holds, whatever it was for.
- **The database is the record; the laptop holds what it has not yet sent,** and
  the newest one. One op on the site, `record_work_zero` (machine key), safe to
  receive twice.
- **When the position is lost** the zero is gone from the machine, and the newest
  record is what is offered to get it back.

**How it is offered:**

- **Never applied by itself.** When a job of that part is loaded on a homed
  machine: "Use this part's zero: set Tuesday at 3:42 pm, at Tube fence, left, for
  job 1". Beside it, always: set a new one. Only a person knows whether the stock
  has moved.
- **No time limit.** A part clamped on Tuesday and finished on Thursday keeps its
  zero. If the record is from an earlier day, using it asks first: "Is the same
  piece still clamped where it was?"
- **It gives back X and Y. Z is probed again.** Probing takes twenty seconds and
  catches a bit that slid in the collet. (With no probe, the old Z is offered too,
  for the same tool only, with the warning in words.)
- **Z is needed again** whenever the record's Z tool is not the loaded job's tool.

### Saved places (the site)

- One table, `MachinePlace`: a name, a kind, machine X and Y in inches, who saved
  it and when, and which agent it was saved from.

  | Kind | How many | For |
  |------|----------|-----|
  | `zero` | Any number | A spot where the corner of a piece of stock sits: "Tube fence, left", "Sheet corner" |
  | `tool_change` | One | Where the spindle goes for a change of bit |
  | `check` | One, optional | A mark fixed to the table (a small drilled hole). Go there and look: if the bit is not over the mark, the home switches have moved, and every place is off by the same amount |

- **A place is X and Y only.** Z comes from the probe.
- Ops, in one new `web/ops/` module with `record_work_zero`: list (any user),
  save, rename, delete (mentors). Never on the MCP allow list.
- **Saving one is done at the machine:** a mentor jogs the bit over the spot and
  presses "Save this place". The page reads the machine position from the status
  and calls the site's op. Nobody types coordinates.
- **The coordinates of a `zero` place are the bit's centre over the stock's
  corner,** the same thing a student lines up by eye today.

### The GPRO half

The local ops are there already (session 1), one for each action. What this half
adds is what happens after:

| Op | Ends in |
|----|---------|
| `machine_set_work_zero`, `machine_set_work_zero_at` | The recorder. Each gains a few words on where the zero came from |
| `machine_probe_z_zero` | The recorder, once the probe has finished and set Z |
| `machine_go_to` | Nothing: no zero has changed |

The recorder and the outbox are described in "One of each". The status report
gains where work zero is, and the newest zero record.

### The Zero panel

One module, on the manual screen's Position panel and in Prepare. As everywhere
on that page, buttons are enabled by `status.actions`, never by page logic.

- **A list of zeros to choose from,** each one line with where it came from:
  the part's zero (in Prepare), the last zero (when the position was lost), then
  the `zero` places. Choosing one sets X and Y. Nothing moves.
- **Set by eye:** the Zero buttons that exist today.
- **Probe Z:** opens the dialogue. Shown only if the machine has a probe.
- **Place buttons:** Go to work zero, Change tool, Check mark. Each greyed,
  saying why, when its place has not been saved.
- **Save this place** (mentors; a courtesy of the page, as with the Console).
- The map draws the saved places, named.

### The probe dialogue

The first use of the stepper. One step on screen at a time, big text, Stop always
there.

1. **"Clip the lead to the bit. Put the puck on the stock, under the bit."** Jog
   buttons are in the dialogue, for getting the bit over the puck and within about
   0.75 in of it.
2. **"Now check it works: lift the puck until it touches the bit."** The dialogue
   waits until it has seen the probe input go on and off again. **It will not go on
   without that.** With the lead unplugged or the clip off, the machine does not
   stop, and the bit would be driven into the puck. Touching the puck to the bit,
   not to the clip as the makers say, proves the clip is on the bit as well.
3. **"Put the puck back. Press Probe."** The bit comes down slowly, touches, lifts
   a little, touches again more slowly, then lifts clear.
4. **"Z zero is set. Take the clip off the bit, and the puck off the stock."** Two
   things to confirm, and it will not close without both: a spindle started with
   the clip on would whip the lead round.

- If nothing is touched: "The probe touched nothing in 1.00 inch. Nothing was set.
  Jog the bit closer and try again."

### Numbers that are placeholders

Each has a row in [09](09-bring-up.md), "Numbers GPRO is waiting for".

| Number | Where | Placeholder |
|--------|-------|-------------|
| The puck's height | Settings > Machine (new) | Not set. **Probe Z is refused, saying why, until it is.** A wrong height is a wrong depth on every cut, so this one has no made-up value |
| Longest distance down | Settings > Machine (new) | 1.0 in |
| First touch, second touch | The profile | 3 and 1 in/min |
| Lift between touches, and after | The profile | 0.08 in, 0.5 in |

### Later: a probe fixed to the table

Not built now. The pieces above already fit it: it is one more kind of place, one
more use of `go_to`, and one more way into the recorder.

- The puck is fixed at a saved place. After a change of tool the machine goes
  there by itself and measures the new bit.
- Z zero for the new tool is then the old Z zero moved by the difference between
  the two bits. The student touches nothing between jobs.
- With the spoilboard's height saved as well, and the stock's thickness from the
  part's material, Z zero needs no touch on the stock at all, even for the first
  tool.
- It needs one more thing from the contract: a probe that reports where it
  touched, in place of setting zero.

## Tasks

Three sessions. Each leaves the tests green and is useful without the next.

**Before any of it**

- [ ] At the machine: the puck's clip, and what is behind the Probe port ("Open
      questions"). Does not hold up the sessions below
- [ ] Sketch the Zero panel and the probe dialogue; agree them

**Session 1: the machine. Built, 16 December 2026** (see "Session 1: what was
built"). Below and at the contract; nothing on the site.

- [x] The shared helpers, used by `precut.py`, `rules.py` and `fake.py`
- [x] Contract: the three actions, the two problems, their rules, the version
- [x] The fake machine and its rig (`place_puck`)
- [x] Contract tests (`tests/machine/contract/test_places.py`): fifteen stories,
      each on both machines
- [x] The mapper and the simulator; a capture step for each guess; `zero-at`,
      `goto` and `probe` on the command line; the three local ops

**Session 2: the records. Built, 16 December 2026** (see "Session 2: what was
built"). The site and the GPRO half; no screen.

- [x] `WorkZero` in `machine/report.py`; the recorder (`machine/server/zeros.py`);
      the outbox (`machine/server/outbox.py`); where work zero is, and the newest
      record, in the status report
- [x] The ops end in the recorder, every way of setting zero; a record made with
      the site away is sent when it is back, and once
- [x] On the site, one migration: `WorkZero`, `MachinePlace`,
      `MachineRun.work_zero_id`. One service, one ops module
- [x] The puck's height and the longest distance down in machine settings
- [x] Docs

**Session 3: the screen.**

- [ ] The stepper; the probe dialogue on it
- [ ] "Save this place" is offered only on a real machine, or on a local copy of the
      site: a fake machine's numbers must not become a place on the live one
- [ ] The Zero panel and the place button; the map reads work zero from the
      report and draws the places
- [ ] The walk through "Done when", in a browser, on the fake machine
- [ ] Docs: `README-UI.md`, `docs/usage/README-CNC.md`

**At the machine:** [09](09-bring-up.md), stage H.

## Session 1: what was built

16 December 2026. How it works: `docs/architecture/README-MACHINE.md`, "Translating
down".

- **Run against grblHAL's own firmware on a desk** as well as the simulator. Seen
  there: zero set at a machine position takes; a probe that touches nothing raises
  no alarm, and answers only when it has stopped; Stop part way through a probe
  leaves the board ready and nothing set. **A real touch has been seen only on our
  own simulator:** the desk firmware has nothing to touch.
- **`go_to` and `probe_z_zero` run as homing does,** on a thread of their own: the
  second line can never go out after Stop, and the status does not flicker to
  `ready` between the two touches.
- **The local ops are one for each action,** as the GPRO half's rule is
  (`machine_set_work_zero_at`, `machine_go_to`, `machine_probe_z_zero`), and not an
  extra option on `machine_set_work_zero` as first planned here.
- **A probe that finds nothing goes back up to where it began.**
- **The real machine's profile says it has no probe** (`has_probe`), so the action
  is refused on it until bring-up has seen the input work. The pretend machines
  have one.
- **The map (`controls.js`) still works out work zero for itself.** It changes in
  session 3, once the report carries it (session 2).

## Session 2: what was built

16 December 2026. How it works: `docs/architecture/README-MACHINE.md`, "The record of
work zero"; `README-DATA.md`; `README-OPS.md`.

- **Tried as a whole:** the agent and the site running together on a Postgres
  database. A zero set with the site down arrived by itself when it came back.
- **A record is read back from the machine** after the action, so it cannot say
  anything the machine did not do, and carrying the other axes needs no code.
- **On a machine that has not been homed nothing is recorded:** the numbers would
  mean nothing next time. [08](08-cut-button.md) has to ask for Z zero for itself
  there, since there is no record to say which tool it was set with.
- **A record outlives its part,** as cut history does, with the part left blank.
- **The probe's settings are for mentors** (Brian, 16 December 2026), as an op of
  their own, `update_probe_settings`, marked `mentor_only` like any other. Not part
  of `update_machine_settings`, which is open to every user.

## Done when

On the fake machine, in a browser:

- A mentor jogs to a spot and saves it; a student picks it and X and Y are zeroed.
- The E-stop is pressed; after unlock and home, the last zero is offered, puts X
  and Y back, and Go to work zero ends over the same spot.
- Change tool lifts, then travels, and is refused with the spindle on.
- The probe dialogue sets Z; with the probe made never to touch, it sets nothing
  and says so; it cannot be got past step 2 with the probe unplugged.
- Each of those left one zero record on the site, and none of them changed a part.

Then the same contract tests pass on the simulator. At the machine it is proven
in bring-up ([09](09-bring-up.md), stage H).

## Open questions

- **The puck, when next at the machine:** is there a clip on its lead, or a second
  wire? Does the button give when pressed, and by how much? (It sets how fast the
  first touch may be, nothing else.)
- **Behind the Probe port:** which header on the old card do its wires reach, and
  what plug is on them? It is an eighth adapter at the swap
  ([00](00-hardware.md)). The firmware's pin map gives the probe an input of its
  own, so there is a place for it.
- Where is the tool change place: front and centre, or wherever the collet is
  easiest to reach on this machine?
- Fence places for tubes: one zero per fence, or one for each end a tube may be
  pushed against?
- Who may pick a place and probe: any student, as planned here, with saving kept
  to mentors?

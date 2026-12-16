# Plan 06: The CNC Screen (Manual)

**Status:** Built, 15 December 2026, against the fake machine. Not every state has
been walked through yet, and nobody has used it at the machine. See "Built: what it
found" · Part of [machine-control](README.md) · Builds on
[04-gpro-half.md](04-gpro-half.md) and [05-gpro-site.md](05-gpro-site.md). Not used by
students until [09-bring-up.md](09-bring-up.md) is done

## Where this sits

| | |
|---|---|
| Side of the contract | **Above.** The page knows the machine only as the `MachineStatus` and the actions in [contract.md](contract.md), reached through the GPRO half's local API |
| Where the page lives | **On the GPRO site.** It is the CNC page from unit 05, an ordinary GPRO page. In the shop laptop's browser its script calls the agent at `http://localhost:8765` directly (decision 3 in the [README](README.md)) |
| Tested against | **The fake machine:** a local copy of the site, with `python -m machine.server --fake` beside it, made to misbehave with its rig |
| After verification at the machine | How jogging feels may be tuned. Nothing else should change |
| The rule for this page | **It draws what the status says and nothing it has worked out for itself.** No button is enabled, hidden or explained by page logic: `status.actions` and `status.capabilities` say |

## Goal

The controls for working the machine by hand, added to the CNC page: move the gantry,
set zero, run the spindle, read the settings and the log. They appear only in the
browser marked as the shop laptop's; everywhere else the same page stays read-only.

Cutting a job on the same page is [08](08-cut-button.md).

Mockup: https://claude.ai/artifact/YBZKcfAd2zYtTqrHEcVPe6

## Background

- The person using it is standing at a loud machine with their eyes on the spindle:
  big text, few choices, and the screen always says what to do next.
- **It is a normal GPRO page:** `base.html`, Bootstrap 5, `Notify` for every message
  and confirmation (`docs/architecture/README-UI.md`). Nothing is copied into the
  agent, and the agent serves none of it.
- **One page, two sources of the same picture.** In the shop laptop's browser the
  status comes live from the agent's event stream; elsewhere it comes from the
  reports. The modules are the same; controls show only where the agent is.
- **Build it with the fake machine misbehaving.** Each state and each problem kind in
  the contract is a screen the student will one day see; the fake's rig makes each one
  happen on demand.
- **The page and the agent can be different versions** ([04](04-gpro-half.md)): the
  page checks the version the agent reports and says "update the agent" rather than
  call something an older agent does not have.

## Scope

In: the client for the agent's local API, the control modules below, the tabs.

Out: the page itself, the read-only form, the menu item, marking the shop laptop's
browser ([05](05-gpro-site.md)); job mode ([08](08-cut-button.md)).

## Approach

### The client (`static/js/machine/agent.js`)

Shaped like `API.op()`: `Agent.op(name, input)` posts to the local API and returns the
contract's output or its refusal with the reason; `Agent.onStatus(fn)` follows the
event stream. Used only in a marked browser. It is the single place in GPRO's
JavaScript that knows the agent's address.

When the agent does not answer, or the browser has not been allowed to reach it, the
page says which, in words, with a link to the how-to page.

### The screen, top to bottom

1. **Status bar, always visible:** the contract's state as one big coloured word; the
   problem's sentence when there is one; one button for the next step (for example
   "Alarm: a limit switch was hit. The machine no longer knows exactly where it is."
   → "Unlock, then home"). A big **Stop** on the right, never disabled. Also here:
   "Not connected" (control box off or USB unplugged) and "Update available". **When
   the connection has dropped it says what the contract says: the machine may still
   be moving; use the E-stop.** **When paused it says "Paused. The spindle is still
   on."** whenever the status shows it on: a hold stops motion only, and a paused
   machine looks safe to reach into.
2. **Tabs:** Controls · Diagnostics (inputs live, Copy diagnostics) · Settings · Log ·
   Console (behind a warning). Settings, Log and Console show the contract's **board
   passage**: the board's own settings, traffic and replies, displayed as text and
   never interpreted by the page.
3. **Position:** large work position for each axis the status lists (for our machine
   X, Y, Z in inches and A in degrees), a Zero button per axis, machine position small
   underneath. Greyed with "Position not trusted" whenever `position_trusted` is
   false. Home, Raise Z.
4. **Jog:** step sizes 0.001, 0.01, 0.1, 1 inch, and hold-to-move (short jogs kept
   topped up by the agent while the heartbeat arrives, ended by `jog_cancel` on
   release or when it stops: [04](04-gpro-half.md)). While homing, the position
   stops updating (the board is silent until it ends) and the screen says "Homing…"
   rather than look frozen. XY cross, Z up and
   down, A rotate. Jog speed slider. Keyboard jogging is off until ticked.
5. **Map:** the table from above, the tool, work zero. For seeing, not for clicking to
   move.
6. **Spindle:** on, off, speed.
7. **Inputs:** one light for each input the status lists, by its name (for our
   machine "X/Z limit", "Y limit", "E-stop"), lit when active.

Any button that can't run right now is greyed out and says why ("Home first"). The
reason comes from the contract, not from page logic: the status carries, for each
action, whether it is allowed and why not. The screen shows only what the contract's
capabilities say the machine has (no Home button if it cannot home).

### How quick it is

A click reaches the agent in about a millisecond and the board a few milliseconds
later; none of it leaves the laptop. Position on the screen follows the machine by up
to a fifth of a second (the status rate), which can be raised if it feels slow.

### DRY

- Status bar, position, jog pad, inputs, spindle, Stop and map are each one JS module
  in `static/js/machine/` with a `readonly` flag: the same modules unit 05 uses for
  the read-only form.

## Tasks

- [x] `agent.js`: ops, the event stream, the version check, the "cannot reach the
      agent" messages
- [x] Controls added to the modules: status bar with Stop, position, jog (with the
      dead man heartbeat), map, spindle, inputs
- [x] Tabs: Diagnostics, Settings, Log, Console
- [ ] A walk through every state and problem kind on the fake, checking the screen
      says something sensible for each. **Part done:** see "Built: what it found"
- [x] Docs: `docs/architecture/README-UI.md`, a `docs/usage/` page for students
      (`docs/usage/README-CNC.md`)
- [ ] Try it with students on the shop laptop, at the machine (after 09)

## Built: what it found

15 December 2026. How it is built: `docs/architecture/README-UI.md`, "The Machine".
The mockup's "CNC screen, manual controls" artboard was read first and followed for
what is on the screen and where.

**To see it:** a local copy of the site with machine control switched to "On", and
beside it the fake machine that takes commands:

```bash
MACHINE_KEY=dev-key flask run
python scripts/fake_agent.py --site http://localhost:5000
# then at its prompt:  press E-stop · release E-stop · drop · restore · fail home
```

Mark the browser on `/cnc/setup`, then open `/cnc/`.

**Walked through in Chrome on the fake machine:** ready and not homed; homing (the
position says "Homing…", every button greyed with the contract's reason); jogging by
steps; setting work zero and seeing it on the map; a held jog from the keyboard,
started and cancelled; the E-stop pressed (alarm, no Unlock offered while it is
held, the input's light on) and released (Unlock offered, then clears); the link to
the board dropped and restored; the agent killed ("Lost touch with the machine
agent… use the E-stop"); the Diagnostics, Settings and Log tabs.

**Not yet walked through:** paused and running (they need a program: unit 08); a
limit switch, a failed homing, a refused action; the spindle on; a second tab
watching and taking control; the Console sending a line; a jog button held with a
real finger or mouse; "status only" in a marked browser. The code for each is
there; none has been seen working.

Decided in building it. Each is for Brian to confirm or change:

| Point | What the code does |
|-------|--------------------|
| Where the controls' code is | `static/js/machine/controls.js`: `MachineControls` (status bar, position, jog, spindle, inputs), `MachineMap`, `MachineBoard` (the four tabs). `page.js` starts it, only in a marked browser |
| Where the live status comes from | The agent's event stream, through `Agent.follow()`. Opened only by the CNC page. The read-only parts below it (the job, Recent cuts) still ask every 2.5 seconds |
| With machine control at "status only" | A marked browser gets the same parts drawn `readonly`: position, map and inputs live, no button, no tabs |
| With it "on" | The controls take the place of the read-only status bar and banner |
| What greys a button | `status.actions` alone, and its reason is the button's tip; the jog card shows the reason in words too. Nothing is worked out by the page |
| Stop | Never disabled, in any state, driving or watching |
| The one "next step" button | Unlock in an alarm, Resume when paused, Home when ready and not homed; shown only while the status allows it. The one piece of choosing the page does: three lines, in `NEXT` |
| The words in the status bar | The problem's sentence when there is one. Otherwise "Homed / Not homed", "Position not trusted", and which axes have work zero, read straight from the status |
| Who drives | The first tab to act, as the agent decides. A tab that is watching says so and offers "Take control". A tab lets go as it closes |
| A held jog | `hold_jog` every 100 ms while the button is down; `machine_jog_cancel` on release, on losing the pointer, when the window loses focus, when the stream drops |
| Steps | 0.001, 0.01, 0.1, 1 and "Hold to move". The same numbers are degrees on the rotary axis |
| Jog speed | One slider, 1 up to the slowest axis's top speed, starting at 40. Before the position is trusted the contract's rule refuses a speed above its careful speed and says why; the slider does not second-guess it |
| Keyboard jogging | Off until ticked. Arrows for X and Y, Page Up and Page Down for Z. Never while typing in a box. A held key is one press |
| "Go to work zero" in the mockup | Left out: the contract has no such action. It would be a contract change. **That change is now planned:** unit [11](11-places-and-probe.md) adds it to this screen, with saved places, the record of zeros, Change tool and the probe |
| The map | The table from `capabilities.table`, else from travel; the tool at its machine position; work zero where the two positions say it is, once X and Y are zeroed. Dimmed, with a line saying why, until homed |
| Inputs | On the Controls tab, as in the mockup, not on Diagnostics |
| The Console, and saving the board's settings | **Mentors only,** and the Console asks once before its first line. This is the page's doing: the agent does not know who is signed in, so it is a courtesy, not a lock |
| Reading the settings and the log | Anyone |
| Copy diagnostics | The agent's `get_diagnostics`, as JSON, to the clipboard |
| An agent older than the page | An op it does not have answers "The machine agent on this laptop is older than this page. Update it."; "a newer agent is available" shows under the status bar |
| The fake that takes commands | `scripts/fake_agent.py`: the same local API, with the rig's commands typed at its prompt. `python -m machine.server --fake` has no way to make the machine misbehave from outside |

Found on the way:

- **Flask keeps templates in memory** when not in debug mode: a change to a template
  needs the local site restarted. Scripts and styles do not.
- **The fake homes at 60 inches a minute,** so a full home takes about eleven
  seconds, silent. It looked stuck the first time; the "Homing…" words are what
  make that bearable.
- **After the E-stop is released the problem still reads "The E-stop is pressed"**
  until the alarm is unlocked. That is the fake's sentence, below the page; whether
  the real board's reads better is for bring-up.

## Done when

With a local copy of the site and the fake machine: every action in the contract can
be done from the page; every state and problem shows correctly; the same page in an
unmarked browser is read-only and never calls `localhost`.

## Open questions

- Who may use the controls: anyone, or mentors only for Console and Settings at first?

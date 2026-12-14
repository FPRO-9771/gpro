# Plan 06: The CNC Screen (Manual)

**Status:** Not started · Part of [machine-control](README.md) · Builds on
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

- [ ] `agent.js`: ops, the event stream, the version check, the "cannot reach the
      agent" messages
- [ ] Controls added to the modules: status bar with Stop, position, jog (with the
      dead man heartbeat), map, spindle, inputs
- [ ] Tabs: Diagnostics, Settings, Log, Console
- [ ] A walk through every state and problem kind on the fake, checking the screen
      says something sensible for each
- [ ] Docs: `docs/architecture/README-UI.md`, a `docs/usage/` page for students
- [ ] Try it with students on the shop laptop, at the machine (after 09)

## Done when

With a local copy of the site and the fake machine: every action in the contract can
be done from the page; every state and problem shows correctly; the same page in an
unmarked browser is read-only and never calls `localhost`.

## Open questions

- Who may use the controls: anyone, or mentors only for Console and Settings at first?

# Plan 03: The CNC Screen

**Status:** Not started · Part of [machine-control](README.md) · Builds on
[01-core.md](01-core.md) and [02-agent-and-setup.md](02-agent-and-setup.md); can be
built against the simulator

## Goal

One screen for the machine, reached two ways, readable from across the shop:

- **Manual:** from the new **CNC** menu item. Move the gantry, set stock, clean the
  machine, run the bring-up checks.
- **Job:** from a **Cut** button on one of a part's jobs. The same screen with the job
  loaded: its toolpath, the steps to get ready, progress and time remaining.

Every computer sees the machine's state; only the shop laptop has controls.

Mockup of every state below: https://claude.ai/artifact/YBZKcfAd2zYtTqrHEcVPe6

## Background

- The person using it is standing at a loud machine with their eyes on the spindle:
  big text, few choices, and the screen always says what to do next.
- GPRO's UI conventions: `docs/architecture/README-UI.md`. Bootstrap 5, the purple
  `#2F055A`, `Notify` for every message and confirmation, `API.op()` for calls.
- `preview_part` already draws a part's jobs as SVG with `data-job`, `data-op` and
  `data-point` on every shape, so the current operation can be highlighted and
  finished cuts filled in without new drawing code.
- Which computer a page is on comes from plan 02: pages served through the agent carry
  the shop-laptop marker; all others are view-only.

## Approach

### The CNC menu item (in `base.html`, every page)

Between Parts and Settings. One small `MachineStatus` script feeds it and the pop-ups:
from the agent's event stream on the shop laptop, from `get_machine_status` every few
seconds elsewhere.

| State | Shows | Where |
|-------|-------|-------|
| Ready | Green dot, "CNC" | Everywhere |
| Cutting | Glowing blue pill, "CNC 42% · 12 min" | Everywhere |
| Paused | Amber pill, "CNC paused" | Everywhere |
| Alarm | Red pill, "CNC alarm" | Everywhere |
| Not connected | Amber dot, "CNC · not connected" (control box off or USB unplugged) | Shop laptop |
| Last seen | Grey dot, "CNC · last seen 2:10 PM" (no report for a minute: laptop off, asleep, or agent stopped) | Other computers |

On other computers an **eye icon** beside the item means view only. There is no
"offline" state: it would mean different things on different computers.

**Pop-ups on any page** (via `Notify`): job done (with the next job and tool), paused
and needs attention, alarm. Clicking opens the CNC screen.

### The screen, top to bottom

1. **Status bar, always visible:** the state as one big coloured word; a plain
   sentence; one button for the next step (for example "Alarm: limit switch hit. The
   machine no longer knows exactly where it is." → "Unlock, then home"). A big **Stop**
   on the right, never disabled.
2. **Tabs:** Controls · Diagnostics (plan 01's checks as a wizard, with saved reports) ·
   Settings (`$$` with names and units; compare with the known-good set) · Log ·
   Console (behind a warning).
3. **Position:** large work position for X, Y, Z (inches) and A (degrees), a Zero
   button per axis, machine position small underneath. Greyed with "Not homed" until
   homing. Home, Go to work zero, Raise Z to safe height.
4. **Jog:** step sizes 0.001, 0.01, 0.1, 1 inch, and hold-to-move. XY cross, Z up and
   down, A rotate. Jog speed slider. Keyboard jogging is off until ticked.
5. **Map:** the table from above, the tool, work zero, and the stock outline when a job
   is loaded. For seeing, not for clicking to move.
6. **Spindle:** on, off, speed.
7. **Inputs:** a light for each limit (X and Z shared), E-stop and probe, lit when
   active.

Any button that can't run right now is greyed out and says why ("Home first"). The
reason comes from the agent's guards (plan 01), not from page logic.

### Job mode (Cut on a part's job)

The same screen plus:

- **Steps rail:** Load → Prepare (tool, clamps, set zero) → Air cut (optional) → Cut →
  Done.
- **Toolpath** in place of the map: the job's drawing from `preview_part`, finished
  cuts filled in, still-to-cut dashed, the current operation highlighted, the tool live.
  Beside it the job's operations with Done / Cutting / Next.
- **Progress:** bar, percent, time remaining, finish time, start time; **Pause** and
  **Stop**; feed and spindle overrides.
- **Jog is locked while cutting** ("Pause first if you need to look closer").
- **After this job:** "Next: job 3 of 3, Chamfer. Change to the 90° chamfer bit."

Cut buttons on the part screen: "Cut" on the shop laptop when ready; "Machine busy:
<part>, job N" when another job is loaded; "Cut from the shop laptop" elsewhere. One job
is loaded at a time. Students can move around GPRO while it cuts; the agent runs the
job, not the page.

(The Cut button only becomes live with the later streaming plan. Until then job mode
can be built and shown against the simulator.)

### View-only mode (every other computer)

The same components with controls off, not a second screen: a banner ("Controls are on
the shop laptop. This view is read-only."), the status with time remaining in large
type, progress, toolpath with finished cuts, the operations list, and **Recent cuts**
from `list_machine_runs`. Each part also shows its last cut ("last cut today, done").

### Time remaining

- Before a job: each G-code line gets an expected time (length ÷ feed, rapids at the
  machine's top speed read from grblHAL `$110`-`$113`, plus dwells). That total is
  also shown per job on the part screen ("about 14 min").
- While cutting: the agent compares actual time with expected time so far and scales
  the rest by that ratio and the feed override, so the estimate settles within a minute
  or two.
- The estimator is written once, in `src/utils/` (it is pure G-code analysis), with
  tests in `tests/src/`, and used by both the agent and `GCodeService`.

### DRY

- Status bar, position, jog pad, inputs, spindle, Stop, toolpath and progress are
  template partials plus JS modules in `static/js/machine/`, each written once and used
  in manual, job and view-only modes (a `readonly` flag).
- The page talks to the agent through one small client (like `API.op()`), pointed at
  the agent's `/machine/api/` on the shop laptop.

## Tasks

- [ ] `MachineStatus` script and the CNC menu item in `base.html` (all states, eye
      icon)
- [ ] Pop-ups through `Notify`
- [ ] CNC screen route (served by the agent on the shop laptop; view-only route on
      cnc.fpro.team)
- [ ] Partials and JS modules: status bar, position, jog, map, spindle, inputs, Stop
- [ ] Tabs: Diagnostics wizard, Settings, Log, Console
- [ ] Job mode: steps rail, toolpath with progress, operations list, overrides, locked
      jog, next job
- [ ] Cut buttons on the part screen (three states)
- [ ] View-only mode and Recent cuts; last cut on the part screen
- [ ] Time estimator in `src/utils/`; "about N min" per job on the part screen
- [ ] Docs: `docs/architecture/README-UI.md`, `docs/usage/` page for students
- [ ] Try it with students on the shop laptop, at the machine

## Open questions

- Who may use the screen: anyone logged in, or mentors only at first (Console and
  Settings at least)?
- A phone or tablet pendant at the machine someday? (Changes layout and network setup;
  not in scope.)
- Do we show the Diagnostics wizard automatically on first connection to a new board?

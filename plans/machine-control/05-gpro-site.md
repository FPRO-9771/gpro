# Plan 05: The GPRO Site

**Status:** Not started · Part of [machine-control](README.md) · Needs only the status
report format from [04-gpro-half.md](04-gpro-half.md)

## Where this sits

| | |
|---|---|
| Side of the contract | **Above, and one step further away.** The site's server never talks to a machine at all. It receives reports, and serves the pages. (A page's script, in the shop laptop's browser, calls the agent: that is unit [06](06-cnc-screen.md)) |
| May import | From `machine/`: only `machine.report` and `machine.contract` (for the report's types). Enforced by the import test |
| Tested against | Made-up reports. No machine of any kind, not even the fake |
| After verification at the machine | Does not change |

## Goal

Everything on cnc.fpro.team that makes the machine visible: receiving the agent's
status, a **CNC** item in the menu on every page, the CNC page itself in its
read-only form, cut history, and the page that explains how to set up the shop laptop.

The CNC page is one page for every computer. Everywhere it shows the machine,
read-only, from the reports. On the shop laptop the same page also gets live status
and controls, straight from the agent ([06](06-cnc-screen.md)). This unit builds the
page and its read-only form; it can be built and deployed before any control exists,
with a script posting made-up reports.

## Background

- GPRO's conventions: every action is an op (`docs/architecture/README-OPS.md`);
  pages follow `docs/architecture/README-UI.md` (Bootstrap 5, `Notify`, `API.op()`).
- The server is one instance with one worker, so the latest report can live in memory
  (`docs/deploy.md`). gunicorn has 8 threads: status here is **polled**, never a
  stream held open (the same choice as `plans/foundation.md`).
- `preview_part` already draws a part's jobs with `data-job`, `data-op` and
  `data-point` on every shape, so progress can be shown on the drawing without new
  drawing code.

## Scope

In: the status ops, the `MachineRun` model and its ops, `MACHINE_KEY`, the CNC menu
item and pop-ups, the CNC page in its read-only form, last cut on the part screen,
the how-to page, marking a browser as the shop laptop's.

Out: any control ([06](06-cnc-screen.md)), the live Cut button
([08](08-cut-button.md)).

## Approach

### The switch

One setting in GPRO's general settings, **machine control: off, status only, or on**,
off by default. A deploy changes nothing a student can see.

| Setting | What appears |
|---------|--------------|
| Off | Nothing: no menu item, no CNC page, no Cut buttons. Reports are still received |
| Status only | The menu item and the read-only CNC page, on every computer |
| On | As well: controls and Cut in the shop laptop's browser |

The how-to page is reachable by its address in every setting, so the laptop can be set
up before anything is shown.

### Status

- The report is the model in `machine/report.py` ([04](04-gpro-half.md)): the
  contract's state, activity and problem, plus the job and its progress. Nothing here
  knows what kind of controller the machine has.
- `report_machine_status` (called only with the machine key) stores the latest report
  in memory. `get_machine_status` (read) returns it with its age. No database writes.
  After a server restart the status is unknown until the next report, at most 30
  seconds.
- **These ops are reached with the machine key and no login.** Every route is behind
  `@login_required` today, and the op funnel has no notion of a caller without a
  session. Add one, narrowly: a short list of ops that accept the machine key in
  place of a session, a test that the list is exactly the reporting and cut-history
  ops, and a test that the key opens nothing else.
- The reports keep the Cloud Run instance awake while the laptop is on. Check the
  cost; it should be negligible.

### Cut history

- The one database addition: a `MachineRun` row per job cut (part, job, started,
  finished, outcome), written at start and end. The outcome is the contract's
  (`status.program.outcome`: finished, stopped or failed), not worked out here.
- Ops: `start_machine_run`, `finish_machine_run` (machine key), `list_machine_runs`
  (read). Migration, model in `web/models.py`, documented in
  `docs/architecture/README-DATA.md`.
- Nothing writes these until [08](08-cut-button.md); build the model and ops here
  so the read-only page has its "Recent cuts".
- **A cut can end while the internet is down.** The agent keeps what it could not
  send and sends it when it can ([08](08-cut-button.md)), so `finish_machine_run`
  may arrive late, and must be safe to receive twice. A row started long ago with
  no end shows as "ended, not reported", never as still cutting: whether the
  machine is cutting comes from the status, not from this table.

### The CNC menu item (in `base.html`, every page)

Between Parts and Settings, fed by one small `MachineStatus` script that calls
`get_machine_status` every few seconds. (In the shop laptop's browser it asks the
agent instead, which is live: see "Which browser is the shop laptop's".)

Every state in [contract.md](contract.md) has a row; there are no others to handle.

| Contract state | Shows |
|----------------|-------|
| `ready` | Green dot, "CNC" |
| `moving` | Green dot, "CNC" (someone is at the machine) |
| `running` | Blue pill, "CNC 42% · 12 min" ("CNC checking" for a check) |
| `paused` | Amber pill, "CNC paused" |
| `alarm` | Red pill, "CNC alarm" |
| `disconnected` | Grey dot, "CNC · control box off" |

Two more that are the site's own knowledge, not the machine's:

| | Shows |
|---|-------|
| No report for a minute | Grey dot, "CNC · last seen 2:10 PM" (laptop off, asleep, or agent stopped) |
| Never a report | Grey dot, "CNC" |

Pop-ups on any page, through `Notify`: job done (with the next job and tool), paused
and needs attention, alarm. Clicking opens the CNC page.

### The CNC page, read-only

One route on cnc.fpro.team, an ordinary GPRO page (`base.html`, `Notify`, the usual
styles). In this form: a banner ("Controls are on the shop laptop. This view is
read-only."), the status with time remaining in large type, progress, the job's
drawing with finished cuts, the operations list, and Recent cuts. Each part screen
also shows its last cut ("last cut today, done").

Its parts are JS modules in `static/js/machine/`, each written once with a `readonly`
flag. Unit [06](06-cnc-screen.md) adds the controls to the same page and the same
modules; there is no second screen.

Both forms draw the same thing from the same shapes: the report
(`machine/report.py`) carries the contract's state, activity and problem, so a module
does not care whether its data came from a report or from the agent.

### Which browser is the shop laptop's

A page must not go looking for an agent on every computer: the browser would ask each
student at home for permission to connect to apps on their device.

- A browser is **marked** as the shop laptop's, once, by a button on the how-to page
  ("This is the shop laptop"). The mark is kept in that browser's local storage for
  the site. (A page cannot read a MAC address or any other hardware identity:
  browsers forbid it. Something kept in the browser is the only way a page can know
  to look, without looking.)
- **The mark only means "look for an agent here". It is not what identifies the
  machine, and it is not security.** Marking a browser on some other computer only
  makes it look, find nothing, and say so. What identifies the machine is the agent's
  own identity ([04](04-gpro-half.md), "Identity"): when a browser is marked it
  records which agent it found, and from then on the page checks that the agent it is
  talking to is the one whose reports the site is showing. If they differ (a
  developer's laptop running a fake machine, say) the page says which agent it
  controls, and warns.
- "Unmark this browser" on the how-to page undoes it.
- Only a marked browser ever calls `localhost:8765`. In it, the menu item and the CNC
  page take live status from the agent and show the controls.
- Every other browser uses the reports and never calls `localhost`.
- A marked browser whose agent does not answer says so ("The machine agent is not
  running on this laptop") and links to the how-to page.

### The how-to page: "Set up the shop laptop"

On cnc.fpro.team (it must work before anything is installed), written for a student
who has never opened Terminal:

1. Use Firefox on this laptop (or Chrome, where the Mac is new enough for a current
   one; not Safari), and say why in one line.
2. Open Terminal (Command and Space, type Terminal, Return), with a picture.
3. A Copy button beside the install line; paste with Command-V; press Return.
4. What appears while it runs, and the last line that means it worked. No password.
5. The machine key, with a Copy button, for when the installer asks.
6. **"This is the shop laptop"** button. Pressing it marks this browser and makes the
   first call to the agent, so the browser asks its question here, where the page can
   show a picture of the prompt and say "choose Allow".
7. "Connected ✓", and a button to the CNC page.
8. If something goes wrong: the common messages, what each means, and "copy
   everything in the window and send it to Brian".

Mockup: the "How-to: set up the shop laptop" artboard in
https://claude.ai/artifact/YBZKcfAd2zYtTqrHEcVPe6

## Tasks

- [ ] The machine-control setting (off, status only, on), and everything below
      honouring it
- [ ] `MACHINE_KEY` (`config.py`, `docs/deploy.md`); `report_machine_status`,
      `get_machine_status`
- [ ] `MachineRun` model, migration, ops
- [ ] `MachineStatus` script and the CNC menu item; pop-ups
- [ ] The CNC page in its read-only form; Recent cuts; last cut on the part screen
- [ ] Marking and unmarking a browser as the shop laptop's; only a marked browser
      calls the agent; the check that its agent is the one reporting
- [ ] How-to page and its route
- [ ] A script that posts made-up reports, for building this without the agent
- [ ] Docs: `README-OPS.md`, `README-DATA.md`, `README-UI.md`, `docs/deploy.md`
- [ ] Tests in `tests/ops/` and `tests/routes/`

## Open questions

- Should machine status go on the MCP allow list (read only) once this exists?
  `plans/mcp-access.md` leaves it denied until then.

# Plan 05: The GPRO Site

**Status:** Built, 15 December 2026, but for two things that wait on others: the
job's drawing and operations list on the CNC page (they need unit 08), and the
pictures and the browser's exact words on the how-to page (they need the trial). See
"Built so far" · Part of [machine-control](README.md) · Needs only the status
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

- (Unit [11](11-places-and-probe.md) later adds two tables, for saved places and
  for zero records, and a pointer from each cut to its zero.)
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

At the right of the header, beside the name of who is signed in, and quiet: a small
dot and a few words, never a filled pill (Brian, 15 December 2026: the first build
put a large pill between Parts and Settings, which was too loud and in the wrong
place). Fed by one small `MachineStatus` script that calls
`get_machine_status` every few seconds. (In the shop laptop's browser it asks the
agent instead, which is live: see "Which browser is the shop laptop's".)

Every state in [contract.md](contract.md) has a row; there are no others to handle.

| Contract state | Shows |
|----------------|-------|
| `ready` | Green dot, "CNC" |
| `moving` | Green dot, "CNC" (someone is at the machine) |
| `running` | Blue dot, "CNC · 42% · 12 min" ("CNC · checking" for a check) |
| `paused` | Amber dot, "CNC · paused" |
| `alarm` | Red dot, "CNC · alarm" |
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

- [x] The machine-control setting (off, status only, on), and everything below
      honouring it
- [x] `MACHINE_KEY` (`config.py`, `docs/deploy.md`); `report_machine_status`,
      `get_machine_status`
- [x] `MachineRun` model, migration, ops
- [x] `MachineStatus` script and the CNC menu item; pop-ups (alarm, paused, a cut
      ended)
- [x] Pop-ups: the next job and its tool when a job is done; a click opens the CNC
      page
- [x] The CNC page in its read-only form: the banner, status and time remaining in
      large type, the job and its progress, which agent reported, Recent cuts
- [ ] The CNC page: the job's drawing with finished cuts, and the operations list.
      Both need to know which operation a program line belongs to, which the report
      does not carry yet ([08](08-cut-button.md))
- [x] Last cut on the part screen
- [x] Marking and unmarking a browser as the shop laptop's; only a marked browser
      calls the agent; the check that its agent is the one reporting
- [x] How-to page and its route (`/cnc/setup`)
- [ ] How-to page: a picture of Terminal, a picture of the browser's question and
      its exact words, and which browser to name first. After the trial
      ([04](04-gpro-half.md), "First: the trial")
- [x] A script that posts made-up reports, for building this without the agent
      (`scripts/fake_machine_reports.py`)
- [x] Docs: `README-OPS.md`, `README-DATA.md`, `README-SERVER.md`, `README-UI.md`,
      `docs/deploy.md`. To add to as the rest is built
- [x] Tests in `tests/ops/` and `tests/routes/`, for what is built
- [ ] Set `MACHINE_KEY` on the Cloud Run service (Brian; after this branch is
      deployed, which is not until it is proven on the machine)

## Built so far

15 December 2026. How it is built: `docs/architecture/README-OPS.md`, "The machine on
the site"; `README-UI.md`, "The Machine"; `README-DATA.md`, "MachineRun".

**To see it,** with no agent and no machine, on a scratch database:

```bash
MACHINE_KEY=dev-key flask run          # then Settings, General: Machine Control, "Status only"
python scripts/fake_machine_reports.py --key dev-key --part <part id> --job <job id>
```

The script goes round every state: ready, a jog, a check, a cut with a pause in it,
done (and a row in Recent cuts), an alarm, the control box off. Tried in Chrome
against a local copy of the site: the menu item, the page and the pop-ups followed
it, with nothing in the console.

Decided in building it. Each is for Brian to confirm or change:

| Point | What the code does |
|-------|--------------------|
| Where the switch is | Its own op, `set_machine_control`, **mentors only**, with its own card on Settings, General. It is not a field of `update_general_settings`: that op is open to every user, so a student's save could have turned control on |
| Who may run the agent's ops | Only the machine key. A signed-in mentor cannot post a report or a cut either, so what the site shows of the machine can only have come from the agent |
| The list | `web/ops/machine_key_ops.py`: `report_machine_status`, `start_machine_run`, `finish_machine_run`. Tests hold that it is exactly these and that the key opens nothing else |
| The key and a session together | A request with the key is the agent's, whoever is signed in |
| No `MACHINE_KEY` on the service | Every key is refused. Nothing is received until it is set |
| A wrong key | 401 with the code `bad_machine_key`. Not counted or locked out |
| "No report for a minute" | 60 seconds, judged by the site's clock from when the report arrived, not from the agent's `sent_at`: a laptop with a wrong clock changes nothing |
| With the switch off | Reports are received and `get_machine_status` answers; no page asks. `/cnc/` is a 404 and `base.html` loads no machine script |
| A report from a fake or simulated machine | Accepted (the agent already sends one only to a site on its own computer), and the CNC page says "Not the real machine" |
| Two agents reporting | The latest report wins, whoever sent it. The page names the agent. To look at again with the shop laptop's mark |
| A report with a field the site does not know | Refused, as every op input is. The site is deployed far more often than the agent is updated, so the site is the newer of the two; a new field goes to the site first |
| A cut's id | Made by the agent and sent with both `start_machine_run` and `finish_machine_run`. Unit 08 makes it |
| A start or an end received twice | The first stands |
| An end for a cut the site never heard start | Refused, "Cut not found". Unit 08 sends them in order |
| What a row keeps | The part's and job's names and the tool as they were, and which agent. The part's and job's ids go null if they are deleted |
| A row's state | `finished`, `stopped`, `failed`; `cutting` only while a fresh report says the machine is running or paused on that job and it is not a check; otherwise `not_reported` |
| How often a page asks | Every 5 seconds; 2.5 on the CNC page; not at all in a hidden tab |
| A pop-up comes once | What the tab last knew is kept in `sessionStorage`. The first page of a new tab never pops up |
| The CNC page's address | `/cnc/` |

The second session, the same day: the mark, the how-to page, live status on the
laptop, last cut, the rest of the pop-ups.

| Point | What the code does |
|-------|--------------------|
| The agent's client | `static/js/machine/agent.js`, `Agent`: the address, the mark, `Agent.op()`. Unit 06 adds the event stream to it; it stays the one place that knows the address |
| The mark | In `localStorage` under `gpro.machine.shopLaptop`: the id and name of the agent found, and when. Made only if an agent answers |
| Who may mark | Anyone signed in. The mark is not security |
| Live status on the laptop | A marked browser asks the site as every browser does, **and** asks its own agent; the agent's answer takes the report's place. So the menu item and the CNC page are live there, from the same modules |
| What the agent is asked | A new op of the agent's, `get_status_report`: the report it sends the site, on request. The sixth op about the page; nothing about the machine was added. It keeps the page's modules to one shape, the report's, whatever the source |
| With machine control at "status only" | A marked browser still asks its agent. "On" will add the controls (06) |
| The agent does not answer | The page falls back to the site's reports and says "The machine agent is not running on this laptop, or this browser has not been allowed to reach it", with a link to the how-to page. It cannot tell the two apart: the browser gives a page no reason |
| An agent older than the page | "The machine agent on this laptop is older than this page. Update it." |
| A different agent is the one reporting | A warning naming both. Judged against the site's latest fresh report, so with two agents reporting it comes and goes |
| The how-to page | `/cnc/setup`, for anyone signed in, whatever the switch says. Linked from the CNC page's warnings; not in the menu |
| The machine key on it | Shown to anyone signed in, as planned. With none set on the site the page says so |
| The install line on it | Written from the address the page was asked at; a test holds it equal to the agent's own (`install_line` in the platform file, which the site may not import) |
| Last cut on the part screen | One line under the part's name, "Last cut: Holes, today 2:10 PM. Done", asked for by the page's script. Not there if the part was never cut |
| The next job in a pop-up | The job after this one in the part's run order, with its tool's description: two reads, made only when a cut finishes |
| A click on a pop-up | Opens the CNC page. `Notify` gained an `href` option for it |

**Tried for real,** on a development Mac: a local copy of the site with the real
agent on a fake machine beside it (`python -m machine.server --fake --site …`). The
agent's reports were received with the machine key (**unit 04's "a report reaches a
local copy of the site" is now true**); the browser was marked from the how-to page
and showed the agent live; made-up reports from a second "agent" brought the
warning; stopping the agent brought the other one and the fall back to reports; the
browser was unmarked. **Not tried:** a page on `https://` calling the agent, and the
browser's question. That is the trial.

Found on the way:

- **A race in the agent, fixed** (`machine/server/agent.py`): a machine found busy
  was remembered as "being stopped" a moment before the thread that stops it had
  started, and `settle_found` could join a thread not yet running. One test in
  `test_joined.py` failed about one run in six for it.
- **The report's part and job ids were numbers; the site's are text** (UUIDs).
  `ReportJob.part_id` and `job_id` are now `str` in `machine/report.py`. No agent was
  installed anywhere, so nothing had to stay compatible.
- **The key's header and the op's name moved into `machine/report.py`**
  (`KEY_HEADER`, `REPORT_OP`): the site may import the report and not the sender, and
  both sides need the same two words.
- **Both of these change the agent's package, so its version.** Expected: unit 04
  said a change to what is shared is a new agent.
- **The agent's reports should now be received by a local copy of the site** (unit
  04's "Done when"). The sender and the op agree in the tests; the real agent posting
  to a running site has not been tried yet.
- **A request's mark that it came with the key is kept on the request,** not on
  Flask's `g`: in the tests `g` outlives a request and the next caller inherited it.
- `tests/migrations/test_program_limits.py` read general settings through the model
  at an old revision, which fails as soon as the model gains a column. It reads the
  table now.

## Open questions

- Should machine status go on the MCP allow list (read only) once this exists?
  `plans/mcp-access.md` leaves it denied until then.

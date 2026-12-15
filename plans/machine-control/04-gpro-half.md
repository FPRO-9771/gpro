# Plan 04: The GPRO Half

**Status:** Built, 14 December 2026, both sessions: the API, and living on the
laptop. See "Built: what it found" and "Built: living on the laptop". The install
line has run in a sandbox on a development Mac; **not yet on the shop laptop**, and
the trial of the browser permission is still to do · Part of [machine-control](README.md) · Builds on
[01-contract.md](01-contract.md) only

## Where this sits

| | |
|---|---|
| Side of the contract | **Above.** It talks to the machine only through the `Machine` interface in [contract.md](contract.md) |
| May import | `machine.contract`, `machine.report`, the shared op core. **Never** `machine.mapper` or `machine.grbl` |
| Tested against | **The fake machine,** including its bad behaviour (E-stop, link lost, a refused program line) |
| After verification at the machine | Should not change. If it has to, the contract was wrong, and that is handled as a contract change |
| Which machine it gets | Chosen once, at start-up, outside this code: the real one, `--sim` or `--fake` |

## Goal

The part of the agent that faces GPRO, kept running on the shop laptop with no one
looking after it. It:

- is handed one `Machine` at start-up and never knows what is behind it;
- offers a local API at `http://localhost:8765` that GPRO's own pages, open in the
  shop laptop's browser, call directly;
- sends a small status report to cnc.fpro.team so every other computer can see what the
  machine is doing;
- is set up on the laptop with one pasted line.

It serves no pages. The CNC screen is a page of the GPRO site ([05](05-gpro-site.md),
[06](06-cnc-screen.md)) whose script calls this API.

## Background

- **How the page reaches it** (decision 3 in the [README](README.md)): a page from
  `https://cnc.fpro.team` makes ordinary requests to `http://localhost:8765`. Browsers
  permit this once the person has allowed it, the way they allow a camera: Chrome
  (142 and later) and Firefox (151 and later) ask "allow cnc.fpro.team to connect to
  apps on this device?" the first time. Safari is not supported on the shop laptop.
  An older Chrome or Firefox does not ask at all and simply allows it. Current
  Chrome needs macOS 13, so on a Monterey laptop the browser is Firefox. Confirmed
  from Chrome's own page: the prompt is in Chrome 142, covers addresses on this
  computer, and needs an `https://` page. Not confirmed anywhere, so for the trial:
  Firefox's version, whether the answer is remembered, and whether an event stream
  is covered as a `fetch` is.
- A running cut does not need the internet or the browser: the agent runs it. Status
  reports simply fail quietly and resume. Loading the screen does need the site
  (working with no internet is a version 2 goal).
- **`web/ops/core.py` cannot be imported as it is.** The file has no Flask imports, but
  importing it runs `web/ops/__init__.py`, which loads every op and, through them, the
  services and models. It also has one global registry and imports the MCP allow list.
- The server runs as exactly one Cloud Run instance with one worker (`docs/deploy.md`),
  so values kept in its memory are shared by every visitor. The database file is
  copied to the bucket only after a request that changed it (`web/db_backup.py`), so a
  status report kept in memory costs nothing.

## Scope

In: the trial of the browser permission, the agent process, its local API, events to
the page, the checks on who may call
it, status reports (the sending side), the machine key, install and uninstall for
macOS, start at login, keeping the laptop awake during a cut, "Copy diagnostics".

Out: receiving status and everything else on cnc.fpro.team ([05](05-gpro-site.md)),
the screen ([06](06-cnc-screen.md)), running a job from the screen ([08](08-cut-button.md)),
Windows and Linux, updating itself.

## Approach

### The process

- `python -m machine.server`. One process, bound to **127.0.0.1 only**, port 8765.
  `--fake` and `--sim` choose the machine; with neither, the real board. That choice
  is made in one small start-up file, the only place that imports both
  `machine.server` and `machine.mapper`.
- **Web server: to choose at the start of this unit.** It needs threads (an event
  stream stays open while other requests are served) and little else. Flask with
  `waitress`, or the standard library's `ThreadingHTTPServer`, are the candidates;
  prefer whichever adds least to the install.
- Holds one `Machine` (the contract) for the life of the process. The machine
  reconnects to the board by itself when it reappears (USB replugged, control box
  power cycled); this half only sees `disconnected` come and go.
- Logs to a rotating file in the platform's log folder. "Copy diagnostics" returns the recent
  log, the current `MachineStatus`, and the board's recent traffic, which comes up
  through the contract's board passage as text.

### Local API

- **One op per action in the contract, and nothing more.** The op's input and output
  are the contract's own models; the op adds no meaning of its own. If the screen
  needs something the contract does not have, the contract is changed first
  ([contract.md](contract.md), rule 7); it is never worked round here.
- Each is declared once, with a typed pydantic input and output and every field
  described, the way GPRO's ops are. **First task:** move the pieces of
  the op core that have no ties to GPRO's data (`op()`, `OpInput`, `OpOutput`, the
  error envelope, a registry that can be instantiated) somewhere both `web/ops/` and
  the agent can import, so there is one definition of what an op is. Do not copy it.
- `POST /machine/api/ops/<name>`, with the same envelopes as `/api/ops/<name>`.
  The contract's `RefusedError` becomes the op error, reason included.
- A new `OpKind.MACHINE`, with a test in `tests/ops/` that no machine op can ever be
  on the MCP allow list (`plans/mcp-access.md` asks for this).
- `GET /machine/api/events`: Server-Sent Events. The `MachineStatus` on connect, then
  each time it changes.
  **Only the CNC screen opens this stream.** A browser allows about six connections to
  one address, so a stream on every tab would lock the seventh tab out.
- `GET /machine/api/status`: the `MachineStatus` once, for anything that only needs a
  glance.

### First: the trial

Before anything else, about an hour, on the shop laptop's own browser (Brian has
the likely laptop to hand, 14 December 2026). It needs no code from any unit, so it is
done before unit 01 ([README](README.md), "Order"). The page has to come from a real
`https://` address: a throwaway test page on the site (behind the login, removed
afterwards) or on any static host.

- A ten-line local server on port 8765 and a page on an `https://` address that calls
  it. Does the browser ask? Once allowed, does it stay allowed after a restart? Do a
  `POST` with a JSON body and an open event stream both work?
- Try Chrome and Firefox. Note the exact wording of the prompt, for the how-to page.
- **If it works: carry on as written. If it does not:** the fallback is this half
  also serving the CNC screen's files at `localhost:8765`, with links to and from the
  site. That changes units 05 and 06 (where the page lives), and nothing else.

### Who may call it

- **The `Origin` of every request must be the GPRO site** (`https://cnc.fpro.team`;
  the address is set at install, so a local copy of the site can be used when
  developing), and the `Host` must be `localhost:8765` or `127.0.0.1:8765`. Anything
  else is refused. So no other website open on the laptop can drive the machine.
- The usual cross-origin answers (CORS) are given to that one origin only, including
  to the browser's advance check before a `POST`.
- A request that changes anything must be a `POST` with a JSON body.
- **One driver at a time:** the first page to take control holds it; other tabs watch
  and can take control explicitly.
- **Dead man for hold-to-jog:** the page sends a heartbeat while a jog button is held;
  if it misses it for about 250 ms it calls the contract's `jog_cancel`. A false
  cancel only stops a jog early.
- **Holding a button is a run of short jogs, never one long one**
  ([contract.md](contract.md), "How actions behave"). While heartbeats arrive, this
  half keeps the machine a short distance ahead (the policy's longest single jog);
  when they stop it cancels. The dead man covers the page dying; the short jogs
  cover this process dying, when nothing is left to send a cancel and the board
  would finish whatever it had been given. On a machine that has not been homed
  nothing else would stop it before the end of its travel.

### Identity

- At install the agent makes itself a random id and takes a name ("Shop laptop"),
  kept in the platform's config folder. They never change for that install.
- The local API gives the id, the name, the agent's version and the contract's
  version, and whether the machine behind it is real, simulated or fake.
- Every status report carries the id and the name. So the site knows which agent it
  is hearing from, and a page can tell whether the agent it reaches on this laptop is
  that same one ([05](05-gpro-site.md), "Which browser is the shop laptop's").
- A fake or simulated machine never reports to the live site as the machine.

### Status reports

- The agent posts a report to cnc.fpro.team: every 2-3 seconds while a job runs, about
  every 30 seconds otherwise, and at once on a state change.
- Contents: machine state, the job (part id, job id, names, tool), current operation,
  percent done, time remaining, expected finish, alarm text, agent version, time sent.
  This format is all that passes between the agent and the site ([05](05-gpro-site.md)). It is
  one pydantic model beside the contract (`machine/report.py`), built from the
  contract's `MachineStatus`, and imported by both sides. Importing it brings in no
  serial port and no grblHAL.
- Sent with the **machine key**: a random secret set on the Cloud Run service
  (`MACHINE_KEY`) and given to the agent at install, stored in the platform's config
  folder. The key lets its holder post status and cut history
  and nothing else. It cannot move the machine, so it can be shown to any logged-in
  user on the how-to page.
- The cloud never sends commands to the agent. There is no route for it.

### Install

- One line, pasted into Terminal:
  `curl -fsSL https://cnc.fpro.team/agent/install.sh | sh`
- **Anything the script asks is read from the terminal (`/dev/tty`), not from
  standard input:** under `curl … | sh` standard input is the script itself, so a
  plain `read` for the machine key would swallow the script's next line.
- **`/agent/` and the two ops the agent calls are reached with no login.** Every
  route on the site is behind `@login_required` today (`web/auth.py`), and `curl`
  has no session. `/agent/` is public on purpose; the reporting ops accept the
  machine key in place of a session, and only those ops do ([05](05-gpro-site.md)).
- It installs `uv`, a pinned Python and the agent package; sets the agent to start at
  login and restart after a crash (on macOS, a LaunchAgent); checks
  `http://localhost:8765` answers; prints "✓ GPRO machine agent is running. Now go
  back to the set-up page in your browser".
- No admin password: everything goes in the user's own folders.
- Running it again repairs and updates. An uninstall script removes everything.
- **What gets published:** each deploy puts the agent package and the install script
  under `/agent/` on the site, with a version that changes **only when what is in
  the package changes** (a hash of every file in it), so a fix to a web page is not
  a new agent. The package holds `machine/` and everything it imports from the rest
  of the repository, and never the machine key. That is more than `machine/`: the
  shared op core, and from `src/utils/` the units and the G-code reader (the
  accepted-codes check before a job is loaded, and `compare`,
  [07](07-gcode.md)). A test builds the package, imports it with nothing else on
  the path, and fails if anything is missing; the hash is taken over the built
  package, so a change to the reader is a new agent version. The package has its
  own short list of dependencies (`pydantic`, `pyserial`, the web server), apart
  from the site's `requirements.txt`. Check `.gcloudignore` lets it through.
- **The site and the agent can be different versions,** because the site changes on
  every deploy and the agent only when a person updates it. So the local API only
  ever grows: a field or an op may be added, never changed or removed, while an older
  agent may still be in use. The API reports the agent's version and the contract's;
  the page checks them and says "update the agent" rather than misbehave.
- **Updates are by hand** (decision 10): the agent compares its version with the
  site's and reports "update available"; the screen says so; a person runs the install
  line with the machine idle. The installer refuses while a job is running and keeps
  the previous version to fall back to if the new one does not start.
- The laptop is kept awake while a job runs. **That does not cover closing the lid,**
  which sleeps a Mac whatever `caffeinate` says, and may cut power to the USB port
  and so to the controller ([00](00-hardware.md)). The screen says "keep the lid
  open" while cutting; what the port does on sleep is measured at bring-up.
- `python -m machine.server stop | start | status`: for a person who needs the USB
  port for the command line (bring-up, a capture), and to see whether it is running.

### Operating systems

Only macOS is built now. **The shop laptop may change, so nothing outside one folder
may know which system it is on.**

- `machine/server/platform/` has one interface and one file per system. The interface
  is everything that differs:

| | macOS (built now) | Windows 10/11 (later) | Linux (later) |
|---|---|---|---|
| Where config, the machine key and logs go | `~/Library/Application Support`, `~/Library/Logs` | `%LOCALAPPDATA%` | XDG folders |
| Start at login, restart after a crash | LaunchAgent | Scheduled Task | systemd user service |
| Keep awake during a cut | `caffeinate` | A Windows power request | `systemd-inhibit` |
| Install line | `install.sh` in Terminal | `install.ps1` in PowerShell | `install.sh` |

- **A test** fails if any file outside that folder (and the install scripts) contains a
  system-specific path or command (`~/Library`, `launchctl`, `caffeinate`, `%APPDATA%`,
  `systemd`…), or asks which system it is running on.
- Paths are built with `pathlib`, never by joining strings with `/`.
- The CNC half is already free of this: `pyserial` is the same on all three, and the
  board is found by its USB identity, not by a port name like `/dev/cu…` or `COM3`.
- Wherever these plans say `~/Library/…` or LaunchAgent, read "what the platform file
  for this system provides".

## Tasks

Done ahead of everything (see the [README](README.md), "Order"):

- [ ] **The trial** of a site page calling a local server, in Chrome and Firefox

First session, the API:

- [x] Choose the web server
- [x] Move the reusable op core; `OpKind.MACHINE`; never-on-MCP test
- [x] `machine/server/`: an op for every action in the contract, events, status
- [x] Origin and Host checks, CORS for the one origin, one-driver lock, dead man,
      hold-to-jog as short jogs; tests for each
- [x] Identity and version in the API and in every report; the rule that the API
      only grows
- [x] Status report model and sender; machine key
- [x] Tests: the local API against the fake machine, every problem kind included

Second session, living on the laptop:

- [x] `machine/server/platform/`: the interface, the macOS file, and the test that
      nothing outside it is system-specific; start at login, keeping awake
- [x] Install and uninstall scripts (questions read from the terminal); publishing
      under `/agent/` with no login; version by hash of the built package; the test
      that the package imports on its own
- [x] `stop`, `start`, `status`; "Update available" and "Copy diagnostics"
- [x] Docs: `docs/architecture/README-MACHINE.md`, `README-SERVER.md`, `docs/deploy.md`
      (what each deploy publishes)
- [ ] **Run the install line on the shop laptop itself** (Brian). Everything above
      was run on a development Mac with a stand-in for `launchctl`
- [x] **The joining test** (once unit 03 exists): the same API tests with the mapper on
      the simulator underneath. The first time the two halves meet; it should pass
      without changing anything in this unit. **It did** (`test_joined.py`)

## Built: what it found

The first session, 14 December 2026. How the code is built is in
`docs/architecture/README-MACHINE.md`, "The GPRO half". To see it run:
`python -m machine.server --fake --site http://localhost:5000`.

Decided in building it. **Brian confirmed all fifteen on 14 December 2026.**

| Point | What the code does |
|-------|--------------------|
| The web server | The standard library's `ThreadingHTTPServer`. Three routes; nothing added to the install, and no Flask in `machine/` |
| Where the op core went | `opcore/`, a package at the top of the repository, beside `web/` and `machine/`. `web/ops/core.py` is now the site's registry on top of it; a registry is made, not global, so the agent has its own |
| What the ops are called | `machine_` and the contract's action: `machine_jog`, `machine_run_program`. The action names alone (`stop`, `jog`) do not fit the standard for an op's name, and the prefix makes one unmistakable in an allow list |
| What an action's op returns | The `MachineStatus` once the action is accepted |
| Ops that are not contract actions | Four, all about the page: `get_agent_info`, `take_control`, `release_control`, `hold_jog`. Nothing about the machine was added |
| How a tab says who it is | A header, `X-GPRO-Client`, with an id the page makes for itself |
| What a tab that is not driving may do | Stop, pause, cancel a jog, read the settings. Anything that can only make the machine stop |
| When the driver changes | Only on purpose (`take_control`, `release_control`). A driver whose tab was closed is not forgotten by itself |
| The dead man | 250 ms without a `hold_jog` call cancels the jog. The page is expected to call about every 100 ms |
| A held jog on the rotary axis | Kept a quarter of a second ahead, since `held_jog_step` is in inches. To look at with the contract's other rotary question |
| No request without the site's `Origin`, none at all | So `curl`, and the install script's check that the agent answers, must send the `Origin` themselves (second session) |
| What a report carries beyond the plan's list | The program's name, whether it is a check, and its outcome |
| The key's header; where reports go | `X-Machine-Key`, to `/api/ops/report_machine_status`. Unit 05 receives it |
| A fake or simulated machine | Reports only to a site on this computer (`localhost`), never to the live one |
| Time remaining | Not worked out here: the report has the field, and unit 08 fills it |

Found on the way:

- **The joining test passed with nothing changed above the line.** Its two failures
  were both the test's own: home is a corner of the simulated table, and a held
  jog cannot be judged with the simulated board running twenty times faster than
  life.
- **A held jog will stutter on the real board at high speed** if the board is asked
  for its position less often than a short jog lasts: at 200 inches a minute,
  0.25 inch is 75 ms. At 60 inches a minute on the simulated board it is smooth.
  This is feel, for unit 06 and bring-up: the cure is a longer `held_jog_step` or
  asking the board more often, and both are below the line or policy.
- **(Done, 15 December 2026: unit 05 built it, and the real agent's reports were
  seen arriving.)** "A report reaches a local copy of the site" waited for unit 05, which builds
  the op that receives it. Here the sender is tested against a stand-in for the
  site.
- **`main` was merged into this branch first** (sign-in for every user, and the MCP
  endpoint, had changed the op core). The program-limits migration now follows the
  users migration.

## Built: living on the laptop

The second session, 14 December 2026. How it is built is in
`docs/architecture/README-MACHINE.md`, "Living on the laptop".

**Tried for real, in a sandbox:** a local copy of the site served the install line,
which was piped to `sh` with a throwaway home folder and a stand-in for `launchctl`
that starts whatever it is asked to load. It downloaded the package, installed `uv`,
Python 3.12 and the requirements, started the agent, and the agent answered. Then:
a changed file gave a new version and the line updated to it, keeping the key and
the version before; a version made not to start was rolled back to the one before;
the uninstall line left nothing. **Not tried:** the real `launchctl`, a login, a
crash, a sleeping laptop, macOS Monterey, an Intel Mac.

Decided in building it. Each is for Brian to confirm or change:

| Point | What the code does |
|-------|--------------------|
| Where the package is built | By the site, from its own files, the first time `/agent/` is asked after a deploy. No build step was added to the deploy |
| What the site may import from `machine/` | Now also `machine/package.py` (the standard library only), beside the contract and the report |
| What comes from `src/` | Only the modules the agent imports (five files), with empty `__init__.py` files. GPRO's own `src/__init__.py` loads the whole engine, which would have made every engine fix a new agent version |
| The version | The first 12 characters of a hash of the package's files, in `machine/server/VERSION`. A checkout is `dev` and never says "update available" |
| The install scripts are not in the hash | A fix to a script is not a new agent |
| Python | 3.12, fetched by `uv` into the agent's own folder. `uv` is installed there too, off the `PATH`, by its own installer from astral.sh: **the one thing the install fetches that is not from our site or PyPI** |
| The machine key at install | Asked at the terminal; Return keeps the one the laptop has, or does without. `GPRO_MACHINE_KEY` set beforehand skips the question |
| Versions kept | The running one and the one before it |
| "Did it start?" | The local API answers within 30 seconds. If not, back to the version before |
| When the agent asks about updates | At start and every hour. `get_agent_info` gained `latest_version` and `update_available` |
| `stop` | Refused while a program runs. It stays stopped until `start` or the next login |
| Kept awake | From a program's start to its end, a pause included: display and system. Not during jogging or homing |
| Diagnostics | A new op, `get_diagnostics`: the fifth about the page. The last 400 log lines are kept in memory |
| Logs | `agent.log`, five files of 2 MB. `traffic.log` is not kept to a size yet |
| Told to end (logout, shutdown, Ctrl-C) | **The agent stops the machine first** if it is moving, running or paused: the contract's `stop`, spindle off. Then it closes. Asked by Brian, 14 December 2026: left alone, the board would run out the moves it holds and sit in the stock with the spindle turning. macOS is asked to wait 30 seconds for this (`ExitTimeOut`) |
| The machine found busy (agreed with Brian, 15 December 2026) | When the agent starts, and when a lost connection comes back, a machine found moving, running, paused or with its spindle on is stopped the same way. So an agent that crashes in a cut and is started again (about five seconds) stops the board instead of leaving it to run out its moves and sit in the stock with the spindle on. Done in the GPRO half with the contract alone: the contract, the mapper and the command line are unchanged |
| What neither covers | The time with no agent at all: killed and not yet back, a frozen laptop. The board runs out the moves it holds, and only the E-stop reaches it. A pulled cable or a laptop that sleeps kills the board itself ([contract.md](contract.md), "How actions behave"). **For bring-up:** during an air cut, end the agent and see the board stop; kill it outright and see how far the board goes before the new agent stops it |

Found on the way:

- **The install script cannot check the agent without saying which site it is,** as
  the first session expected: its check sends the site's `Origin`.
- **Loading a LaunchAgent straight after unloading it is refused** for a moment, so
  the macOS file tries again for five seconds.
- **(No longer, since unit 05, 15 December 2026.)** Reports got a 401 from the site until unit 05 built the op that receives them
  with the machine key. Seen in the trial; expected.
- **The local copy of the site had been uploading `traffic-*.log` files** from
  bring-up work: `.gcloudignore` now leaves out `*.log`.
- **For unit 05's how-to page:** macOS shows a "Background Items Added" notice the
  first time; and the install line is in the platform file (`install_line`).

## Done when

Every action in the contract can be called through the local API against the fake
machine; the events stream follows it; a report reaches a local copy of the site; and
no file here imports `machine.mapper` or `machine.grbl`.

## Open questions

- Port 8765: fine, or pick another?
- Is the GitHub repository public? If not, `/agent/` serving the package without a
  login makes that code public.

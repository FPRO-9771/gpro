# Plan 02: The Machine Agent and Setting Up the Shop Laptop

**Status:** Not started · Part of [machine-control](README.md) · Builds on
[01-core.md](01-core.md)

## Goal

A small program on the shop laptop that is always running, needs no one to look after
it, and can be set up on a new laptop with one pasted line. It:

- owns the USB connection through the core from plan 01;
- serves GPRO on that laptop at `http://localhost:8765`, passing normal pages through
  to cnc.fpro.team and adding the CNC screen itself;
- sends a small status report to cnc.fpro.team so every other computer can see what
  the machine is doing;
- updates itself from the live site.

## Background

- **Why the agent serves the page:** the CNC screen, the menu item and the Cut buttons
  must talk to the agent. If those pages came from cnc.fpro.team, every browser would
  stand between them: mixed content (secure page to `http://`), Chrome's Local Network
  Access prompts, and Safari blocking `localhost` from secure pages entirely
  ([WebKit bug 279249](https://bugs.webkit.org/show_bug.cgi?id=279249)). From one
  address, none of that applies.
- **The shop laptop** is likely a Mac on macOS Monterey 12.7 (can't be upgraded).
  Safari there stopped at 17.6 (July 2024); Chrome stopped at 150. Current Firefox still
  supports it. The pass-through design works in any of them.
- **The server** runs as exactly one Cloud Run instance with one worker
  (`docs/deploy.md`), so values kept in its memory are shared by every visitor. Every
  request that changes data copies the whole SQLite file to the bucket
  (`web/db_backup.py`), so frequent writes to the database are to be avoided.
- `SESSION_COOKIE_SECURE` is on in production (`config.py`). Cookies passed through the
  agent over plain `http://localhost` need care (see Approach).

## Scope

In: the agent process, its local API, the pass-through, status reports and the
server's side of them, the machine key, install/update/uninstall scripts for macOS,
Windows and Linux, auto-start and restart, keeping the computer awake during a cut, the
"Set up the shop laptop" how-to page, "Copy diagnostics".

Out: the CNC screen's own layout (plan 03), job streaming (later).

## Approach

### The agent process

- `python -m machine.agent`. Single process, binds **127.0.0.1 only**, port 8765.
- Holds one `MachineService` (plan 01) for the life of the process; reconnects to the
  board by itself when it reappears (USB unplugged and replugged, control box power
  cycled).
- Logs to a rotating file in the user's own folders; "Copy diagnostics" returns the
  recent log plus the current `MachineState`.

### Local API: machine ops

- Machine actions are ops with GPRO's `op()` shape (typed pydantic input and output,
  described fields), registered in **the agent's own registry**, so cnc.fpro.team never
  lists ops it can't run. Reuse `web/ops/core.py`'s `op()`, models and errors (it has no
  Flask imports); do not copy them. If `run_op` can't take a second registry cleanly,
  refactor it so it can.
- A new `OpKind.MACHINE`. `tests/ops/test_core.py` gains a test that no `MACHINE` op can
  ever be on the MCP allow list (`plans/mcp-access.md` asks for this).
- Served as `POST /machine/api/ops/<name>`, same envelopes as `/api/ops/<name>`.
- State changes pushed to the page with Server-Sent Events (`/machine/api/events`):
  a snapshot on connect, then changes. The page never polls the board.
- **Only requests from this agent's own pages are accepted:** check `Origin`/`Host`
  is `localhost:8765`, so no other website open on the laptop can drive the machine.
- **One driver at a time:** the first page to take control holds it; other tabs watch
  and can take control explicitly.
- **Dead man for hold-to-jog:** the page sends a heartbeat while a jog button is held;
  if the agent misses it for about 250 ms it sends jog cancel (`0x85`).

### The pass-through to cnc.fpro.team

- Every path the agent doesn't serve itself is forwarded to cnc.fpro.team over HTTPS,
  with the response passed back. The agent serves: `/machine/...` (the CNC screen and
  its API) and the CNC screen's static files.
- Tells GPRO's pages they are on the shop laptop: the agent adds a header on forwarded
  requests (for example `X-GPRO-Shop-Laptop: 1`, signed with the machine key) so
  `base.html` can switch the menu item and Cut buttons to live mode. A page served
  without it is a view-only computer.
- **Cookies:** strip `Secure` (and any `Domain`) from `Set-Cookie` on the way back so
  login works over `http://localhost` in every browser, Safari included. **Spike this
  first**, with the site's `APP_PASSWORD` login, before building on it.
- Downloads (G-code ZIPs) and redirects must pass through unchanged.

### Status reports to the cloud

- The agent posts a status report to cnc.fpro.team: every 2-3 seconds while a job runs,
  about every 30 seconds otherwise, and at once on a state change.
- Contents: machine state, the job (part id, job id, names, tool), current operation,
  percent done, time remaining, expected finish, alarm text, agent version, time sent.
- **Server side:** `report_machine_status` op (called only with the machine key) stores
  the latest report in memory; `get_machine_status` (read) returns it, with how old it
  is. No database writes. After a server restart the status reads unknown until the
  next report.
- A report older than about a minute shows as "CNC · last seen 2:10 PM" on other
  computers.
- The reports keep the Cloud Run instance warm while the laptop is on. Check the cost
  impact is negligible.
- **Cut history** is the one database addition: a `MachineRun` row per job cut (part,
  job, started, finished, outcome: done, stopped or alarm), written at start and end.
  Ops: `start_machine_run`, `finish_machine_run` (agent, machine key), `list_machine_runs`
  (read). Migration in `migrations/`, model in `web/models.py`, documented in
  `docs/architecture/README-DATA.md`.
- The cloud never sends commands to the agent. There is no route for it.

### The machine key

- A random secret set on the Cloud Run service (`MACHINE_KEY`, added to
  `docs/deploy.md`'s environment table) and given to the agent at install.
- The install line asks for it once, or the how-to page shows it to a logged-in user
  with a Copy button. Stored in the user's own config folder.

### Install, update, uninstall

- **One line per system**, served by the live site:
  - macOS and Linux (Terminal): `curl -fsSL https://cnc.fpro.team/agent/install.sh | sh`
  - Windows (PowerShell): `irm https://cnc.fpro.team/agent/install.ps1 | iex`
- The script installs `uv`, a pinned Python, and the agent package downloaded from the
  site; sets up auto-start; checks `http://localhost:8765` answers; prints a last line
  such as "✓ GPRO machine agent is running. Open GPRO at http://localhost:8765".
- **No admin password:** everything goes in the user's own folders.
- Running it again repairs and updates. An uninstall script removes everything.
- **The site serves the agent:** each deploy publishes the `machine/` package (zip or
  wheel) and the install scripts under `/agent/`, with the version. Check the
  `.gcloudignore` and the build include what's needed.
- **Self-update:** once a day and at start, the agent compares its version with the
  site's and updates itself if behind. An "Update now" button calls the same thing.
- Everything that differs by system lives in one small module, `machine/platform/`,
  one version per system:

| | macOS | Windows 10/11 | Linux |
|---|---|---|---|
| Starts at login, restarts on crash | LaunchAgent (`RunAtLoad`, `KeepAlive`) | Scheduled Task at log-on, restart on failure | systemd user service |
| Keep awake during a cut | `caffeinate` | Windows power request (`SetThreadExecutionState`) | `systemd-inhibit` |
| Config and log folders | `~/Library/Application Support`, `~/Library/Logs` | `%LOCALAPPDATA%` | XDG folders |

### The how-to page: "Set up the shop laptop"

On cnc.fpro.team (it must work before anything is installed), written for a student
who has never opened Terminal. It detects Mac or Windows and shows only those steps:

1. Open Terminal (Command and Space, type Terminal, Return) or PowerShell, with a
   picture.
2. Copy button beside the install line; paste with Command-V or Ctrl-V; press Return.
3. What appears while it runs, and the last line that means it worked. No password.
4. "Open GPRO on this laptop" button, and "bookmark this address".
5. If something goes wrong: the common messages, what each means, and "copy everything
   in the window and send it to Brian".

The page also checks whether the agent answers on this computer (best effort; it may
be blocked by the browser, in which case it says so) and shows "Installed and running".
The CNC screen's "not connected" states link here.

Mockup: the "How-to: set up the shop laptop" artboard in
https://claude.ai/artifact/YBZKcfAd2zYtTqrHEcVPe6

## Tasks

- [ ] Spike: pass-through with login cookies over `http://localhost` in Firefox,
      Safari and Chrome; downloads and redirects
- [ ] Machine registry on `op()`; `OpKind.MACHINE`; never-on-MCP test
- [ ] `machine/agent/`: local API, SSE events, Origin check, one-driver lock, dead man
- [ ] Pass-through with the shop-laptop header
- [ ] `MACHINE_KEY`; `report_machine_status`, `get_machine_status` (in-memory)
- [ ] `MachineRun` model, migration, ops
- [ ] `machine/platform/` for macOS, Windows, Linux
- [ ] Install, uninstall scripts; publishing the agent and scripts on each deploy
- [ ] Self-update and "Update now"
- [ ] "Set up the shop laptop" page and its route
- [ ] "Copy diagnostics"
- [ ] Docs: `docs/deploy.md` (new variable, what each deploy publishes),
      `docs/architecture/README-MACHINE.md`, `README-OPS.md`, `README-DATA.md`
- [ ] Tests: agent API against the simulator; status ops; pass-through header and
      cookie handling

## Open questions

- Should the how-to page show the machine key to any logged-in user, or only after a
  mentor password?
- Port 8765: fine, or pick another?

# Plan: Machine Control

**Status:** Designed 13 December 2026; nothing built yet · **Priority:** 5 (unblocked:
the new controller parts are ordered)

## Goal

GPRO talks to the CNC directly. First as a **bring-up and diagnostics tool** for the
day the new controller is wired in, then as the lasting **CNC screen**: manual control
(jog, home, zero, spindle) and, later, cutting a part's jobs with one Cut button, like a
3D printer.

Nothing built for bring-up is thrown away: the diagnostics screen and the job screen
are the same screen, on the same machine-control core.

## Background

### The hardware

- **Machine:** OMIO X8-2200L, 4 axes (XYZ plus the A rotary chuck), Jingrui VFD
  spindle, front-panel E-stop.
- **Old controller:** the OMIO USB card, which only Mach3 can drive (closed plugin
  DLL, undocumented protocol). It stays in the box, unplugged, so the swap can be
  undone.
- **New controller:** an Expatria **PicoBOB** (RP2040) running **grblHAL**, plugged by
  DB25 into a generic DAOKI Mach3-style breakout board. The breakout drives the
  existing stepper drivers and gives 0-10 V spindle speed to the VFD.
  - Ships as a different axis layout: it needs an **XYZA firmware build**.
  - The X and Z limit switches **share one input**.
  - No SD card. Connects to the computer by USB (a USB-C cable is ordered).
- **Open:** the motor supply voltage (pending a power converter).

grblHAL does all the timing-critical work (acceleration, arcs, step pulses, soft
limits, homing). GPRO only sends plain-text G-code lines and reads the replies. That
split is what makes this safe for students to build.

### What changed from the earlier version of this plan

The earlier plan (and the December 2026 upgrade write-up) assumed Heroku, a Flexi-HAL
board and the browser's Web Serial API. GPRO now runs on Google Cloud Run
(`docs/deploy.md`), the board is a PicoBOB, and the decision below replaces Web
Serial.

## Decisions (13 December 2026, with Brian)

1. **A Python machine agent on the shop computer owns the USB port.** Not Web Serial.
   - The machine code is Python, tested with pytest, in GPRO's own conventions.
   - A cut keeps running if the browser tab closes, crashes or the laptop's screen
     sleeps.
   - It works from a command line on power-on day, before any screen exists.
   - The shop laptop is likely an older Mac stuck on **macOS Monterey 12.7**. Chrome
     stopped updating there (Chrome 150 was the last), so Web Serial would have run in
     an unpatched browser. The agent needs only Python.
2. **The agent's code lives in this repo** (a top-level `machine/` package) and is
   **served by the live site**: every deploy publishes it, the install line downloads
   it, and the agent updates itself from the site once a day.
3. **On the shop laptop, GPRO is opened through the agent** at
   `http://localhost:8765`. The agent passes normal pages through to cnc.fpro.team and
   serves the CNC screen itself. One address means no browser rule (mixed content,
   Local Network Access, Safari's blocking of `localhost` from secure pages) can get in
   the way. Firefox or any current browser works.
4. **One install line per system**, pasted into Terminal (Mac) or PowerShell
   (Windows), with a how-to page on cnc.fpro.team for students who have never opened
   either. Mac, Windows and Linux are all supported; only setup differs.
5. **Only the shop laptop controls the machine.** Every other computer sees live
   status (state, job, progress, time remaining) read-only. The cloud site has no way
   to send a command to the machine, by design. No remote Pause or Stop.
6. **Live status is kept in server memory, not the database.** The database only gets
   one row per cut (history).
7. **One CNC screen, two ways in:** the CNC menu item (manual) and a Cut button on a
   part's job (job loaded). Same components in both, and read-only on other computers.
8. **The red E-stop at the machine is the safety system.** On-screen Stop is a
   convenience.
9. **AI never moves the machine.** Machine ops never go on the MCP allow list
   (`plans/mcp-access.md` already says so); reading status may, later.

## The sub-plans

| Order | Sub-plan | What | Needs hardware |
|-------|----------|------|----------------|
| 0 | [00-hardware.md](00-hardware.md) | Background: the no-cut controller swap, the parts, wiring, and the hardware facts the code must respect | It is the hardware |
| 1 | [01-core.md](01-core.md) | The `machine/` package: transport, protocol, link, machine state, services, simulator; command line with diagnostics | Only to finish (power-on day) |
| 2 | [02-agent-and-setup.md](02-agent-and-setup.md) | The agent process: local API, pass-through to cnc.fpro.team, status reports, install scripts, auto-start, self-update, how-to page | No |
| 3 | [03-cnc-screen.md](03-cnc-screen.md) | The UI: CNC menu item, manual screen, job screen, read-only view, cut history, time estimates | No (simulator) |
| Later | (not yet written) | Job streaming and the Cut button working end to end; grblHAL-ready G-code output (no M98 subroutines) | Yes |

01 is written to be done first and alone. 02 and 03 can overlap once 01's state model
and command service exist.

### What to bring to power-on day

01 complete: `python -m machine status`, `python -m machine diag` and
`python -m machine console` against the real board. The screens are not needed.

## Related material

- Architecture proposal with diagrams (Claude Doc):
  https://claude.ai/artifact/CR52dQ4DURUKXBkmz8bApS
- Clickable mockup of every screen: https://claude.ai/artifact/YBZKcfAd2zYtTqrHEcVPe6

## Open questions

- **Shop laptop:** which Mac model? Does it have USB-C, or only USB-A (the ordered cable
  is USB-C)?
- **Known-good grblHAL settings:** saved from the board into GPRO once tuned (leaning
  this way), or a file in the repo?
- **Travel limits:** grblHAL's `$130`-`$132` or GPRO's `MachineSettings.max_x/max_y` as
  the source of truth? Leaning grblHAL, with GPRO reading them when connected.
- **Homing with X and Z on one input:** home Z alone first, then X?
- **E-stop wiring:** which PicoBOB input it reaches through the DAOKI board, and does it
  also cut motor power?
- **Who may use the CNC screen:** anyone logged in, or mentors only at first? Console
  and Settings at least may need a mentor.
- **A phone or tablet pendant someday?** It would change the layout and mean the agent
  listens beyond `localhost`. Not in scope now.

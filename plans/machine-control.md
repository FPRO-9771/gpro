# Plan: Direct Machine Control ("Print" Button)

**Status:** **Ambition — blocked.** Depends on replacing the CNC's interface board to
move off Mach3. Nothing here starts until that hardware change happens.

## Goal

When the computer running GPRO is connected to the CNC, GPRO can talk to the machine
directly: see its status, and eventually start a job with one button, like a 3D printer.

## First milestone: "Can we talk to it?"

Before any job streaming, prove basic two-way communication:

- Connect to the controller from GPRO.
- Read and display live status: machine state (idle/running/alarm), position (X/Y/Z),
  feed, spindle, and limit/alarm messages.
- Send safe commands only: status query, unlock/reset, maybe home.
- **No motion from GPRO at this stage** except possibly homing, with an e-stop
  reachable at the machine.

If that works reliably, the rest is incremental.

## Things that shape the design

### 1. Which board / firmware

The interface board determines the protocol. Open-source **grblHAL** (or GRBL)
boards are the most natural fit: they take G-code over USB serial (or Ethernet on some
boards), have a documented streaming protocol, and answer a `?` status query with
machine state and position. That status query *is* the telemetry milestone.
Proprietary controllers (UCCNC, Masso, etc.) are less open to direct control from our
own software. **Choose the board with this plan in mind.**

### 2. GPRO runs in the cloud; the machine is in the shop

A cloud server can't reach a USB device on a shop computer. Options:

- **Browser Web Serial API (recommended to evaluate first):** the GPRO page, open in
  Chrome/Edge on the shop computer, connects straight to the controller over USB. No
  local server needed; GPRO can stay where it is, on Google Cloud Run at
  https://cnc.fpro.team (`docs/deploy.md`). Web Serial only works on an HTTPS page,
  which that is. Supported in Chrome and Edge, not Firefox or Safari.
- **Run GPRO locally on the shop computer** and talk serial from Python (`pyserial`).
  Simple, but means running/updating a local install.
- **Small local "bridge" agent** on the shop computer that relays between GPRO and the
  controller. Most flexible, most moving parts.

### 3. The engine's output must match the new controller

- Our G-code uses Mach3-specific features: `M98 (-path) Lnn` subroutine calls to
  separate files with absolute Windows paths. GRBL doesn't support these. (grblHAL
  may support some subroutine forms — to verify.)
- The engine already has an **inline (no subroutines) mode**
  (`supports_subroutines=False` in machine settings), so a "flattened single file"
  output mostly exists. It needs testing as the primary path.
- Arc handling, dwell (`G04 P` units), and supported G/M codes need checking against the
  chosen firmware. The arc validator from the G-code fixes plan helps here.

### 4. Safety

- A physical e-stop at the machine stays the primary safety system. GPRO is never
  the only way to stop the machine.
- "Start job" needs a pre-flight: tool loaded matches the program, work zero set,
  stock clamped (checklist confirmation), dry-run/air-cut option.
- Mentor-only permission for starting jobs, at least initially.

## Tasks (once the board is chosen)

- [ ] Choose board/firmware with GPRO control in mind (document the choice here).
- [ ] Spike: connect from a laptop with a terminal; send `?`, read status.
- [ ] Spike: Web Serial page in GPRO that connects and shows live status.
- [ ] Verify engine inline output on the new firmware (air cuts).
- [ ] Decide connection architecture (Web Serial vs. local vs. bridge).
- [ ] Later: job streaming with flow control, pause/resume/abort, progress in UI.

## Open questions

- Which board is being considered?
- Is the shop computer dedicated to the CNC? What OS and browser?

# Plan 01: The Machine-Control Core

**Status:** Not started · Part of [machine-control](README.md) · Can be built before the
board arrives, against the simulator

## Goal

A plain-Python package, `machine/`, that talks to a grblHAL controller and exposes a
clean, typed picture of the machine plus a small set of guarded actions. Everything else
(the agent, the CNC screen, a future job streamer) sits on top of it and never touches
the serial port or the protocol.

Finished, it is driven from a command line on power-on day:

```bash
python -m machine status     # connect, print one snapshot, exit
python -m machine diag       # run the bring-up checks, save a report
python -m machine console    # type lines, see every reply (logged)
```

## Background

- GPRO's own core follows the same idea: `web/ops/core.py` has no Flask imports, and
  the G-code engine in `src/` has no web imports. `machine/` is a third such package.
- It must run on the shop laptop without the rest of GPRO: **no Flask, no SQLAlchemy,
  no `web/` imports.** It may import `src/utils/` (for unit conversion and the time
  estimator in [03](03-cnc-screen.md)), which are pure.
- grblHAL protocol essentials:
  - Each G-code or `$` line gets `ok` or `error:N`. Alarms arrive as `ALARM:N`.
  - Real-time single bytes skip the line queue: `?` status, `!` feed hold, `~` resume,
    `0x18` soft reset, `0x85` jog cancel, plus override bytes.
  - `?` returns `<State|MPos:…|FS:…|Pn:…|…>`. Some fields (`WCO`, `Ov`) are sent only
    now and then; the state model keeps the last value.
  - `$I` build info, `$$` settings, `$#` offsets, `$G` modal state, `$X` unlock, `$H`
    home, `$J=…` jog.
  - `$EA`, `$EE`, `$ES` list alarm text, error text and setting metadata (name, unit,
    group). **Read these from the board; keep no copy of grblHAL's tables in GPRO.**
  - Positions are in millimetres unless `$13=1`. Store millimetres internally and
    convert for display with `src/utils/units.py`, so nothing depends on `$13`.
- Check every message and field name against the PicoBOB's actual firmware once it is
  flashed; record any differences in this plan.

## Scope

In: the five layers below, the simulator, diagnostics, the command line, tests,
`docs/architecture/README-MACHINE.md`.

Out: HTTP, the agent process, any UI, job streaming (later plan).

## Approach

### Layers

Each depends only on the one below it.

```
interfaces   machine/cli.py (now) · the agent (plan 02) · CNC screen (plan 03)
services     MachineService (guarded actions) · DiagnosticsService (checks, report)
state        MachineState snapshot + event log
link         reader thread · send queue paired with ok/error · real-time bytes · status poll
protocol     parse lines into typed records · build commands (pure functions)
transport    SerialTransport (pyserial) | SimTransport (simulated grblHAL)
```

| Layer | Owns | Knows nothing about |
|-------|------|---------------------|
| `machine/transport.py` | Opening a port; bytes in and out. `SerialTransport` and `SimTransport` share one interface | What bytes mean |
| `machine/protocol.py` | Typed records (`Ok`, `Error`, `Alarm`, `StatusReport`, `Setting`, `Message`, `Welcome`, `BuildInfo`…) parsed from lines; command builders (`jog(axis, distance, feed)`, real-time bytes). **Pure, no I/O** | Ports, threads, time |
| `machine/link.py` | The reader thread, the send queue that pairs each line with its reply, real-time bytes that bypass the queue, the status poll (about 5 per second) | What a command is for |
| `machine/state.py` | `MachineState`: one pydantic snapshot (connection, firmware, settings with names and units, state and sub-state, machine and work position, pins, alarm, last error, overrides, spindle, homed) updated from records; a timestamped event log (ring buffer, also written to a log file) | How it's shown |
| `machine/service.py` | `MachineService`: connect, disconnect, unlock, home, jog, jog cancel, set work zero, go to work zero, spindle on/off/speed, feed hold, resume, stop (soft reset), overrides, raw line (console). **Every guard lives here** and raises `InvalidError` with a reason ("Home first"), like GPRO's services | HTTP, pages |
| `machine/diagnostics.py` | `DiagnosticsService`: the ordered checks below; a saved report (JSON plus readable text) | HTTP, pages |
| `machine/sim.py` | A simulated grblHAL: welcome line on reset, `ok` per line, status per `?`, settings, alarms, a pressable limit switch and E-stop, jog moving the position over time | |
| `machine/cli.py` | `status`, `diag`, `console` | Protocol details |

Use `web/services/errors.py`'s `InvalidError`/`ConflictError` if they can be imported
without pulling in Flask; if not, move the error classes somewhere both can import
(do not copy them).

### Finding the board

Find the PicoBOB by its USB identity (vendor and product id from pyserial's port list),
not by a port name like `/dev/cu.usbmodem1101` or `COM3`, so nothing is configured per
computer. Allow an explicit `--port` override. The RP2040's USB serial needs no driver
on macOS, Windows 10/11 or Linux.

### Guards (examples; the full table goes in the code and the doc)

| Action | Allowed when |
|--------|--------------|
| Stop, feed hold | Always |
| Unlock | Alarm |
| Home | Idle or Alarm (after unlock if needed) |
| Jog | Idle or Jog, homed, target inside soft limits |
| Set work zero, spindle, go to work zero | Idle |
| Overrides | Run, Hold, Idle |
| Raw console line | Idle, and the caller confirmed the warning |

### Diagnostics: the bring-up checks

Run in order; each passes, fails, or waits for a person to confirm what they saw.
Steps 1-6 move nothing; 7-9 ask before every action. Every run is saved as a report so
a later power-on can be compared with the first.

1. **Connection:** the port is found and opens; a soft reset gets the grblHAL welcome
   line.
2. **Firmware:** `$I` reports a PicoBOB grblHAL build with four axes, XYZA. Anything
   else fails with "flash the XYZA firmware".
3. **Settings:** `$$` read and shown with names and units from `$ES`. Once a known-good
   set exists, list every value that differs.
4. **Inputs, live:** the person presses each limit switch, the E-stop and the probe;
   the check records whether the matching pin lit. X and Z share one input, so one
   press lights both: say so rather than calling it a fault.
5. **E-stop:** pressing it gives an alarm; releasing and resetting clears it.
6. **Alarms and errors:** any shown with grblHAL's own text (`$EA`, `$EE`).
7. **Spindle:** on at a low speed, then off; the person confirms the VFD.
8. **Motion, one axis at a time:** a short slow jog in the plus direction; the person
   confirms direction and distance. A 1.000 inch jog measured with a rule checks steps
   per inch.
9. **Homing:** only once 4 and 8 pass.

## Tasks

- [ ] `machine/` package skeleton; `pyserial` in `requirements.txt`
- [ ] `protocol.py` with tests for every message type, using captured real lines once
      the board is flashed
- [ ] `sim.py` (simulated grblHAL) with tests
- [ ] `transport.py`: `SerialTransport`, `SimTransport`; board discovery by USB id
- [ ] `link.py`: queue paired with replies, real-time bypass, status poll; tests
      against the simulator (including a dropped connection)
- [ ] `state.py`: `MachineState` and the event log; tests
- [ ] `service.py`: actions and guards; tests for every guard
- [ ] `diagnostics.py`: checks 1-9, saved report; tests against the simulator
- [ ] `cli.py`: `status`, `diag`, `console`
- [ ] Power-on day: run against the real board; fix the protocol to match; note
      differences here
- [ ] `docs/architecture/README-MACHINE.md`; add it to `CLAUDE.md`'s documentation
      table
- [ ] Tests in `tests/machine/`

## Open questions

- Known-good settings: where they live (see the [README](README.md)).
- Do we want `$13=1` (report inches) on the board for people using other senders, even
  though GPRO won't depend on it?

# Plan 01: The Coding

> **Built, 29 December 2026.** How it really works is in `docs/architecture/README-PRINTING.md`. This is the plan it
> was built from, and differs in places: each Mac has its own key, and each printer is one Mac's at a time.

**Status:** 1 and 2 built 25 December 2026 (`docs/architecture/README-PRINTING.md`); 27 December: printer settings, and a guided **Send to 3D Printer** (beta).
29 December: 3 and 4 built, installer included · Part of [3d-printing](README.md)

Four pieces: printed parts in GPRO, the slicer, the list of prints, the helper.

## What exists already

| Piece | Where | Use |
|-------|-------|-----|
| Browsing Onshape's folders, documents and parts | `web/services/onshape_library.py`, the In Onshape tab | As it is |
| Calling Onshape: signing, following redirects, counting, daily limits | `web/services/onshape_client.py`, `onshape_usage.py` | As it is |
| A part's size | `part_size` in `src/onshape_geometry.py` | Warn if it is too big for the A1 |
| The page for one Onshape part | `templates/onshape/part.html` | Gains the 3D print choice |
| Ops, sign-in, seasons, categories | `web/ops/`, `web/auth.py` | As they are |
| An agent on a lab computer | [machine-control/02](../machine-control/02-agent-and-setup.md) | **A design only, not built.** Share the install, self-update and key code with it, whichever is built first |

## 1. Printed parts

A GPRO `Part` is a piece of stock with drill and cut jobs. A printed part has neither, so it
gets its own table rather than a `Part` with most of it empty.

**`PrintedPart`**: name, season, category, where it is in Onshape (document, workspace, tab, part
id, microversion), size, the saved model's file, who added it, when.

**`PrintRun`**, one row per print sent: printed part, preset, filament, quantity, the sliced
file, estimated time and grams, who sent it, state, times, and why it failed if it did.

States: `waiting` → `sending` → `printing` → `done`, or `failed`, `cancelled`, `expired`,
`unknown`.

**Files** (models and sliced files) go in a folder on the mounted bucket, set by a new
`PRINT_FILES_DIR`, not in the database: the whole database is copied to the bucket on every
change. Delete sliced files after a while; they can be made again.

### Getting the model

- One new method on `OnshapeClient`: the part as a binary STL, from
  `/parts/d/{did}/{wvm}/{wvmid}/e/{eid}/partid/{partid}/stl`. Onshape answers with a redirect,
  which the client already follows.
- **Ask for millimeters.** STL has no units and slicers assume millimeters; GPRO works in inches.
  Test that a 1" cube comes out at 25.4 mm.
- `OnshapeUsage.require` first, and save the file. Count what it really takes; expect one or two
  calls. Printing again takes none. The microversion says when the part has changed since.

### On screen

- The Onshape part's page offers **Cut on the CNC** (what it does now) and **3D print**. A part with
  no flat face now ends at "GPRO cannot cut it"; it should lead to 3D print instead.
- **Download to GPRO** asks for a name and category, like the CNC import.
- The printed part's page: picture, size, preset, filament, quantity, and **Send to 3D Printer**.
  The preset and filament start on the usual choice, so most people change nothing.
- Printed parts show in the In GPRO tab beside CNC parts, clearly marked.

### Which way up

The one choice that really needs know-how. Try the slicer's automatic orientation on real team
parts first. If it isn't good enough, show the part and let the student click the face that goes
on the bed.

## 2. The slicer

Its own Cloud Run service. GPRO's has 1 CPU and 512 MiB and must stay at one instance, so a big
slice could take the whole site down.

- A container with Bambu Studio or OrcaSlicer, run by command with no screen. Test both; pin the
  exact version of the one chosen.
- One small HTTP endpoint: model, preset, filament and quantity in; sliced `.gcode.3mf`, time, grams
  and a picture out, or a plain reason why not.
- Private: only GPRO's service account may call it. One slice at a time per instance, and no
  instances when idle, so it costs nothing between prints.
- GPRO waits for the answer while the page shows "Getting it ready...". It has 8 threads, so one
  waiting is fine. If real parts take more than a minute or so, start it and check back instead.

**Presets** are exported from Bambu Studio by someone whose prints come out well, and kept in the
repo with the slicer: one printer preset, the filaments the team stocks, and about three strengths
(Draft, Standard, Strong). An exported preset may only hold its differences from a built-in one;
check that the command line handles that, or save them complete.

## 3. The list of prints

Ops in a new `web/ops/printing.py`, service in `web/services/print_service.py`.

| Op | Who | What |
|----|-----|------|
| `add_printed_part`, `get_printed_part`, `list_printed_parts` | Anyone signed in | The parts |
| `prepare_print` | Anyone signed in | Slice; returns time, grams, picture |
| `send_print`, `cancel_print` | Anyone signed in | Put in the list; take out |
| `get_printer_status` | Anyone signed in | Free, printing (what, whose, %), or not connected |
| `list_printers` (built) | Anyone signed in | Every printer, and how to connect to it |
| `create_printer`, `update_printer`, `delete_printer` (built) | Mentors | Name, address, serial number, access code |
| `claim_print`, `report_print` | Helpers, with their key | Take the next print; say how it went |

Rules:

- **The bed.** The A1 can't clear its own bed or tell that it is clear. `send_print` needs the student
  to confirm "I looked at the printer: the bed is empty and the right filament is in".
- **Printer busy: refuse**, and say whose print it is and when it should finish. No queue behind a
  running print, because nobody will have cleared the bed when it ends.
- **A waiting print expires after 2 minutes.** Nothing may start later, when the bed may no longer
  be clear.
- **One helper takes it.** GPRO runs as one process, so claiming is a single guarded update.
- **Never start a print twice.** A helper that vanishes before the file is sent gives the print back.
  After the start command it is `unknown`, and a person looks.
- **Status stays in memory**, like the CNC plan: writing progress to the database would copy it to the
  bucket every few seconds. Only a change of state is written.
- **The access code** is stored in GPRO so changing it once reaches all 8 helpers. It goes to helpers
  and, while students type it into Bambu Studio, to anyone signed in (27 December 2026). Never to a log, the
  MCP or this repo. Once helpers send every print, stop showing it.
- **AI never prints.** None of these ops go on the MCP allow list. Reading parts and status may, later.

## 4. The helper

Python, in a new top-level package, tested with pytest against a pretend printer.

- **Asks GPRO every few seconds** whether a print is waiting, over ordinary HTTPS. Nothing connects
  in to the school. All helpers use a `PRINT_HELPER_KEY`, set on the service.
- **Sends the file** to the A1 over its local file transfer (FTPS, port 990), then starts it and
  reads progress with its local messages (MQTT over TLS, port 8883). User `bblp`, password the access
  code. These are known from the community, not documented by Bambu for the A1: test 4 settles them.
- **Asks the printer first** if it is free, whatever GPRO thinks: someone may be printing from Bambu
  Studio.
- **Checks it is the right printer**: remember its certificate when set up, and refuse a different one.
- **Reports** progress, finished, and errors in plain words ("The printer is out of filament").
- One helper at a time reports the printer's status, so 8 of them don't all connect to it.

### Installing it

- It must run **for every user account**, so on a Mac it is a system service (LaunchDaemon) and needs
  an admin password once. The CNC agent is for one user; this part differs.
- It runs as an account of its own with few rights, not as root, if macOS allows it to reach the local
  network that way. Recent macOS asks a user to allow that, and a background service has nobody to ask:
  test on the lab's versions.
- One line to paste, the same line to repair or update, and it updates itself. A sleeping computer
  can't send, so at least one has to be awake: the one the student is using is.

## Tasks

- [ ] Tests 3 and 4 from the [README](README.md#test-before-building)
- [x] `OnshapeClient`: a part as STL in millimeters
- [ ] Get one from Onshape for real: only its redirect has been seen. Check a 1" part is 25.4 mm, and
      count the calls
- [x] Open a print file in Bambu Studio: a project it wants to slice again
- [x] Models, migration, `print_service.py`, ops, file storage
- [x] Onshape part page: CNC or 3D print; printed part page; In GPRO tab
- [x] Slicer service: container, endpoint, presets
- [ ] Deploy the slicer; the team's own presets
- [ ] Delete old print files
- [x] **Download print file**
- [x] Helper: claim, send, start, report; pretend printer for tests
- [x] **Send to 3D Printer** (beta), guided: file, printer details, steps in Bambu Studio
- [x] **Send to 3D Printer** for real, to the printer chosen: bed check, busy, expiry, status
- [x] A real print through the helper; the picture on the printer's screen
- [x] Printer settings for mentors, for several printers
- [x] Install, update and uninstall for all users; the setup page
- [x] Installed for real, with an admin password
- [ ] Still there after that Mac is restarted
- [ ] Docs: `README-DATA.md`, `README-OPS.md`, `README-SERVER.md`, `docs/deploy.md`, `README-PARTS.md`,
      `guides/printing-parts.md` (says today's guided steps)

## Open questions

- 8 computers asking every few seconds keeps GPRO's server awake whenever they are on. Check the cost.
- Bambu Studio's and OrcaSlicer's licence is AGPL. Running it unchanged as its own service should be
  fine; confirm before changing its code.

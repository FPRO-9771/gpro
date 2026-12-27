# 3D Printing: Where We Are

**Start here to pick the work up.** Last updated 27 December 2026.

- **Merged into `main`** 27 December 2026. **Not deployed.** Start new work from `main`.
- **Pull request #7 (`onshape-sync`) needs a fix before it is merged:** its migration `c93f7a1e5d28` and this
  work's `c9f3a5072b18` both follow `b8e2d4f61a07`, and the site won't start with two last migrations. Point
  #7's `down_revision` at `d1a4b6183c29`. It also has small conflicts in `CLAUDE.md`, `web/models.py` and
  `web/routes/settings.py`: keep both sides.
- **Why, and what was ruled out:** [README.md](README.md) · **Coding:** [01-gpro.md](01-gpro.md) ·
  **The lab:** [02-lab-setup.md](02-lab-setup.md)
- **How the code works:** `docs/architecture/README-PRINTING.md` · **Deploying:** `docs/deploy.md`,
  "The slicer"

## 27 December

Brian can't test yet, and asked to put the tests on hold, assume they will work, and add:

- **Settings > 3D Printers** (mentors): several printers, each with a short name, IP address, access code and
  serial number.
- **Send to 3D Printer (beta):** downloads the print file and shows the chosen printer's details and the steps
  in Bambu Studio. **GPRO does not send it.** The steps are from our research; nobody has followed them.

## Picking up the helper

**Decided 27 December:** the helper waits until Brian is in the lab with the printer, so it can be tried and
debugged as it is built. Until then the guided button is the way to print. No helper code exists yet.

**Work from a lab Mac.** A cloud session can't reach the printer. Run Claude Code on a Mac on the lab's
network, with `main` checked out.

In the lab, in this order. Stop at the first that fails: it changes the plan.

1. Open a print file from GPRO in Bambu Studio (next section).
2. Write down the A1's firmware version, IP address, access code and serial number. Not in this repo.
3. Check the Mac reaches the printer: the two `nc` commands in [02-lab-setup.md](02-lab-setup.md#2-the-network).
4. Turn on LAN Only Mode and Developer Mode ([how, and how to undo it](02-lab-setup.md#1-the-printer-a-mentor-once)).
   This stops the phone app and cloud printing, so tell the team first.
5. Print from Bambu Studio with only the access code, following the steps in GPRO's Send window. Fix any
   that are wrong in `templates/print/_send_modal.html`.
6. Write a short script that sends one print file to the printer, starts it and reads its progress. This is
   the first real test of the helper's idea.
7. Then build the helper: [01-gpro.md](01-gpro.md), sections 3 and 4. It uses the printers in Settings.

## The next thing to test

**Find out whether Bambu Studio opens GPRO's print file as already sliced.** Brian is testing
`Test_Plate_pla_standard.gcode.3mf` (a 100 mm square plate, 5 holes, made for the A1).

First try: the shape was right, but the screen showed **A1 mini**, "0.20mm Standard @BBL A1M" and an
active **Slice plate** button. Brian had not changed the printer from A1 mini. It looks as if only the
shape was loaded, without our slicing; the reason is not known.

Asked to try next: a new project, printer set to **Bambu Lab A1 0.4 nozzle**, then **File > Open
Project** (not drag, not Import), "as a project" if it asks. **No answer yet.**

- **It worked if** it shows an A1 (maybe named "GPRO printer"), sliced layers in Preview without
  pressing Slice plate, about 42 minutes and 29 g, and the plate in the middle.
- **If it loads only the shape again,** GPRO's file has to change before deploying. What is known of the
  file: the G-code, `printer_model` "Bambu Lab A1" and a 256 mm bed are all in it. Its
  `Metadata/slice_info.config` has a blank `printer_model_id` and filament `tray_info_idx`. Its presets
  have names of our own ("GPRO printer", "GPRO Standard", "GPRO PLA"). Compare it with a file of the same
  plate that Bambu Studio itself exports for the A1. Those are leads, not findings.
- Never print something sliced for the A1 mini on the A1.

## Built

Onshape part → **Download to GPRO** → filament, strength, how many → **Get it ready** (time and grams)
→ **Send to 3D Printer** (beta) or **Download print file**.

| Checked | How |
|---|---|
| Slicing with A1 settings, no screen, on Linux | All 6 presets on a 1" cube, with the real OrcaSlicer 2.5.4 |
| A real team part | The plate in `Test_Cut`: 42 min, 29.2 g in Standard PLA |
| The pages, start to finish | In a browser with the real slicer; Onshape stood in for |
| Printer settings and the Send window | In a browser, with two made-up printers |
| Tests | All passed |

## Not proven

- [ ] The file in Bambu Studio (above), and a real print from it
- [ ] **Getting a model from Onshape.** Onshape answered with the redirect we expect, to
      `cad-usw2.onshape.com`, which the cloud session's network blocks. The plate's shape came from another
      call (`tessellatedfaces`). Once deployed, check a part's size is right and count the calls
- [ ] **The slicer on Google Cloud.** The steps in `docs/deploy.md` have never been run
- [ ] The team's own presets. It uses Bambu's standard ones, and assumes a 0.4 mm nozzle and the textured
      plate
- [ ] Slicing compared with Bambu Studio's for the same part

## Then, in order

1. Fix the print file if Bambu Studio needs it.
2. Merge, and deploy the slicer and GPRO. Try one part from Onshape to a print.
3. In the lab ([checklist](02-lab-setup.md#checklist)): firmware version; can the Macs reach the printer;
   one print from Bambu Studio in Developer Mode with only the access code.
4. Only if those pass: the helper on each Mac, so **Send to 3D Printer** needs no Bambu Studio ([01-gpro.md](01-gpro.md), 3 and 4).

## What Brian has said

- **The goal:** from any of about 8 lab computers, under any user account: browse Onshape in GPRO, download
  the part, click Send to 3D Printer. Simple, with no expertise needed.
- **No** print station, **no** memory cards, **no** Bambu sign-in for students.
- One **Bambu Lab A1** today; GPRO should handle several printers. Assume the latest firmware.
- Developer Mode, giving up Bambu's cloud, "might be a good approach". Final once the lab tests pass.
- The lab is on the school's private, password-protected network.

**Not answered:** who has that network's password; whether the A1 has an AMS lite; the nozzle size and usual
filament; who may print without asking a mentor. More in [README.md](README.md#open-questions).

## For the next Claude session

- **Onshape calls:** 5 used on this, all reading. They come off a yearly allowance.
- `Test_Cut` is the name of several strangers' public documents too. FPro's is
  `f2abf7c68f17b2d2b92438ea`, workspace `90078abe169674f583417c4c`; the plate is part `JHD` in tab
  `91aaabf8b6f0b704afa40fbc`.
- **Trying the slicer:** `docs/architecture/README-PRINTING.md`, "Changing a preset". Start `dockerd` first
  in a cloud session. The image comes from Docker Hub, which is allowed there; Flathub is not, and attaching
  OrcaSlicer's own GitHub repository was refused. Neither is needed.
- **OrcaSlicer saying "Success" proves nothing.** Read the settings in the G-code.
- In a cloud session `OnshapeClient` doesn't use that environment's certificates, so a script calling Onshape
  has to point `requests` at `/root/.ccr/ca-bundle.crt`. Don't turn checking off.

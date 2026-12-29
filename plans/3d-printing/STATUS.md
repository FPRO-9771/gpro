# 3D Printing: Where We Are

**Start here to pick the work up.** Last updated 29 December 2026.

- **GPRO's print file prints, sent straight to an A1 with no Bambu Studio.** Tried at Brian's home, 29 December.
- **The helper and the real Send button are built**, on the branch `print-helper`. **Not merged or deployed.**
- **Why, and what was ruled out:** [README.md](README.md) · **Coding:** [01-gpro.md](01-gpro.md) ·
  **The lab:** [02-lab-setup.md](02-lab-setup.md)
- **How the code works:** `docs/architecture/README-PRINTING.md` · **Deploying:** `docs/deploy.md`,
  "The slicer"

## 29 December, at Brian's home

His own full-size A1 with an AMS lite, firmware 01.09, LAN Only and Developer Mode on.

| Tried | Result |
|---|---|
| Reaching the printer from a Mac | Works. At first it was on another Wi-Fi network, and nothing answered |
| Status, over MQTT with only the access code | Works: state, errors, and the filament in each slot |
| Sending the test plate and starting it, by script | Works. It printed in green from slot 4, first layer good |
| Our slicing against Bambu Studio's, same plate | 42 min and 29.2 g, against 44 min and 29.3 g. Same 32 layers |
| The file in Bambu Studio 2.9.2 | Opens as a project with our settings, but wants slicing again. Four settings have names it doesn't know |
| A jam | Black stuck in slot 2 (1200-8014). Not our file. The printer said exactly what was wrong |
| A clog | Green paused on layer 2 (1200-8016, slot 4), perhaps left from the jam. Resumed at the printer |

The helper's own code has read that printer's status, but **has not yet sent it a print**: the script did.
The Send window, the menu item and the 3D Printers page have been through whole prints with two pretend
printers at once, one of them jamming.

**Decided 29 December:** the helper goes on all 8 lab Macs, set up once each by Brian. Not a Raspberry Pi.
Students must be able to fix the usual problems without him. The first full test is on the live site, with
his home printer standing in for the lab's: no private copies.

**Reviewed before deploying, 29 December,** by a second reader too. Fixed: a print starting hours late after a Mac
slept, the bed tick outliving the look, a print handed over twice around a deploy, Macs cut off by going back to an
older GPRO, and memory for the picture.

## Next, in order

1. At home: a print sent with GPRO's own button through the helper. See if the part's picture shows on the
   printer's screen.
2. Get the slicer running (this Mac has no Docker) or deployed, so GPRO can make new files.
3. A part from Onshape to a print, start to finish.
4. Set up this Mac from the live site, as a mentor would: the installer has only been rehearsed in a scratch
   folder, without the steps that need an admin (its account, starting with the Mac, no question about the
   local network).
5. In the lab: [the checklist](02-lab-setup.md#checklist). The school's network is the biggest unknown.

## Built

Onshape part → **Download to GPRO** → filament, strength, how many → **Get it ready** (time and grams)
→ **Send to 3D Printer** (beta), which prints it if a helper is
connected, or **Download print file**.

| Checked | How |
|---|---|
| Slicing with A1 settings, no screen, on Linux | All 6 presets on a 1" cube, with the real OrcaSlicer 2.5.4 |
| A real team part | The plate in `Test_Cut`: 42 min, 29.2 g in Standard PLA |
| The pages, start to finish | In a browser with the real slicer; Onshape stood in for |
| Printer settings and the Send window | In a browser, with two made-up printers |
| Tests | All passed |

## Not proven

- [ ] **Getting a model from Onshape.** Onshape answered with the redirect we expect, to
      `cad-usw2.onshape.com`, which the cloud session's network blocks. The plate's shape came from another
      call (`tessellatedfaces`). Once deployed, check a part's size is right and count the calls
- [ ] **The slicer on Google Cloud.** The steps in `docs/deploy.md` have never been run
- [ ] The team's own presets. It uses Bambu's standard ones, and assumes a 0.4 mm nozzle and the textured
      plate
- [ ] Slicing compared with Bambu Studio's for the same part

## What Brian has said

- **The goal:** from any of about 8 lab computers, under any user account: browse Onshape in GPRO, download
  the part, click Send to 3D Printer. Simple, with no expertise needed.
- Students must find it totally easy, and see that it is working: the picture on the printer matters to them.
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

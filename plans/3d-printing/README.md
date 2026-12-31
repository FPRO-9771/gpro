# Plan: 3D Printing

**Built and in use.** How it works is in `docs/architecture/README-PRINTING.md`. This page is why it works that way,
and what is left.

| File | For |
|------|-----|
| This file | What we are making, why it works this way, what is left |
| [01-gpro.md](01-gpro.md) | The plan it was coded from: GPRO, the slicer, the helper |
| [02-lab-setup.md](02-lab-setup.md) | The lab: the printer, the network, the computers, Bambu Studio |

## Goal

Any student, on any lab computer, under their own computer account, prints a part
designed in Onshape:

1. In GPRO, browse Onshape and find the part.
2. Click **Download to GPRO**.
3. Click **Send to 3D Printer**.

No Bambu software to open, no Bambu account, and no slicer settings to know about.

## Background

- A **Bambu Lab A1**, one team Bambu account, and few students with Bambu Studio set up well
  enough to print. GPRO should handle several printers. The computers have many user accounts, and students use a different
  computer on different days, so every sign-in and setting has to be done again each time.
- A printer can't use a 3D model as it is. A **slicer** (the part of Bambu Studio that does the
  work) turns it into the printer's moves and temperatures.

## How it works

```
 Student's browser          GPRO (Google Cloud)              Lab network
 ─────────────────          ───────────────────              ───────────
 Download to GPRO  ───────► gets the model from Onshape
 Send to 3D Printer ──────► slicer service makes the file
                            print waits in a list  ◄──────── helper on a lab computer asks
                                                             "anything to print?"
                                                                      │ sends file, starts it
 "Printing, 42%"   ◄─────── latest status          ◄──────── helper   ▼
                                                                  Bambu A1
```

- **The slicer** runs in the cloud with the team's saved presets, so every print uses the same
  settings.
- **The helper** is a small background program on each lab computer. It is needed because
  neither a web page nor Google Cloud can reach the printer. An admin installs it once per
  computer, and it works whichever user is signed in. Any one computer that is on is enough.

## Decisions (with Brian)

1. **Print from any lab computer.** No separate print station, and not a Raspberry Pi. The helper goes on every lab Mac.
2. **No memory cards,** and nothing that needs expertise from a student or mentor.
3. **Developer Mode looks acceptable** (final once the lab is set up and works). On
   current firmware the A1 takes prints from other software only in Developer Mode, which is
   off Bambu's cloud. We assume the A1 has the latest firmware.
4. **The old way stays:** Bambu Studio still prints from the lab, with the printer's access code
   in place of the team login.
5. **Students must find it totally easy,** see that it is working (the picture on the printer matters to them), and be
   able to fix the usual problems without a mentor.

### What we give up

- The Bambu Handy phone app, and printing or watching from outside the lab's network.
- Protection on the printer itself: in Developer Mode it obeys anything on its network that has
  its access code. The network has to be the protection.

It can be undone: turn Developer Mode and LAN Only Mode off, and sign the printer in again.

### Ruled out

| Idea | Why not |
|------|---------|
| GPRO sends prints through Bambu's cloud | Bambu blocks other software from starting cloud prints |
| Bambu Connect, Bambu's app for sliced files | Needs the Bambu sign-in on every user account |
| Bambu Connect on a cloud computer | Made to be clicked by a person; a script doing it would be fragile and gets round Bambu's controls |
| A print station beside the printer | Decided against |
| microSD card | Decided against |
| Our own slicer | A huge job, and worse than the real one |

## What is left

- [ ] **Set up the lab:** [the checklist](02-lab-setup.md#checklist). The school's network is the biggest unknown.
- [ ] Restart a Mac with the helper on it: does the helper come back by itself?
- [ ] Press Stop on the printer during a print from GPRO: does GPRO say so?
- [ ] Take Brian's home printer off the site once the lab's is on it, and change its access code.
- [ ] The team's own presets. It uses Bambu's standard ones, and assumes a 0.4 mm nozzle and the textured plate.
- [ ] Delete old print files.
- [ ] Say how many would fit when too many are asked for.
- [ ] Different parts on one bed, each with its own quantity.

## Open questions

- Which firmware does the lab's A1 have? Developer Mode came to the A series with 01.05.00.00.
- Does it have an AMS lite (several filaments), or one spool? Which nozzle size, and which filament is usual?
- Which macOS versions are the lab's Macs on?
- Who has the password of the school's network, and can the computers reach the printer on it?
- Which presets does the team want to offer? Who agrees them?
- May any student send a print, or do some need a mentor's OK first (long prints, lots of
  filament)?

## Sources

From search summaries, not Bambu's own pages: check them before relying on them.

- Developer Mode: https://wiki.bambulab.com/en/knowledge-sharing/enable-developer-mode
- What other software may do: https://wiki.bambulab.com/en/software/third-party-integration
- Connecting with the access code: https://wiki.bambulab.com/en/knowledge-sharing/access-code-connect
- A-series firmware: https://all3dp.com/4/bambu-labs-controversial-authorization-control-hits-budget-3d-printers/
- Cloud prints blocked for others: https://simplyprint.io/features/api/bambu-lab-api
- Slicing by command: https://github.com/bambulab/BambuStudio/wiki/Command-Line-Usage and
  https://www.orcaslicer.com/wiki/cli/cli_mode

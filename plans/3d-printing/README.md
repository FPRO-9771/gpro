# Plan: 3D Printing

**Status:** Step 2 built 25 December 2026, and a guided **Send to 3D Printer** (beta) 27 December; not
deployed; nothing printed from it yet. GPRO sending prints by itself waits for the lab tests · **Priority:** not set

| File | For |
|------|-----|
| **[STATUS.md](STATUS.md)** | **Where we are and what is next. Start here** |
| This file | What we are making, why it works this way, what to test first |
| [01-gpro.md](01-gpro.md) | The coding: GPRO, the slicer, the helper |
| [02-lab-setup.md](02-lab-setup.md) | The lab: the printer, the network, the computers, Bambu Studio |

## Goal

Any student, on any of the 8 lab computers, under their own computer account, prints a part
designed in Onshape:

1. In GPRO, browse Onshape and find the part.
2. Click **Download to GPRO**.
3. Click **Send to 3D Printer**.

No Bambu software to open, no Bambu account, and no slicer settings to know about.

## Background

- One **Bambu Lab A1**, one team Bambu account. Only one or two students have Bambu Studio set
  up well enough to print. The computers have many user accounts, and students use a different
  computer on different days, so every sign-in and setting has to be done again each time.
- GPRO already browses the team's Onshape folders and reads parts. It only reads their geometry
  so far, to make CNC jobs. It has nothing for 3D printing.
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

## Decisions (25 December 2026, with Brian)

1. **Print from any lab computer.** No separate print station.
2. **No memory cards,** and nothing that needs expertise from a student or mentor.
3. **Developer Mode looks acceptable** (leaning yes, final once the tests below pass). On
   current firmware the A1 takes prints from other software only in Developer Mode, which is
   off Bambu's cloud. We assume the A1 has the latest firmware.
4. **The old way stays:** Bambu Studio still prints from the lab, with the printer's access code
   in place of the team login.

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

## Test before building

In this order. Any of them failing changes the plan. The first two need no code.

- [ ] **1. The network.** Can a lab computer reach the printer? ([how](02-lab-setup.md#2-the-network))
- [ ] **2. The old way in Developer Mode.** Print from Bambu Studio with only the access code, on
      a user account that isn't signed in to Bambu.
- [ ] **3. Slicing in the cloud.** Works on Linux with Bambu's own A1 presets (25 December 2026): a real
      plate from `Test_Cut`, 42 minutes and 29 g. **Still to do:** the team's presets, and the comparison. Slice a real part by command on Linux with the team's presets.
      Open the result in Bambu Studio and compare it with the same part sliced there: time,
      filament, supports.
- [ ] **4. Sending.** From one lab computer, a short script sends that file to the A1, starts it
      and reads its progress.

## Order of work

1. The four tests.
2. GPRO: printed parts, the model from Onshape, slicing, and a **Download print file** button.
   Useful by itself: the file can be opened in Bambu Studio and printed.
3. The helper on one computer, and **Send to 3D Printer**.
4. The helper on all 8, live progress, the setup page for admins.

## Open questions

- Which firmware does the A1 have? Developer Mode came to the A series with 01.05.00.00.
- Does the A1 have an AMS lite (several filaments), or one spool?
- Are all 8 computers Macs? Which macOS versions? Who has the admin password?
- The lab is on the school's private, password-protected network. Who has the password, and can the
  computers reach the printer on it?
- Which presets does the team want to offer? Who agrees them?
- May any student send a print, or do some need a mentor's OK first (long prints, lots of
  filament)?

## Sources

From search summaries on 25 December 2026. Bambu's own pages couldn't be opened from the session
that wrote this, so check them when testing.

- Developer Mode: https://wiki.bambulab.com/en/knowledge-sharing/enable-developer-mode
- What other software may do: https://wiki.bambulab.com/en/software/third-party-integration
- Connecting with the access code: https://wiki.bambulab.com/en/knowledge-sharing/access-code-connect
- A-series firmware: https://all3dp.com/4/bambu-labs-controversial-authorization-control-hits-budget-3d-printers/
- Cloud prints blocked for others: https://simplyprint.io/features/api/bambu-lab-api
- Slicing by command: https://github.com/bambulab/BambuStudio/wiki/Command-Line-Usage and
  https://www.orcaslicer.com/wiki/cli/cli_mode

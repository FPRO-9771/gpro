---
title: Setting up and fixing the 3D printers
about: Getting a printer or a lab Mac working with GPRO, and what to do when it stops.
when: A 3D printer or a lab Mac is being set up, isn't connected, or a print has stopped or gone wrong.
group: team
order: 12
status: draft
---

GPRO is a website, so it can't reach a printer itself. **A small helper program on the lab Macs passes prints
along.** One Mac that is awake is enough, and it doesn't matter which.

**Claude: look before you advise.** `list_printer_status` says what each printer is doing, what is wrong, what to
do about it, and which Macs are on. `list_printed_parts` and `list_print_runs` say how a part's last prints went.
You can only look. A person does the fixing, in GPRO and at the printer. Give one step at a time, then look again.
Never ask for a printer's access code, or for the line that sets up a Mac.

## What `trouble` means

| `trouble` | What is wrong | What to do |
|---|---|---|
| `computer` | No lab Mac is connected | Wake up any lab Mac and check its Wi-Fi. Wait a minute. If that fails, restart it, or try another |
| `connecting` | A Mac is connecting now | Wait half a minute and look again |
| `printer` | The Macs are fine, but the printer isn't answering | See "The printer isn't answering" |
| `details` | GPRO has the wrong serial number or access code | A mentor corrects it: **Settings > 3D Printers**, the pencil |
| `settings` | Its address or access code was never filled in | The same |

**No `trouble`, but a `problem`:** the printer itself has stopped. `fix` says what to do.

## The printer isn't answering

1. **Is it on?** Its screen should be lit.
2. **Is it on the same Wi-Fi as the lab Macs?** Not a guest network. This is the usual reason with a new printer.
3. **Has its IP address changed?** Compare the one on its **LAN Only** screen with the one in GPRO. If they differ, a
   mentor changes it in **Settings > 3D Printers**.
4. **Are LAN Only Mode and Developer Mode both on?** They are on the same screen.
5. **Turn it off, wait 10 seconds, and turn it on.** Not in the middle of a print. Give it two minutes.

If every step is right and it still doesn't answer, the network may be keeping devices apart. The school's IT people
can say.

## A print stopped

- **Tangled or stuck filament:** free the spool so it turns, and push its tube in at both ends. Then press **Resume** on
  the printer.
- **Clogged nozzle, or it can't stay hot:** a mentor's job. The nozzle is hot enough to burn.
- **Overheating:** switch the printer off at the back at once, and get a mentor. Don't turn it on again.
- **It keeps happening:** print one of the models built into the printer. If that fails too, it is the printer, not our
  file.
- **"Go and look at the printer":** GPRO isn't sure how a print ended. Look at the bed before printing again.

Turning off the Macs doesn't stop a print. Once it says "Warming up", the printer has the whole file.

## Setting up a printer

It has to be a **Bambu Lab A1**, full size. A mentor does it:

1. On the printer, join the lab's Wi-Fi. Then open **LAN Only** in its settings, and turn on **LAN Only Mode** and
   **Developer Mode**. If Developer Mode isn't there, update the firmware: it needs 01.05 or newer. The Bambu phone app
   stops working, so tell the team first.
2. In GPRO, open **Settings > 3D Printers > Add Printer**. Copy the IP address and access code from the printer's screen.
   The serial number can be left blank.
3. The dot beside **3D Printer**, at the top of GPRO, turns green.

## Setting up a lab Mac

A mentor does this once on each Mac, with its admin password: **Settings > 3D Printers > Set Up a Mac**, and follow the
steps there. It then starts by itself, for everyone who uses that Mac. Doing it again repairs it.

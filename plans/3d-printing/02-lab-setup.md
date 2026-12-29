# Plan 02: Setting Up the Lab

**Status:** Proposed; nothing has been tried on our printer · Part of [3d-printing](README.md)

Menu names can differ a little between versions.

## What changes for people

| | Now | After |
|---|---|---|
| **Usual way** | Bambu Studio, signed in to the team account | GPRO: **Send to 3D Printer**. Nothing to set up |
| **Bambu Studio** | Sign in to the team account | No sign-in. Pick the printer, type its access code |
| **Where from** | Anywhere | The lab's network only |
| **Phone app** | Works | Doesn't |

## 1. The printer (a mentor, once)

1. Write down the firmware version from the A1's settings. Developer Mode needs 01.05.00.00 or newer.
2. Let any print finish, and tell people the cloud and the phone app are about to stop.
3. Connect the A1 to the lab's network (below). It is Wi-Fi only, 2.4 GHz.
4. In Settings, turn on **LAN Only Mode**, then **Developer Mode** just below the access code.
5. Write down the **IP address**, **access code** and **serial number**. Keep them where mentors can
   find them, not in this repo or a public channel.
6. In the router, give the A1 a fixed address, so it doesn't change.
7. A mentor enters all three in GPRO: **Settings > 3D Printers > Add Printer**.

**To undo it:** turn both modes off and sign the printer in to the team account again.

## 2. The network

The printer and the 8 computers must be able to reach each other, and the computers need the internet
for GPRO.

**Today** everything is on the school's private, password-protected network (Brian, 25 December 2026).
**Try that first.** It will do if the checks below succeed and only a limited group has the password.
In Developer Mode the access code is the printer's only protection, so keep the code private, and
don't use a network that every student's phone is on.

**If it won't do:** ask the school's IT people to let the lab computers reach the printer, or for a
separate network for the lab. Failing that, a small router of our own, with their agreement.

School Wi-Fi often stops devices from reaching each other, even on the same network. To check, with
the printer in LAN Only Mode, in Terminal on a lab Mac:

```bash
nc -vz -w 5 PRINTER_IP 990     # sending files
nc -vz -w 5 PRINTER_IP 8883    # starting prints and progress
```

Both should say "succeeded". Try it from every computer. If they time out, the network is in the way.

## 3. The lab computers (an admin, once each)

For printing from GPRO, on each Mac:

1. Put it on the lab's network.
2. In GPRO, as a mentor: **Settings > 3D Printers > Set Up a Mac**. Copy the line, paste it into Terminal, and
   type the Mac's admin password.
3. GPRO's window says the Mac is connected.

Students' accounts need nothing. A new account works straight away.

For Bambu Studio, if it isn't there: install it in the main Applications folder, so every account has it.

## 4. Bambu Studio without signing in

For anyone who wants to change settings, use supports their own way, or print several things at once.
**No Bambu account is needed.** Each student does this once per computer account:

1. Open Bambu Studio. If it asks to sign in, skip it. If it asks for a printer, choose **A1** and
   the nozzle size we use.
2. Open **Device**. Our printer is in the list, with a lock by its name.
3. Click it, type the **access code**, and confirm.
4. Slice and print as usual, and choose our printer when sending.

**If the printer isn't in the list:** choose **Bind with Access Code** and type its IP address and the
access code. This way has to be done again each time Bambu Studio is opened, so if everyone needs it,
fix the network instead.

**Team presets:** signed out, presets saved in the team account don't arrive by themselves. Export them
once from Bambu Studio (**File > Export**) and put the file where students can get it. They import it
(**File > Import**) once.

**If the access code changes,** everyone types the new one, and a mentor changes it in GPRO.

## 5. Every print, either way

1. Look at the printer: bed empty, right filament in.
2. Send it.
3. Watch the first layer go down.
4. When it is done, take the print off and leave the bed clear.

## Checklist

- [ ] Firmware version written down
- [ ] School IT asked about the network
- [ ] Printer and one computer on the lab's network; both checks succeed
- [ ] LAN Only Mode and Developer Mode on
- [ ] One print from Bambu Studio, access code only, on an account not signed in to Bambu
- [ ] Closed Bambu Studio and opened it again: does it remember the code?
- [ ] Both checks succeed on all 8 computers
- [ ] Team presets exported and shared
- [ ] Team told what changes

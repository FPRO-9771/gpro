# Plan 00: The Hardware Swap

**Status:** Parts ordered 8 December 2026 (arriving from 11 December); one part still
open (power converter) · Part of [machine-control](README.md) · Done by hand in the
shop, not in code

## Goal

Replace the CNC's Mach3 controller card with an open grblHAL controller that GPRO can
talk to, **without cutting a single existing wire**, so the machine can be put back
exactly as it was in about 15 minutes if the project goes sideways.

This page is background for the software plans: what is being wired, how, and the
facts about the hardware that the code has to respect.

## The machine today

| Part | What it is | Plan |
|------|------------|------|
| Machine | OMIO X8-2200L, 4 axes: X, Y, Z and an A rotary chuck (AH60-XX80M-10) | Keep |
| Controller | OMIO USB card M3-USB-JB4 (label M-USB-4J CH:V5.3.2), USB-powered, only works with Mach3 (closed plugin DLL, private protocol) | **Replace**, but keep it in the box, unplugged |
| Stepper drivers | 4 separate drivers (X, Y, Z, A), step/direction inputs on green pluggable terminals, no enable wire | Keep, untouched |
| Motor supply | One large supply; voltage not yet read off the label (likely 36-48 V) | Keep |
| Spindle | Jingrui VFD, 110 V input, controlled by FWD/GND (run) and AI1 (0-10 V speed) | Keep |
| E-stop | Front-panel mushroom button, wired to the old card's ESTOP input | Keep |
| Limit switches | Present on X, Y, Z (LIMIT jack); not yet confirmed working | Keep; check before homing |

Every signal leaves the old card on a white plug-in connector. That is what makes a
no-cut swap possible.

## The new controller

```
Control laptop ──USB-C──▶ PicoBOB (RP2040, grblHAL)
                              │ DB25
                              ▼
                     DAOKI 5-axis breakout board ──▶ stepper drivers (X, Y, Z, A)
                     (12-24 V, 0-10 V out, relay)  ──▶ VFD: relay closes FWD-GND, 0-10 V into AI1
                                                   ◀── limit switches, E-stop
```

- **Expatria PicoBOB** ($18, order 2711): a small RP2040 board running grblHAL that
  plugs into a standard Mach3-style parallel-port breakout board. It talks to the
  computer over USB-C as a plain serial device (no driver needed).
- **DAOKI 12-24 V 5-axis breakout board** (two ordered, one spare): drives the stepper
  drivers, has a built-in 0-10 V speed output (P1) and a spindle relay (P17), which is
  exactly what the VFD needs. Powered at 12-24 V; its 5 V logic is fed from the PicoBOB
  over a short micro-USB cable.
- Chosen over the Flexi-HAL A7 (sold out, no restock date) and the FlexiHAL 2350
  ($280, beta, needs extra spindle parts). The whole order came to about $125.

### What this choice means for the software

| Fact | Consequence |
|------|-------------|
| Ships as XYYZ (two Y motors) | Flash an **XYZA** build from the grblHAL Web Builder (RP2040, PicoBOB) before first use. Bring-up's first check fails any other build |
| Only 5 inputs on the breakout board | **X and Z limit switches share one input.** Home one axis at a time; bring-up must expect one press to light both. This is fixed in the firmware's pin map (`picobob_map.h`: "X and Z limit pins are shared"), not a choice in our wiring. The same map gives Y its own input, the fourth motor (A) its own limit input, and one input each to the probe and the E-stop |
| The PicoBOB is powered through its USB cable, from the laptop | **Unplugging the cable, or a laptop that cuts power to its USB port when it sleeps or its lid closes, switches the controller off.** Motion ends at once and the position is lost. The breakout board still has its 12-24 V. What its spindle relay and step outputs do with a dead or starting PicoBOB behind them is not known: test it ([09](09-bring-up.md), stage B) |
| The E-stop arrives on the firmware's reset input ("Only Estop is supported on the Mach3 BOB") | grblHAL shows it as an E-stop (alarm 10, pin letter `E`) or as a plain reset depending on how the firmware was built. Note the Web Builder options; the capture shows which we got. While the button is pressed a reset does not clear it; setting `$484` decides whether unlock is allowed afterwards |
| No SD card | No subroutines or loops on the board: GPRO must send every move written out in full (no M98) |
| Single-ended 5 V step signals, common anode | Same kind of signal the old card sends. If motors stutter, flip step pulse polarity (`$2`) |
| HALT/E-stop input only tells grblHAL to stop | The hardware E-stop must keep doing whatever it does today. On-screen Stop is never the safety system |
| 0-10 V spindle output | Spindle speed range (`$30`, `$31`) must match the VFD's AI1 range |

## How the no-cut swap works

1. **On the bench, build seven adapters:** four motor, one spindle, one limit, one
   E-stop. Each has a JST header (male pins) that the existing white harness plug fits
   into, wired on perfboard to the breakout board's matching header or screw terminal.
   Each header copies the old card's pin order exactly; check with a continuity meter.
2. **Swap day:** unplug the seven harness plugs from the old card, plug each into its
   adapter. The old card stays on its standoffs.
3. **Power:** the breakout board gets 24 V from the motor supply (directly if it is
   24 V, through a DC-DC converter if it is 36 or 48 V) or from a 24 V wall adapter.
4. **Mounting:** adhesive standoffs, no drilling. The PicoBOB and breakout board take
   about 90 × 70 mm.
5. **Revert:** unplug the seven harness plugs from the adapters, plug them back into the
   old card, disconnect the converter's two wires. About 15 minutes, a screwdriver only.

### Adapter wiring

| Adapter | Harness side | Breakout board side |
|---------|--------------|---------------------|
| Motor ×4 | JST XH 4-pin header | Axis header via a 4-pin pigtail: PUL+ and DIR+ to +5 V, PUL- to CLK, DIR- to CW. EN unconnected |
| Spindle | JST VH 4-pin header (3.96 mm; won't fit perfboard, solder and heat-shrink) | FWD and GND across the relay (P17 jumper set to Relay); AI1 to the 0-10 V output; GND shared; the VFD's 10 V wire unconnected |
| Limit | JST XH 6-pin header | X and Z to the shared limit terminal, Y to the Y limit terminal, GND to GND |
| E-stop | JST XH 2-pin header | Emergency Stop terminal and GND |

## Parts

All ordered 8 December 2026 except the power converter. Full list with part numbers:
[CNC Controller Upgrade: Parts Order](https://claude.ai/artifact/JFJnKP2m1BVZTPQZoRCwgA).

- **Expatria:** PicoBOB.
- **DigiKey:** JST headers (XH 4-, 6- and 2-pin, VH 4-pin), pre-crimped XH jumpers and
  XHP-4 housings, with spares. No crimp tool needed.
- **Amazon:** DAOKI breakout board ×2, USB-C to USB-C cables (laptop to PicoBOB),
  micro-USB cables (PicoBOB to breakout 5 V), XH pigtails (backup), ring terminals,
  adhesive standoffs, heat shrink, perfboard. 22 AWG wire on hand.
- **Still open:** a DC-DC converter (36-72 V in, 24 V out, 0.5 A or more) only if the
  motor supply is 36 or 48 V. Nothing if it is 24 V.

## Before swap day

- [ ] Read the motor supply's label (volts, amps, a spare V+/V- screw pair); order the
      converter if needed
- [ ] Confirm plug types by measurement: 4-pin XH about 12.4 mm wide, 6-pin XH about
      17.4 mm, 4-pin VH about 15.8 mm
- [ ] Find a flat spot near the old card for the new boards
- [ ] Note which header the green/yellow E-stop pair uses and whether the E-stop also
      cuts motor power; read the sixth label on the LIMIT header
- [ ] **The probe** (a puck: black base, silver button). The makers say it plugs into
      the Probe port on the front of the box, with a clip that goes on the bit.
      Check both. Inside the box, follow the port's wires to the old card: which
      header, how many pins? **It is an eighth adapter,** to the breakout board's
      probe input; the seven above do not include it
      ([11](11-places-and-probe.md), "Background")
- [ ] **What the E-stop cuts, found out now, on the machine as it is** (it decides
      whether a part must be ordered, and nothing may move on the new controller
      until it is known). The button reaches the old card as a two-wire signal, which
      suggests it only tells the card to stop. To find out:
      - With Mach3 running a slow jog and the spindle on: press it. What stops?
      - Then unplug the E-stop's plug from the card (Mach3 will show an E-stop) and,
        with the box still powered, press the button: do the motors lose their hold
        (a shaft turns by hand) and does the VFD's display go dark? If neither, the
        button cuts nothing itself.
      - Look for a second set of contacts on the back of the button.
      - If it only signals: choose and order the fix (a contactor on the motor
        supply's mains and the VFD's, worked by a second contact block on the
        button) before swap day
- [ ] Limit switches: 2-wire mechanical (works directly) or 3-wire powered (needs a
      12-24 V feed)?
- [ ] VFD manual: FWD is a contact closure to GND, AI1 is 0-10 V (both assumed)
- [ ] On the breakout board when it arrives: two screw terminals labelled 0-10 V
- [ ] Back up `C:\Mach3` (settings and plugin DLL); photograph and label every cable;
      tape a revert checklist inside the lid

## Bring-up order

1. Flash the XYZA grblHAL build onto the PicoBOB.
2. Build and continuity-test the adapters on the bench.
3. With the bare PicoBOB on USB, before the swap: stage A of
   [09-bring-up.md](09-bring-up.md). Most of what the software needs to learn about
   the board can be learned here.
4. Swap, power on with the motor supply off, and carry on through
   [09-bring-up.md](09-bring-up.md): inputs and E-stop first, then settings, then
   motion and spindle one axis at a time.

## To write down during the swap

The software plans read their facts from here. Fill these in at the bench.

- [ ] **Mach3's settings for each axis,** before unplugging anything: steps per unit,
      top speed, acceleration, direction, homing direction; and the spindle's maximum
      RPM. These become grblHAL's `$100`-`$132` and `$30`.
- [ ] **Wiring table as built:** for every signal, the breakout board terminal, the
      DB25 pin and the grblHAL input or output it becomes.
- [ ] **E-stop:** what the button physically cuts (motor power, the VFD, both, or only
      a signal). See "Before anything moves".
- [ ] **Firmware:** the Web Builder options chosen, the `.uf2` file kept somewhere
      safe, and the `$I` output of the flashed board pasted here.
- [ ] **USB identity** the board reports (`python -m machine.grbl ports`).
- [ ] **Limit switches:** normally open or closed, and whether the inputs need
      inverting (`$5`).
- [ ] **VFD parameters** changed, if any.

## Before anything moves

The E-stop input only tells grblHAL to stop. Before the first motion or spindle test
([09-bring-up.md](09-bring-up.md), stage C), confirm at the machine:

- Pressing the E-stop stops the motors and the spindle **with the USB cable unplugged
  and the laptop closed.** If it does not, it is not yet a safety system, and that has
  to be fixed in the wiring, not in software.
- Releasing it does not restart anything by itself.

**How to check it without anything moving under GPRO's control** (the check comes
before the first motion, so it cannot use motion): with the motor supply on, the
motors hold; press the button and try to turn a shaft by hand. Start the spindle
from the VFD's own keypad, press the button, and watch it stop. Both with the USB
cable out. The answer should already be known from the same check on the old card
("Before swap day").

The drivers have no enable wire, so the motors are live whenever the motor supply is
on. "Motors disabled" in the bring-up order means the motor supply switched off.

## What was found

Dated notes from the bench and from bring-up: what differed from these plans, what the
board sends that the code did not expect, settings changed and why. The capture
files from [09-bring-up.md](09-bring-up.md) are the raw record; this is the summary.

## Sources

- [CNC Controller Upgrade: Parts Order](https://claude.ai/artifact/JFJnKP2m1BVZTPQZoRCwgA)
  (board comparison, photos of each connector, adapter wiring)
- [PicoBOB repository](https://github.com/Expatria-Technologies/PicoBOB) (breakout board
  pinout, power, relay jumper, Web Builder link)
- The draft "CNC Controller Upgrade Plan" (8 December 2026, written for the Flexi-HAL)
  and machine photos IMG_4173-4183, in the project's files

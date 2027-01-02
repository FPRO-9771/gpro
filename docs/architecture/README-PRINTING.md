# 3D Printing Architecture

From a part in Onshape, or a file someone sent, to a print on the team's Bambu Lab A1. Why it works this way, and what is
left to do: `plans/3d-printing/README.md`.

```
Onshape ──STL, mm──► PrintService ──► SlicerClient ──HTTP──► slicer/ (OrcaSlicer) ──► .gcode.3mf
   or a file ───►    (web/services)                          its own Cloud Run service
```

| Where | What |
|-------|------|
| `slicer/presets.json` | The printer, filaments and strengths. The only list of them: GPRO reads it too |
| `slicer/slicing.py` | Runs OrcaSlicer with no screen, and checks what it made |
| `slicer/step.py` | Turns a STEP file into an STL, with OpenCASCADE (`cascadio`) |
| `slicer/server.py` | `POST /slice` and `POST /convert` |
| `web/services/model_file.py` | Reads a file someone sent: STL here, STEP by the slicer |
| `web/services/original_file.py` | The file as it was sent, kept at fpro.team |
| `web/services/model_upload.py` | Short-lived addresses Claude sends a file to |
| `web/services/print_service.py` | `PrintedPart`s, their models, their print files |
| `web/services/slicer_client.py` | The one place that calls the slicer |
| `web/services/print_picture.py` | Draws the picture of a print, and puts it in the print file |
| `web/services/print_run_service.py`, `web/ops/print_runs.py` | Prints sent to a printer, and what the printers are doing |
| `web/routes/helper.py` | `/helper/ops/<name>`: the helper's way in, with its own key |
| `print_helper/` | The helper: runs on a lab computer and talks to the printers. Imports nothing from GPRO |
| `web/ops/printing.py`, `web/routes/prints.py`, `templates/print/`, `static/js/print.js` | The ops and the pages |

## Printers, and Send to 3D Printer (beta)

`Printer` rows are kept by mentors (`web/services/printer_service.py`, Settings > 3D Printers). GPRO is in
Google's cloud and can't reach the lab's network, so a **helper** on each lab Mac does.

```
Send window ──send_print──► PrintRun: waiting ◄──check_in_print_helper, every 3 s── print_helper/ ──► A1
            ◄─get_print_run─ state, %, problem ◄──────── status, reports ──────────┘   FTPS 990, MQTT 8883
```

`waiting` → `sending` → `printing` → `done`, or `failed`, `cancelled`, `expired`, `unknown`.

- **Never twice.** A print is handed over once, and the start is sent once (MQTT QoS 0: a resend would be a
  second print). If nothing sure is heard after that it is `unknown`, and a person looks.
  The helper also remembers what it was handed, in case GPRO is restarted at that moment and hands it over again.
- **Never late.** A print no helper took in 2 minutes expires: the bed may not be clear any more. One that was
  taken must start within 4, by the clock: a Mac can be closed while it sends, and wake hours later. The printer
  is asked what it is doing right before the file goes, and again right before the start.
- **Each printer is one helper's at a time**; the others leave it alone. If that helper is quiet for 20
  seconds (its Mac went to sleep), the next to check in gets the printer. If it is on but can't reach the
  printer for 30, the others each get a go in turn. A print already going is picked up by the new one, which
  knows it by its file's name.
- **Status is in memory**, in GPRO's one process. Only a change of state is written to the database.
- **Each helper has a key of its own**, kept hashed (`PrintHelper`), and can run only `HELPER_OPS`
  (`web/ops/core.py`). Nobody else can run those. It gets the access codes of the printers that are its own.
- **It checks which printer it is** before giving it the access code: the serial number, if Settings has it,
  and the certificate it had the first time. If a printer's certificate really has changed, delete
  `certificates.json` from the helper's folder on each Mac.
- **Claude can look, not print.** `list_printer_status` and `list_print_runs` are on the MCP
  allow list, with `guides/fixing-printers.md` for what to do. Nothing that prints, changes a printer or sets up a Mac
  is, nor anything that gives an access code. All printers are taken to be A1s, the only model
  `presets.json` has.

With no printer in reach, the window and the 3D Printers page say what to do (`templates/print/_fix.html`),
in steps a student can follow with no password: `trouble` in `list_printer_status` says whether it is the
Macs, the printer, or a missing or wrong setting. The window also has the steps for Bambu Studio. **Bambu Studio opens our
file as a project but not as already sliced**, so those steps press Slice plate.

### Following a print

`static/js/printers.js` is on every page once there is a printer. It asks `list_printer_status` every 4
seconds while something prints, every 20 when nothing does, and not at all in a hidden tab. It fills in:

- **The menu item**, left of the user's name. Quiet, like the CNC's on the machine-control branch: a dot and
  a few words, never a filled pill; the dot turns into a warning triangle when a printer needs help. It speaks for a printer that needs help, then your own print, then the
  others; several at once is "2 printing". When machine control is merged, the two sit side by side, and
  their styles (`.printer-nav`, `.machine-nav`) should become one.
- **Steps, then a bar** (`templates/print/_steps.html`, `PrintShow.progress`). The helper says which `stage` a
  print is on: warm, load, clean or print. GPRO keeps the furthest one reached, as the A1 goes back to finding
  its position after cleaning. The A1's own percentage counts getting ready, a third of a small print, so GPRO
  takes that part off: the print file says how much it is (`percent_before_printing`).
- **Pop-ups**, only for the person who sent the print: it is done, needs help, or didn't finish.
- **How many are good?** is asked when a print is done, in a project that counts its parts: on the part's page and the
  project's, until someone answers (`PrintRun.ask_good`, `count_good_prints`). Prints from before it counted aren't asked about.
- **The 3D Printers page** (`/prints/printers`), a card for each printer, with links to the part in GPRO and Onshape.

### Talking to an A1

Bambu documents none of this. `print_helper/bambu.py` was worked out on a real A1, firmware 01.09, in
Developer Mode.

- Files: FTP, TLS from the first byte, the data connection on the same TLS session. The printer never
  answers TLS's goodbye, so don't wait for it (Python's own `storbinary` does).
- After the start it still says how the *last* print ended, then `IDLE`, then `RUNNING`.
- Once a print has ended, done or stopped, `gcode_file` is blank. So the helper remembers which print it had. If
  every Mac was off when it ended, nobody does: then GPRO goes by `subtask_name`, the part's name, which the
  printer keeps until it is switched off.
- It sends only what changed. Lists of spools have to be merged by id.
- What its error codes mean is in `print_helper/words.py`: what is wrong and what to do, in our own words, for
  those someone in the lab could meet. The A1's whole list is in Bambu Studio's folder on a Mac
  (`~/Library/Application Support/BambuStudio/hms/hms_en.json`). Any other code is shown, with a link to
  Bambu's help. `urgent` ones say to switch the printer off.

### Installing the helper

Settings > 3D Printers > **Set Up a Mac** gives a mentor one line to paste into Terminal:

```bash
curl -fsSL https://cnc.fpro.team/helper/install | sudo bash -s -- <code>
```

`print_helper/install.sh` puts everything in `/Library/Application Support/GPRO Print Helper`: a Python of its
own and paho-mqtt (both pinned, and checked by hash), the program, `config.json` with its key, `log.txt`. It
runs from `/Library/LaunchDaemons/team.fpro.print-helper.plist` as the hidden account `_gproprint`: from when
the Mac starts, whoever is signed in. macOS lets programs it starts this way reach the local network without
asking. The code is signed with GPRO's `SECRET_KEY` and lasts 2 hours. Pasting the line again repairs a Mac;
`/helper/remove` is the script that takes it all off.

**It looks after itself.**

- If it ends, macOS starts it again. If it is stuck for 3 minutes, it ends itself.
- Every check-in is told the `version` GPRO has: a hash of `print_helper/*.py`. If it runs another it gets that
  one, makes sure it starts, and switches (`updates.py`). So **deploying GPRO updates every Mac.**
- If GPRO refuses what it says (the two versions don't understand each other, say after going back to an older
  GPRO), it gets the version GPRO has.
- A version that starts 5 times and never checks in is given up on for the one before (`run.sh`).
- `install.sh`, its Python and `run.sh` are not updated that way: paste the line again.

To try it by hand: `pip install paho-mqtt`, then `GPRO_URL=... PRINT_HELPER_KEY=... python -m print_helper`. The
key comes from the `enroll_print_helper` op.

## PrintedPart

Not a `Part`: that is stock with jobs to cut. A printed part is a model, and where it is in Onshape.
AI may look at them, upload a file to print, and get or update models with a person's yes to the Onshape calls
(`README-MCP.md`, "3D printed parts"). It can't make a print file, print or remove one.

**Is it still the shape in Onshape?** `PrintService.shapes` says `current`, `changed` or `unknown`, for no calls.

- GPRO's copy of a document has a change id for each tab (`OnshapeLibrary.tabs`). Loading or refreshing the document
  notes them, and so does **Check Prints for Changes** in a project's menu (`check_printed_parts`), for one call a document.
- A print keeps the id its tab had when the model was got (`tab_version`), read *before* getting it, so an edit in
  between shows as `changed`. If the tab's id is another now, it is `changed`.
- It can't tell which part of the tab was edited, so it says "may be out of date".
- `unknown` is a print got before GPRO knew its tab's id. Getting the latest once settles it, after a check.
- **Not yet seen on the real Onshape:** that a tab's `microversionId` in `/documents/.../contents` changes only when that
  tab is edited. In the list of *parts* it is the same for the whole document. If it is here too, the check marks
  every print of a document after any edit in it: too many, but never too few.

**Several at once.** `add_printed_parts` gets any number of parts of one tab for the two calls one part
takes. Onshape's Part Studio export with `grouping=false` answers with a zip of one STL per part, named
`<Part Studio> - <part>.stl`. The files don't carry part ids, so they are matched to the library by name,
ignoring punctuation. A name that isn't there, or that two files share, is reported in `missing`, never
guessed. A part already here that season is updated in place, so its project and its address stay the same.

**When Onshape renumbers parts.** Editing a tab, most of all a script, can give its parts new ids.
`PrintService.of_tab` finds a print by its part's id, or, once that id is gone from the tab, by name:
the same name, or the same piece number (`R02`, `L3`). The rules are the `RULES` list in
`web/services/part_matching.py`. If more than one part fits, it is taken as new. The 3D Print Several page
shows what was found before anything is downloaded.

## From a file

**3D Print a File** (`/prints/new`) makes a `PrintedPart` from an STL or STEP file, with no Onshape calls. It has a
`file_name`, and its Onshape columns are null: that is how the two kinds are told apart. Its `shape` is `uploaded`, and
checking for changes passes over it. **Replace the file** is its **Get the latest**.

- **What a file is goes by what is in it,** not its name. Anything but STL and STEP is refused.
- **An STL doesn't say its units,** so the page shows the size in both and the person chooses (`print-file.js`).
  Everything is kept as a binary STL in millimeters.
- **STEP files are read by the slicer service,** in a program of its own with a time limit: a broken file can crash
  OpenCASCADE, and GPRO is one process. A model over 20 MB is tried again rougher. All the solids in a file
  become one model.
- **The original is kept at fpro.team** (`web/services/original_file.py`), with the projects' documents
  (`README-SERVER.md`, "Documents") but in a folder of its own, **3D print files**. GPRO keeps its id, as `original`. Replacing
  the file adds a newer version there, and removing the part removes it there, where it can be put back.
- **Printing never waits on that.** If fpro.team doesn't answer, the part is made, and the person is told its file wasn't
  kept. Unlike documents, these files do go through GPRO, which has to read them.

**Claude** can't put a file in a tool call, so `start_model_upload` gives it an address to `curl` the file to
(`/prints/upload/<token>`). The address is the permission: it is signed, lasts 15 minutes, and is for one part. The id
of a new part is in it, so using it twice doesn't make two. It runs `add_printed_file` or `replace_printed_file`, which
are not on the allow list themselves. It carries fpro.team's own address for the original too, asked for with the
person's pass when Claude starts. The pass is never in it: an address is signed, not secret.

## Files

In `PRINT_FILES_DIR` (`output/prints/` if unset), not the database, which is copied to the bucket on
every change.

- `<hash>.stl`: a model, named by its content.
- `<hash>.gcode.3mf`, `.json` and `.png`: a print file, its time and grams, and its picture. Over
  `MOST_TRIANGLES` on the plate there is no picture: drawing would take too much memory. Named by the model, the choices
  and all of `presets.json`, so asking again slices nothing and changing a preset slices afresh.

Nothing deletes them yet.

## OrcaSlicer, and what goes wrong

- **It can say "Success" having ignored the presets.** The file then has generic settings: PETG at
  200 °C, two walls for Strong, not even the A1's start-up. So `check` reads the settings back out of
  the G-code, and refuses the file unless they match `expect` in `presets.json`. **Every preset needs
  an `expect`**, with something that tells it from the generic settings.
- A preset is only used if it is in the data folder under `user/default/<kind>/`, names its parent in
  `inherits`, and has a `version`. The parents are in `BBL.opc`, which has to be copied to `system/`.
- **It can turn a part that fits until it doesn't.** On an A1 it turns a part's long side along Y, and with
  `--allow-rotations` also looks for the smallest rectangle around it. Either can be longer than the bed. So what
  doesn't fit is tried once more as it was drawn, before it is refused. That takes `--align-to-y-axis=0`:
  leaving out `--allow-rotations` is not enough.
- STL has no units. Onshape is asked for millimeters, which is what slicers assume.

## Changing a preset

Edit `presets.json`, including `expect`, then try every preset on the real slicer:

```bash
docker build -t gpro-slicer -f slicer/Dockerfile .
docker run --rm -p 8099:8080 gpro-slicer
SLICER_URL=http://127.0.0.1:8099 python scripts/try_slicer.py [some.stl]
```

In a cloud session, start `dockerd` first; the image comes from Docker Hub, which is allowed there.

To use a preset of the team's own, export it from Bambu Studio and put what differs from its parent
in `settings`. Deploy the slicer **and** GPRO: both read the file.

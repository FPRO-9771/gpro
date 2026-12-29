# 3D Printing Architecture

From a part in Onshape to a file that prints on the team's Bambu Lab A1. A person sends the file with
Bambu Studio: GPRO sending it is not built (`plans/3d-printing/`).

```
Onshape ──STL, mm──► PrintService ──► SlicerClient ──HTTP──► slicer/ (OrcaSlicer) ──► .gcode.3mf
                     (web/services)                          its own Cloud Run service
```

| Where | What |
|-------|------|
| `slicer/presets.json` | The printer, filaments and strengths. The only list of them: GPRO reads it too |
| `slicer/slicing.py` | Runs OrcaSlicer with no screen, and checks what it made |
| `slicer/server.py` | `POST /slice`. Python's own library only |
| `web/services/print_service.py` | `PrintedPart`s, their models, their print files |
| `web/services/slicer_client.py` | The one place that calls the slicer |
| `web/ops/printing.py`, `web/routes/prints.py`, `templates/print/`, `static/js/print.js` | The ops and the pages |

## Printers, and Send to 3D Printer (beta)

`Printer` rows are kept by mentors (`web/services/printer_service.py`, `web/ops/printers.py`, Settings >
3D Printers). The button only downloads the print file and opens `templates/print/_send_modal.html`: the
printer's details, if any printers are added, and the steps in Bambu Studio. GPRO is in Google's cloud and can't reach the lab's network,
so sending for real takes the planned helper, which will use the same rows.

Everyone signed in can read the access code, because Bambu Studio asks them for it. None of these ops is on
the MCP allow list. All printers are taken to be A1s, the only model `presets.json` has.

## PrintedPart

Not a `Part`: that is stock with jobs to cut. A printed part is a model, and where it is in Onshape.
None of its ops is on the MCP allow list.

**Several at once.** `add_printed_parts` gets any number of parts of one tab for the two calls one part
takes. Onshape's Part Studio export with `grouping=false` answers with a zip of one STL per part, named
`<Part Studio> - <part>.stl`. The files don't carry part ids, so they are matched to the library by name,
ignoring punctuation. A name that isn't there, or that two files share, is reported in `missing`, never
guessed. A part already here this season is updated in place, so its address stays the same.

**When Onshape renumbers parts.** Editing a tab, most of all a script, can give its parts new ids.
`PrintService.of_tab` finds a print by its part's id, or, once that id is gone from the tab, by name:
the same name, or the same piece number (`R02`, `L3`). The rules are the `RULES` list in
`web/services/part_matching.py`. If more than one part fits, it is taken as new. The 3D Print Several page
shows what was found before anything is downloaded.

## Files

In `PRINT_FILES_DIR` (`output/prints/` if unset), not the database, which is copied to the bucket on
every change.

- `<hash>.stl`: a model, named by its content.
- `<hash>.gcode.3mf` and `.json`: a print file, and its time and grams. Named by the model, the choices
  and all of `presets.json`, so asking again slices nothing and changing a preset slices afresh.

Nothing deletes them yet.

## OrcaSlicer, and what goes wrong

- **It can say "Success" having ignored the presets.** The file then has generic settings: PETG at
  200 °C, two walls for Strong, not even the A1's start-up. So `check` reads the settings back out of
  the G-code, and refuses the file unless they match `expect` in `presets.json`. **Every preset needs
  an `expect`**, with something that tells it from the generic settings.
- A preset is only used if it is in the data folder under `user/default/<kind>/`, names its parent in
  `inherits`, and has a `version`. The parents are in `BBL.opc`, which has to be copied to `system/`.
- STL has no units. Onshape is asked for millimeters, which is what slicers assume.

## Changing a preset

Edit `presets.json`, including `expect`, then try every preset on the real slicer:

```bash
docker build -t gpro-slicer -f slicer/Dockerfile .
docker run --rm -p 8099:8080 gpro-slicer
SLICER_URL=http://127.0.0.1:8099 python scripts/try_slicer.py [some.stl]
```

To use a preset of the team's own, export it from Bambu Studio and put what differs from its parent
in `settings`. Deploy the slicer **and** GPRO: both read the file.

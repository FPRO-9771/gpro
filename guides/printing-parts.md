---
title: 3D printing a part
about: From a drawing in Onshape to a print on the bed.
when: A part will be 3D printed, or something printed needs a change.
group: team
order: 7
status: draft
---

A part we design is **drawn in Onshape**. Everything is **printed from GPRO**, files other people send too. GPRO makes the print file, so nobody
needs to know the printer's settings. This is new: have a mentor with you for your first print.

**Claude can help with the design, upload a file someone sent** (`start_model_upload`), **get parts from Onshape and update them** (`add_printed_parts`), **and see how the
printers are doing** (`list_printer_status`), but it can't print. It asks you before it uses any Onshape calls. A person does the steps in GPRO. If a printer is in trouble,
see [Setting up and fixing the 3D printers](fixing-printers.md). Don't
make a printed part with `create_part`: that is for stock the CNC router cuts.

## Draw it

- Draw it in Onshape, in the team's documents. Claude can help [by hand](onshape-by-hand.md).
- **Draw it once,** however many you need. You choose how many when you print.
- **It must fit the printer:** about 10 inches each way.
- **Flat plates and tubes** are usually better cut from aluminum. See [Making a part](making-parts.md).

**Several parts in one tab?** Get them together: open the tab in GPRO's **In Onshape** list and press
**3D Print Several**. It costs the same as getting one.

## A file from someone else

For a STEP or STL file, such as a bought part's. It doesn't need Onshape.

1. On GPRO's Parts page, press **3D Print a File** and choose the file. Got both kinds? Use the STEP file.
2. **Check the size.** An STL doesn't say if it is in millimeters or inches: pick the one that is right.
3. Name it after the maker's part number, and file it in the **Bought Parts** project. Press **Upload to GPRO**.
4. Print it as below, from step 3. It stays in GPRO, so next time just open it.

**Claude:** ask how many, and check the size with the person. Look in `list_printed_parts` first: it may be here already.

**Does it go in a robot's assembly too?** Import the file in Onshape as well. By hand it uses no calls: open the team's
folder for the year, then **Bought Parts**, **Create**, **Import files**. **Original File**, on the part's page in GPRO,
downloads it if you no longer have it. If its shape will change in Onshape, print it from there instead, with **Add by Link**.

## Print it

1. On GPRO's Parts page, open **In Onshape** and find the part. If its document isn't loaded yet, press
   **Load Parts**. If the document isn't listed, press **Add by Link** and paste its address from Onshape. Don't
   refresh the whole list for it: that uses three times the calls.
2. Under **3D print it**, check its name, project and category, and press **Download to GPRO**.
3. Choose the filament, the strength and how many:

   | Choice | For |
   |---|---|
   | **PLA** | Most parts. It softens in a hot car |
   | **PETG** | Tougher, and takes more heat. Slower |
   | **Standard** | Most parts |
   | **Strong** | Parts that carry a load on the robot |
   | **Draft** | A quick check that something fits |

4. Press **Get it ready**. GPRO says how long it takes and how much filament it uses.
5. **Go and look at the printer:** the bed is empty, and the right filament is in.
6. Press **Send to 3D Printer**, choose the printer and the filament, and press **Print it now**. GPRO shows
   how it is going. You can carry on working: **3D Printer** at the top of every page shows your print, and
   says when it is done or needs help. If GPRO can't reach the printer, it says what
   to do: usually, wake up any Mac in the lab.
7. **Watch the first layer go down.** When it is done, leave the bed clear for the next person.
   Put the good ones in the project's bin, and say how many on the part's page, if it asks ([why](project-list.md)).

## Change it later

**GPRO keeps the old shape until you get the new one.** Change the same part in Onshape. Then open it in GPRO, in
its project, where a printer marks the parts to 3D print, and press **Get the latest**. Don't download it a second time. If several parts of one tab changed, **3D Print Several**
updates them together. Check that the size on its page is the new one.

**Not sure what has changed?** Open the project in GPRO, press **⋯**, then **Check Prints for Changes**. Parts whose tab was edited in
Onshape are marked **May be out of date**. Do this before a robot's parts are printed. It goes by the
whole tab, so a part can be marked when only its neighbor changed.

**Claude:** to update many, `load_onshape_document` with `refresh` once (mentors only), then for each tab
`list_prints_of_onshape_tab` and `add_printed_parts` with those parts. Tell the user the calls for all of it, 2 a tab
and 2 to refresh, and get one yes.

## Onshape calls

About 3 to get a part the first time, and 2 more if its document wasn't loaded, or 3 to 4 if it wasn't listed and
you use **Add by Link**. **Get the latest** uses about 2. **3D Print Several** uses about 2 for a whole tab, and
**Check Prints for Changes** 1 for each document.
Printing again uses none, so finish the changes in Onshape before you get it.

# UI Architecture

This document describes the frontend architecture of GPRO, covering templates, JavaScript modules, and styling.

## Overview

GPRO uses a server-rendered frontend with Jinja2 templates and vanilla JavaScript for interactivity. The stack:

- **Templates**: Jinja2 with template inheritance
- **Styling**: Bootstrap 5 with custom CSS overrides
- **JavaScript**: Vanilla JS, no framework
- **AJAX**: Fetch API for API communication

## File Structure

```
├── templates/
│   ├── base.html               # Master template
│   ├── bare.html               # Shell for screens outside the app (logo and one card): not on a team, connecting an AI app
│   ├── not_on_a_team.html      # For someone signed in who may not use GPRO (extends bare.html)
│   ├── oauth/                  # Connecting an AI app to /mcp: the Allow page, and "can't connect" (extend bare.html)
│   ├── account.html            # Who you are signed in as; how to add GPRO to Claude
│   ├── parts_base.html         # Parts page frame: heading, search, the In GPRO and In Onshape tabs
│   ├── index.html              # Parts page, In GPRO tab: one season's projects
│   ├── project.html            # Parts page, inside a project: a folder for each category
│   ├── search.html             # Parts page, search results (_search_results.html is the results alone)
│   ├── onshape/                # Parts page, In Onshape tab (library.html, _document.html, _rows.html); importing a part (part.html)
│   ├── partials/               # Reusable components
│   │   ├── modal_footer.html   # Modal buttons
│   │   ├── unsaved_indicator.html # Floating Unsaved changes / Save / Discard box
│   │   ├── part_rows.html      # GPRO's parts as rows: to cut and to 3D print, together
│   │   ├── place_fields.html   # Where a part is filed: project and category, inside a form
│   │   ├── project_options.html # The options of a project select, by season
│   │   ├── project_modal.html  # New Project / Rename Project form
│   │   ├── onshape_logo.html, gpro_mark.html # The two tools' logos
│   │   └── part_form_modal.html # New Part / Edit Part form
│   ├── guides/                 # The public guides: the start file and the list, and one guide (Markdown from guides/)
│   ├── part/
│   │   └── view.html           # Part screen: jobs, operations and points beside one drawing
│   └── settings/
│       ├── index.html          # Settings dashboard (links to all settings pages)
│       ├── tools.html          # Tool management
│       ├── materials.html      # Material list
│       ├── material_edit.html  # Material editor
│       ├── materials_compare.html # All materials' cutting parameters in one table
│       ├── machine.html        # Machine settings
│       ├── general.html        # General settings (safety/travel heights, warmup)
│       ├── seasons.html        # Seasons and categories
│       └── onshape_usage.html  # Onshape calls: left, by day, by person; limits (mentors only)
│
└── static/
    ├── css/
    │   └── styles.css          # Custom styles
    ├── fonts/
    │   ├── SDGlitch.woff2      # Logo font (SD Glitch), same files as the FPRO website
    │   └── SDGlitch.ttf        # Fallback for browsers without woff2
    └── js/
        ├── notify.js           # Notifications (toasts), used by every page
        ├── api.js              # API utilities
        ├── build-list.js       # A project's page: its build list
        ├── documents.js        # A project's page: its documents
        ├── parts.js            # Parts page search and part form behaviours
        ├── onshape.js          # Parts page: buttons that copy from Onshape, opening a document
        ├── part-editor.js      # Part screen: state, saving, job actions
        ├── part-editor-tree.js # Part screen: the accordion and editing in it
        ├── part-editor-preview.js # Part screen: the drawing, validation, pointing
        ├── copy.js             # data-copy buttons
        ├── materials-compare.js # Compare Materials controller
        └── unsaved-changes.js  # Dirty state tracking
```

## Template Inheritance

### Base Template (`templates/base.html`)

Master template with:
- Navbar with "GPRO" brand logo
- Server-flashed messages, shown as notifications (see `notify.js`)
- Content block for pages
- Footer: "GPRO is an FPRO Production"
- Bootstrap 5 and custom CSS

```html
<!DOCTYPE html>
<html>
<head>
    <title>{% block title %}GPRO{% endblock %}</title>
    <link href="bootstrap.min.css" rel="stylesheet">
    <link href="{{ url_for('static', filename='css/styles.css') }}" rel="stylesheet">
</head>
<body>
    <nav class="navbar navbar-expand-lg navbar-dark bg-primary">
        <a class="navbar-brand" href="/">
            <span class="brand-text">GPRO</span>
        </a>
        <!-- Navigation links -->
    </nav>

    <main class="{% block main_class %}container{% endblock %} py-4">
        {% block content %}{% endblock %}
    </main>

    <footer>GPRO is an FPRO Production</footer>

    <script src="notify.js"></script>
    <script src="api.js"></script>

    <!-- Flashed messages become notifications -->
    {% with messages = get_flashed_messages(with_categories=true) %}
    {% if messages %}
    <script>
        {{ messages | tojson }}.forEach(([kind, message]) => Notify.show(message, kind));
    </script>
    {% endif %}
    {% endwith %}

    {% block scripts %}{% endblock %}
</body>
</html>
```

### Page Templates

Pages extend base and override blocks:

```html
{% extends "base.html" %}

{% block title %}Parts - GPRO{% endblock %}

{% block content %}
<h1>Parts</h1>
<!-- Page content -->
{% endblock %}

{% block scripts %}
<script src="{{ url_for('static', filename='js/api.js') }}"></script>
{% endblock %}
```

## Reusable Partials

### Modal Footer (`partials/modal_footer.html`)

Standard modal buttons:

```html
{% macro modal_footer(confirm_text='Save', confirm_class='btn-primary') %}
<div class="modal-footer">
    <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">
        Cancel
    </button>
    <button type="submit" class="btn {{ confirm_class }}">
        {{ confirm_text }}
    </button>
</div>
{% endmacro %}
```

### Unsaved Indicator (`partials/unsaved_indicator.html`)

The floating "Unsaved changes / Save / Discard" box that `UnsavedChanges` shows and
hides. Set `controller` to the name of the page's JS controller (default `editor`); it
must have `save()` and `discard()` methods. Set `indicator_left` to put the box bottom
left, for a page with something at the bottom right (the part screen's validation list).

```html
{% set controller = 'materialsCompare' %}
{% include 'partials/unsaved_indicator.html' %}
```

## Key Pages

### Compare Materials (`settings/materials_compare.html`)

One editable table of every material's cutting parameters, reached from **Compare All**
on the Materials page. The template is only the frame; `materials-compare.js` draws the
tabs, columns and rows from the output of the `get_cutting_params_table` op, which the
route embeds as `CUTTING_PARAMS_TABLE`. No parameter name, label or unit is written in
the template or the JS.

The per-material page (`settings/material_edit.html`) builds its cutting parameter tabs
from the same op output (`tool_types`), with one loop instead of a block per tool type.

### Parts Page (`parts_base.html`)

One page for every part, in GPRO or in Onshape. The frame has the heading, **New Part**, one
search box and two tabs; the pages below extend it and set `tab`. What they share on the
server is in `web/routes/parts_page.py` (`page_frame()`).

Both tabs are cards with compact rows (`.part-table`, fixed column widths, so they line up from
card to card). Colour says where a part is: GPRO purple (`.gpro-card`, **Open**), Onshape green
(`.onshape-card`, `.btn-outline-onshape`, **Import**). A part in both carries the other's logo.

**In GPRO (`index.html`, `/`).** One season's projects, a row each.
The season comes from `?season=`, then the `season` cookie (set whenever `?season=` is used), then
the current season. Empty states: no seasons at all, and no projects in the season.

**A project (`project.html`, `/projects/<id>`).** A card per category that folds, with parts to cut and to
3D print together (`by_category()`; rows from `partials/part_rows.html`). **Select** (`Parts.initPicking`)
shows a tick box on each row and a bar with **Move**; the boxes belong to the move window's form. The menu
has renaming, another season, checking prints for changes, and deleting an empty project. On a phone, rows
show only names (`.folder-table`).

Above the folders are its description, its links and its documents (`partials/documents.html`, `documents.js`, which gets
the list once the page is there and sends files straight to fpro.team). Once its parts are counted, the folders are drawn by
`static/js/build-list.js` instead, from `get_build_list` (embedded as `BUILD_LIST_DATA`, with what a part's row has
besides: its page, material, Onshape address). The script does no arithmetic. Every button runs an op and gets the list
again, as does coming back to the tab. Buttons say what they do in `data-act`, looked up in `ACTS`. All windows are the one
`#buildDialog`, filled by `ask()`. `look()` is the window about one line, with
the next thing to do about it. `changeLine()` is the one to correct it, with its history (`changeRows`). The filter is in the address (`#buy`), so a link can open on it. Folders fold without the
list being drawn again, as that would lose what is ticked; which are open is in `localStorage`.

**Check the lab** and **Count This Bin** are checklists (`tickRow`). What is filled in is in `drafts` until Save, which is one
op for all of it, and the list isn't refreshed meanwhile.

**On a phone** (under 768 px) the same rows are two lines, by CSS, and the script makes the whole row one button that opens
`look()`. `parts_base.html` hides the heading, search and tabs there inside a project.

**On paper** it is `/projects/<id>/sheet` (`project_sheet.html`), made on the server. It says how a line stands in the same
words as `status()` in the script: change both. Rows keep `.pick` boxes,
so **Select** works the same; `parts.js` looks for them each time, as they are drawn again.

**In Onshape (`onshape/library.html`, `/onshape/?folder=`).** One folder of GPRO's saved copy:

| A document with | Is shown as |
|---|---|
| Several parts | A card that opens in place. Its parts are fetched then (`_document.html`), one row per tab (Part Studio) |
| One part | A row under Single parts |
| Parts never loaded | A row under Not loaded yet, with **Load Parts** |
| No solid parts | A row in a card of its own |

- Tabs whose parts are all named like bought ones (`bought`) are folded away under "Show bought items".
- Open documents are in the address (`?open=`), so Back shows them open. `/onshape/document?id=`
  goes to a document wherever it is filed.

- **Add by Link** (`onshape/_add_document_modal.html`) adds a document that isn't listed yet, then opens it.
- Everything has a button to open it in Onshape (`partials/onshape_link.html`; the addresses come
  from `web/onshape_url.py`).

**A part (`onshape/part.html`, `/onshape/part?id=`).** What it is, whether or not GPRO can import it:
size, material, each different flat face drawn from its geometry, and what is cut into the face.
Then the import form and the jobs GPRO would make, or why it can't. All from `read_onshape_part`,
which spends one Onshape call the first time a Part Studio is read.

**Search (`search.html`, `/search?q=`).** GPRO's parts of every season, each saying where it is filed, then Onshape's. A part that
is in both is shown once, under GPRO, whichever of its two names matched. `parts.js` asks for
the results alone (`&fragment=1`) while someone types.

### Part Screen (`part/view.html`)

One screen per part: its jobs, operations and points in an accordion on the left, one
live drawing of every job on the right, validation under the drawing. It uses the full
window width (`{% block main_class %}`).

The template is the frame: the header (part name, **Edit**, **Download**, a menu with
Duplicate and Delete, **+ Drill Job**, **+ Cut Job**), an empty `#partTree`, the preview
card, and the modals (new job per job type, move job, the part form). The route embeds
the outputs of `get_part` and `list_tools` and the part's material as
`PART_EDITOR_DATA`. Everything in the accordion and the preview is drawn by the editor
(see "Part Editor" below).

- **Explicit Save.** Edits change the editor's state only. The floating box (bottom
  left) saves every job in one step with `save_part_jobs`, or discards.
- **What reloads the page asks to save first.** The header's forms and the job menu's
  Duplicate, Move to part and Delete work on the saved part. `PartEditor` intercepts
  them while there are unsaved changes and offers "Save and continue". Downloads do
  the same. A modal that holds a form asks before it opens (`show.bs.modal`), so the
  question never sits on top of a filled-in form.
- **Job actions go through `API.op`** (`create_job` with `copy_from_job_id`,
  `move_job`, `delete_job`), then reload. Adding an empty job is the one job form post.
- **View state** (which rows are open, what is hidden) is kept in `localStorage` per
  part, not saved to the part.

### Part Form (`partials/part_form_modal.html`)

One modal (`#partFormModal`) for New Part (home) and Edit Part (part page). Set
`form_part` to edit; otherwise `form_project` is the project to offer. `projects`
fills the project select. `form_categories` fills a
`<datalist>`, so the category input offers existing names and accepts a new one.

```html
{% set form_part = part %}
{% set form_categories = categories %}
{% include 'partials/part_form_modal.html' %}
```

The tube length and Tube Lies Along fields are in a `data-tube-only` box; `parts.js` shows it only when the selected
material's option has `data-form="tube"`.

**Tubes on the part screen.** `PartTree.sideHtml` draws a section for each of the four
sides (`editor.sides`, from `get_part`), holding the jobs whose `tube_side` it is. Each is
a drop target, so dragging a job to another side changes its side. What a side with no
jobs is (`[data-side-answer]`) is saved as it is chosen, by `set_tube_side`; a job's side
is saved with the jobs. `#tubeSetup` says how to set the tube up for its `tube_axis`. The Cut Off window posts to `parts.cut_off`.

### Onshape Usage (`settings/onshape_usage.html`)

Mentors only. From one op, `get_onshape_usage`: calls left and how long they last, a bar for each of
the last 30 days (plain HTML, `.usage-chart`), who, what for, and the latest things done. Two forms:
correcting the count with Onshape's own, and the limits. Everyone sees one line of it on the In
Onshape tab (`onshape/_calls_left.html`) and in the upload window.

### Seasons and Categories (`settings/seasons.html`)

Lists seasons with **Make Current**, a form to add one, and a rename form per category.
All form posts; no script.

## JavaScript Modules

### API Utilities (`static/js/api.js`)

Shared API communication. All data calls go through `API.op(name, params)`, which
posts to `/api/ops/<name>` (see [README-OPS.md](README-OPS.md)). Underlying helpers:

```javascript
const API = {
    async op(name, params = {}) { ... },   // run an op, return its output, throw on error
    opUrl(name, params = null) { ... },    // URL for an op; with params, a GET link
    async post(url, data = {}) { ... },    // used by op()
    async get(url) { ... },
    async download(url, filename = null) { ... },
    escapeHtml(text) { ... },
};
```

An error thrown by `op()` carries the op error's `code` and `details`, so a page can
point at the exact input that was rejected.

### Notifications (`static/js/notify.js`)

The one way any page tells the user something happened. A notification is a toast that
floats at the top centre of the window, over the page and over any open modal, so it
never moves the layout.

```javascript
Notify.success('Part saved');
Notify.error('Failed to save: ' + error.message);
Notify.warning('...');
Notify.info('...');
```

- Loaded by `base.html`, so it is available on every page that extends it.
- Messages flashed by the server (`flash()`, `flash_op()`) are shown through it too;
  the flash category is the kind (`error`, `success`, ...).
- Success and info close after 4 seconds, warnings and errors after 8. Hovering pauses
  the timer; every toast has a close button.
- Repeating a message replaces the earlier toast instead of stacking a copy.
- Line breaks in the message are kept, so a short list can be one notification.
- The message is inserted as text, never as HTML.

**Asking "are you sure?"** goes through the same module, in one shared modal:

```javascript
if (!await Notify.confirm('Remove this operation?', { confirmText: 'Remove', danger: true })) return;
```

`confirmText` labels the confirm button (default `OK`). `danger: true` makes it red and
puts the keyboard focus on Cancel, for anything that deletes or discards. It resolves
to `false` if the modal is cancelled or dismissed.

A form that should ask before it is submitted needs no script, only attributes:

```html
<form method="POST" action="..." data-confirm="Delete &quot;{{ part.name }}&quot;? This cannot be undone."
      data-confirm-text="Delete">
```

Do not add page-level alert markup or call `alert()` or `confirm()`; use `Notify`.

**Who is signed in.** Every template has `current_user` (`id`, `name`,
`is_mentor`). The header shows the name with Account, Switch person and Sign out under
it; the 3D Printers and Onshape Usage links and cards show only to mentors.

**Download links.** A link with a `data-download` attribute downloads in place through
`API.download`, so a failure is an error notification with the server's reason instead
of a page of raw error text:

```html
<a href="{{ url_for('api.call_op', name='download_part', part_id=part.id) }}" data-download>
```

### Parts (`static/js/parts.js`)

Small behaviours for the parts page and the part form. `Parts.init()` runs each one
only if the page has the element it works on:

| Method | Works on | Does |
|--------|----------|------|
| `initAutoSubmit` | `select[data-auto-submit]` | Submits its form on change (season selector) |
| `initSearch` | `#part-search` | Shows what matches in GPRO and Onshape in place of the page, while typing |
| `initPicking` | `#project-parts` | **Select**: tick boxes on a project's parts, and the bar that moves them |
| `initTubeLength` | `select[data-part-material]` | Shows `[data-tube-only]` when the material is a tube |

### Part Editor (`part-editor.js`, `part-editor-tree.js`, `part-editor-preview.js`)

Three classes, split by concern. `PartEditor` owns the other two.

| Class | File | Owns |
|-------|------|------|
| `PartEditor` | `part-editor.js` | The state (`jobs`), `UnsavedChanges`, `save()` / `discard()`, the view state, the job menu's actions |
| `PartTree` | `part-editor-tree.js` | The accordion: drawing rows, typing, adding, deleting, reordering |
| `PartPreview` | `part-editor-preview.js` | The drawing, zoom and pan, the validation list, pointing between rows and shapes |

**State.** `editor.jobs` is the part's jobs exactly as `save_part_jobs` takes and
returns them; `UnsavedChanges` holds the saved copy. Everything on screen is worked out
from those. `editor.payload()` is the one place that turns the state into op input
(for save, preview and validation); it returns `null` while a number or a name is
missing. New operations and points get ids in the browser (`PartEditor.newId`), which
the server keeps, so a row and its shapes match before anything is saved.

**Rows.** A row is found by its id: `.pj-job[data-job]`, `.pj-op[data-op]`,
`.pj-pt[data-point]`. A control names the field it edits in `data-field` (`x`,
`lead_in.type`); the row it is in says which job, operation or point it belongs to.
One `input` listener on the tree handles every field.

- `render()` redraws the rows: after adding, deleting, moving, opening or closing. It
  puts the cursor back in the field it was in.
- `decorate()` updates what is worked out from the data (summaries, hole counts, the
  job's colour, problems) in place. It runs on every keystroke, so typing never
  redraws the field being typed in.

**Live preview.** Every edit calls `editor.changed()`, which marks the page unsaved and
schedules `preview.refresh()` 300 ms later. `refresh()` sends the unsaved jobs to
`preview_part` and `validate_part`, cancelling the call before it if that is still
running. If the drawing can't be made (a field is blank, the server refuses), the last
good drawing stays and a note in its corner says why.

**The drawing.** The SVG comes from `PreviewService` with `data-job`, `data-op` and
`data-point` on its groups and shapes, and its own styles inside it. The page adds
only classes: `pv-hidden` (eye off), `pv-focus` / `pv-lit` / `pv-hot` (pointing).
Zoom and pan change the SVG's `viewBox`; `--pv-zoom` is set on the SVG so its text and
markers stay the same size on screen. `data-fit` on the SVG is the view that **Fit**
shows.

**Pointing.** Hovering a row calls `preview.setFocus({job, op, point})`; hovering a
shape does the same and marks the row; clicking a shape, or a problem in the
validation list, calls `tree.reveal(...)`, which opens the rows down to it.

**Validation.** `validate_part` returns each problem with the operation and point it is
about. `decorate()` marks those rows; the list under the drawing links to them.

**Reordering.** SortableJS (CDN) on three levels of list, with a grip as the handle.
Lists of the same kind share a group (`points-<operation type>`, `ops-<job type>`), so
a point can go to another operation of the same type and an operation to another job
of the same type. After a drop `readOrder()` rebuilds the state from the order of the
rows. `move()` is the keyboard way (Alt+Up / Alt+Down, and the job menu). Operations
are kept in run order (circles, hexagons, paths), as the server does on save.

### Compare Materials (`static/js/materials-compare.js`)

`MaterialsCompare` keeps two copies of the parameters, `saved` and `current`. Everything
else is derived from them:

- `rowState(row)` works out, from the data alone, each value's state (edited, has a
  problem, differs from materials of the same base material) and the pass count.
- `changes()` is the difference between `saved` and `current`: the save payload, and
  what `UnsavedChanges` is told about.
- `render()` draws the table when the data or the view (tab, grouping, filter) changes.
  `decorate()` updates classes, hints, pass counts, group ranges and tab badges in place
  on every keystroke, so the input being typed in keeps focus.
- `save()` sends `changes()` through `API.op('update_cutting_params', ...)` and loads the
  table it returns. If the op rejects values, `showServerErrors()` marks those cells
  using the error's `details`.

The pass count repeats one line of `calculate_num_passes` (`src/utils/multipass.py`) so
it can update while typing; the depth it divides comes from the server.

### Unsaved Changes Tracker (`static/js/unsaved-changes.js`)

`UnsavedChanges` answers one question for a page: is what is on screen different from
what was last saved? It holds two JSON snapshots, shows or hides the floating box
(`partials/unsaved_indicator.html`, found by its id `unsavedIndicator`), and warns
before the page is left with changes unsaved. It knows nothing about the data; the
page's controller tells it.

```javascript
this.unsaved = new UnsavedChanges();

this.unsaved.setOriginal(data);      // What was loaded or just saved: now clean
this.unsaved.update(data);           // After every edit: dirty if it differs from the original
this.unsaved.hasChanges();           // true while dirty
const saved = this.unsaved.discard();// Back to the original, which it returns
this.unsaved.markSaved(data);        // Same as setOriginal
this.unsaved.markFieldsSaved({ name });  // Some fields were saved on their own;
                                         // any other unsaved changes stay unsaved
```

`data` is whatever describes the page's state and can be turned into JSON: the part
screen passes its jobs, Compare Materials its list of changes. The Save and Discard
buttons in the box call `save()` and `discard()` on the page's controller, not on this
class.

## Styling

### Custom Colors (`static/css/styles.css`)

CSS variables override Bootstrap:

```css
:root {
    --bs-primary: #2F055A;      /* Purple - main brand, drill badges */
    --bs-info: #5a7a8a;         /* Teal - circle badges */
    --bs-warning: #c9a87c;      /* Amber - hexagon badges */
    --bs-success: #5a8a6e;      /* Green - line badges */
    --bs-danger: #a85a6e;       /* Pink - delete buttons */
}

/* Brand font for logo */
@font-face {
    font-family: 'SD Glitch';
    src: url('../fonts/SDGlitch.woff2') format('woff2'),
         url('../fonts/SDGlitch.ttf') format('truetype');
    font-weight: 400;
    font-display: swap;
}

.brand-logo {
    font-family: 'SD Glitch', 'Arial Black', Impact, sans-serif;
    font-weight: 400;   /* the font has one weight; never ask for bold */
}

/* System font stack */
body {
    font-family: 'Avenir', 'Nunito', -apple-system, sans-serif;
}
```

### Job Colours

A job is drawn in its own colour (`Colors.JOBS` in `web/services/preview_service.py`,
by run order). `preview_part` returns each job's colour and the editor puts it on the
job's row, so the palette is defined once.

### Part Screen Classes

All in `styles.css` under "Part screen": `ps-` the page layout, `pj-` the accordion
(`pj-job`, `pj-op`, `pj-pt` rows), `pv-` the preview and what the page adds to the
drawing.

## Data Flow: Frontend → Backend

### Changing a Part

1. User submits a form (the part form modal, New Job, Duplicate, Delete)
2. The route in `web/routes/parts.py` collects the fields with `form_data` and runs the
   op with `flash_op`
3. The op's input model converts and checks the values; a problem is flashed as an error
4. The route redirects to the part screen, where the flashed message is shown by `Notify`

### Editing a Part's Jobs

1. A field changes: `PartTree` updates `editor.jobs` and calls `editor.changed()`
2. 300 ms after the last edit, `PartPreview` sends the unsaved jobs to `preview_part`
   and `validate_part` and shows the drawing and the problems
3. **Save** sends the same jobs to `save_part_jobs`; what it returns is the new saved
   state

### Downloading G-Code

1. User clicks a `data-download` link (`download_part` or `download_gcode`)
2. `API.download` fetches it; the server validates and generates
3. On success the browser saves the ZIP; on failure the server's reason is shown as an
   error notification

## Key Patterns

1. **Server-Side Rendering + AJAX**: Pages rendered by Jinja2, interactivity via fetch API.

2. **Data Embedding**: Server data passed to JavaScript via `<script>` tags with `| tojson`.

3. **Forms Before Scripts**: Pages change data with plain form posts and a redirect
   where a form will do. The part screen's editor is the exception: it holds unsaved
   state and talks to the ops API.

4. **Dirty Tracking**: Compare current state to last saved to detect unsaved changes.

5. **Consistent Badge Colors**: Each operation type has a semantic color throughout the UI.

6. **Modal Forms**: Bootstrap modals for add/edit forms of whole things (a part, a new
   job). A part's operations and points are edited in place, never in a modal, so the
   drawing stays in view.

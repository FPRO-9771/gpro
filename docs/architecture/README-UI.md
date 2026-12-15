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
│   ├── bare.html               # Shell for screens outside the app (logo and one card): login, connecting an AI app
│   ├── login.html              # Sign in with Google, or a username and password (extends bare.html)
│   ├── oauth/                  # Connecting an AI app to /mcp: the Allow page, and "can't connect" (extend bare.html)
│   ├── account.html            # Who you are signed in as; change your own password; how to add GPRO to Claude
│   ├── index.html              # Parts home: one season's parts, grouped by category
│   ├── partials/               # Reusable components
│   │   ├── modal_footer.html   # Modal buttons
│   │   ├── unsaved_indicator.html # Floating Unsaved changes / Save / Discard box
│   │   └── part_form_modal.html # New Part / Edit Part form
│   ├── part/
│   │   └── view.html           # Part screen: jobs, operations and points beside one drawing
│   ├── machine/
│   │   ├── cnc.html            # CNC page: what the machine is doing, read-only
│   │   └── setup.html          # Set up the shop laptop: the install line, the machine key, marking the browser
│   └── settings/
│       ├── index.html          # Settings dashboard (links to all settings pages)
│       ├── tools.html          # Tool management
│       ├── materials.html      # Material list
│       ├── material_edit.html  # Material editor
│       ├── materials_compare.html # All materials' cutting parameters in one table
│       ├── machine.html        # Machine settings
│       ├── general.html        # General settings (safety/travel heights, warmup)
│       └── seasons.html        # Seasons and categories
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
        ├── parts.js            # Parts home and part form behaviours
        ├── part-editor.js      # Part screen: state, saving, job actions
        ├── part-editor-tree.js # Part screen: the accordion and editing in it
        ├── part-editor-preview.js # Part screen: the drawing, validation, pointing
        ├── materials-compare.js # Compare Materials controller
        ├── unsaved-changes.js  # Dirty state tracking
        └── machine/            # The CNC machine on the site's pages
            ├── agent.js        # Agent: the machine agent on this laptop; the shop laptop's mark
            ├── status.js       # MachineStatus: asks for the status, and puts it in words
            ├── nav.js          # The CNC item in the menu, the pop-ups, a part's last cut
            ├── page.js         # The CNC page's modules
            ├── controls.js     # The CNC page's controls, on the shop laptop: position, jog, spindle, the board's tabs
            └── setup.js        # The set-up page: marking, Copy buttons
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

### Parts Home (`index.html`)

The parts of one season, with a card for each category and a compact row for each part
(name, material, job count, modified date, **Open**, **Download**).

- **Season selector**: a `GET` form whose select has `data-auto-submit`. The route
  takes the season from `?season=`, then from the `season` cookie (set whenever
  `?season=` is used), then the current season.
- **Filter box** (`#part-filter`): `parts.js` hides rows whose `data-name` doesn't
  contain the text, and cards left with no rows.
- **New Part** opens the part form modal for the season being shown.
- Columns have fixed widths (`.part-table`) so they line up from card to card.
- Empty states: no seasons at all (links to Settings), and no parts in the season.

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
`form_part` to edit; otherwise set `form_season`. `form_categories` fills a
`<datalist>`, so the category input offers existing names and accepts a new one.

```html
{% set form_part = part %}
{% set form_categories = categories %}
{% include 'partials/part_form_modal.html' %}
```

The tube length field has `data-tube-only`; `parts.js` shows it only when the selected
material's option has `data-form="tube"`.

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

Do not add page-level alert markup or call `alert()` or `confirm()`; use `Notify`. The
login page is standalone (it does not extend `base.html`) and shows its error inline in
the login card.

**Who is signed in.** Every template has `current_user` (`name`, `email`, `username`,
`is_mentor`, `has_password`). The header shows the name with Account and Logout under
it; the Users link and card show only to mentors (`settings/users.html`).

**Download links.** A link with a `data-download` attribute downloads in place through
`API.download`, so a failure is an error notification with the server's reason instead
of a page of raw error text:

```html
<a href="{{ url_for('api.call_op', name='download_part', part_id=part.id) }}" data-download>
```

### Parts (`static/js/parts.js`)

Small behaviours for the parts home and the part form. `Parts.init()` runs each one
only if the page has the element it works on:

| Method | Works on | Does |
|--------|----------|------|
| `initAutoSubmit` | `select[data-auto-submit]` | Submits its form on change (season selector) |
| `initFilter` | `#part-filter` | Filters part rows by name; hides empty category cards |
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

### The Machine (`static/js/machine/`)

Shown only when machine control is switched to "Status only" or "On" (Settings,
General; mentors). Switched off, `base.html` has no CNC item and loads none of these
scripts, and `/cnc/` is a 404.

- **`status.js`, `MachineStatus`.** Asks `get_machine_status` every 5 seconds (2.5 on
  the CNC page; not at all in a tab nobody is looking at) and tells its listeners
  (`onChange`). **`describe(status)` is the one place a status becomes words and a
  tone** (`ok`, `busy`, `paused`, `alarm`, `unknown`), one case for each state of the
  machine contract plus the site's own two: no report for a minute ("last seen 2:10
  PM") and never a report. The CSS class is `machine-<tone>`.
- **`nav.js`, `MachineNav`.** The CNC item in the header of every page, at the right
  beside who is signed in. It is meant to be quiet: a small dot in the state's colour
  and a few words in the header's own muted text ("CNC", "CNC · 42% · 12 min",
  "CNC · paused"), a little brighter while cutting, checking, paused or in alarm. Also
  the pop-ups, through `Notify`, when the machine alarms, pauses, or a cut ends. What
  the tab last knew is kept in `sessionStorage`, so a pop-up comes once and not again
  on every page.
- **`page.js`.** The CNC page, one module per part of it (`MachineStatusBar`,
  `MachineJob`, `MachineAgent`, `MachineRuns`), each drawn from the status and taking a
  `readonly` flag. Today every computer gets the read-only form. The controls for the
  shop laptop's browser are added to these same modules
  (`plans/machine-control/06-cnc-screen.md`): there is no second screen.

- **`agent.js`, `Agent`.** The machine agent on this computer, for the one browser
  that has one: `Agent.op(name, input)`, shaped like `API.op()`. **The single place
  that knows the agent's address** (`http://localhost:8765`). **Only a browser marked
  as the shop laptop's ever calls it** (`Agent.marked()`, kept in `localStorage`): a
  page that looked on every computer would make each student's browser ask whether
  GPRO may connect to apps on their device. The mark means "look here" and is not
  security.
- **In a marked browser** `MachineStatus` also asks the agent for its report
  (`get_status_report`) and puts it in the site's place, so the same modules are live
  there. `MachineStatus.agentNotice(status)` says, in words, when the agent does not
  answer, is older than the page, or is not the one the site is hearing from.
- **`setup.js`** and `machine/setup.html` (`/cnc/setup`, reachable whatever the switch
  says): the install line, the machine key, and the "This is the shop laptop" button,
  which makes the first call to the agent and so is where the browser asks its
  question.
- **`controls.js`: the controls,** shown only in a marked browser, from the agent's
  event stream (`Agent.follow()`, which only the CNC page opens). `MachineControls`
  draws the status bar with Stop, position and Zero, the jog pad, the spindle and the
  inputs; `MachineMap` the table from above; `MachineBoard` the Diagnostics, Settings,
  Log and Console tabs. **It draws what the status says and works nothing out:** a
  button is enabled by `status.actions[<action>].allowed` and greyed with its
  `reason`; axes, inputs and what the machine can do come from the status. With
  machine control at "status only" the same parts are drawn `readonly` (the
  `machine-readonly` class hides everything marked `machine-act`). A held jog is
  `hold_jog` every 100 ms and `machine_jog_cancel` on letting go; the agent stops the
  machine itself if the calls stop. The Console and saving the board's settings show
  only to mentors.
- **To build it with the machine misbehaving:** `python scripts/fake_agent.py --site
  http://localhost:5000`, and type `press E-stop`, `drop`, `fail home` at its prompt.
- **A part's last cut:** an element with `data-machine-last-cut="<part id>"` is filled
  in by `nav.js` ("Last cut: Holes, today 2:10 PM. Done"). The part screen has one.
- **A notification that opens a page:** `Notify.success(message, {href})`.

To see it with no machine: `scripts/fake_machine_reports.py` (`README-OPS.md`, "The
machine on the site"); or the real agent on a fake machine,
`python -m machine.server --fake --site http://localhost:5000`.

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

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
│   ├── login.html              # Authentication
│   ├── index.html              # Parts home: one season's parts, grouped by category
│   ├── partials/               # Reusable components
│   │   ├── coord_input.html    # X/Y coordinate input
│   │   ├── pattern_fields.html # Pattern type fields
│   │   ├── modal_footer.html   # Modal buttons
│   │   ├── lead_in_fields.html # Lead-in settings fields
│   │   ├── unsaved_indicator.html # Floating Unsaved changes / Save / Discard box
│   │   └── part_form_modal.html # New Part / Edit Part form
│   ├── part/
│   │   └── view.html           # Part page: the part and its jobs
│   ├── project/
│   │   └── edit.html           # Old project editor. Not routed; see "Retired editor"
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
    │   └── gpro-brand.ttf      # Logo font
    └── js/
        ├── notify.js           # Notifications (toasts), used by every page
        ├── api.js              # API utilities
        ├── validation.js       # Input validation
        ├── parts.js            # Parts home and part page behaviours
        ├── project-editor.js   # Old editor controller. Not loaded; see "Retired editor"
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

    <main class="container py-4">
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

### Coordinate Input (`partials/coord_input.html`)

X/Y coordinate pair input with labels:

```html
{% macro coord_input(prefix, x_value='', y_value='', x_label='X', y_label='Y') %}
<div class="row g-2">
    <div class="col">
        <label class="form-label">{{ x_label }}</label>
        <input type="number" step="0.0001" name="{{ prefix }}_x"
               value="{{ x_value }}" class="form-control" required>
    </div>
    <div class="col">
        <label class="form-label">{{ y_label }}</label>
        <input type="number" step="0.0001" name="{{ prefix }}_y"
               value="{{ y_value }}" class="form-control" required>
    </div>
</div>
{% endmacro %}
```

### Pattern Fields (`partials/pattern_fields.html`)

Dynamic fields for linear/grid patterns:

```html
{% macro pattern_fields(prefix) %}
<div class="pattern-type-select mb-3">
    <select name="{{ prefix }}_type" class="form-select pattern-type-trigger">
        <option value="single">Single Point</option>
        <option value="pattern_linear">Linear Pattern</option>
        <option value="pattern_grid">Grid Pattern</option>
    </select>
</div>

<div class="pattern-linear-fields" style="display: none;">
    <div class="row g-2">
        <div class="col">
            <label>Axis</label>
            <select name="{{ prefix }}_axis" class="form-select">
                <option value="x">X (Horizontal)</option>
                <option value="y">Y (Vertical)</option>
            </select>
        </div>
        <div class="col">
            <label>Spacing</label>
            <input type="number" step="0.0001" name="{{ prefix }}_spacing">
        </div>
        <div class="col">
            <label>Count</label>
            <input type="number" min="2" name="{{ prefix }}_count">
        </div>
    </div>
</div>

<div class="pattern-grid-fields" style="display: none;">
    <!-- Grid-specific fields -->
</div>
{% endmacro %}
```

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
must have `save()` and `discard()` methods.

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

### Part Page (`part/view.html`)

The part's name, material, category and season, with **Edit**, **Download** and a menu
holding Duplicate, "Duplicate into <current season>" (only for a part from another
season) and Delete. Below it, one card per job in run order:

- Header: run-order number, name, type badge, tool, **Download** for the job, and a
  menu: Name and tool, Duplicate, Move to part..., Delete.
- Left: the job's operations, read-only, one line each from the `operation_summary`
  macro. Under them, the result of `validate_job`.
- Right: the job's preview from `preview_job`.

`parts.js` loads the preview and the validation result for each `.job-card` after the
page loads. Everything else on the page is a form post to `web/routes/parts.py`; each
job's two modals (name and tool, move) are rendered per job, so no script fills them.

**+ Drill Job** and **+ Cut Job** open separate modals, so each lists only the tools
that fit the job type.

Operations can't be edited here. That is the part screen in
`plans/ux-redo/06-part-screen.md`, which replaces this page.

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

### Retired editor

`templates/project/edit.html` and `static/js/project-editor.js` are the old project
editor. They are not routed or loaded, and they read and write the operations shape
that projects used, which no longer exists. They are kept only as reference for
`plans/ux-redo/06-part-screen.md`, which removes them. The partials they use
(`coord_input.html`, `pattern_fields.html`, `lead_in_fields.html`) and
`unsaved-changes.js` are meant to be reused there.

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

**Download links.** A link with a `data-download` attribute downloads in place through
`API.download`, so a failure is an error notification with the server's reason instead
of a page of raw error text:

```html
<a href="{{ url_for('api.call_op', name='download_part', part_id=part.id) }}" data-download>
```

### Validation (`static/js/validation.js`)

Input validation functions:

```javascript
function isValidCoordinate(value, maxX, maxY) {
    const num = parseFloat(value);
    return !isNaN(num) && num >= 0 && num <= Math.max(maxX, maxY);
}

function isPositiveNumber(value) {
    const num = parseFloat(value);
    return !isNaN(num) && num > 0;
}

function validateOperation(type, operation) {
    const errors = [];

    if (type === 'drill') {
        if (!isValidCoordinate(operation.x, MACHINE.max_x, MACHINE.max_y)) {
            errors.push('Invalid X coordinate');
        }
        if (!isValidCoordinate(operation.y, MACHINE.max_x, MACHINE.max_y)) {
            errors.push('Invalid Y coordinate');
        }
    }

    // ... more validation by type

    return errors;
}

function validateProject(project) {
    const errors = [];
    // Check for at least one operation
    const opCount = project.operations.drill_holes.length +
                    project.operations.circular_cuts.length +
                    project.operations.hexagonal_cuts.length +
                    project.operations.line_cuts.length;
    if (opCount === 0) {
        errors.push('Project must have at least one operation');
    }
    return errors;
}
```

### Parts (`static/js/parts.js`)

Small behaviours for the parts home and the part page. `Parts.init()` runs each one
only if the page has the element it works on:

| Method | Works on | Does |
|--------|----------|------|
| `initAutoSubmit` | `select[data-auto-submit]` | Submits its form on change (season selector) |
| `initFilter` | `#part-filter` | Filters part rows by name; hides empty category cards |
| `initTubeLength` | `select[data-part-material]` | Shows `[data-tube-only]` when the material is a tube |
| `initJobCards` | `.job-card[data-job-id]` | Runs `preview_job` and `validate_job` for each job and shows the results |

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

`markFieldsSaved(fields)` records that some fields were saved on their own, leaving any
other unsaved changes unsaved.

Dirty state tracking:

```javascript
class UnsavedChangesTracker {
    constructor(editor) {
        this.editor = editor;
        this.indicator = document.getElementById('unsaved-indicator');

        window.addEventListener('beforeunload', (e) => {
            if (this.isDirty()) {
                e.preventDefault();
                e.returnValue = '';
            }
        });
    }

    isDirty() {
        const current = JSON.stringify(this.editor.project.operations);
        return current !== this.editor.lastSavedData;
    }

    markDirty() {
        this.indicator?.classList.remove('d-none');
    }

    markClean() {
        this.indicator?.classList.add('d-none');
    }
}
```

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
    font-family: 'GPRO-Brand';
    src: url('../fonts/gpro-brand.ttf') format('truetype');
}

.brand-text {
    font-family: 'GPRO-Brand', sans-serif;
    font-size: 1.5rem;
}

/* System font stack */
body {
    font-family: 'Avenir', 'Nunito', -apple-system, sans-serif;
}
```

### Operation Badge Colors

Each operation type has a distinct color:

| Type | Color | CSS Class |
|------|-------|-----------|
| Sequence # | Gray | `bg-secondary` |
| Drill | Purple | `bg-primary` |
| Circle | Teal | `bg-info` |
| Hexagon | Amber | `bg-warning` |
| Line | Green | `bg-success` |

### Operation Controls

Each operation item includes:
- **Sequence number**: Shows machining order (#1, #2, etc.)
- **Type badge**: Color-coded operation type
- **Summary**: Brief description of the operation
- **Reorder buttons**: Up/down arrows (cut operations only)
- **Edit button**: Opens edit modal (line operations only)
- **Delete button**: Removes the operation

### Card Styling

```css
.operation-card {
    background: #f8f9fa;
    transition: background 0.2s;
}

.operation-card:hover {
    background: #e9ecef;
}

.card-header {
    background: rgba(47, 5, 90, 0.1);
    font-weight: 600;
}
```

## Data Flow: Frontend → Backend

### Changing a Part or Job

1. User submits a form (the part form modal, New Job, Name and tool, Move...)
2. The route in `web/routes/parts.py` collects the fields with `form_data` and runs the
   op with `flash_op`
3. The op's input model converts and checks the values; a problem is flashed as an error
4. The route redirects to the part page, where the flashed message is shown by `Notify`

### Showing a Job

1. The part page renders each job's operations from `get_part`
2. `parts.js` runs `preview_job` and `validate_job` for each job card
3. The SVG and the validation lines are inserted into the card

### Downloading G-Code

1. User clicks a `data-download` link (`download_part` or `download_gcode`)
2. `API.download` fetches it; the server validates and generates
3. On success the browser saves the ZIP; on failure the server's reason is shown as an
   error notification

## Key Patterns

1. **Server-Side Rendering + AJAX**: Pages rendered by Jinja2, interactivity via fetch API.

2. **Data Embedding**: Server data passed to JavaScript via `<script>` tags with `| tojson`.

3. **Forms Before Scripts**: The parts pages change data with plain form posts and a
   redirect; JavaScript is only for what a form can't do (filtering, live previews).

4. **Dirty Tracking**: Compare current state to last saved to detect unsaved changes.

5. **Consistent Badge Colors**: Each operation type has a semantic color throughout the UI.

6. **Modal Forms**: Bootstrap modals for add/edit forms, keeping the main page uncluttered.

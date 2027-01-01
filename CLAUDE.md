# CLAUDE.md

Instructions for Claude Code sessions working on this repository.

## IMPORTANT: Read Documentation First

**Before making ANY code changes, read the relevant documentation.**

This project has comprehensive documentation. Reading it first will save time and prevent mistakes.

### Documentation Library

**Architecture (how the code works):**
- `docs/architecture/README-GCODE.md` - G-code generation pipeline, algorithms, utilities
- `docs/architecture/README-GCODE-SAFETY.md` - Safety features (trace and ramp lead-ins, corner slowdown, validation)
- `docs/architecture/README-SERVER.md` - Flask routes, services, API design
- `docs/architecture/README-OPS.md` - Ops: the single set of actions behind the UI, API and MCP
- `docs/architecture/README-MCP.md` - MCP: the `/mcp` endpoint for Claude, its sign-in, what AI can do
- `docs/architecture/README-PRINTING.md` - 3D printing: models from Onshape, the slicer, print files
- `docs/architecture/README-UI.md` - Templates, JavaScript, styling
- `docs/architecture/README-DATA.md` - Database models, schemas, relationships

**Deployment:**
- `docs/deploy.md` - Google Cloud Run: deploying, the database in its bucket, backups, rebuilding

**Usage (how features work):**
- `docs/usage/README-PARTS.md` - Parts, jobs, operations, validation, downloads
- `docs/usage/README-SETTINGS.md` - Materials, tools, machine configuration
- `docs/usage/README-GUIDES.md` - The public guides in `guides/`: what belongs in them, editing one

### Writing Docs: Nothing That Goes Stale

GPRO is in daily use. Docs and guides say how it works and why, never how things stand:

- No counts of live things: parts, prints, documents, people, computers, tests, Onshape calls used or left.
  Say where to look them up instead (a page, an op, a file).
- No status pages. What is left to do goes in a plan's checklist, and comes out when it is done.
- Fine to write: rules, limits and costs the code sets, sizes, and what was measured in a test.

### Which Docs to Read

| Task | Read First |
|------|------------|
| G-code generation bug | `docs/architecture/README-GCODE.md` |
| Safety/lead-in/feed issue | `docs/architecture/README-GCODE-SAFETY.md` |
| API, route, or op issue | `docs/architecture/README-OPS.md`, `docs/architecture/README-SERVER.md` |
| Sign-in, who may use GPRO, mentors | `docs/architecture/README-SERVER.md` ("Signing in"), `docs/deploy.md` ("Sign-in") |
| MCP / AI access | `docs/architecture/README-MCP.md`, `docs/architecture/README-OPS.md`, `plans/mcp-access.md` |
| Machine control, the CNC screen, the shop-laptop agent | `plans/machine-control/README.md` and its sub-plans |
| 3D printing, the Bambu printer | `docs/architecture/README-PRINTING.md`, `plans/3d-printing/README.md` |
| Sending parts to Onshape, and updating them | `plans/onshape-json/README.md`, `plans/onshape-json/sync.md` |
| A guide or shop standard (`guides/`) | `docs/usage/README-GUIDES.md` |
| A project's page, what is left to make and buy, orders | `docs/usage/README-PARTS.md` ("The Build List"), `docs/architecture/README-DATA.md` ("The build list"), `plans/project-home/README.md` |
| A project's documents | `docs/architecture/README-SERVER.md` ("Documents") |
| Tubes | `plans/tubes.md`, `docs/usage/README-PARTS.md` ("Tube Stock") |
| Frontend/template issue | `docs/architecture/README-UI.md` |
| Database/model change | `docs/architecture/README-DATA.md` |
| Deploy, production data, backups | `docs/deploy.md` |
| New operation type | All architecture docs |
| Settings feature | `docs/architecture/README-DATA.md`, `docs/usage/README-SETTINGS.md` |

## IMPORTANT: Stay DRY

**Don't Repeat Yourself.** This codebase follows DRY principles strictly.

### Before Writing New Code

1. **Check for existing utilities** in `src/utils/`:
   - `units.py` - Unit conversion
   - `multipass.py` - Multi-pass depth calculations
   - `tool_compensation.py` - Tool radius offsets
   - `arc_utils.py` - Arc direction and I/J calculations
   - `fillet.py` - Rounded corners: a point's corner radius becomes an arc
   - `gcode_format.py` - G-code command formatting
   - `subroutine_generator.py` - M98 subroutine generation
   - `validators.py` - Coordinate and stepdown validation
   - `file_manager.py` - File output handling
   - `lead_in.py` - Ramp lead-in points, approach angle conversion
   - `trace.py` - Trace lead-in: down along the cut's own line (any cut type)
   - `placement.py` - Turns a finished program for a tube that lies along the machine's Y
   - `corner_detection.py` - Corner analysis and feed reduction
   - `config_writer.py` - Debug config file generation
   - `svg_arc.py` - SVG arc parameter conversion for previews

2. **Check for an existing op** in `web/ops/` (the single set of actions):
   - `core.py` - `op()` registration and `run_op()` execution funnel
   - `mcp_allowlist.py` - Which ops AI may use (default deny)
   - `web_adapter.py` - `run_web_op`, `flash_op`, `form_data` for routes
   - `operations.py` - The shape of a job's operations (type, shared settings, points)
   - `parts.py`, `jobs.py`, `gcode.py`, `library.py`, `settings.py`, `printing.py`, `print_runs.py`, `printers.py`, `build_list.py`, `documents.py` - The ops

3. **Check for existing patterns** in services:
   - `web/services/part_service.py` - Part CRUD, duplicate, version bump (`touch`)
   - `web/services/project_service.py` - Projects (what a season's parts are filed under), where an Onshape part belongs
   - `web/services/build_list_service.py` - What a project needs, has and has on order; bins, things to buy, carts and orders. The only place that does that arithmetic
   - `web/services/document_service.py`, `web/fpro_documents.py` - A project's documents, which fpro.team keeps. The second is a copy: change it in the `fpro-website` repo (`fpro/documents/client.py`)
   - `web/services/web_links.py` - Checking an address someone typed (`check`), and which site it is on (`site`)
   - `web/services/job_service.py` - Jobs of a part: CRUD, save all, move, reorder
   - `web/services/operation_service.py` - Operation ids, ordering, conversion to the engine's input, mirroring
   - `web/services/tube_service.py` - A tube's four sides, the order its jobs run in, cutting it off
   - `web/services/errors.py` - `NotFoundError`, `InvalidError`, `ConflictError`; raise these, the op funnel reports them
   - `web/services/settings_service.py` - Settings, materials, tools, seasons, categories
   - `web/auth.py` - `current_user()`, `login_required`, `mentor_required`; who may use GPRO and who is a mentor, from what fpro.team says. GPRO keeps no list of people
   - `web/fpro_sign_in.py` - Signing in at fpro.team. A copy: change it in the `fpro-website` repo (`fpro/sso/client.py`), then copy it here
   - `web/services/gcode_service.py` - G-code orchestration, validation (`validate_issues`), part preview
   - `web/services/onshape_client.py`, `onshape_usage.py` - The one way to call Onshape; who used the calls, what is left, daily limits (`spending`, `require`)
   - `web/services/original_file.py` - The file a print was made from, as it was sent, kept at fpro.team
   - `web/services/model_file.py`, `model_upload.py` - Reading an STL or STEP file someone sent, and the addresses Claude sends one to
   - `web/services/preview_service.py` - SVG drawing of one or more jobs, with ids on every shape

4. **Check for existing UI components** in templates:
   - `templates/partials/modal_footer.html` - Modal buttons
   - `templates/partials/unsaved_indicator.html` - Floating Unsaved changes / Save / Discard box
   - `templates/parts_base.html` - Frame of the parts page: search, In GPRO and In Onshape tabs
   - `templates/partials/part_rows.html` - GPRO parts as rows, to cut and to 3D print; `templates/onshape/_rows.html` for Onshape's
   - `templates/partials/place_fields.html` - Project and category fields, for any form that files a part
   - `templates/partials/part_form_modal.html` - New Part / Edit Part form

5. **Check for existing JS utilities** in static:
   - `static/js/notify.js` - Notifications and confirmations: `Notify.success/error/warning/info(message)`, `await Notify.confirm(message, options)`, `data-confirm` on forms; never `alert()`, `confirm()` or inline alert markup
   - `static/js/api.js` - API communication (`API.op(name, params)`)
   - `static/js/parts.js` - Parts page and the part form (search, season selector, tube length, ticking parts to move)
   - `static/js/build-list.js` - A project's build list: bins, what to buy, carts and orders (`BuildList`)
   - `static/js/documents.js` - A project's documents: the list, sending files (`Documents`)
   - `static/js/onshape.js` - Parts page: buttons that copy from Onshape, opening a document
   - `static/js/part-editor.js` - Part screen: state, saving, job actions (`PartEditor`)
   - `static/js/part-editor-tree.js` - Part screen: the accordion of jobs, operations and points (`PartTree`)
   - `static/js/part-editor-preview.js` - Part screen: live drawing, zoom, validation list, pointing (`PartPreview`)
   - `static/js/printers.js` - 3D printers: the menu item on every page, pop-ups, the 3D Printers page
   - `static/js/print-helpers.js` - Settings > 3D Printers: the lab Macs, setting one up
   - `static/js/print-send.js` - 3D print page: the Send window, choosing a spool and following a print (`PrintSend`)
   - `static/js/print-file.js` - Choosing a file to 3D print: its name, and its size in each unit
   - `static/js/part-onshape.js` - Part screen: the Onshape button, its upload and update window, and Unlink (`PartOnshape`)
   - `static/js/unsaved-changes.js` - Dirty state tracking
   - `static/js/copy.js` - `data-copy` buttons, on any page
   - `static/js/print-show.js` - How a 3D print is shown: time, progress bar, picture (`PrintShow`)
   - `static/js/materials-compare.js` - Compare Materials controller

### Creating Reusable Code

When adding new functionality:

1. **Extract shared logic** to utility modules
2. **Create template partials** for repeated HTML
3. **Add to existing utilities** rather than creating new files
4. **Follow existing patterns** for consistency

## Project Overview

GPRO is a Flask web application that generates G-code for OMIO CNC machines. Built for FIRST Robotics teams.

### Core Components

```
src/                    # G-code generation core
├── constants.py        # Enums and type constants
├── models.py           # Dataclasses for Points, Cuts, Parameters
├── gcode_generator.py  # Main orchestrator
├── pattern_expander.py # Pattern → coordinates
├── hexagon_generator.py # Hexagon geometry
└── utils/              # Shared utilities

web/                    # Flask application
├── models.py           # SQLAlchemy models
├── ops/                # Every action, declared once; MCP allow list
├── mcp/                # /mcp endpoint for Claude: protocol, OAuth sign-in
├── routes/             # Blueprints (main, parts, settings, api)
└── services/           # Business logic layer

slicer/                 # Its own service: a 3D model → a print file, with OrcaSlicer
print_helper/           # Runs on a lab computer: sends GPRO's prints to the 3D printers. Imports nothing from GPRO
onshape_export/         # GPRO part → Onshape. Walled off: only web/services/onshape_export_service.py may import it
```

### Key Patterns

1. **Application Factory** (`app.py`): Flask app created via `create_app()`
2. **Service Layer**: All business logic in `web/services/`, routes are thin
   - **Ops**: Every action declared once in `web/ops/`; UI, API and MCP all call `run_op()`
3. **Static Service Methods**: No instance state, all methods are `@staticmethod`
4. **Singleton Settings**: Machine/General settings auto-create with `id=1`
5. **Seasons, Projects, Parts and Jobs**: A Season has Projects (a robot), and a Project has Parts. A Part (one piece of stock) has ordered Jobs (one tool, one G-code program each)
6. **JSON Operations**: A job's operations are a JSON list (type + shared settings + points), with one schema in `web/ops/operations.py`

## Development Commands

```bash
# Activate virtual environment
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Run development server
flask run --debug

# Run tests
pytest

# Run tests with coverage
pytest --cov

# Database migrations
flask db migrate -m "Description"
flask db upgrade
```

## Common Tasks

### Adding a New Utility Function

1. Find the appropriate file in `src/utils/`
2. Add the function following existing patterns
3. Import and use in calling code
4. Add tests in `tests/src/`

### Adding a New Action (Op)

Do not add per-feature API routes. Every action is an op.

1. Read `docs/architecture/README-OPS.md`
2. Add business logic to the appropriate service in `web/services/`
3. Register the op in the matching `web/ops/` module with `@op(...)`:
   typed input and output models, every input field described
4. Call it with `API.op(...)` from JS or `run_web_op` / `flash_op` from a page route
5. Only if AI should be able to use it: add its name to `web/ops/mcp_allowlist.py`
6. Add tests in `tests/ops/` (fixtures `project`, `sample_part`, `sample_job`, `add_part`, `add_job`, `add_user`; operation builders in `tests/factories.py`). The `client` fixture is signed in as a mentor; `anon_client` is signed out

### Adding a New Template

1. Read `docs/architecture/README-UI.md`
2. Extend `base.html`
3. Use existing partials where possible
4. Follow Bootstrap 5 patterns
5. Pass data via template variables, not inline JSON

### Modifying G-Code Output

1. Read `docs/architecture/README-GCODE.md` thoroughly
2. Understand the generation pipeline
3. Use existing formatting utilities in `src/utils/gcode_format.py`
4. **Remember: No comments in G-code** (breaks Mach3 M98 parsing)
5. Add tests in `tests/src/`

## Critical Conventions

### Units
- **UI and storage**: Inches
- **G-code output**: Inches (G20)
- Tool sizes stored with unit field for flexibility

### Hexagons
- **Orientation**: Point-up (vertices at top/bottom)
- **Measurement**: Flat-to-flat distance

### Arcs
- **Direction**: Calculated automatically via cross product
- **G02**: Clockwise, **G03**: Counterclockwise

### M98 Subroutines (Mach3)
- Full absolute paths required
- Numeric filenames (1000.nc, 1100.nc, etc.)
- **No comments in G-code files**

## Testing

```bash
# Run all tests
pytest

# Run specific module tests
pytest tests/src/test_gcode_generator.py
pytest tests/services/test_part_service.py
pytest tests/ops/
pytest tests/routes/test_api.py

# Run with verbose output
pytest -v

# Run with coverage report
pytest --cov --cov-report=html
```

## Troubleshooting

### Common Issues

| Issue | Solution |
|-------|----------|
| Import errors | Check `__init__.py` files, verify virtual environment |
| Database errors | Run `flask db upgrade` |
| Missing data | Run `python seed_data.py` |
| Template not found | Check template path in route |
| API returning 404 | Check blueprint registration in `app.py` |

### Debugging Tips

1. Check Flask debug output in terminal
2. Use browser dev tools for frontend issues
3. Add `print()` statements (remove before commit)
4. Check test output for expected behavior

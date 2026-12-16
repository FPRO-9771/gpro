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
- `docs/architecture/README-UI.md` - Templates, JavaScript, styling
- `docs/architecture/README-DATA.md` - Database models, schemas, relationships
- `docs/architecture/README-MACHINE.md` - Machine control: the contract, the rules, the fake machine, the mapper, the CNC half, the command line (`machine/`)

**Deployment:**
- `docs/deploy.md` - Google Cloud Run: deploying, the database in its bucket, backups, rebuilding

**Usage (how features work):**
- `docs/usage/README-PARTS.md` - Parts, jobs, operations, validation, downloads
- `docs/usage/README-SETTINGS.md` - Materials, tools, machine configuration
- `docs/usage/README-CNC.md` - The CNC screen: working the machine by hand

### Which Docs to Read

| Task | Read First |
|------|------------|
| G-code generation bug | `docs/architecture/README-GCODE.md` |
| Safety/lead-in/feed issue | `docs/architecture/README-GCODE-SAFETY.md` |
| API, route, or op issue | `docs/architecture/README-OPS.md`, `docs/architecture/README-SERVER.md` |
| Sign-in, users, mentors | `docs/architecture/README-SERVER.md` ("Signing in"), `docs/deploy.md` ("Sign-in") |
| MCP / AI access | `docs/architecture/README-MCP.md`, `docs/architecture/README-OPS.md`, `plans/mcp-access.md` |
| Machine control, the CNC screen, the shop-laptop agent | `docs/architecture/README-MACHINE.md`, `plans/machine-control/README.md` and its sub-plans |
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
   - `arc_utils.py` - Arc direction and I/J calculations; putting right an arc a little out
   - `gcode_format.py` - G-code command formatting
   - `subroutine_generator.py` - M98 subroutine generation
   - `gcode_reader.py` - A program read back: moves, time, extent, `compare_paths`
   - `program_checks.py` - **The one list of checks before a cut** (`CHECKS`), run by the site before a download and by the agent before a cut. A new check goes here and nowhere else
   - `validators.py` - Coordinate and stepdown validation
   - `file_manager.py` - File output handling
   - `lead_in.py` - Ramp lead-in points, approach angle conversion
   - `trace.py` - Trace lead-in: down along the cut's own line (any cut type)
   - `corner_detection.py` - Corner analysis and feed reduction
   - `config_writer.py` - Debug config file generation
   - `svg_arc.py` - SVG arc parameter conversion for previews

2. **Check for an existing op** in `web/ops/` (the single set of actions):
   - `core.py` - `op()` registration and `run_op()` execution funnel (what an op is lives in `opcore/`, shared with the machine agent)
   - `mcp_allowlist.py` - Which ops AI may use (default deny)
   - `web_adapter.py` - `run_web_op`, `flash_op`, `form_data` for routes
   - `operations.py` - The shape of a job's operations (type, shared settings, points)
   - `machine_key_ops.py` - Which ops the machine agent's key opens (and nobody else runs)
   - `parts.py`, `jobs.py`, `gcode.py`, `library.py`, `settings.py`, `users.py`, `machine.py`, `work_zero.py` - The ops

3. **Check for existing patterns** in services:
   - `web/services/part_service.py` - Part CRUD, duplicate, version bump (`touch`)
   - `web/services/job_service.py` - Jobs of a part: CRUD, save all, move, reorder
   - `web/services/operation_service.py` - Operation ids, ordering, conversion to the engine's input
   - `web/services/errors.py` - `NotFoundError`, `InvalidError`, `ConflictError`; raise these, the op funnel reports them
   - `web/services/settings_service.py` - Settings, materials, tools, seasons, categories
   - `web/services/machine_service.py` - The CNC as the site knows it: the machine-control switch, the latest status report (in memory), cut history
   - `web/services/work_zero_service.py` - Where work zero was set ("the part's zero" is the newest), and saved places on the table
   - `web/services/user_service.py` - Who may sign in, passwords; `web/auth.py` - `current_user()`, `login_required`, `mentor_required`
   - `web/services/gcode_service.py` - G-code orchestration, validation (`validate_issues`), part preview
   - `web/services/preview_service.py` - SVG drawing of one or more jobs, with ids on every shape
   - `web/services/proving_service.py` - The proving set: jobs that use every kind of cut, made as a part

4. **Check for existing UI components** in templates:
   - `templates/partials/modal_footer.html` - Modal buttons
   - `templates/partials/unsaved_indicator.html` - Floating Unsaved changes / Save / Discard box
   - `templates/partials/part_form_modal.html` - New Part / Edit Part form

5. **Check for existing JS utilities** in static:
   - `static/js/notify.js` - Notifications and confirmations: `Notify.success/error/warning/info(message)`, `await Notify.confirm(message, options)`, `data-confirm` on forms; never `alert()`, `confirm()` or inline alert markup
   - `static/js/api.js` - API communication (`API.op(name, params)`)
   - `static/js/parts.js` - Parts home screen and the part form (filter, season selector, tube length)
   - `static/js/part-editor.js` - Part screen: state, saving, job actions (`PartEditor`)
   - `static/js/part-editor-tree.js` - Part screen: the accordion of jobs, operations and points (`PartTree`)
   - `static/js/part-editor-preview.js` - Part screen: live drawing, zoom, validation list, pointing (`PartPreview`)
   - `static/js/unsaved-changes.js` - Dirty state tracking
   - `static/js/materials-compare.js` - Compare Materials controller
   - `static/js/machine/` - The CNC on the site's pages: `MachineStatus` (status in words), `Agent` (the one place that calls the shop laptop's agent), the CNC page and its controls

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
├── tube_void_checker.py # Tube void detection
└── utils/              # Shared utilities

web/                    # Flask application
├── models.py           # SQLAlchemy models
├── ops/                # Every action, declared once; MCP allow list
├── mcp/                # /mcp endpoint for Claude: protocol, OAuth sign-in
├── routes/             # Blueprints (main, parts, settings, api)
└── services/           # Business logic layer
```

### Key Patterns

1. **Application Factory** (`app.py`): Flask app created via `create_app()`
2. **Service Layer**: All business logic in `web/services/`, routes are thin
   - **Ops**: Every action declared once in `web/ops/`; UI, API and MCP all call `run_op()`
3. **Static Service Methods**: No instance state, all methods are `@staticmethod`
4. **Singleton Settings**: Machine/General settings auto-create with `id=1`
5. **Parts and Jobs**: A Part (one piece of stock) has ordered Jobs (one tool, one G-code program each)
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
6. Add tests in `tests/ops/` (fixtures `sample_part`, `sample_job`, `add_part`, `add_job`, `add_user`; operation builders in `tests/factories.py`). The `client` fixture is signed in as a mentor; `anon_client` is signed out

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
5. **Two dialects, one path** (Mach3 and grblHAL: "Dialects" in `README-GCODE.md`). A change must leave `tests/src/test_proving_set.py` passing: both dialects trace the same path
6. Add tests in `tests/src/`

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

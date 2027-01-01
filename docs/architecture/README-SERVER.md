# Server Architecture

This document describes the Flask backend architecture of GPRO, covering application structure, routes, services, and API design.

## Overview

GPRO uses Flask with the application factory pattern. The backend handles:

- Who may use GPRO, once fpro.team has said who they are
- Part, job and settings CRUD operations
- G-code generation orchestration
- RESTful API for AJAX operations

## Technology Stack

- **Flask 3.0+**: Web framework
- **Flask-SQLAlchemy**: ORM
- **Flask-Migrate**: Database migrations (Alembic)
- **requests**: Calls to Onshape and the slicer
- **Gunicorn**: WSGI server (production)
- **SQLite** (in production, kept in a Cloud Storage bucket: see `docs/deploy.md`)

## File Structure

```
├── app.py              # Application factory
├── config.py           # Configuration management
├── seed_data.py        # Database initialization
├── Procfile            # Start command (Cloud Run)
├── .python-version     # Python version (3.13)
├── .gcloudignore       # What stays out of a deploy
│
└── web/
    ├── __init__.py
    ├── extensions.py   # SQLAlchemy & Migrate instances
    ├── auth.py         # The current user, login_required, mentor_required
    ├── fpro_sign_in.py # Signing in at fpro.team: a copy, changed in fpro-website
    ├── fpro_documents.py # Documents kept at fpro.team: a copy, changed in fpro-website
    ├── models.py       # SQLAlchemy models
    ├── ops/            # Every action, declared once (see README-OPS.md)
    │   ├── core.py     # op() / run_op() funnel
    │   ├── mcp_allowlist.py  # What AI may do
    │   ├── operations.py     # The shape of a job's operations
    │   └── ...         # parts, jobs, gcode, library, settings ops
    ├── mcp/            # /mcp for Claude: protocol and OAuth sign-in (see README-MCP.md)
    ├── routes/         # Flask blueprints (thin callers of ops)
    │   ├── main.py     # Home
    │   ├── auth.py     # The signed-in person's own page
    │   ├── projects.py # Parts page inside a project; projects; moving parts
    │   ├── parts.py    # Part screen and its form posts
    │   ├── settings.py # Settings management
    │   └── api.py      # /api/ops/<name> endpoint
    ├── services/       # Business logic
    │   ├── errors.py            # NotFoundError, InvalidError, ConflictError
    │   ├── part_service.py
    │   ├── project_service.py   # Projects, and where an Onshape part belongs
    │   ├── build_list_service.py # What a project needs, has and has on order
    │   ├── document_service.py  # A project's documents, which fpro.team keeps
    │   ├── web_links.py         # Addresses people type: only web pages
    │   ├── job_service.py
    │   ├── operation_service.py # Ids, ordering, conversion to the engine's input
    │   ├── settings_service.py  # Materials, tools, settings, seasons, categories
    │   ├── gcode_service.py
    │   └── preview_service.py
    └── utils/
        └── responses.py  # API response helpers
```

## Application Factory (`app.py`)

```python
def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Initialize extensions
    db.init_app(app)
    migrate.init_app(app, db)

    # Cloud Run passes requests on as http; believe that they came in as https
    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1)

    # Register blueprints (inside factory to avoid circular imports)
    # URL prefixes are set here, not in the blueprint definitions
    from web.routes.auth import auth_bp
    from web.routes.main import main_bp
    from web.routes.parts import parts_bp
    from web.routes.settings import settings_bp
    from web.routes.api import api_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(parts_bp, url_prefix='/parts')
    app.register_blueprint(settings_bp, url_prefix='/settings')
    app.register_blueprint(api_bp, url_prefix='/api')

    return app

app = create_app()  # Global instance for gunicorn
```

**Entry Points:**
- `create_app()` for testing and migrations
- `app` global for `gunicorn app:app`

## Configuration (`config.py`)

Environment-based configuration:

| Variable | Purpose | Default |
|----------|---------|---------|
| `SECRET_KEY` | Flask session signing | `'dev-key-change-in-production'` |
| `DATABASE_URL` | Database connection | `'sqlite:///gcode.db'` |
| `DB_SAVE_PATH` | Where a SQLite database is kept between restarts (`web/db_backup.py`) | `None` (off) |
| `FPRO_URL` | Where people sign in | `'https://fpro.team'` |

```python
class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-key-change-in-production')

    # Some hosts say postgres://; SQLAlchemy needs postgresql://. The driver is named
    # because SQLAlchemy 2.1+ defaults to psycopg (v3) and we install psycopg2.
    database_url = os.environ.get('DATABASE_URL', 'sqlite:///gcode.db')
    for scheme in ('postgres://', 'postgresql://'):
        if database_url.startswith(scheme):
            database_url = database_url.replace(scheme, 'postgresql+psycopg2://', 1)
    SQLALCHEMY_DATABASE_URI = database_url

    FPRO_URL = os.environ.get('FPRO_URL', 'https://fpro.team')
```

## Extensions (`web/extensions.py`)

Shared extension instances to avoid circular imports:

```python
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate

db = SQLAlchemy()
migrate = Migrate()
```

## Signing in (`web/auth.py`)

People sign in at fpro.team, with the one login they have for all the team's sites. GPRO keeps no
list of people and no passwords. How the sites talk is in `docs/sign-on.md` of the `fpro-website`
repo; `web/fpro_sign_in.py` is that repo's file, copied. Never change it here.

fpro.team says who someone is: an id that never changes, a name, student or adult, whether they are
an admin there, and what they are on each team. `user_from()` works out the rest, and is the only
place that does:

| Who | May use GPRO | Mentor here |
|-----|--------------|-------------|
| A student on either team | yes | no, even as a mentor of the younger team |
| An adult mentor or coach of either team | yes | yes |
| An fpro.team admin | yes | yes |
| Anyone else (a parent, a fan, a donor) | no: they get a page that says why | |

To change what someone may do, change what they are on fpro.team. Nothing here overrides it.

- **The session cookie holds what fpro.team said**, signed with `SECRET_KEY`. After 12 hours the
  browser goes to fpro.team and back, which people don't notice. So someone switched off there is out
  within 12 hours. Meanwhile GPRO works even if fpro.team is down.
- **`@login_required`** is on every route but the sign-in ones and the guides (a test in
  `tests/routes/test_auth.py` walks the URL map to check). A signed-out page request is
  sent to `/sign-in?next=<the page>`; a signed-out API call gets `401` with code
  `signed_out` in JSON, so the editor can say so instead of failing on a login page.
- **`@mentor_required`** is on the mentors' pages. The real gate is in the op funnel:
  their ops are `mentor_only` (`README-OPS.md`), which also covers `/api/ops`.
- **Shop computers are shared**, so the menu under the name has **Not you? Switch person**. It signs
  out here and at fpro.team, and asks who is there.
- **Tests** are signed in as a mentor by the `client` fixture; `anon_client` is signed
  out. `fpro` stands in for fpro.team (`tests/conftest.py`).

## Documents (`web/services/document_service.py`)

A project's documents are kept by fpro.team, and GPRO stores nothing about them. `web/fpro_documents.py` is the
`fpro-website` repo's file, copied: never change it here. How it all works, and how to try it with both sites on one
computer, is in that repo's `docs/documents-for-gpro.md`.

- **Each call shows two things:** GPRO's key (`FPRO_SITE_KEY`) and the person's pass. In the browser the pass is in the
  session. For Claude it comes with the access token, as `OpContext.ticket`. Never log or return either.
- **Files don't go through GPRO.** `start_document_upload` gets an address at fpro.team, and the browser or Claude sends
  the file there.
- **The files 3D prints were made from** are there too, in a folder of their own (`README-PRINTING.md`, "From a file").
- **The page never waits for fpro.team.** The list is asked for after it loads. With no answer, the box says so and the
  rest works. Renaming a project goes ahead too.
- **Anyone who can sign in to fpro.team can open, change and remove them,** whoever may use GPRO. Every version is kept.

## Routes

### Main Routes (`web/routes/main.py`)

```python
main_bp = Blueprint('main', __name__)

@main_bp.route('/')
@login_required
def index():
    """Home page - the projects of one season."""
    frame = page_frame()   # the season: ?season=, then the cookie, then the current season
    # ... render index.html with the season's projects;
    # remember a season chosen with ?season= in a cookie
```

### Page Routes (`web/routes/parts.py`, `web/routes/settings.py`)

Page routes render templates and handle HTML form posts. They never call services
directly: reads go through `run_web_op`, form posts through `form_data` + `flash_op`
(all from `web/ops/web_adapter.py`).

```python
@parts_bp.route('/<part_id>')
@login_required
def view(part_id):
    """Part screen: the part's jobs, operations and points beside one drawing of them all."""
    try:
        part = run_web_op('get_part', {'part_id': part_id})
    except OpNotFound:
        abort(404)
    ...
    return render_template('part/view.html', part=part, ...)


@parts_bp.route('/<part_id>/update', methods=['POST'])
@login_required
def update(part_id):
    """Save the part form. A blank material or tube length clears it."""
    data = {'part_id': part_id, **form_data(['name', 'project_id', 'category', 'tube_axis'])}
    data.update(form_data(['material_id', 'working_length'], blank_as_none=True))
    flash_op('update_part', data, 'Part saved')
    return redirect(url_for('parts.view', part_id=part_id))


@settings_bp.route('/machine/save', methods=['POST'])
@login_required
def machine_save():
    """Save machine settings."""
    data = form_data(
        ['name', 'max_x', 'max_y', 'units', 'controller_type', 'gcode_base_path'],
        checkboxes=['supports_subroutines', 'supports_canned_cycles'],
    )
    flash_op('update_machine_settings', data, 'Machine settings saved')
    return redirect(url_for('settings.machine'))
```

Routes pass form values through as strings. Converting them to numbers and rejecting
bad ones is the op input model's job, so a bad value becomes a flashed error.

| Blueprint | Pages | Form posts |
|-----------|-------|------------|
| `main` | `/` (projects of one season), `/search` | |
| `projects` | `/projects/<id>` (a project's parts) | `create`, `<id>/update` (name, season), `<id>/delete`, `<id>/move` (the ticked parts) |
| `prints` | `/prints/<id>`, `/prints/new` (a file), `/prints/tab`, `/prints/printers` | `add`, `new`, `tab`, `check`, `<id>/file`, `<id>/refresh`, `<id>/delete`. `upload/<token>` takes a file from Claude, with no sign-in (`README-PRINTING.md`) |
| `auth` | `/account`; `/login` only goes on to `/sign-in` | |
| `fpro_sign_in` | `/sign-in`, `/sign-in/return`, `/sign-out` | |
| `parts` | `/parts/<id>` | `create`, `<id>/update`, `<id>/duplicate`, `<id>/delete`; `<id>/jobs/create`. Everything else about jobs is done by the part screen's editor through `/api/ops` |
| `settings` | `materials`, `materials/compare`, `materials/<id>/edit`, `machine`, `general`, `tools`, `seasons`, `printers` and `onshape` (mentors only) | create/update/delete for materials and tools, `machine/save`, `general/save`, `seasons/create`, `seasons/<id>/current`, `categories/<id>/rename`, `printers/create`, `printers/<id>/update`, `printers/<id>/delete` |

There is no page for editing a job's operations yet; that is the part screen in
`plans/ux-redo/06-part-screen.md`.

### API Routes (`web/routes/api.py`)

There are no per-feature API routes. One endpoint runs any op:

| Route | Purpose |
|-------|---------|
| `GET /api/ops` | List every op as a tool definition |
| `POST /api/ops/<name>` | Run an op; the JSON body is its input |
| `GET /api/ops/<name>?...` | Same, for read/output ops only (e.g. the G-code download link) |

Page and form routes in `parts.py`, `settings.py` and `main.py` also read and write
through ops (`run_web_op`, `flash_op`), so validation and type coercion happen once, in
the op's input model. See [README-OPS.md](README-OPS.md).

### API Response Helpers (`web/utils/responses.py`)

```python
success_response(data)   # {"status": "ok", "data": ...}
error_response(message, status_code=400, code=None, details=None)
                         # {"status": "error", "message": ..., "code": ..., "details": ...}
```

## Services Layer

Services contain business logic, keeping routes thin. All methods are static (no instance state).
Services return ORM objects; turning them into JSON is the job of the op output models
in `web/ops/`, so services have no `*_dict` serializers.

A service reports a failure by raising `NotFoundError`, `InvalidError` or
`ConflictError` (`web/services/errors.py`); the op funnel turns each into the matching
op error. Simple lookups (`get`) return `None` instead.

### PartService (`web/services/part_service.py`)

| Method | What |
|--------|------|
| `get_all(season_id=None, category_id=None, project_id=None)` | The parts of one project, or of one season (the current one by default), by category then name |
| `get(part_id)` / `require(part_id)` | One part, or `None` / `NotFoundError` |
| `create(data)` | New part with no jobs. `category` is a name (get-or-create); `project_id` is required |
| `update(part_id, data)` | Changes the fields in `data` |
| `move(part_ids, printed_part_ids, project_id=None, category=None)` | Files parts of both kinds elsewhere, all or none. They keep their `modified_at` |
| `duplicate(part_id, new_name=None, project_id=None)` | Deep copy with its jobs; operations and points get new ids |
| `delete(part_id)` | Deletes the part and its jobs |
| `touch(part)` | Raises `version` and `modified_at`. Called by every write to a part or its jobs |

### ProjectService (`web/services/project_service.py`)

`get_all`, `require`, `create`, `update` (name, season) and `delete` (only when empty), and:

| Method | What |
|--------|------|
| `contents()` | How many parts to cut and to print each project has, and when one last changed |
| `suggest(onshape_id)` | Where an Onshape part belongs: the project with other parts of its document, or else with the document's name; and the category named like its folder of tabs |
| `for_restored(project_id, season_id)` | Where a deleted part goes back: its project, or one called "Restored" if that has gone |

### JobService (`web/services/job_service.py`)

| Method | What |
|--------|------|
| `get(job_id)` / `require(job_id)` | One job, or `None` / `NotFoundError` |
| `create(part_id, data)` | Adds a job at the end of the part: empty with a `job_type`, or a copy of a job in the same part (`copy_from_job_id`) |
| `update(job_id, data)` | Changes the fields in `data`; `operations` replaces the whole list |
| `save_part_jobs(part_id, jobs)` | Saves every job of a part (order, fields, operations). Everything is checked before anything is changed |
| `drafts(part_id, jobs=None)` | The part and its jobs as `save_part_jobs(jobs)` would leave them, without saving: for drawing and checking unsaved changes. With no `jobs`, the saved jobs |
| `move(job_id, part_id)` | Moves a job to the end of another part |
| `reorder(part_id, job_ids)` | Sets the run order |
| `delete(job_id)` | Deletes a job and closes the gap in the run order |

Rules it enforces: a drill job takes a drill and a cut job an end mill; an operation's
type must belong in the job's type; `job_type` never changes.

### OperationService (`web/services/operation_service.py`)

Works on the plain dicts stored in `job.operations` (shape: `web/ops/operations.py`,
described in [README-DATA.md](README-DATA.md)).

| Method | What |
|--------|------|
| `normalize(operations, job_type)` | Ready to store: ids for anything without one, cut operations sorted into run order, wrong types refused |
| `copy(operations)` | Deep copy with new ids |
| `to_engine(operations)` | The four lists the G-code engine takes |
| `from_engine(engine)` | The reverse; used by the parts-and-jobs migration |

### SettingsService (`web/services/settings_service.py`)

Materials, tools, cutting parameters, the two settings singletons, and how parts are
filed: seasons (`get_seasons`, `create_season`, `get_current_season`,
`set_current_season`) and categories (`get_categories`, `find_category`,
`get_or_create_category`, `rename_category`). Category names are matched ignoring case.

Singleton pattern for machine/general settings:

```python
class SettingsService:
    @staticmethod
    def get_machine_settings() -> MachineSettings:
        """Get or create singleton machine settings."""
        settings = MachineSettings.query.get(1)
        if not settings:
            settings = MachineSettings(
                id=1,
                name='OMIO CNC',
                max_x=12.0,
                max_y=8.0,
                units='in',
                controller_type='mach3',
                supports_subroutines=True,
                supports_canned_cycles=True,
                gcode_base_path='C:\\Mach3\\GCode'
            )
            db.session.add(settings)
            db.session.commit()
        return settings

    @staticmethod
    def get_general_settings() -> GeneralSettings:
        """Get or create singleton general settings."""
        settings = GeneralSettings.query.get(1)
        if not settings:
            settings = GeneralSettings(
                id=1,
                safety_height=0.5,
                travel_height=0.2,
                spindle_warmup_seconds=3
            )
            db.session.add(settings)
            db.session.commit()
        return settings
```

### OnshapeUsage (`web/services/onshape_usage.py`)

Counts the Onshape calls GPRO makes, by person, and holds everyone but mentors to daily limits.

- **Every call goes through `OnshapeClient.request`** (`web/services/onshape_client.py`), the exporter's
  too. It signs the request, so the secret key is never sent, and writes the call down.
- **An op that can call Onshape** runs its work inside `with spending(ctx, 'upload'):`
  (`web/ops/onshape_usage.py`), so the calls are put down to someone. A new action needs its words
  in `ACTIONS` (`web/routes/settings.py`).
- **A service about to make several calls** asks first with `OnshapeUsage.require(calls)`, so a limit
  never stops anything half-way, and names what it is for with `about(...)`.
- **Days** are the shop's (`web/team_time.py`), not the server's.
- **Onshape can't be asked** how many calls are left (nothing in its published API does), and GPRO
  can't see calls made without it. A mentor types in Onshape's own number now and then.
- **A script run without the app** has no database: its calls go in `calls.log`, beside the saved copy.

### GCodeService (`web/services/gcode_service.py`)

Orchestrates G-code generation, validation, and preview:

```python
class GCodeService:
    @staticmethod
    def get_gcode_params(material: Material, tool_size: float, tool_type: str) -> Optional[Dict]:
        """Get G-code parameters for a material/tool combination."""
        # Returns dict with spindle_speed, feed_rate, plunge_rate, and
        # pecking_depth (drill) or pass_depth (end mills)

    @staticmethod
    def engine_operations(job: Job, operations: Optional[List[Dict]] = None) -> Dict:
        """A job's operations (or unsaved ones) as the four lists the engine takes."""
        # Every method below goes through this; the engine never sees a job

    @staticmethod
    def validate(job: Job, operations: Optional[List[Dict]] = None) -> List[str]:
        """Validate a job and return error messages: the messages of validate_issues()."""

    @staticmethod
    def validate_issues(job: Job, operations: Optional[List[Dict]] = None) -> List[Dict]:
        """What stops a job from being generated, and where each problem is:
        'message', 'operation_id' and 'point_id' (None for the job as a whole)."""
        # Check required fields (the part's material, the job's tool)
        # Check operations exist
        # Validate coordinates within machine bounds
        # Validate line cut compensation (checks if arcs are too small)

    @staticmethod
    def operation_shapes(operation: Dict) -> List[Tuple[Optional[str], object]]:
        """What the engine cuts for one operation, each shape with the id of the
        point it comes from. Used by validation and the preview, so both can say
        which point a shape is."""

    # The preview's lead-ins are not worked out here. _lead_in_planner(job) asks the
    # engine (WebGCodeGenerator.plan_cut) where each cut starts and how the tool
    # leads in, so the drawing is what generate() will do.
    # A cut that comes down on its own profile (a circle's ramp along itself, a
    # plunge) is a 'profile' lead-in: a dot where the profile starts.

    @staticmethod
    def generate_preview_svg(job: Job, operations: Optional[List[Dict]] = None,
                             coords_mode: str = 'off') -> str:
        """
        Generate an SVG preview of a job's toolpaths.

        Args:
            job: The job to preview
            operations: Operations to draw instead of the saved ones (unsaved changes)
            coords_mode: 'off', 'feature' (show feature coords), or 'toolpath' (show compensated coords)

        Returns:
            SVG markup string
        """
        # Handles tube dimensions, tool compensation preview (dashed lines)
        # Shows sequence numbers on each operation

    @staticmethod
    def generate_part_preview(part: Part, jobs: List, coords_mode: str = 'off') -> Dict:
        """One SVG of all of a part's jobs (saved, or drafts from JobService.drafts),
        each in its own colour; a tube as its four sides. Returns the svg, and per
        job its colour and side."""

    @staticmethod
    def validate_part(jobs: List) -> List[Dict]:
        """Errors and warnings for each job, as messages and as 'issues' that
        name the operation and point each is about."""

    @staticmethod
    def output_name(job: Job, numbered: bool = False) -> str:
        """Folder a job's files go in, also in every M98 path: "<part>_<job>",
        or "<n>_<part>_<job>" in a download of the whole part."""

    @staticmethod
    def generate(job: Job, numbered: bool = False) -> GenerationResult:
        """Generate G-code for a job (in-memory, not saved)."""

    @staticmethod
    def generate_and_save(job: Job, numbered: bool = False) -> Dict:
        """Generate G-code and save to filesystem."""
        # Returns dict with directory, main_file, subroutines, folder_name, warnings

    @staticmethod
    def generate_download(job: Job) -> Tuple[bytes, str]:
        """Generate one job's G-code and return ZIP bytes + filename."""
        save_result = GCodeService.generate_and_save(job)
        zip_bytes = package_directories([save_result['directory']])
        return zip_bytes, f"{save_result['folder_name']}.zip"

    @staticmethod
    def generate_part_download(part: Part) -> Tuple[bytes, str]:
        """Every job of a part as one ZIP, a numbered folder per job in run order."""
        # Refused (ValueError) if the part has no jobs or any job fails validation

    @staticmethod
    def get_gcode_preview(job: Job) -> Dict:
        """Generate G-code and return as preview (not saved to filesystem)."""
        # Returns dict with main_gcode, subroutines, folder_name, warnings
```

## Database Migrations

Using Flask-Migrate (Alembic wrapper):

```bash
# Create migration
flask db migrate -m "Add new column"

# Apply migrations
flask db upgrade

# Rollback
flask db downgrade
```

Migrations stored in `migrations/versions/`.

## Deployment

### Local Development
```bash
source .venv/bin/activate
pip install -r requirements.txt
flask db upgrade
python seed_data.py
flask run --debug
```

### Google Cloud Run
```bash
gcloud run deploy gpro --source . --region us-central1 \
  --account admin@fpro.team --project fpro-web
```

The database is a SQLite file that `web/db_backup.py` restores from a Cloud
Storage bucket on startup and saves back after every request that changed data.
Migrations run on startup. See `docs/deploy.md`.

Key files:
- **Procfile**: restore the database, `flask db upgrade`, save, then gunicorn with one worker
- **.python-version**: `3.13`
- **.gcloudignore**: what stays out of the upload

## Key Design Patterns

1. **Application Factory**: Enables testing with different configs, avoids circular imports.

2. **Blueprint Organization**: Routes grouped by domain (main, parts, settings, api).

3. **Service Layer**: Business logic separated from routes for testability.

4. **Static Service Methods**: No instance state, all methods are class methods.

5. **Singleton Settings**: Machine and General settings auto-create if missing.

6. **Consistent API Responses**: All endpoints return `{status, data/message}` JSON.

7. **Ops**: Every action is declared once in `web/ops/` and executed through one
   funnel, `run_op()`. Routes, the JSON API and MCP are callers of it.

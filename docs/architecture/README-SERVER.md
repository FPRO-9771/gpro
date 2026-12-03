# Server Architecture

This document describes the Flask backend architecture of GPRO, covering application structure, routes, services, and API design.

## Overview

GPRO uses Flask with the application factory pattern. The backend handles:

- Session-based authentication (optional)
- Project and settings CRUD operations
- G-code generation orchestration
- RESTful API for AJAX operations

## Technology Stack

- **Flask 3.0+**: Web framework
- **Flask-SQLAlchemy**: ORM
- **Flask-Migrate**: Database migrations (Alembic)
- **Flask-CORS**: Cross-origin support for API
- **Gunicorn**: WSGI server (production)
- **PostgreSQL** (production) / **SQLite** (development)

## File Structure

```
├── app.py              # Application factory
├── config.py           # Configuration management
├── seed_data.py        # Database initialization
├── Procfile            # Heroku process definition
├── runtime.txt         # Python version (3.13.0)
│
└── web/
    ├── __init__.py
    ├── extensions.py   # SQLAlchemy & Migrate instances
    ├── auth.py         # Authentication decorator
    ├── models.py       # SQLAlchemy models
    ├── ops/            # Every action, declared once (see README-OPS.md)
    │   ├── core.py     # op() / run_op() funnel
    │   ├── mcp_allowlist.py  # What AI may do
    │   └── ...         # projects, gcode, library, settings ops
    ├── routes/         # Flask blueprints (thin callers of ops)
    │   ├── main.py     # Home, login, logout
    │   ├── projects.py # Project CRUD pages
    │   ├── settings.py # Settings management
    │   └── api.py      # /api/ops/<name> endpoint
    ├── services/       # Business logic
    │   ├── project_service.py
    │   ├── settings_service.py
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
    CORS(app, resources={r"/api/*": {"origins": "*"}})

    # Register blueprints (inside factory to avoid circular imports)
    # URL prefixes are set here, not in the blueprint definitions
    from web.routes.main import main_bp
    from web.routes.projects import projects_bp
    from web.routes.settings import settings_bp
    from web.routes.api import api_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(projects_bp, url_prefix='/projects')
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
| `APP_PASSWORD` | Optional simple auth | `None` (no auth) |
| `SESSION_TIMEOUT_MINUTES` | Session expiry | `480` (8 hours) |

```python
class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-key-change-in-production')

    # Heroku says postgres://; SQLAlchemy needs postgresql://. The driver is named
    # because SQLAlchemy 2.1+ defaults to psycopg (v3) and we install psycopg2.
    database_url = os.environ.get('DATABASE_URL', 'sqlite:///gcode.db')
    for scheme in ('postgres://', 'postgresql://'):
        if database_url.startswith(scheme):
            database_url = database_url.replace(scheme, 'postgresql+psycopg2://', 1)
    SQLALCHEMY_DATABASE_URI = database_url

    APP_PASSWORD = os.environ.get('APP_PASSWORD')
    SESSION_TIMEOUT_MINUTES = int(os.environ.get('SESSION_TIMEOUT_MINUTES', 480))
```

## Extensions (`web/extensions.py`)

Shared extension instances to avoid circular imports:

```python
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate

db = SQLAlchemy()
migrate = Migrate()
```

## Authentication (`web/auth.py`)

Simple password-based authentication (optional):

```python
def is_authenticated() -> bool:
    """Check if user is authenticated and session not expired."""
    if not current_app.config.get('APP_PASSWORD'):
        return True  # No password configured = open access

    if not session.get('authenticated'):
        return False

    # Check timeout
    last_activity = session.get('last_activity')
    timeout = current_app.config.get('SESSION_TIMEOUT_MINUTES', 480)
    if datetime.utcnow() - last_activity > timedelta(minutes=timeout):
        session.clear()
        return False

    session['last_activity'] = datetime.utcnow()
    return True

def login_required(f):
    """Decorator for protected routes."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not is_authenticated():
            return redirect(url_for('main.login'))
        return f(*args, **kwargs)
    return decorated

def authenticate(password: str) -> bool:
    """Attempt authentication."""
    if password == current_app.config.get('APP_PASSWORD'):
        session['authenticated'] = True
        session['last_activity'] = datetime.utcnow()
        return True
    return False

def logout():
    """Clear session."""
    session.clear()
```

## Routes

### Main Routes (`web/routes/main.py`)

```python
main_bp = Blueprint('main', __name__)

@main_bp.route('/')
@login_required
def index():
    """Projects dashboard."""
    projects = ProjectService.get_all()
    return render_template('index.html', projects=projects)

@main_bp.route('/login', methods=['GET', 'POST'])
def login():
    """Authentication page."""
    if request.method == 'POST':
        if authenticate(request.form.get('password', '')):
            return redirect(url_for('main.index'))
        flash('Invalid password', 'error')
    return render_template('login.html')

@main_bp.route('/logout')
def logout():
    """Clear session and redirect to login."""
    auth.logout()
    return redirect(url_for('main.login'))
```

### Page Routes (`web/routes/projects.py`, `web/routes/settings.py`)

Page routes render templates and handle HTML form posts. They never call services
directly: reads go through `run_web_op`, form posts through `form_data` + `flash_op`
(all from `web/ops/web_adapter.py`).

```python
@projects_bp.route('/<project_id>')
@login_required
def edit(project_id):
    """Project editor page."""
    try:
        project = run_web_op('get_project', {'project_id': project_id})
    except OpNotFound:
        abort(404)
    materials = run_web_op('list_materials').materials
    ...
    return render_template('project/edit.html', project=project,
                           project_json=project.model_dump_json(), ...)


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
| `projects` | `/projects/new`, `/projects/<id>` | `create`, `<id>/delete`, `<id>/duplicate` |
| `settings` | `materials`, `materials/compare`, `materials/<id>/edit`, `machine`, `general`, `tools` | create/update/delete for materials and tools, `machine/save`, `general/save` |

### API Routes (`web/routes/api.py`)

There are no per-feature API routes. One endpoint runs any op:

| Route | Purpose |
|-------|---------|
| `GET /api/ops` | List every op as a tool definition |
| `POST /api/ops/<name>` | Run an op; the JSON body is its input |
| `GET /api/ops/<name>?...` | Same, for read/output ops only (e.g. the G-code download link) |

Page and form routes in `projects.py`, `settings.py` and `main.py` also read and write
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

### ProjectService (`web/services/project_service.py`)

```python
class ProjectService:
    @staticmethod
    def get_all() -> List[Project]:
        """Get all projects ordered by modified_at desc."""
        return Project.query.order_by(Project.modified_at.desc()).all()

    @staticmethod
    def get(project_id: str) -> Optional[Project]:
        return Project.query.get(project_id)

    @staticmethod
    def create(data: dict) -> Project:
        project = Project(
            id=str(uuid.uuid4()),
            name=data['name'],
            project_type=data['project_type'],
            material_id=data.get('material_id'),
            drill_tool_id=data.get('drill_tool_id'),
            end_mill_tool_id=data.get('end_mill_tool_id'),
            operations={'drill_holes': [], 'circular_cuts': [],
                        'hexagonal_cuts': [], 'line_cuts': []},
            created_at=datetime.utcnow(),
            modified_at=datetime.utcnow()
        )
        db.session.add(project)
        db.session.commit()
        return project

    @staticmethod
    def save(project_id: str, data: dict) -> Optional[Project]:
        project = Project.query.get(project_id)
        if not project:
            return None
        if 'operations' in data:
            project.operations = data['operations']
        if 'tube_void_skip' in data:
            project.tube_void_skip = data['tube_void_skip']
        project.modified_at = datetime.utcnow()
        db.session.commit()
        return project

    @staticmethod
    def delete(project_id: str) -> bool:
        project = Project.query.get(project_id)
        if project:
            db.session.delete(project)
            db.session.commit()
            return True
        return False

    @staticmethod
    def duplicate(project_id: str, new_name: str) -> Optional[Project]:
        original = Project.query.get(project_id)
        if not original:
            return None
        new_project = Project(
            id=str(uuid.uuid4()),
            name=new_name,
            project_type=original.project_type,
            material_id=original.material_id,
            drill_tool_id=original.drill_tool_id,
            end_mill_tool_id=original.end_mill_tool_id,
            operations=copy.deepcopy(original.operations),
            tube_void_skip=original.tube_void_skip,
            created_at=datetime.utcnow(),
            modified_at=datetime.utcnow()
        )
        db.session.add(new_project)
        db.session.commit()
        return new_project
```

### SettingsService (`web/services/settings_service.py`)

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
    def validate(project: Project) -> List[str]:
        """Validate project and return error messages."""
        errors = []
        machine = SettingsService.get_machine_settings()

        # Check required fields (material, tool selection)
        # Check operations exist
        # Validate coordinates within machine bounds
        # Validate line cut compensation (checks if arcs are too small)

        return errors

    @staticmethod
    def generate_preview_svg(project: Project, operations: Optional[Dict] = None,
                             coords_mode: str = 'off') -> str:
        """
        Generate an SVG preview of the project toolpaths.

        Args:
            project: The project to preview
            operations: Optional operations dict (for previewing unsaved changes)
            coords_mode: 'off', 'feature' (show feature coords), or 'toolpath' (show compensated coords)

        Returns:
            SVG markup string
        """
        # Handles tube dimensions, tool compensation preview (dashed lines)
        # Shows sequence numbers on each operation

    @staticmethod
    def generate(project: Project) -> GenerationResult:
        """Generate G-code for a project (in-memory, not saved)."""

    @staticmethod
    def generate_and_save(project: Project) -> Dict:
        """Generate G-code and save to filesystem."""
        # Returns dict with directory, main_file, subroutines, project_name, warnings

    @staticmethod
    def generate_download(project: Project) -> Tuple[bytes, str]:
        """Generate G-code and return ZIP bytes + filename."""
        save_result = GCodeService.generate_and_save(project)
        zip_bytes = package_for_download(save_result['directory'])
        return zip_bytes, f"{save_result['project_name']}.zip"

    @staticmethod
    def get_gcode_preview(project: Project) -> Dict:
        """Generate G-code and return as preview (not saved to filesystem)."""
        # Returns dict with main_gcode, subroutines, project_name, warnings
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

### Heroku
```bash
heroku create app-name
heroku addons:create heroku-postgresql:essential-0
heroku config:set SECRET_KEY=your-secret-key
heroku config:set APP_PASSWORD=your-password
git push heroku main
heroku run flask db upgrade
heroku run python seed_data.py
```

Key files:
- **Procfile**: `web: gunicorn app:app`
- **runtime.txt**: `python-3.13.0`

## Key Design Patterns

1. **Application Factory**: Enables testing with different configs, avoids circular imports.

2. **Blueprint Organization**: Routes grouped by domain (main, projects, settings, api).

3. **Service Layer**: Business logic separated from routes for testability.

4. **Static Service Methods**: No instance state, all methods are class methods.

5. **Singleton Settings**: Machine and General settings auto-create if missing.

6. **Consistent API Responses**: All endpoints return `{status, data/message}` JSON.

7. **Ops**: Every action is declared once in `web/ops/` and executed through one
   funnel, `run_op()`. Routes, the JSON API and MCP are callers of it.

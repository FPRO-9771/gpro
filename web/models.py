from datetime import datetime, UTC
import uuid

from web.extensions import db


class Material(db.Model):
    """Material type with G-code standards per tool size."""

    id = db.Column(db.String(50), primary_key=True)
    display_name = db.Column(db.String(100), nullable=False)
    base_material = db.Column(db.String(50), nullable=False)  # 'aluminum', 'polycarbonate'
    form = db.Column(db.String(20), nullable=False)  # 'sheet' or 'tube'

    # For sheets
    thickness = db.Column(db.Float, nullable=True)

    # For tubes
    outer_width = db.Column(db.Float, nullable=True)
    outer_height = db.Column(db.Float, nullable=True)
    wall_thickness = db.Column(db.Float, nullable=True)

    # G-code standards stored as JSON, keyed by tool_type then size (as string)
    # Format: {
    #   "drill": {"0.125": {"spindle_speed": ..., "feed_rate": ..., "plunge_rate": ..., "pecking_depth": ...}},
    #   "end_mill_1flute": {"0.125": {"spindle_speed": ..., "feed_rate": ..., "plunge_rate": ..., "pass_depth": ...}},
    #   "end_mill_2flute": {"0.125": {"spindle_speed": ..., "feed_rate": ..., "plunge_rate": ..., "pass_depth": ...}}
    # }
    # NOTE: Tool sizes are string keys in JSON. When looking up parameters, convert tool size to string:
    #   params = material.gcode_standards.get(tool_type, {}).get(str(tool.size))
    gcode_standards = db.Column(db.JSON, nullable=False, default=dict)


class MachineSettings(db.Model):
    """Machine configuration (singleton - one row)."""

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100))
    max_x = db.Column(db.Float)
    max_y = db.Column(db.Float)
    # What a program is checked against before it is written (see
    # src/utils/program_checks.py). Null is not checked. Until they
    # are measured at the machine these hold placeholders: MACHINE_PLACEHOLDERS
    # in web/services/settings_service.py
    max_z = db.Column(db.Float)            # Z travel, inches
    max_feed = db.Column(db.Float)         # Top speed, inches a minute
    spindle_min_rpm = db.Column(db.Float)  # Slowest the spindle runs
    spindle_max_rpm = db.Column(db.Float)  # Fastest
    # The probe. The puck's height is null until measured: Probe Z is refused till then
    probe_height = db.Column(db.Float)       # inches
    probe_max_travel = db.Column(db.Float)   # how far down to go looking for it, inches
    units = db.Column(db.String(10))  # 'inches' or 'mm'
    controller_type = db.Column(db.String(20))
    supports_subroutines = db.Column(db.Boolean)  # M98 subroutine calls
    supports_canned_cycles = db.Column(db.Boolean)  # G83 peck drilling
    gcode_base_path = db.Column(db.String(500))  # Where G-code directories are stored


class GeneralSettings(db.Model):
    """General G-code settings (singleton - one row)."""

    id = db.Column(db.Integer, primary_key=True)
    safety_height = db.Column(db.Float)
    travel_height = db.Column(db.Float)
    spindle_warmup_seconds = db.Column(db.Integer)

    # Per-cut-type lead-in settings
    # Each is 'none' (plunge), 'ramp' (straight ramp from beside the cut) or
    # 'trace' (down along the line of the cut itself)
    circle_lead_in_type = db.Column(db.String(20))
    hexagon_lead_in_type = db.Column(db.String(20))
    line_lead_in_type = db.Column(db.String(20))

    # Entry angle of a ramp and steepest slope of a trace, in degrees (2-5° recommended)
    ramp_angle = db.Column(db.Float)

    # First pass feed reduction (reduces feed on first pass to reduce tool stress)
    first_pass_feed_factor = db.Column(db.Float)  # 70% of normal feed

    # Stepdown validation (warn if pass_depth exceeds this factor of tool diameter)
    max_stepdown_factor = db.Column(db.Float)  # 50% of tool diameter

    # Corner slowdown (reduce feed at sharp corners)
    corner_slowdown_enabled = db.Column(db.Boolean)
    corner_feed_factor = db.Column(db.Float)  # 50% of normal feed at corners

    # Arc slowdown (reduce feed on arc moves for improved cut quality)
    arc_slowdown_enabled = db.Column(db.Boolean)
    arc_feed_factor = db.Column(db.Float)  # 80% of normal feed on arcs

    # Bounds validation - allow toolpaths to extend past zero (for exterior cuts at origin)
    allow_negative_coordinates = db.Column(db.Boolean)

    # Cut-through buffer - extra Z depth for cut jobs to ensure complete separation
    cut_through_buffer = db.Column(db.Float)

    # How far above the surface of the stock every rapid stays; the tool is fed
    # the rest of the way down. 0 or null: rapids go to the surface itself
    rapid_clearance = db.Column(db.Float)

    # How far below the underside of the stock a program may go before it is
    # refused (room for the cut-through buffer and a drill's tip). Null is not checked
    depth_allowance = db.Column(db.Float)

    # The season new parts go into and the home screen opens on
    current_season_id = db.Column(db.Integer, db.ForeignKey('season.id'), nullable=True)
    current_season = db.relationship('Season')

    # How much of machine control anyone can see: 'off' (nothing), 'status'
    # (the CNC menu item and the read-only page) or 'on' (controls too, in the
    # shop laptop's browser). Null is off. Only a mentor changes it
    machine_control = db.Column(db.String(10))


class Tool(db.Model):
    """Available tools (drill bits and end mills)."""

    id = db.Column(db.Integer, primary_key=True)
    tool_type = db.Column(db.String(20), nullable=False)  # 'drill', 'end_mill_1flute', 'end_mill_2flute'
    size = db.Column(db.Float, nullable=False)  # diameter
    size_unit = db.Column(db.String(5), nullable=False, default='in')  # 'in' or 'mm'
    description = db.Column(db.String(100))
    # Tip compensation for drills - extra depth to account for drill point geometry
    # Typical values: 0.03-0.05" for standard 118° drill points
    tip_compensation = db.Column(db.Float, nullable=True, default=0.0)


class Season(db.Model):
    """A competition season, e.g. "2027". Every part belongs to one.

    The current season is GeneralSettings.current_season_id.
    """

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), nullable=False, unique=True)


class Category(db.Model):
    """A robot subsystem that parts are grouped by, e.g. "Shooter".

    Shared by every season. Names are unique regardless of case.
    """

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)


db.Index('ix_category_name_lower', db.func.lower(Category.name), unique=True)


class Part(db.Model):
    """One piece of stock, and everything that is machined from it.

    A part has ordered jobs. All of them share the part's material and origin.
    """

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = db.Column(db.String(200), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(UTC))
    modified_at = db.Column(db.DateTime, default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC))

    # Goes up by one on every change to the part or any of its jobs, so a
    # caller can tell that what it loaded is stale (see plans/foundation.md).
    version = db.Column(db.Integer, nullable=False, default=1)

    season_id = db.Column(db.Integer, db.ForeignKey('season.id'), nullable=False, index=True)
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'), nullable=False, index=True)
    material_id = db.Column(db.String(50), db.ForeignKey('material.id'), nullable=True)
    season = db.relationship('Season')
    category = db.relationship('Category')
    material = db.relationship('Material')

    # Tubes only: length of the piece being machined. The rest of the stock's
    # size comes from the material.
    working_length = db.Column(db.Float, nullable=True)

    jobs = db.relationship(
        'Job', back_populates='part', order_by='Job.position',
        cascade='all, delete-orphan'
    )

    @property
    def job_count(self) -> int:
        return len(self.jobs)


class Job(db.Model):
    """One setup on a part: one tool, one G-code program.

    A drill job drills holes; a cut job mills circles, hexagons and paths.
    """

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    part_id = db.Column(
        db.String(36), db.ForeignKey('part.id', ondelete='CASCADE'), nullable=False, index=True
    )
    part = db.relationship('Part', back_populates='jobs')
    position = db.Column(db.Integer, nullable=False, default=0)  # Run order in the part, from 0

    name = db.Column(db.String(200), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(UTC))
    modified_at = db.Column(db.DateTime, default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC))

    job_type = db.Column(db.String(20), nullable=False)  # 'drill' or 'cut'; fixed once created

    # A drill for a drill job, an end mill for a cut job
    tool_id = db.Column(db.Integer, db.ForeignKey('tool.id'), nullable=True)
    tool = db.relationship('Tool')

    # Ordered list of operations. Each is a type, its shared settings and a
    # list of points; operations and points both carry a stable id. The shape
    # is defined once, in web/ops/operations.py.
    operations = db.Column(db.JSON, nullable=False, default=list)

    # Tube settings that can differ between jobs, because the tube may be
    # turned over or moved between them
    tube_void_skip = db.Column(db.Boolean, nullable=False, default=False)
    tube_orientation = db.Column(db.String(10), nullable=True)  # 'wide' or 'narrow' - which face is up
    tube_axis = db.Column(db.String(1), nullable=True)  # 'x' or 'y' - tube placement on machine bed


class User(db.Model):
    """Someone who may sign in. Added by a mentor; nobody signs themselves up.

    A user signs in with Google (``email``), with a username and password, or
    either. See web/auth.py.
    """

    __tablename__ = 'users'  # "user" is a reserved word in Postgres

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)

    # Google account address, lower case. Any domain.
    email = db.Column(db.String(255), nullable=True, unique=True)

    # For people without a Google account. Lower case. A mentor sets the
    # password and sets a new one if it is forgotten: the site sends no email.
    username = db.Column(db.String(80), nullable=True, unique=True)
    password_hash = db.Column(db.String(255), nullable=True)

    # Mentors manage the list of users. Nothing else depends on it yet.
    is_mentor = db.Column(db.Boolean, nullable=False, default=False)

    created_at = db.Column(db.DateTime, default=lambda: datetime.now(UTC))

    @property
    def has_password(self) -> bool:
        return bool(self.username and self.password_hash)


class MachineRun(db.Model):
    """One job cut on the machine: a row of cut history.

    Written by the machine agent, at the start of a cut and at its end. The id
    is made by the agent, so either message can arrive twice (or late, after
    the internet came back) and change nothing. Whether the machine is cutting
    now is never read from here: that comes from its status.
    """

    id = db.Column(db.String(36), primary_key=True)

    # The part and job as they were named when cut, so history outlives them
    part_id = db.Column(
        db.String(36), db.ForeignKey('part.id', ondelete='SET NULL'), nullable=True, index=True)
    job_id = db.Column(
        db.String(36), db.ForeignKey('job.id', ondelete='SET NULL'), nullable=True)
    part_name = db.Column(db.String(200), nullable=False)
    job_name = db.Column(db.String(200), nullable=False)
    tool = db.Column(db.String(100), nullable=True)

    agent_id = db.Column(db.String(64), nullable=True)   # which agent cut it
    started_at = db.Column(db.DateTime, nullable=False, index=True)   # UTC
    finished_at = db.Column(db.DateTime, nullable=True)               # UTC
    # The contract's outcome: 'finished', 'stopped' or 'failed'. Null until it ends
    outcome = db.Column(db.String(20), nullable=True)
    # The zero it was cut at. Written with the Cut button (unit 08)
    work_zero_id = db.Column(
        db.String(36), db.ForeignKey('work_zero.id', ondelete='SET NULL'), nullable=True)


class WorkZero(db.Model):
    """One record of where work zero was set on the machine. Never changed.

    Written by the machine agent each time any axis is zeroed
    (``machine/report.py``, ``WorkZero``). Positions are the machine's own, in
    inches. The newest for a part is "the part's zero": what its next job, or a
    fresh start after an E-stop, can be cut from if the stock has not moved.
    """

    id = db.Column(db.String(36), primary_key=True)     # made by the agent
    part_id = db.Column(
        db.String(36), db.ForeignKey('part.id', ondelete='SET NULL'), nullable=True, index=True)
    job_id = db.Column(
        db.String(36), db.ForeignKey('job.id', ondelete='SET NULL'), nullable=True)
    agent_id = db.Column(db.String(64), nullable=False)
    set_at = db.Column(db.DateTime, nullable=False)     # UTC
    # Null: that axis had no zero
    x = db.Column(db.Float, nullable=True)
    y = db.Column(db.Float, nullable=True)
    z = db.Column(db.Float, nullable=True)
    xy_from = db.Column(db.String(200), nullable=True)  # 'by eye', or a place's name
    z_from = db.Column(db.String(200), nullable=True)   # 'by eye' or 'probe'
    z_tool = db.Column(db.String(100), nullable=True)   # Z is only right for this tool


class MachinePlace(db.Model):
    """A named spot on the machine's table, in the machine's own coordinates."""

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    # 'zero': a corner of stock sits here. 'tool_change' and 'check': one of each
    kind = db.Column(db.String(20), nullable=False)
    x = db.Column(db.Float, nullable=False)     # inches
    y = db.Column(db.Float, nullable=False)
    saved_at = db.Column(db.DateTime, nullable=False)            # UTC
    saved_by = db.Column(db.String(100), nullable=True)          # a name, as it was
    agent_id = db.Column(db.String(64), nullable=True)           # measured on its machine

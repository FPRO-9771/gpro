from datetime import datetime, UTC
from typing import Optional
import uuid

from src.constants import TUBE_AXIS_Y
from web.extensions import db
from web.onshape_url import document_url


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
    """Machine configuration (singleton - one row). The defaults are what a
    new installation starts with."""

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), default='OMIO CNC')
    max_x = db.Column(db.Float, default=15.0)
    max_y = db.Column(db.Float, default=15.0)
    units = db.Column(db.String(10), default='inches')  # 'inches' or 'mm'
    controller_type = db.Column(db.String(20), default='mach3')
    supports_subroutines = db.Column(db.Boolean, default=True)  # M98 subroutine calls
    supports_canned_cycles = db.Column(db.Boolean, default=True)  # G83 peck drilling
    gcode_base_path = db.Column(db.String(500), default='C:\\Mach3\\GCode')  # Where G-code directories are stored


class GeneralSettings(db.Model):
    """General G-code settings (singleton - one row). The defaults are what a
    new installation starts with."""

    id = db.Column(db.Integer, primary_key=True)
    safety_height = db.Column(db.Float, default=0.5)
    travel_height = db.Column(db.Float, default=0.2)
    spindle_warmup_seconds = db.Column(db.Integer, default=2)

    # Per-cut-type lead-in settings
    # Each is 'none' (plunge), 'ramp' (straight ramp from beside the cut) or
    # 'trace' (down along the line of the cut itself)
    circle_lead_in_type = db.Column(db.String(20), default='trace')
    hexagon_lead_in_type = db.Column(db.String(20), default='trace')
    line_lead_in_type = db.Column(db.String(20), default='trace')

    # Entry angle of a ramp and steepest slope of a trace, in degrees (2-5° recommended)
    ramp_angle = db.Column(db.Float, default=3.0)

    # First pass feed reduction (reduces feed on first pass to reduce tool stress)
    first_pass_feed_factor = db.Column(db.Float, default=0.7)  # 70% of normal feed

    # Stepdown validation (warn if pass_depth exceeds this factor of tool diameter)
    max_stepdown_factor = db.Column(db.Float, default=0.5)  # 50% of tool diameter

    # Corner slowdown (reduce feed at sharp corners)
    corner_slowdown_enabled = db.Column(db.Boolean, default=True)
    corner_feed_factor = db.Column(db.Float, default=0.5)  # 50% of normal feed at corners

    # Arc slowdown (reduce feed on arc moves for improved cut quality)
    arc_slowdown_enabled = db.Column(db.Boolean, default=True)
    arc_feed_factor = db.Column(db.Float, default=0.8)  # 80% of normal feed on arcs

    # Bounds validation - allow toolpaths to extend past zero (for exterior cuts at origin)
    allow_negative_coordinates = db.Column(db.Boolean, default=False)

    # Cut-through buffer - extra Z depth for cut jobs to ensure complete separation
    cut_through_buffer = db.Column(db.Float, default=0.01)

    # The season new parts go into and the home screen opens on
    current_season_id = db.Column(db.Integer, db.ForeignKey('season.id'), nullable=True)
    current_season = db.relationship('Season')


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
    """A competition season, e.g. "2027". It holds projects, and they hold the parts.

    The current season is GeneralSettings.current_season_id.
    """

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), nullable=False, unique=True)


class Project(db.Model):
    """What a season's parts are filed under: a robot, or things made together, e.g. "Shop".

    Like a document in Onshape. Names are unique in a season, regardless of case.
    """
    # An id is never used again, so a deleted part can't be restored into another project
    __table_args__ = {'sqlite_autoincrement': True}

    id = db.Column(db.Integer, primary_key=True)
    season_id = db.Column(db.Integer, db.ForeignKey('season.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    season = db.relationship('Season')

    description = db.Column(db.Text, nullable=False, default='', server_default='')
    # Since when its parts are counted (web/services/build_list_service.py). Null if they aren't
    counting_since = db.Column(db.DateTime, nullable=True)
    links = db.relationship('ProjectLink', order_by='ProjectLink.position', cascade='all, delete-orphan')


db.Index('ix_project_season_name', Project.season_id, db.func.lower(Project.name), unique=True)


class ProjectLink(db.Model):
    """A page or document a project's page links to, e.g. its build guide."""
    __tablename__ = 'project_link'

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('project.id', ondelete='CASCADE'), nullable=False, index=True)
    position = db.Column(db.Integer, nullable=False, default=0)
    name = db.Column(db.String(100), nullable=False)
    url = db.Column(db.String(2000), nullable=False)
    note = db.Column(db.String(200), nullable=False, default='')


class Category(db.Model):
    """A robot subsystem that parts are grouped by, e.g. "Shooter".

    Shared by every project. Names are unique regardless of case.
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

    project_id = db.Column(db.Integer, db.ForeignKey('project.id'), nullable=False, index=True)
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'), nullable=False, index=True)
    material_id = db.Column(db.String(50), db.ForeignKey('material.id'), nullable=True)
    project = db.relationship('Project')
    category = db.relationship('Category')
    material = db.relationship('Material')

    # Tubes only: length of the piece being machined. The rest of the stock's
    # size comes from the material.
    working_length = db.Column(db.Float, nullable=True)

    # Tubes only: what is decided about a side that has no jobs, by side
    # number as text: {"2": "none", "3": "same"}. 'none' is no cuts; 'same' is
    # the opposite side's cuts, mirrored. A side with jobs has its own cuts and
    # is not in here. See web/services/tube_service.py.
    tube_sides = db.Column(db.JSON, nullable=True)

    # Tubes only: the machine axis the tube lies along, 'x' or 'y'. Operations
    # always have X along the tube; the G-code is turned (src/utils/placement.py).
    tube_axis = db.Column(db.String(1), nullable=False, default=TUBE_AXIS_Y)

    # How many the project needs. Not part of the design: changing it is not a new version
    need = db.Column(db.Integer, nullable=False, default=1, server_default='1')

    jobs = db.relationship(
        'Job', back_populates='part', order_by='Job.position',
        cascade='all, delete-orphan'
    )

    @property
    def season(self) -> Season:
        return self.project.season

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

    # Tubes only: the side of the tube that is up for this job, 1 to 4
    tube_side = db.Column(db.Integer, nullable=True)


class OnshapeLink(db.Model):
    """Which part in Onshape a GPRO part is the same thing as. At most one each.

    Kept out of ``Part`` so that nothing about parts depends on Onshape. Made
    by an upload or an import (web/services/onshape_link_service.py). An upload
    makes the row before its first call to Onshape, so a part can't be uploaded
    twice at once.
    """

    id = db.Column(db.Integer, primary_key=True)
    part_id = db.Column(
        db.String(36), db.ForeignKey('part.id', ondelete='CASCADE'), nullable=False, unique=True
    )
    # Deleting a part forgets its link. What is in Onshape stays there
    part = db.relationship('Part', backref=db.backref(
        'onshape_link', uselist=False, cascade='all, delete-orphan'))

    # Which side the part came from: 'gpro' (it was uploaded) or 'onshape' (imported)
    made_in = db.Column(db.String(10), nullable=False, default='gpro')

    # Empty only for the moment an upload takes to make a new document
    document_id = db.Column(db.String(24), nullable=True)
    workspace_id = db.Column(db.String(24), nullable=True)
    element_id = db.Column(db.String(24), nullable=True)  # The tab

    # These three are empty until an upload has finished. The part's id can
    # change when the part is edited in Onshape; the tab's does not.
    onshape_part_id = db.Column(db.String(50), nullable=True)
    microversion = db.Column(db.String(24), nullable=True)  # Onshape's state then
    part_version = db.Column(db.Integer, nullable=True)     # Part.version then

    # What was sent, to work out later what has changed (onshape_export/changes.py), and the
    # name the part was given. Empty for an import, and for uploads from before 26 December 2026
    sent = db.Column(db.JSON, nullable=True)
    sent_name = db.Column(db.String(200), nullable=True)
    sent_at = db.Column(db.DateTime, nullable=True)

    linked_by = db.Column(db.String(100), nullable=True)    # A name: it outlives the user
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(UTC))

    @property
    def finished(self) -> bool:
        return self.onshape_part_id is not None

    @property
    def url(self) -> Optional[str]:
        """The part's tab in Onshape, or its document if there is no tab yet, if that."""
        if not self.document_id:
            return None
        return document_url(self.document_id, self.workspace_id, self.element_id)

    @property
    def changed_in_gpro(self) -> bool:
        """Whether the GPRO part has been changed since the two were the same."""
        return self.finished and self.part.version != self.part_version


class OnshapeCall(db.Model):
    """One call GPRO made to Onshape: who for, and what for. Written by
    web/services/onshape_usage.py, and never changed or deleted."""
    __tablename__ = 'onshape_call'

    id = db.Column(db.Integer, primary_key=True)
    made_at = db.Column(db.DateTime, nullable=False, index=True, default=lambda: datetime.now(UTC))

    # Who it was for: their id on fpro.team, and their name then
    user_id = db.Column(db.String(64), nullable=True, index=True)
    who = db.Column(db.String(150), nullable=False)

    # What for. Calls made for one press of a button share a 'run'
    run = db.Column(db.String(32), nullable=False, index=True)
    action = db.Column(db.String(30), nullable=False)
    subject = db.Column(db.String(200), nullable=True)   # The part or document it was about

    method = db.Column(db.String(10), nullable=False)
    path = db.Column(db.String(500), nullable=False)
    status = db.Column(db.Integer, nullable=False)
    counted = db.Column(db.Boolean, nullable=False)      # Comes off the yearly allowance


class OnshapeAllowance(db.Model):
    """How many Onshape calls there are, and how many anyone may use. Singleton, id=1."""
    __tablename__ = 'onshape_allowance'

    id = db.Column(db.Integer, primary_key=True)
    yearly_calls = db.Column(db.Integer, nullable=False, default=2500)
    renews_month = db.Column(db.Integer, nullable=False, default=9)
    renews_day = db.Column(db.Integer, nullable=False, default=4)

    # Calls in one day, for everyone but mentors
    daily_per_person = db.Column(db.Integer, nullable=False, default=25)
    daily_team = db.Column(db.Integer, nullable=False, default=75)

    # What Onshape's own page said had been used, and when a mentor typed it in. GPRO's
    # count carries on from there, since it can't see calls made without it
    onshape_said = db.Column(db.Integer, nullable=True)
    onshape_said_at = db.Column(db.DateTime, nullable=True)


class PrintedPart(db.Model):
    """A part to be 3D printed, from Onshape or from a file someone sent.

    Not a ``Part``, which is stock with jobs to cut: this is a model, sliced when someone
    wants to print it. The model is a file, not in here (web/services/print_service.py).
    """
    __tablename__ = 'printed_part'

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = db.Column(db.String(200), nullable=False)
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'), nullable=False, index=True)
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'), nullable=False, index=True)
    project = db.relationship('Project')
    category = db.relationship('Category')

    # Where it is in Onshape: all of these, or none if it came from a file
    document_id = db.Column(db.String(24), nullable=True, index=True)
    workspace_id = db.Column(db.String(24), nullable=True)
    element_id = db.Column(db.String(24), nullable=True)
    onshape_part_id = db.Column(db.String(50), nullable=True)

    file_name = db.Column(db.String(200), nullable=True)    # The file it came from, if it did
    original = db.Column(db.String(40), nullable=True)      # That file's id at fpro.team, if it was kept

    # The model: the hash of its file, which is also the file's name, and the box it fits in
    model = db.Column(db.String(64), nullable=False)
    size_mm = db.Column(db.JSON, nullable=False)            # [x, y, z], as drawn
    model_from = db.Column(db.DateTime, nullable=False)     # When it was got from Onshape, or uploaded
    # The tab's change id, as GPRO last knew it before getting the model. Null if it didn't
    tab_version = db.Column(db.String(40), nullable=True)

    need = db.Column(db.Integer, nullable=False, default=1, server_default='1')     # As on Part

    added_by = db.Column(db.String(100), nullable=True)     # A name: it outlives the user
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(UTC))

    @property
    def season(self) -> Season:
        return self.project.season

    @property
    def url(self) -> Optional[str]:
        """The part's tab in Onshape, if it is there."""
        if not self.document_id:
            return None
        return document_url(self.document_id, self.workspace_id, self.element_id)

    @property
    def onshape_id(self) -> Optional[str]:
        """Its id in the Onshape library, if it is there."""
        if not self.document_id:
            return None
        return f'{self.element_id}.{self.onshape_part_id}'


class Printer(db.Model):
    """One of the team's 3D printers, and what it takes to connect to it on the lab's network."""
    __tablename__ = 'printer'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(30), nullable=False, unique=True)    # Short, as people call it

    # From the printer's own screen. Blank until a mentor fills them in
    ip_address = db.Column(db.String(15), nullable=True)
    access_code = db.Column(db.String(20), nullable=True)           # Its only protection
    serial_number = db.Column(db.String(30), nullable=True)


class PrintHelper(db.Model):
    """A lab computer that can send prints to the 3D printers (web/services/print_helper_service.py)."""
    __tablename__ = 'print_helper'

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    computer = db.Column(db.String(60), nullable=False)     # Its name, as its owner set it
    key_hash = db.Column(db.String(64), nullable=False, unique=True)    # What it signs in with, hashed
    set_up_by = db.Column(db.String(100), nullable=True)
    set_up_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(UTC))
    # To the hour: the exact time is in memory, as this is saved to storage on every change
    last_seen = db.Column(db.DateTime, nullable=True)


class PrintRun(db.Model):
    """One print sent to a 3D printer. Its progress is not here: that stays in memory
    (web/services/print_run_service.py), as this is saved to storage on every change."""
    __tablename__ = 'print_run'

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    # Names are kept as well: a print outlives its part, its printer and who sent it
    printed_part_id = db.Column(db.String(36), db.ForeignKey('printed_part.id', ondelete='SET NULL'),
                                nullable=True, index=True)
    printed_part = db.relationship('PrintedPart')
    part_name = db.Column(db.String(200), nullable=False)
    printer_id = db.Column(db.Integer, db.ForeignKey('printer.id', ondelete='SET NULL'),
                           nullable=True, index=True)
    printer_name = db.Column(db.String(30), nullable=False)
    sent_by = db.Column(db.String(100), nullable=True)

    file = db.Column(db.String(64), nullable=False)     # The print file's name, a hash
    spool = db.Column(db.Integer, nullable=False)       # Which spool, as the printer numbers them
    copies = db.Column(db.Integer, nullable=False, default=1)
    seconds = db.Column(db.Integer, nullable=False)
    grams = db.Column(db.Float, nullable=False)

    # waiting, sending, printing; then done, failed, cancelled, expired or unknown
    state = db.Column(db.String(10), nullable=False, default='waiting', index=True)
    problem = db.Column(db.String(300), nullable=True)  # Why it isn't done, in plain words
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(UTC))
    changed_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(UTC))

    # How many came out well, once someone has said (web/services/build_list_service.py)
    good = db.Column(db.Integer, nullable=True)

    @property
    def ask_good(self) -> bool:
        """Whether someone still has to say how many of it came out well."""
        since = self.printed_part and self.printed_part.project.counting_since
        return bool(since and self.state == 'done' and self.good is None and self.changed_at >= since)

    @property
    def onshape_url(self) -> Optional[str]:
        """The part's tab in Onshape, while the part is still in GPRO."""
        return self.printed_part.url if self.printed_part else None


class BoughtItem(db.Model):
    """Something a project needs that is bought, not made. Filed like a part.

    How many there are, and are on order, is worked out: see BuildChange and StoreOrder.
    """
    __tablename__ = 'bought_item'

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = db.Column(db.String(200), nullable=False)
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'), nullable=False, index=True)
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'), nullable=False, index=True)
    project = db.relationship('Project')
    category = db.relationship('Category')

    need = db.Column(db.Integer, nullable=False, default=1)
    unit = db.Column(db.String(20), nullable=False, default='')     # 'ft', 'pack', or '' for single things
    url = db.Column(db.String(2000), nullable=False, default='')    # Its product page
    store = db.Column(db.String(100), nullable=False, default='')   # Where it is bought, as people call it
    note = db.Column(db.String(500), nullable=False, default='')    # What to know before ordering

    asked_by = db.Column(db.String(150), nullable=True)     # A name, "Claude for Sam" if it was Claude
    lab_checked = db.Column(db.Boolean, nullable=False, default=False)  # Someone looked if we have it
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(UTC))

    @property
    def season(self) -> Season:
        return self.project.season


class StoreOrder(db.Model):
    """An order from a store. Until it is placed it is a cart: what someone has said they will order."""
    __tablename__ = 'store_order'

    id = db.Column(db.Integer, primary_key=True)
    store = db.Column(db.String(100), nullable=False, default='')
    by = db.Column(db.String(150), nullable=True)           # A name: it outlives the user
    started_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(UTC))
    placed_at = db.Column(db.DateTime, nullable=True)       # Null while it is a cart
    number = db.Column(db.String(100), nullable=False, default='')
    lines = db.relationship('OrderLine', back_populates='order', order_by='OrderLine.id',
                            cascade='all, delete-orphan')


class OrderLine(db.Model):
    """One bought item on an order. An item is in one cart at most."""
    __tablename__ = 'order_line'

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('store_order.id', ondelete='CASCADE'),
                         nullable=False, index=True)
    item_id = db.Column(db.String(36), db.ForeignKey('bought_item.id', ondelete='CASCADE'),
                        nullable=False, index=True)
    quantity = db.Column(db.Integer, nullable=True)         # Null while it is in a cart
    order = db.relationship('StoreOrder', back_populates='lines')
    item = db.relationship('BoughtItem')


class BuildChange(db.Model):
    """Something someone did to a line of a project's build list: a part, a print or a bought item.

    How many are in the bin is the sum of ``change``, and is kept nowhere else.
    """
    __tablename__ = 'build_change'

    id = db.Column(db.Integer, primary_key=True)
    # One of these three
    part_id = db.Column(db.String(36), db.ForeignKey('part.id', ondelete='CASCADE'), nullable=True, index=True)
    printed_part_id = db.Column(db.String(36), db.ForeignKey('printed_part.id', ondelete='CASCADE'),
                                nullable=True, index=True)
    item_id = db.Column(db.String(36), db.ForeignKey('bought_item.id', ondelete='CASCADE'),
                        nullable=True, index=True)

    what = db.Column(db.String(300), nullable=False)        # As it reads after the name: 'put 2 in the bin'
    change = db.Column(db.Integer, nullable=False, default=0)   # To how many are in the bin
    by = db.Column(db.String(150), nullable=True)
    at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(UTC))

    # The Part.version or PrintedPart.model they were made from
    made_from = db.Column(db.String(64), nullable=True)
    # The order they came from
    order_line_id = db.Column(db.Integer, db.ForeignKey('order_line.id', ondelete='SET NULL'),
                              nullable=True, index=True)
    ordered = db.Column(db.Integer, nullable=False, default=0)  # To how many that order line is for
    # The print someone said how many were good of
    print_id = db.Column(db.String(36), nullable=True)
    # How it is undone (UNDO in web/services/build_list_service.py). Null if it can't be, or has been
    undo = db.Column(db.String(10), nullable=True)


class DeletedPart(db.Model):
    """A part someone deleted, kept so that it can be put back. Read and written by
    web/services/part_service.py."""
    __tablename__ = 'deleted_part'

    id = db.Column(db.String(36), primary_key=True)     # The part's own, which it gets back
    name = db.Column(db.String(200), nullable=False)
    deleted_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(UTC))
    deleted_by = db.Column(db.String(150), nullable=True)   # A name, "Claude for Sam" if it was Claude
    data = db.Column(db.JSON, nullable=False)   # The part, its jobs, Onshape link and bin: their columns

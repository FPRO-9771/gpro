"""Test configuration and fixtures."""
import io
import json
import time
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import pytest
from flask import Flask
from sqlalchemy.orm import object_session

from app import create_app
from web.extensions import db
from web.models import (
    Category, GeneralSettings, Job, MachineSettings, Material, Part, Project, Season, Tool
)
from tests import factories as f
from web import fpro_documents, fpro_sign_in
from web.auth import User, user_from


class TestConfig:
    """Test configuration."""
    TESTING = True
    SECRET_KEY = 'test-secret-key'
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = False
    FPRO_URL = 'https://fpro.team'
    FPRO_SITE_KEY = 'gpro-key'


@pytest.fixture(autouse=True)
def _own_folder(tmp_path, monkeypatch):
    """Run each test in a folder of its own. G-code is written to a Windows path, which on
    a Mac or Linux is a folder of that name wherever the test is run from."""
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def app():
    """Create and configure a test application instance."""
    app = create_app(TestConfig)

    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


class FakeFpro:
    """fpro.team, as far as GPRO can tell. ``people`` is everyone on its list by
    id; take one out and they are switched off. A person's pass is their id."""

    def __init__(self):
        self.people = {}
        self.down = False

    def urlopen(self, asked, timeout):
        if self.down:
            raise OSError('no answer')
        form = {name: values[0] for name, values in parse_qs(asked.data.decode()).items()}
        path = urlsplit(asked.full_url).path
        shown = form['code' if path == '/sso/person' else 'pass']
        if shown not in self.people:
            raise HTTPError(asked.full_url, 403, 'no', {}, None)
        return io.BytesIO(json.dumps({**self.people[shown], 'pass': shown}).encode())


@pytest.fixture(autouse=True)
def fpro(monkeypatch):
    fake = FakeFpro()
    monkeypatch.setattr(fpro_sign_in, 'urlopen', fake.urlopen)
    return fake


class FakeDocuments:
    """fpro.team's documents, as far as GPRO can tell. ``asked`` is every request: its path, its form
    and the pass it came with. ``answer`` is what comes back, or an error to raise."""

    def __init__(self):
        self.asked = []
        self.answer = {'documents': [], 'large': 10, 'largest': 30}

    def urlopen(self, question, timeout):
        assert question.get_header('Authorization') == 'Bearer gpro-key'
        address = urlsplit(question.full_url)
        said = parse_qs(question.data.decode() if question.data else address.query)
        self.asked.append((address.path.removeprefix('/api/documents'), {k: v[0] for k, v in said.items()},
                           question.get_header('X-fpro-pass')))
        if isinstance(self.answer, Exception):
            raise self.answer
        return io.BytesIO(json.dumps(self.answer).encode())

    def refuse(self, status, words):
        self.answer = HTTPError('https://fpro.team', status, 'no', {}, io.BytesIO(json.dumps({'error': words}).encode()))


@pytest.fixture(autouse=True)
def fpro_docs(monkeypatch):
    fake = FakeDocuments()
    monkeypatch.setattr(fpro_documents, 'urlopen', fake.urlopen)
    return fake


def person(name, kind='student', admin=False, **orgs):
    """Someone as fpro.team describes them: person('Sam', fpro='member')."""
    return {'id': name.lower().replace(' ', '-'), 'name': name, 'kind': kind, 'admin': admin,
            'orgs': {org: {'part': part, 'teams': []} for org, part in orgs.items()}}


def sign_in(client, someone):
    """Make ``client`` signed in as ``someone``: a person, or a user from add_user."""
    if isinstance(someone, User):
        someone = _people[someone.id]
    with client.session_transaction() as session:
        session['fpro_person'] = {'person': someone, 'pass': someone['id'],
                                  'at': time.time(), 'ask_at': time.time() + 3600}


_people = {}        # the person each user was made from


@pytest.fixture
def add_user(fpro):
    """Put someone on fpro.team's list: add_user('Sam'), or add_user('Lead', is_mentor=True).
    Returns the user they are in GPRO."""
    def add(name, is_mentor=False):
        made = person(name, kind='adult' if is_mentor else 'student', fpro='coach' if is_mentor else 'member')
        fpro.people[made['id']] = _people[made['id']] = made
        return user_from(made)
    return add


@pytest.fixture
def mentor(add_user):
    """The mentor that ``client`` is signed in as."""
    return add_user('Test Mentor', is_mentor=True)


@pytest.fixture
def client(app, mentor):
    """A test client signed in as a mentor."""
    client = app.test_client()
    sign_in(client, mentor)
    return client


@pytest.fixture
def anon_client(app):
    """A test client that is not signed in."""
    return app.test_client()


@pytest.fixture
def runner(app):
    """Create a test CLI runner."""
    return app.test_cli_runner()


@pytest.fixture
def db_session(app):
    """Provide a database session for tests."""
    with app.app_context():
        yield db.session


@pytest.fixture
def sample_material(app):
    """Create a sample material for testing."""
    with app.app_context():
        material = Material(
            id='test_aluminum_0125',
            display_name='Test Aluminum 1/8"',
            base_material='aluminum',
            form='sheet',
            thickness=0.125,
            gcode_standards={
                'drill': {
                    '0.125': {'spindle_speed': 1000, 'feed_rate': 2.0, 'plunge_rate': 1.0, 'pecking_depth': 0.05}
                },
                'end_mill_1flute': {
                    '0.125': {'spindle_speed': 12000, 'feed_rate': 12.0, 'plunge_rate': 2.0, 'pass_depth': 0.025}
                }
            }
        )
        db.session.add(material)
        db.session.commit()
        yield material


@pytest.fixture
def sample_tube_material(app):
    """Create a sample tube material for testing."""
    with app.app_context():
        material = Material(
            id='test_tube_2x1',
            display_name='Test Tube 2x1',
            base_material='aluminum',
            form='tube',
            outer_width=2.0,
            outer_height=1.0,
            wall_thickness=0.125,
            gcode_standards={
                'drill': {
                    '0.125': {'spindle_speed': 1000, 'feed_rate': 2.0, 'plunge_rate': 1.0, 'pecking_depth': 0.05}
                }
            }
        )
        db.session.add(material)
        db.session.commit()
        yield material


@pytest.fixture
def sample_tool(app):
    """Create a sample drill tool for testing."""
    with app.app_context():
        tool = Tool(
            tool_type='drill',
            size=0.125,
            size_unit='in',
            description='1/8" test drill'
        )
        db.session.add(tool)
        db.session.commit()
        yield tool


@pytest.fixture
def sample_end_mill(app):
    """Create a sample end mill tool for testing."""
    with app.app_context():
        tool = Tool(
            tool_type='end_mill_1flute',
            size=0.125,
            size_unit='in',
            description='1/8" test end mill'
        )
        db.session.add(tool)
        db.session.commit()
        yield tool


@pytest.fixture
def season(app):
    """Create a season. With no other season it is the current one."""
    with app.app_context():
        season = Season(name='2027')
        db.session.add(season)
        db.session.commit()
        yield season


@pytest.fixture
def project(app, season):
    """Create a project in the season."""
    with app.app_context():
        project = Project(name='Robot', season_id=season.id)
        db.session.add(project)
        db.session.commit()
        yield project


@pytest.fixture
def category(app):
    """Create a category for testing."""
    with app.app_context():
        category = Category(name='Drivetrain')
        db.session.add(category)
        db.session.commit()
        yield category


def _add_part(name, project, category, material, **fields):
    """Add a part with no jobs. ``category`` is a Category, or a name to file it under."""
    if isinstance(category, str):
        named = Category.query.filter_by(name=category).first()
        if not named:
            named = Category(name=category)
            db.session.add(named)
            db.session.commit()
        category = named
    part = Part(
        name=name,
        project_id=project.id,
        category_id=category.id,
        material_id=material.id if material else None,
        **fields
    )
    db.session.add(part)
    db.session.commit()
    return part


def _add_job(part, name, job_type, tool, operations, **fields):
    """Add a job to the end of a part."""
    job = Job(
        name=name,
        job_type=job_type,
        position=len(part.jobs),
        tool_id=tool.id if tool else None,
        operations=f.stored(operations, job_type),
        **fields
    )
    part.jobs.append(job)
    # Each fixture that opens an app context has a session of its own
    object_session(part).commit()
    return job


@pytest.fixture
def add_part(app, project, category):
    """A function that adds a part: add_part(name, material=None, category=None, **fields).

    ``category`` is a category name; it defaults to the ``category`` fixture.
    """
    def add(name, material=None, **fields):
        return _add_part(name, project, fields.pop('category', category), material, **fields)
    return add


@pytest.fixture
def add_job(app):
    """A function that adds a job: add_job(part, name, job_type, tool, operations, **fields)."""
    return _add_job


@pytest.fixture
def sample_part(app, sample_material, project, category):
    """Create a sample part with no jobs."""
    with app.app_context():
        yield _add_part('Test Part', project, category, sample_material)


@pytest.fixture
def sample_job(app, sample_part, sample_tool):
    """Create a sample drill job, with two holes, on the sample part."""
    with app.app_context():
        yield _add_job(
            sample_part, 'Drill', 'drill', sample_tool,
            [f.drill(f.single(1.0, 1.0), f.single(2.0, 2.0))]
        )


@pytest.fixture
def sample_cut_job(app, sample_material, sample_end_mill, project, category):
    """Create a sample cut job, with one circle, on a part of its own."""
    with app.app_context():
        part = _add_part('Test Cut Part', project, category, sample_material)
        yield _add_job(
            part, 'Cut', 'cut', sample_end_mill,
            [f.circle(1.0, f.single(5.0, 5.0))]
        )


@pytest.fixture
def machine_settings(app):
    """Create machine settings for testing."""
    with app.app_context():
        settings = MachineSettings(
            id=1,
            name='Test CNC',
            max_x=15.0,
            max_y=15.0,
            units='inches',
            controller_type='mach3',
            supports_subroutines=True,
            supports_canned_cycles=True,
            gcode_base_path='C:\\Mach3\\GCode'
        )
        db.session.add(settings)
        db.session.commit()
        yield settings


@pytest.fixture
def general_settings(app):
    """Create general settings for testing."""
    with app.app_context():
        settings = GeneralSettings(
            id=1,
            safety_height=0.5,
            travel_height=0.2,
            spindle_warmup_seconds=2
        )
        db.session.add(settings)
        db.session.commit()
        yield settings


@pytest.fixture
def sample_tube_job(app, sample_tube_material, sample_tool, project, category):
    """Create a sample drill job on a part made of tube."""
    with app.app_context():
        part = _add_part('Test Tube Part', project, category, sample_tube_material,
                         working_length=24.0)
        yield _add_job(
            part, 'Drill', 'drill', sample_tool,
            [f.drill(f.single(1.0, 0.5))],
            tube_side=1
        )

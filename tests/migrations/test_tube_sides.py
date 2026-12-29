"""Tests for the migration that gives a tube four sides."""
import sqlalchemy as sa
from flask_migrate import downgrade, upgrade

from tests.migrations.test_parts_and_jobs import old_database, rows  # noqa: F401
from web.extensions import db

AXIS = 'e5b2c8d70f46'
BEFORE, AFTER = 'f3b6d90c2e41', 'a7d1c3e95b20'


def add_tube_jobs():
    """A tube part with a job on each face, and give the sheet part's job a face it never used."""
    with db.engine.begin() as connection:
        connection.execute(sa.text(
            "INSERT INTO material (id, display_name, base_material, form, outer_width, "
            "outer_height, wall_thickness, gcode_standards) VALUES "
            "('tube', 'Tube', 'aluminum', 'tube', 2, 1, 0.125, '{}')"))
        part = connection.execute(sa.text("SELECT season_id, category_id FROM part LIMIT 1")).one()
        connection.execute(sa.text(
            "INSERT INTO part (id, name, version, season_id, category_id, material_id) "
            "VALUES ('tube-part', 'Rail', 1, :season, :category, 'tube')"),
            {'season': part.season_id, 'category': part.category_id})
        for job_id, face in (('wide', 'wide'), ('narrow', 'narrow'), ('unset', None)):
            connection.execute(sa.text(
                "INSERT INTO job (id, part_id, position, name, job_type, operations, "
                "tube_void_skip, tube_orientation, tube_axis) VALUES "
                "(:id, 'tube-part', 0, :id, 'drill', '[]', :skip, :face, 'x')"),
                {'id': job_id, 'face': face, 'skip': True})


def test_wide_is_side_1_and_narrow_is_side_2_and_back(old_database):  # noqa: F811
    upgrade(revision=BEFORE)
    add_tube_jobs()

    upgrade(revision=AFTER)

    jobs = {job['id']: job for job in rows('job')}
    assert {job_id: jobs[job_id]['tube_side'] for job_id in ('wide', 'narrow', 'unset')} == {
        'wide': 1, 'narrow': 2, 'unset': 1}
    assert jobs['project-drill']['tube_side'] is None   # On a sheet
    assert not {'tube_void_skip', 'tube_orientation', 'tube_axis'} & set(jobs['wide'])
    assert 'tube_sides' in rows('part')[0]

    downgrade(revision=BEFORE)

    jobs = {job['id']: job for job in rows('job')}
    assert (jobs['wide']['tube_orientation'], jobs['narrow']['tube_orientation']) == ('wide', 'narrow')
    assert 'tube_side' not in jobs['wide']


def test_every_tube_lies_along_y(old_database):  # noqa: F811
    upgrade(revision=BEFORE)
    add_tube_jobs()

    upgrade(revision=AXIS)

    assert {part['tube_axis'] for part in rows('part')} == {'y'}

    downgrade(revision='d1a4b6183c29')
    assert 'tube_axis' not in rows('part')[0]

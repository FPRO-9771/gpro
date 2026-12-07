"""Tests for PartService and JobService.

Most behaviour is tested through the ops in tests/ops/test_ops.py. These cover
what an op's output doesn't show.
"""
import pytest

from tests import factories as f
from web.models import Job, Part
from web.services.errors import NotFoundError
from web.services.job_service import JobService
from web.services.part_service import PartService
from web.services.settings_service import SettingsService


class TestPartService:

    def test_new_part_starts_at_version_one(self, app, season):
        part = PartService.create({'name': 'Gusset', 'category': 'Intake'})
        assert part.version == 1
        assert part.created_at is not None

    def test_touch_raises_the_version_and_modified_time(self, app, sample_part):
        part = PartService.get(sample_part.id)
        before = part.modified_at

        PartService.touch(part)

        assert part.version == 2
        assert part.modified_at.replace(tzinfo=None) >= before.replace(tzinfo=None)

    def test_update_does_not_create_a_category_when_the_material_is_unknown(self, app, sample_part):
        with pytest.raises(NotFoundError):
            PartService.update(sample_part.id, {'category': 'Climber', 'material_id': 'nope'})

        assert Part.query.get(sample_part.id).category.name == 'Drivetrain'
        assert SettingsService.find_category('Climber') is None

    def test_duplicate_is_a_deep_copy(self, app, sample_job):
        copy = PartService.duplicate(sample_job.part_id)
        JobService.update(copy.jobs[0].id, {
            'operations': f.stored([f.drill(f.single(9, 9))], 'drill')})

        original = Job.query.get(sample_job.id)
        assert [(p['x'], p['y']) for p in original.operations[0]['points']] == [(1.0, 1.0), (2.0, 2.0)]

    def test_duplicate_gives_operations_and_points_new_ids(self, app, sample_job):
        copy = PartService.duplicate(sample_job.part_id)

        original = Job.query.get(sample_job.id).operations[0]
        copied = copy.jobs[0].operations[0]
        assert copied['id'] != original['id']
        assert {p['id'] for p in copied['points']}.isdisjoint(p['id'] for p in original['points'])

    def test_duplicate_copies_tube_settings(self, app, sample_tube_job):
        copy = PartService.duplicate(sample_tube_job.part_id)

        assert copy.working_length == 24.0
        assert copy.jobs[0].tube_void_skip is True
        assert copy.jobs[0].tube_orientation == 'wide'


class TestJobService:

    def test_jobs_come_back_in_run_order(self, app, sample_part, sample_job, add_job, sample_tool):
        second = add_job(sample_part, 'Second', 'drill', sample_tool, [])
        third = add_job(sample_part, 'Third', 'drill', sample_tool, [])

        JobService.reorder(sample_part.id, [third.id, sample_job.id, second.id])

        assert [job.name for job in PartService.get(sample_part.id).jobs] == [
            'Third', 'Drill', 'Second']

    def test_copy_keeps_the_tube_settings_of_its_source(self, app, sample_tube_job):
        copy = JobService.create(sample_tube_job.part_id, {'copy_from_job_id': sample_tube_job.id})

        assert copy.tube_void_skip is True
        assert copy.tube_orientation == 'wide'
        assert copy.position == 1

    def test_moving_a_job_to_its_own_part_changes_nothing(self, app, sample_job):
        JobService.move(sample_job.id, sample_job.part_id)

        part = PartService.get(sample_job.part_id)
        assert part.version == 1
        assert [job.id for job in part.jobs] == [sample_job.id]


class TestSeedData:

    def test_seeded_sample_part_can_be_generated(self, app):
        """The sample part matches the operations schema and generates G-code."""
        from seed_data import seed_all
        from web.ops.operations import OPERATION_LIST
        from web.services.gcode_service import GCodeService
        from web.services.settings_service import SettingsService

        seed_all()
        seed_all()  # Seeding twice adds nothing

        assert [season.name for season in SettingsService.get_seasons()] == ['2027']
        parts = PartService.get_all()
        assert [part.name for part in parts] == ['Sample Bearing Plate']
        assert [job.name for job in parts[0].jobs] == ['Mounting Holes', 'Bore and Profile']
        for job in parts[0].jobs:
            OPERATION_LIST.validate_python(job.operations)
            assert GCodeService.validate(job) == []
            assert GCodeService.generate(job).main_gcode

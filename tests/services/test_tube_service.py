"""Tests for tubes: four sides, each cut by itself (plans/tubes.md)."""
import io
import zipfile

import pytest

from tests import factories as f
from web.extensions import db
from web.models import DeletedPart
from web.services.errors import InvalidError
from web.services.gcode_service import GCodeService
from web.services.job_service import JobService
from web.services.onshape_export_service import OnshapeExportService
from web.services.operation_service import OperationService
from web.services.part_service import PartService
from web.services.settings_service import SettingsService
from web.services.tube_service import TubeService


def answers(part):
    return [side['answer'] for side in TubeService.sides(PartService.get(part.id))]


class TestMirror:

    def test_points_keep_x_and_cross_the_face(self):
        operations = [f.drill(f.single(3.0, 0.25), f.linear(1, 0.5, 'y+', 0.25, 3),
                              f.linear(1, 0.5, 'x+', 0.25, 3), f.grid(2, 0.25, 1, 0.5, 4, 2))]

        single, up, along, grid = OperationService.mirror(operations, 2.0)[0]['points']

        assert (single['x'], single['y']) == (3.0, 1.75)
        assert (up['y'], up['axis']) == (1.5, 'y-')
        assert (along['y'], along['axis']) == (1.5, 'x+')
        # Rows at 0.25 and 0.75 become rows at 1.75 and 1.25: a grid starts from its lowest
        assert (grid['x'], grid['y'], grid['y_spacing'], grid['y_count']) == (2, 1.25, 0.5, 2)

    def test_the_original_is_left_alone_and_ids_are_kept(self):
        operations = f.stored([f.drill(f.single(3.0, 0.25))], 'drill')

        mirrored = OperationService.mirror(operations, 2.0)

        assert operations[0]['points'][0]['y'] == 0.25
        assert mirrored[0]['id'] == operations[0]['id']
        assert mirrored[0]['points'][0]['id'] == operations[0]['points'][0]['id']

    def test_arcs_turn_the_other_way_and_lead_ins_come_from_the_other_side(self):
        operations = [f.line(
            f.straight(1, 0.5), f.arc_r(2, 0.5, 0.5, 'cw'), f.straight(1, 0.5),
            compensation='interior', lead_in={'type': 'ramp', 'approach_angle': 0})]

        mirrored = OperationService.mirror(operations, 2.0)[0]

        assert mirrored['points'][1]['direction'] == 'ccw'
        assert mirrored['lead_in']['approach_angle'] == 180
        assert mirrored['compensation'] == 'interior'  # Inside a closed shape is still inside

    def test_the_tool_stays_on_the_same_side_of_a_straight_cut(self):
        """Left of the way the tool goes becomes right when the line is turned round."""
        operations = [f.line(f.straight(5, 0), f.straight(5, 2), compensation='exterior')]

        assert OperationService.mirror(operations, 2.0)[0]['compensation'] == 'interior'

    def test_twice_is_where_it_started(self):
        operations = f.stored([
            f.circle(0.5, f.single(1, 0.4), f.linear(2, 0.3, 'y+', 0.5, 2)),
            f.line(f.straight(1, 0.5), f.arc_r(2, 0.5, 0.5, 'cw'), f.straight(1, 0.5))], 'cut')

        assert OperationService.mirror(OperationService.mirror(operations, 2.0), 2.0) == operations


class TestSides:

    def test_a_sheet_has_no_sides(self, app, sample_job):
        assert TubeService.sides(sample_job.part) == []
        assert sample_job.tube_side is None

    def test_a_tube_has_four_and_the_wide_ones_are_1_and_3(self, app, sample_tube_job):
        sides = TubeService.sides(sample_tube_job.part)

        assert [(side['side'], side['width'], side['opposite']) for side in sides] == [
            (1, 2.0, 3), (2, 1.0, 4), (3, 2.0, 1), (4, 1.0, 2)]
        assert [side['answer'] for side in sides] == ['cuts', None, None, None]

    def test_a_side_can_have_no_cuts_or_the_same_as_its_opposite(self, app, sample_tube_job):
        part = sample_tube_job.part
        TubeService.set_side(part.id, 2, 'none')
        TubeService.set_side(part.id, 3, 'same')

        assert answers(part) == ['cuts', 'none', 'same', None]

        TubeService.set_side(part.id, 2, None)
        assert answers(part) == ['cuts', None, 'same', None]

    def test_what_is_refused(self, app, sample_tube_job, sample_job):
        part = sample_tube_job.part
        TubeService.set_side(part.id, 2, 'none')

        with pytest.raises(InvalidError, match='has jobs'):
            TubeService.set_side(part.id, 1, 'none')
        with pytest.raises(InvalidError, match='no cuts of its own'):
            TubeService.set_side(part.id, 4, 'same')
        with pytest.raises(InvalidError, match='Only a tube'):
            TubeService.set_side(sample_job.part_id, 1, 'none')

    def test_a_job_put_on_a_side_gives_it_its_own_cuts(self, app, sample_tube_job, sample_tool):
        part = sample_tube_job.part
        TubeService.set_side(part.id, 2, 'none')

        job = JobService.create(part.id, {'job_type': 'drill', 'tool_id': sample_tool.id,
                                          'tube_side': 2})

        assert answers(part) == ['cuts', 'cuts', None, None]
        assert PartService.get(part.id).tube_sides == {}
        # And a job that doesn't say goes on side 1
        assert JobService.create(part.id, {'job_type': 'drill'}).tube_side == 1
        JobService.update(job.id, {'tube_side': 4})
        assert answers(part) == ['cuts', None, None, 'cuts']

    def test_a_job_moved_to_a_sheet_part_has_no_side(self, app, sample_tube_job, sample_part):
        assert JobService.move(sample_tube_job.id, sample_part.id).tube_side is None

    def test_a_copy_of_a_part_keeps_what_was_decided(self, app, sample_tube_job):
        TubeService.set_side(sample_tube_job.part_id, 3, 'same')

        assert answers(PartService.duplicate(sample_tube_job.part_id)) == [
            'cuts', None, 'same', None]


class TestRunning:

    @pytest.fixture
    def tube(self, app, sample_tube_job, add_job, sample_tool, machine_settings, general_settings):
        """Side 1 and side 2 have a job each; side 3 is the same as side 1; side 4 has no cuts."""
        part = sample_tube_job.part
        add_job(part, 'Narrow', 'drill', sample_tool, [f.drill(f.single(2, 0.5))], tube_side=2)
        add_job(part, 'More', 'drill', sample_tool, [f.drill(f.single(3, 1.75))], tube_side=1)
        TubeService.set_side(part.id, 3, 'same')
        TubeService.set_side(part.id, 4, 'none')
        return PartService.get(part.id)

    def test_jobs_run_side_by_side_with_the_mirrored_ones(self, tube):
        run = TubeService.run_jobs(tube)

        assert [(job.run_number, job.tube_side, job.name) for job in run] == [
            (1, 1, 'Drill'), (2, 1, 'More'), (3, 2, 'Narrow'), (4, 3, 'Drill'), (5, 3, 'More')]
        # Side 1 is 2" across: 0.5 from the fence is 1.5 on side 3
        assert [job.operations[0]['points'][0]['y'] for job in run] == [0.5, 1.75, 0.5, 1.5, 0.25]
        assert [getattr(job, 'mirror_of', None) is not None for job in run] == [
            False, False, False, True, True]

    def test_a_download_has_a_folder_for_each_with_its_side(self, tube):
        content, filename = GCodeService.generate_part_download(tube)

        names = zipfile.ZipFile(io.BytesIO(content)).namelist()
        folders = sorted({name.split('/')[0] for name in names})
        assert folders == [
            '1_Test_Tube_Part_Side1_AlongY_Drill', '2_Test_Tube_Part_Side1_AlongY_More',
            '3_Test_Tube_Part_Side2_AlongY_Narrow', '4_Test_Tube_Part_Side3_AlongY_Drill',
            '5_Test_Tube_Part_Side3_AlongY_More']
        mirrored = zipfile.ZipFile(io.BytesIO(content)).read(
            '4_Test_Tube_Part_Side3_AlongY_Drill/main.tap').decode()
        # 1" from the stop and 1.5" from the near edge, which is on the right of a 2" side
        assert 'X0.5000 Y1.0000' in mirrored

    def test_a_hole_has_to_be_on_the_side_it_is_cut_on(self, tube, sample_tool):
        narrow = next(job for job in tube.jobs if job.name == 'Narrow')
        narrow.operations = f.stored([f.drill(f.single(2, 1.5), f.single(30, 0.5))], 'drill')
        db.session.commit()

        errors = GCodeService.validate(narrow)

        assert len(errors) == 2
        assert all('side 2 of the tube' in error for error in errors)

    def test_a_hole_over_a_side_wall_is_warned_about(self, tube):
        narrow = next(job for job in tube.jobs if job.name == 'Narrow')
        narrow.operations = f.stored([f.drill(f.single(2, 0.1), f.single(3, 0.5))], 'drill')
        db.session.commit()

        warnings = GCodeService.get_validation_warnings(narrow)

        assert any('1 of these is over a side wall' in warning for warning in warnings)

    def test_a_side_with_nothing_decided_is_warned_about(self, tube):
        assert GCodeService.part_warnings(tube) == []

        TubeService.set_side(tube.id, 4, None)

        assert GCodeService.part_warnings(PartService.get(tube.id)) == [
            'Side 4: nothing is decided. Add a job to it, or say that it has no cuts or is '
            'the same as side 2']


class TestLyingAlongYOrX:

    def test_a_tube_lies_along_y_unless_it_says(self, app, sample_tube_job, sample_job):
        assert TubeService.axis(sample_tube_job.part) == 'y'
        assert TubeService.axis(sample_job.part) is None

    def test_along_x_is_as_it_is_drawn(self, app, sample_tube_job, machine_settings, general_settings):
        part = PartService.update(sample_tube_job.part_id, {'tube_axis': 'x'})

        result = GCodeService.generate(part.jobs[0])

        assert result.project_name == 'Test_Tube_Part_Side1_AlongX_Drill'
        assert 'X1.0000 Y0.5000' in result.main_gcode
        assert 'X' not in result.main_gcode.split('X1.0000 Y0.5000')[1].replace('X0 Y0', '')

    def test_a_copy_lies_the_same_way(self, app, sample_tube_job):
        PartService.update(sample_tube_job.part_id, {'tube_axis': 'x'})

        assert PartService.duplicate(sample_tube_job.part_id).tube_axis == 'x'

    def test_onshape_is_not_told_which_way_it_lies(self, app, sample_tube_job):
        def sent(part):
            data = OnshapeExportService._as_data(part)['part']
            for operation in (op for job in data['jobs'] for op in job['operations']):
                # New each time it is asked
                operation.pop('id')
                for point in operation['points']:
                    point.pop('id')
            return data
        before = sent(sample_tube_job.part)

        assert sent(PartService.update(sample_tube_job.part_id, {'tube_axis': 'x'})) == before

    def test_a_tube_deleted_before_there_was_an_axis_can_be_restored(self, app, sample_tube_job):
        part_id = sample_tube_job.part_id
        PartService.delete(part_id)
        kept = db.session.get(DeletedPart, part_id)
        kept.data = {**kept.data, 'part': {
            key: value for key, value in kept.data['part'].items() if key != 'tube_axis'}}
        db.session.commit()

        assert PartService.restore(part_id).tube_axis == 'y'

    def test_its_length_is_checked_against_the_axis_it_lies_along(
            self, app, sample_tube_job, machine_settings, general_settings):
        machine = SettingsService.get_machine_settings()
        machine.max_x, machine.max_y = 10, 20
        sample_tube_job.operations = f.stored([f.drill(f.single(15, 0.5))], 'drill')
        db.session.commit()
        part = sample_tube_job.part

        assert GCodeService.validate(sample_tube_job) == []

        part.tube_axis = 'x'
        assert ['the machine reaches 10" along it, in X' in error
                for error in GCodeService.validate(sample_tube_job)] == [True]


class TestCutOff:

    @pytest.fixture
    def tube(self, app, sample_tube_job, sample_end_mill):
        return sample_tube_job.part

    def test_every_side_gets_a_cut_across_it(self, tube, sample_end_mill):
        part = TubeService.cut_off(tube.id, 10.0, 'start', sample_end_mill.id)

        cuts = {job.tube_side: job for job in part.jobs if job.job_type == 'cut'}
        assert sorted(cuts) == [1, 2, 3, 4]
        assert answers(part) == ['cuts'] * 4
        for side, job in cuts.items():
            cut = job.operations[-1]
            assert (job.tool_id, cut['label'], cut['depth']) == (sample_end_mill.id, 'Cut off at 10"', None)
            assert [(point['x'], point['y']) for point in cut['points']] == [
                (10.0, 0), (10.0, 2.0 if side in (1, 3) else 1.0)]

    def test_the_tool_is_on_the_piece_that_is_not_kept(self, tube, sample_end_mill):
        SettingsService.get_machine_settings()
        for keep, tool_at in (('start', 10.0625), ('end', 9.9375)):
            part = TubeService.cut_off(tube.id, 10.0, keep, sample_end_mill.id)
            cut = next(job for job in part.jobs if job.job_type == 'cut' and job.tube_side == 1)
            shape = GCodeService.operation_shapes(cut.operations[-1])[0][1]
            from src.utils.tool_compensation import compensate_line_path
            path = compensate_line_path(shape['points'], sample_end_mill.size, shape['compensation'])
            assert [round(point['x'], 4) for point in path] == [tool_at, tool_at], keep

    def test_a_side_that_is_the_same_gets_its_cut_from_the_other(self, tube, sample_end_mill):
        TubeService.set_side(tube.id, 3, 'same')

        part = TubeService.cut_off(tube.id, 10.0, 'start', sample_end_mill.id)

        assert answers(part) == ['cuts', 'cuts', 'same', 'cuts']
        mirrored = [job for job in TubeService.run_jobs(part) if job.tube_side == 3]
        cut = next(job for job in mirrored if job.job_type == 'cut').operations[-1]
        # Turned round, and the tool still on the far side of the line from the stop
        assert [point['y'] for point in cut['points']] == [2.0, 0.0]
        assert cut['compensation'] == 'interior'

    def test_it_reuses_a_sides_cut_job(self, tube, sample_end_mill):
        TubeService.cut_off(tube.id, 10.0, 'start', sample_end_mill.id)
        part = TubeService.cut_off(tube.id, 20.0, 'end')

        assert len(part.jobs) == 5
        assert all(len(job.operations) == 2 for job in part.jobs if job.job_type == 'cut')

    def test_what_is_refused(self, tube, sample_tool, sample_job):
        with pytest.raises(InvalidError, match='along the length'):
            TubeService.cut_off(tube.id, 30.0, 'start')
        with pytest.raises(InvalidError, match='end mill'):
            TubeService.cut_off(tube.id, 10.0, 'start', sample_tool.id)
        with pytest.raises(InvalidError, match='Only a tube'):
            TubeService.cut_off(sample_job.part_id, 10.0, 'start')

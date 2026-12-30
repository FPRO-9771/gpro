"""Tests for the registered ops, run through the funnel as the web UI would."""
import re

import pytest

from tests import factories as f
from web.models import Job, Material, Part, Tool, User
from web.ops import (
    SOURCE_WEB, FileOutput, OpConflict, OpContext, OpDenied, OpError, OpInvalid, OpNotFound, run_op,
)
from web.services.settings_service import SettingsService
from web.services.user_service import UserService

WEB = OpContext(source=SOURCE_WEB)

def run(name, data=None):
    return run_op(name, data, WEB)


class TestSeasonAndCategoryOps:

    def test_list_seasons_marks_the_current_one(self, app, season):
        result = run('list_seasons')
        assert [s.name for s in result.seasons] == ['2027']
        assert result.current_season_id == season.id

    def test_create_season_does_not_change_the_current_one(self, app, season):
        created = run('create_season', {'name': '2028'})
        assert created.name == '2028'
        assert run('list_seasons').current_season_id == season.id

    def test_create_season_rejects_a_name_in_use(self, app, season):
        with pytest.raises(OpConflict, match='already exists'):
            run('create_season', {'name': '2027'})

    def test_set_current_season(self, app, season):
        other = run('create_season', {'name': '2028'})
        run('set_current_season', {'season_id': other.id})
        assert run('list_seasons').current_season_id == other.id

    def test_set_current_season_not_found(self, app):
        with pytest.raises(OpNotFound, match='Season'):
            run('set_current_season', {'season_id': 999})

    def test_list_categories(self, app, category):
        assert [c.name for c in run('list_categories').categories] == ['Drivetrain']

    def test_rename_category(self, app, category):
        assert run('rename_category', {'category_id': category.id, 'name': 'Drive'}).name == 'Drive'

    def test_rename_category_rejects_a_name_in_use(self, app, category, sample_part):
        other = run('update_part', {'part_id': sample_part.id, 'category': 'Shooter'}).category
        with pytest.raises(OpConflict, match='already exists'):
            run('rename_category', {'category_id': other.id, 'name': 'DRIVETRAIN'})


class TestPartOps:

    def test_list_parts_defaults_to_the_current_season(self, app, sample_part):
        other = run('create_season', {'name': '2028'})
        robot = run('create_project', {'name': 'Robot', 'season_id': other.id})
        run('create_part', {'name': 'Next Year', 'category': 'Shooter', 'project_id': robot.id})

        assert [p.name for p in run('list_parts').parts] == ['Test Part']
        assert [p.name for p in run('list_parts', {'season_id': other.id}).parts] == ['Next Year']

    def test_list_parts_is_ordered_by_category_then_name(self, app, sample_part, project):
        run('create_part', {'project_id': project.id, 'name': 'Hood', 'category': 'Shooter'})
        run('create_part', {'project_id': project.id, 'name': 'bumper mount', 'category': 'drivetrain'})

        parts = run('list_parts').parts
        assert [(p.category.name, p.name) for p in parts] == [
            ('Drivetrain', 'bumper mount'), ('Drivetrain', 'Test Part'), ('Shooter', 'Hood')]

    def test_list_parts_by_category(self, app, sample_part, category, project):
        run('create_part', {'project_id': project.id, 'name': 'Hood', 'category': 'Shooter'})
        parts = run('list_parts', {'category_id': category.id}).parts
        assert [p.name for p in parts] == ['Test Part']

    def test_list_parts_with_no_season(self, app):
        assert run('list_parts').parts == []

    def test_list_parts_counts_jobs(self, app, sample_job):
        assert run('list_parts').parts[0].job_count == 1

    def test_get_part_includes_its_jobs(self, app, sample_job):
        part = run('get_part', {'part_id': sample_job.part_id})
        assert part.name == 'Test Part'
        assert part.season.name == '2027'
        assert part.category.name == 'Drivetrain'
        assert part.version == 1
        assert [job.name for job in part.jobs] == ['Drill']
        assert len(part.jobs[0].operations[0].points) == 2

    def test_get_part_serializes_to_json(self, app, sample_tube_job):
        data = run('get_part', {'part_id': sample_tube_job.part_id}).model_dump(mode='json')
        assert data['working_length'] == 24.0
        assert data['jobs'][0]['tube_side'] == 1
        assert [(side['side'], side['width'], side['answer']) for side in data['tube_sides']] == [
            (1, 2.0, 'cuts'), (2, 1.0, None), (3, 2.0, None), (4, 1.0, None)]
        assert data['jobs'][0]['operations'][0]['type'] == 'drill'
        assert isinstance(data['modified_at'], str)

    def test_get_part_not_found(self, app):
        with pytest.raises(OpNotFound):
            run('get_part', {'part_id': 'nonexistent'})

    def test_create_part(self, app, season, sample_material, project):
        part = run('create_part', {
            'project_id': project.id, 'name': 'Gusset', 'category': 'Intake', 'material_id': sample_material.id
        })
        saved = Part.query.get(part.id)
        assert saved.material_id == sample_material.id
        assert saved.season.id == season.id and saved.project.id == project.id
        assert saved.category.name == 'Intake'
        assert part.jobs == []

    def test_create_part_reuses_a_category_ignoring_case(self, app, season, category, project):
        part = run('create_part', {'project_id': project.id, 'name': 'Gusset', 'category': 'DRIVETRAIN'})
        assert part.category.id == category.id

    def test_create_part_needs_a_project(self, app, season):
        with pytest.raises(OpInvalid, match='project_id'):
            run('create_part', {'name': 'Gusset', 'category': 'Intake'})

    def test_create_part_rejects_unknown_material(self, app, season, project):
        with pytest.raises(OpNotFound, match='Material'):
            run('create_part', {'project_id': project.id, 'name': 'Gusset', 'category': 'Intake', 'material_id': 'unobtainium'})

    def test_create_part_rejects_unknown_project(self, app, season):
        with pytest.raises(OpNotFound, match='Project'):
            run('create_part', {'name': 'Gusset', 'category': 'Intake', 'project_id': 999})

    def test_update_part_changes_only_sent_fields(self, app, sample_part):
        updated = run('update_part', {'part_id': sample_part.id, 'name': 'Renamed'})
        assert updated.name == 'Renamed'
        assert updated.material_id == 'test_aluminum_0125'
        assert updated.category.name == 'Drivetrain'

    def test_update_part_raises_the_version(self, app, sample_part):
        assert run('update_part', {'part_id': sample_part.id, 'name': 'Renamed'}).version == 2

    def test_update_part_moves_it_to_a_new_category(self, app, sample_part):
        updated = run('update_part', {'part_id': sample_part.id, 'category': 'Climber'})
        assert updated.category.name == 'Climber'
        assert [c.name for c in run('list_categories').categories] == ['Climber', 'Drivetrain']

    def test_update_part_null_clears_material(self, app, sample_part):
        updated = run('update_part', {'part_id': sample_part.id, 'material_id': None})
        assert updated.material_id is None

    def test_update_part_rejects_server_owned_fields(self, app, sample_part):
        with pytest.raises(OpInvalid, match='version'):
            run('update_part', {'part_id': sample_part.id, 'version': 7})

    def test_update_part_not_found(self, app):
        with pytest.raises(OpNotFound):
            run('update_part', {'part_id': 'nonexistent', 'name': 'X'})

    def test_duplicate_part_copies_its_jobs(self, app, sample_job):
        copy = run('duplicate_part', {'part_id': sample_job.part_id})
        assert copy.id != sample_job.part_id
        assert copy.name == 'Test Part (Copy)'
        assert copy.version == 1
        assert [job.name for job in copy.jobs] == ['Drill']
        assert copy.jobs[0].id != sample_job.id
        assert len(copy.jobs[0].operations[0].points) == 2

    def test_duplicate_part_into_another_project(self, app, sample_part):
        other = run('create_season', {'name': '2028'})
        robot = run('create_project', {'name': 'Robot', 'season_id': other.id})
        copy = run('duplicate_part', {
            'part_id': sample_part.id, 'name': 'Test Part', 'project_id': robot.id})
        assert copy.season.name == '2028'
        assert copy.name == 'Test Part'

    def test_delete_part_deletes_its_jobs(self, app, sample_job):
        part_id, job_id = sample_job.part_id, sample_job.id
        assert run('delete_part', {'part_id': part_id}).deleted is True
        assert Part.query.get(part_id) is None
        assert Job.query.get(job_id) is None

    def test_delete_part_not_found(self, app):
        with pytest.raises(OpNotFound):
            run('delete_part', {'part_id': 'nonexistent'})


class TestJobOps:

    def test_get_job(self, app, sample_job):
        job = run('get_job', {'job_id': sample_job.id})
        assert job.name == 'Drill'
        assert job.job_type == 'drill'
        assert job.position == 0
        assert [(p.x, p.y) for p in job.operations[0].points] == [(1.0, 1.0), (2.0, 2.0)]

    def test_get_job_not_found(self, app):
        with pytest.raises(OpNotFound):
            run('get_job', {'job_id': 'nonexistent'})

    def test_create_job_goes_last(self, app, sample_job, sample_end_mill):
        job = run('create_job', {
            'part_id': sample_job.part_id, 'job_type': 'cut', 'tool_id': sample_end_mill.id})
        assert job.name == 'Cut'
        assert job.position == 1
        assert job.operations == []
        assert run('get_part', {'part_id': sample_job.part_id}).version == 2

    def test_create_job_by_copying(self, app, sample_job):
        copy = run('create_job', {
            'part_id': sample_job.part_id, 'copy_from_job_id': sample_job.id})
        assert copy.name == 'Drill (Copy)'
        assert copy.tool_id == sample_job.tool_id
        assert [(p.x, p.y) for p in copy.operations[0].points] == [(1.0, 1.0), (2.0, 2.0)]
        assert copy.operations[0].id != sample_job.operations[0]['id']

    def test_create_job_cannot_copy_from_another_part(self, app, sample_job, sample_cut_job):
        with pytest.raises(OpInvalid, match='same part'):
            run('create_job', {
                'part_id': sample_job.part_id, 'copy_from_job_id': sample_cut_job.id})

    def test_create_job_needs_a_type_or_a_job_to_copy(self, app, sample_part):
        with pytest.raises(OpInvalid, match='job_type'):
            run('create_job', {'part_id': sample_part.id})

    def test_create_job_rejects_unknown_type(self, app, sample_part):
        with pytest.raises(OpInvalid, match='job_type'):
            run('create_job', {'part_id': sample_part.id, 'job_type': 'laser'})

    def test_create_job_rejects_the_wrong_kind_of_tool(self, app, sample_part, sample_end_mill):
        with pytest.raises(OpInvalid, match='needs a drill'):
            run('create_job', {
                'part_id': sample_part.id, 'job_type': 'drill', 'tool_id': sample_end_mill.id})

    def test_create_job_part_not_found(self, app):
        with pytest.raises(OpNotFound, match='Part'):
            run('create_job', {'part_id': 'nonexistent', 'job_type': 'drill'})

    def test_update_job_changes_only_sent_fields(self, app, sample_job):
        updated = run('update_job', {'job_id': sample_job.id, 'name': 'Mounting holes'})
        assert updated.name == 'Mounting holes'
        assert updated.tool_id == sample_job.tool_id
        assert len(updated.operations[0].points) == 2

    def test_update_job_replaces_operations_and_gives_them_ids(self, app, sample_job):
        updated = run('update_job', {
            'job_id': sample_job.id,
            'operations': [f.drill(f.single(3.0, 3.0), f.grid(0, 0, 1, 1, 2, 2), label='Holes')],
        })
        operation = updated.operations[0]
        assert operation.label == 'Holes'
        assert operation.id.startswith('op_')
        assert [p.type for p in operation.points] == ['single', 'grid']
        assert all(p.id.startswith('pt_') for p in operation.points)
        assert Job.query.get(sample_job.id).operations == [operation.model_dump()]

    def test_update_job_keeps_ids_that_are_sent(self, app, sample_job):
        sent = run('get_job', {'job_id': sample_job.id}).model_dump()['operations']
        sent[0]['points'].append(f.single(4.0, 4.0))
        updated = run('update_job', {'job_id': sample_job.id, 'operations': sent})
        assert updated.operations[0].id == sent[0]['id']
        assert [p.id for p in updated.operations[0].points][:2] == [
            p['id'] for p in sent[0]['points'][:2]]

    def test_update_job_sorts_cut_operations_into_run_order(self, app, sample_cut_job):
        updated = run('update_job', {
            'job_id': sample_cut_job.id,
            'operations': [
                f.line(f.straight(0, 0), f.straight(1, 0), label='a'),
                f.hexagon(0.5, f.single(1, 1), label='b'),
                f.circle(1.0, f.single(2, 2), label='c'),
                f.line(f.straight(0, 1), f.arc(1, 1, 0.5, 1, 'cw'), label='d'),
                f.circle(0.5, f.single(3, 3), label='e'),
            ],
        })
        assert [(o.type, o.label) for o in updated.operations] == [
            ('circle', 'c'), ('circle', 'e'), ('hexagon', 'b'), ('line', 'a'), ('line', 'd')]

    def test_update_job_rejects_an_operation_of_the_wrong_kind(self, app, sample_job):
        with pytest.raises(OpInvalid, match="drill job can't hold a circle"):
            run('update_job', {
                'job_id': sample_job.id, 'operations': [f.circle(1.0, f.single(2, 2))]})

    @pytest.mark.parametrize('operation, field', [
        (f.drill(f.straight(1, 1)), 'operations.0.drill.points.0'),
        (f.circle(1.0, f.grid(0, 0, 1, 1, 2, 2)), 'operations.0.circle.points.0'),
        (f.circle(-1.0, f.single(1, 1)), 'operations.0.circle.diameter'),
        (f.line(f.straight(0, 0), lead_in={'type': 'helical'}), 'operations.0.line.lead_in.type'),
        (f.drill(f.linear(0, 0, 'x', 1, 2)), 'operations.0.drill.points.0.linear.axis'),
        (f.drill(f.single(1, 1), depth=3), 'operations.0.drill.depth'),
        (f.circle(1.0, f.single(1, 1), depth=0), 'operations.0.circle.depth'),
        ({'type': 'slot', 'points': []}, 'operations.0'),
    ])
    def test_update_job_rejects_operations_off_the_schema(self, app, sample_cut_job, operation, field):
        with pytest.raises(OpInvalid) as error:
            run('update_job', {'job_id': sample_cut_job.id, 'operations': [operation]})
        assert error.value.details[0]['field'] == field

    def test_update_job_cannot_change_its_type(self, app, sample_job):
        with pytest.raises(OpInvalid, match='job_type'):
            run('update_job', {'job_id': sample_job.id, 'job_type': 'cut'})

    def test_update_job_rejects_the_wrong_kind_of_tool(self, app, sample_cut_job, sample_tool):
        with pytest.raises(OpInvalid, match='needs an end mill'):
            run('update_job', {'job_id': sample_cut_job.id, 'tool_id': sample_tool.id})

    def test_update_job_null_clears_the_tool(self, app, sample_job):
        assert run('update_job', {'job_id': sample_job.id, 'tool_id': None}).tool_id is None

    def test_update_job_raises_the_part_version(self, app, sample_job):
        run('update_job', {'job_id': sample_job.id, 'name': 'Renamed'})
        assert run('get_part', {'part_id': sample_job.part_id}).version == 2

    def test_update_job_not_found(self, app):
        with pytest.raises(OpNotFound):
            run('update_job', {'job_id': 'nonexistent', 'name': 'X'})

    def test_save_part_jobs_saves_order_settings_and_operations(
            self, app, sample_job, sample_part, add_job, sample_end_mill):
        cut = add_job(sample_part, 'Cut', 'cut', sample_end_mill, [])

        result = run('save_part_jobs', {
            'part_id': sample_part.id,
            'jobs': [
                {'job_id': cut.id, 'name': 'Profile',
                 'operations': [f.circle(1.0, f.single(5, 5))]},
                {'job_id': sample_job.id, 'operations': [f.drill(f.single(9, 9))]},
            ],
        })

        assert result.version == 2
        assert [(job.name, job.position) for job in result.jobs] == [('Profile', 0), ('Drill', 1)]
        assert result.jobs[0].operations[0].diameter == 1.0
        assert result.jobs[1].tool_id == sample_job.tool_id
        assert [(p.x, p.y) for p in result.jobs[1].operations[0].points] == [(9.0, 9.0)]

    def test_save_part_jobs_is_all_or_nothing(
            self, app, sample_job, sample_part, add_job, sample_end_mill):
        cut = add_job(sample_part, 'Cut', 'cut', sample_end_mill, [])

        with pytest.raises(OpInvalid, match="cut job can't hold a drill"):
            run('save_part_jobs', {
                'part_id': sample_part.id,
                'jobs': [
                    {'job_id': sample_job.id, 'name': 'Changed', 'operations': []},
                    {'job_id': cut.id, 'operations': [f.drill(f.single(1, 1))]},
                ],
            })

        part = run('get_part', {'part_id': sample_part.id})
        assert part.version == 1
        assert part.jobs[0].name == 'Drill'
        assert len(part.jobs[0].operations) == 1

    @pytest.mark.parametrize('job_ids', [[], ['SAMPLE', 'SAMPLE'], ['SAMPLE', 'nonexistent']])
    def test_save_part_jobs_must_name_every_job_once(self, app, sample_job, job_ids):
        jobs = [{'job_id': sample_job.id if job_id == 'SAMPLE' else job_id, 'operations': []}
                for job_id in job_ids]
        with pytest.raises(OpInvalid, match="don't match"):
            run('save_part_jobs', {'part_id': sample_job.part_id, 'jobs': jobs})

    def test_save_part_jobs_needs_operations_for_each_job(self, app, sample_job):
        with pytest.raises(OpInvalid, match='operations'):
            run('save_part_jobs', {
                'part_id': sample_job.part_id, 'jobs': [{'job_id': sample_job.id}]})

    def test_move_job_goes_last_in_the_other_part(self, app, sample_job, sample_cut_job):
        moved = run('move_job', {'job_id': sample_job.id, 'part_id': sample_cut_job.part_id})

        assert moved.part_id == sample_cut_job.part_id
        assert moved.position == 1
        target = run('get_part', {'part_id': sample_cut_job.part_id})
        assert [job.name for job in target.jobs] == ['Cut', 'Drill']
        assert target.version == 2
        source = run('get_part', {'part_id': sample_job.part_id})
        assert source.jobs == []
        assert source.version == 2

    def test_move_job_closes_the_gap_it_leaves(self, app, sample_job, sample_part, add_job,
                                               sample_tool, sample_cut_job):
        second = add_job(sample_part, 'Second', 'drill', sample_tool, [])
        run('move_job', {'job_id': sample_job.id, 'part_id': sample_cut_job.part_id})
        assert run('get_job', {'job_id': second.id}).position == 0

    def test_move_job_part_not_found(self, app, sample_job):
        with pytest.raises(OpNotFound, match='Part'):
            run('move_job', {'job_id': sample_job.id, 'part_id': 'nonexistent'})

    def test_reorder_jobs(self, app, sample_job, sample_part, add_job, sample_tool):
        second = add_job(sample_part, 'Second', 'drill', sample_tool, [])

        result = run('reorder_jobs', {
            'part_id': sample_part.id, 'job_ids': [second.id, sample_job.id]})

        assert [(job.name, job.position) for job in result.jobs] == [('Second', 0), ('Drill', 1)]
        assert result.version == 2

    def test_reorder_jobs_must_name_every_job_once(self, app, sample_job):
        with pytest.raises(OpInvalid, match='exactly once'):
            run('reorder_jobs', {'part_id': sample_job.part_id, 'job_ids': []})

    def test_delete_job_closes_the_gap_it_leaves(self, app, sample_job, sample_part, add_job,
                                                 sample_tool):
        second = add_job(sample_part, 'Second', 'drill', sample_tool, [])
        job_id = sample_job.id

        assert run('delete_job', {'job_id': job_id}).deleted is True

        assert Job.query.get(job_id) is None
        part = run('get_part', {'part_id': sample_part.id})
        assert [(job.id, job.position) for job in part.jobs] == [(second.id, 0)]
        assert part.version == 2

    def test_delete_job_not_found(self, app):
        with pytest.raises(OpNotFound):
            run('delete_job', {'job_id': 'nonexistent'})


class TestGCodeOps:

    def test_preview_job(self, app, sample_job, machine_settings):
        svg = run('preview_job', {'job_id': sample_job.id}).svg
        assert svg.startswith('<svg')

    def test_preview_job_with_unsaved_operations(self, app, sample_job, machine_settings):
        saved = run('preview_job', {'job_id': sample_job.id}).svg
        unsaved = run('preview_job', {
            'job_id': sample_job.id,
            'operations': [f.drill(f.single(7.0, 7.0))],
            'coords_mode': 'feature',
        }).svg
        assert unsaved.startswith('<svg')
        assert unsaved != saved

    def test_preview_job_rejects_unknown_coords_mode(self, app, sample_job):
        with pytest.raises(OpInvalid, match='coords_mode'):
            run('preview_job', {'job_id': sample_job.id, 'coords_mode': 'all'})

    def test_validate_valid_job(self, app, sample_job, machine_settings):
        result = run('validate_job', {'job_id': sample_job.id})
        assert result.valid is True
        assert result.errors == []

    def test_validate_invalid_job(self, app, season, machine_settings, project):
        part = run('create_part', {'project_id': project.id, 'name': 'Invalid', 'category': 'Intake'})
        job = run('create_job', {'part_id': part.id, 'job_type': 'drill'})
        result = run('validate_job', {'job_id': job.id})
        assert result.valid is False
        assert 'No material selected' in result.errors

    def test_validate_job_with_unsaved_operations(self, app, sample_job, machine_settings):
        result = run('validate_job', {
            'job_id': sample_job.id, 'operations': [f.drill(f.single(99.0, 1.0))]})
        assert result.valid is False
        assert any('exceeds machine bounds' in error for error in result.errors)
        assert run('validate_job', {'job_id': sample_job.id}).valid is True

    def test_preview_part_draws_every_job_with_its_ids(
            self, app, sample_job, sample_part, add_job, sample_end_mill, machine_settings):
        cut = add_job(sample_part, 'Cut', 'cut', sample_end_mill, [
            f.circle(1.0, f.linear(5, 5, 'x+', 2, 3)),
            f.line(f.straight(1, 1), f.straight(3, 1)),
        ])

        preview = run('preview_part', {'part_id': sample_part.id})

        assert [(job.job_id, job.side) for job in preview.jobs] == [
            (sample_job.id, None), (cut.id, None)]
        assert preview.jobs[0].color != preview.jobs[1].color
        for job in (sample_job, cut):
            assert f'data-job="{job.id}"' in preview.svg
            for operation in job.operations:
                assert f'data-op="{operation["id"]}"' in preview.svg
        # A row of three circles is three shapes with the row's id
        row = cut.operations[0]['points'][0]['id']
        assert preview.svg.count(f'data-point="{row}"') == 3
        # Each vertex of a path can be picked out
        for point in cut.operations[1]['points']:
            assert preview.svg.count(f'data-point="{point["id"]}"') == 1

    def test_arc_is_saved_and_read_by_radius(self, app, sample_part, add_job, sample_end_mill):
        """An arc sent or stored by its centre comes back by its radius."""
        job = add_job(sample_part, 'Cut', 'cut', sample_end_mill, [])
        run('update_job', {'job_id': job.id, 'operations': [
            f.line(f.straight(0, 0), f.arc(1, 1, 1, 0), f.arc_r(3, 1, 1, 'cw'))]})

        by_centre, by_radius = run('get_job', {'job_id': job.id}).operations[0].points[1:]

        assert (by_centre.radius, by_centre.direction, by_centre.long_way) == (1, 'cw', False)
        assert by_centre.center_x is None
        assert (by_radius.radius, by_radius.direction) == (1, 'cw')

    @pytest.mark.parametrize('point, problem', [
        ({'radius': 1}, 'needs a direction'),
        ({'radius': 1, 'direction': 'cw', 'center_x': 1, 'center_y': 0}, 'not both'),
        ({'direction': 'cw'}, 'needs a radius'),
        ({'center_x': 1}, 'needs a radius'),
    ])
    def test_arc_needs_a_radius_or_a_centre(self, app, sample_part, add_job, sample_end_mill, point, problem):
        job = add_job(sample_part, 'Cut', 'cut', sample_end_mill, [])

        with pytest.raises(OpInvalid, match=problem):
            run('update_job', {'job_id': job.id, 'operations': [
                f.line(f.straight(0, 0), {'type': 'arc', 'x': 1, 'y': 1, **point})]})

    def test_preview_part_draws_rounded_corners(
            self, app, sample_part, add_job, sample_end_mill, machine_settings):
        """A rounded corner is drawn as an arc, and both its ends point at its row."""
        cut = add_job(sample_part, 'Cut', 'cut', sample_end_mill, [
            f.line(f.straight(1, 1), f.straight(5, 1, corner_radius=0.5), f.straight(5, 4, corner_radius=0.5),
                   f.straight(1, 4, corner_radius=0.5), f.straight(1, 1, corner_radius=0.5),
                   compensation='exterior'),
        ])

        svg = run('preview_part', {'part_id': sample_part.id}).svg

        # The outline and the tool's path each have the four arcs
        for name in ('pv-feature', 'pv-toolpath'):
            assert svg.split(f'class="{name}"')[1].split('/>')[0].count(' A ') == 4
        for point in cut.operations[0]['points'][1:]:
            assert svg.count(f'data-point="{point["id"]}"') == 2
        assert run('validate_part', {'part_id': sample_part.id}).jobs[0].valid

    def test_preview_part_fits_the_view_to_what_is_drawn(
            self, app, sample_job, machine_settings):
        """Holes at (1, 1) and (2, 2) on a 15 x 15 bed: the view is the corner they are in."""
        svg = run('preview_part', {'part_id': sample_job.part_id}).svg
        x, y, width, height = (
            float(value) for value in svg.split('data-fit="')[1].split('"')[0].split())
        assert width < 200 and height < 200  # 50 units to the inch
        assert x < 20 < x + width            # The origin is in view

    def test_preview_part_with_unsaved_jobs(
            self, app, sample_job, sample_part, add_job, sample_end_mill, machine_settings):
        cut = add_job(sample_part, 'Cut', 'cut', sample_end_mill, [])

        preview = run('preview_part', {
            'part_id': sample_part.id,
            'jobs': [
                {'job_id': cut.id,
                 'operations': [{**f.circle(1.0, f.single(5, 5)), 'id': 'op_unsaved'}]},
                {'job_id': sample_job.id, 'operations': []},
            ],
        })

        assert [job.job_id for job in preview.jobs] == [cut.id, sample_job.id]
        assert 'data-op="op_unsaved"' in preview.svg
        assert 'class="pv-hole"' not in preview.svg
        # Nothing was saved
        part = run('get_part', {'part_id': sample_part.id})
        assert part.version == 1
        assert [len(job.operations) for job in part.jobs] == [1, 0]

    def test_preview_part_checks_unsaved_jobs_as_a_save_would(self, app, sample_job):
        with pytest.raises(OpInvalid, match="don't match"):
            run('preview_part', {'part_id': sample_job.part_id, 'jobs': []})

    def test_preview_part_draws_every_side_of_a_tube(
            self, app, sample_tube_job, add_job, sample_tool, machine_settings):
        part = sample_tube_job.part
        narrow = add_job(part, 'Side', 'drill', sample_tool, [f.drill(f.single(2, 0.5))],
                         tube_side=2)
        run('set_tube_side', {'part_id': part.id, 'side': 3, 'answer': 'same'})

        preview = run('preview_part', {'part_id': part.id})

        assert [job.side for job in preview.jobs] == [1, 2]
        assert f'data-job="{narrow.id}"' in preview.svg
        # Side 3 shows side 1's job again, mirrored, under the same id
        assert preview.svg.count(f'data-job="{sample_tube_job.id}"') == 2
        for label in ('Side 1', 'Side 3: same as side 1, mirrored', 'Side 4: not decided'):
            assert f'>{label}<' in preview.svg

    def test_preview_part_draws_how_each_cut_is_led_in_to(
            self, app, sample_part, add_job, sample_end_mill, machine_settings, general_settings):
        """
        Lead-ins are the engine's. Every cut has a dot where the tool comes
        down. A cut traces its own line by default, so it has the dot alone,
        as a plunge does; a ramp has a line to the profile.
        """
        def lead_ins(*operations):
            job = add_job(sample_part, 'Cut', 'cut', sample_end_mill, list(operations))
            svg = run('preview_part', {'part_id': sample_part.id}).svg
            run('delete_job', {'job_id': job.id})
            return (svg.count('<line class="pv-lead-in"'), svg.count('class="pv-dot pv-lead-in"'))

        ramp = {'type': 'ramp', 'approach_angle': 45}
        assert lead_ins(f.circle(2.0, f.single(5, 5))) == (0, 1)
        assert lead_ins(f.hexagon(1.0, f.single(5, 5))) == (0, 1)
        assert lead_ins(f.circle(2.0, f.linear(3, 5, 'x+', 3, 2), lead_in=ramp)) == (2, 2)
        assert lead_ins(f.hexagon(1.0, f.single(5, 5), lead_in=ramp)) == (1, 1)
        assert lead_ins(f.circle(2.0, f.single(5, 5), lead_in={'type': 'none'})) == (0, 1)
        assert lead_ins(f.line(f.straight(1, 1), f.straight(3, 1))) == (0, 1)
        assert lead_ins(f.line(f.straight(1, 1), f.straight(3, 1), lead_in=ramp)) == (1, 1)

    @pytest.mark.parametrize('shape', [
        f.circle(2.0, f.single(5, 5), lead_in={'type': 'trace', 'approach_angle': 45}),
        f.hexagon(1.0, f.single(5, 5), lead_in={'type': 'trace', 'approach_angle': 45}),
    ])
    def test_preview_part_trace_start_dot_is_where_the_engine_starts(
            self, app, sample_part, add_job, sample_end_mill, machine_settings, general_settings,
            shape):
        """A cut that traces its own line has its dot where the G-code comes down."""
        job = add_job(sample_part, 'Cut', 'cut', sample_end_mill, [shape])

        svg = run('preview_part', {'part_id': sample_part.id}).svg
        x, y = re.search(r'G00 X(\d+\.\d+) Y(\d+\.\d+) Z',
                         run('generate_gcode', {'job_id': job.id}).main_gcode).groups()

        # 50 units to the inch, 20 of padding, y measured down from the top of a 15 inch bed
        dot = re.search(r'class="pv-dot pv-lead-in" d="M([\d.]+) ([\d.]+)h', svg)
        assert float(dot.group(1)) == pytest.approx(20 + float(x) * 50, abs=0.01)
        assert float(dot.group(2)) == pytest.approx(20 + (15 - float(y)) * 50, abs=0.01)

    def test_preview_part_ramp_lead_in_starts_where_the_engine_starts(
            self, app, sample_part, add_job, sample_end_mill, machine_settings, general_settings):
        """The drawn ramp starts where the generated G-code rapids to before it cuts."""
        job = add_job(sample_part, 'Cut', 'cut', sample_end_mill, [
            f.circle(2.0, f.single(5, 5), lead_in={'type': 'ramp', 'approach_angle': 45})])

        svg = run('preview_part', {'part_id': sample_part.id}).svg
        gcode = run('generate_gcode', {'job_id': job.id})
        text = gcode.main_gcode + ''.join(gcode.subroutines.values())
        x, y = re.search(r'G00 X(\d+\.\d+) Y(\d+\.\d+) Z', text).groups()

        # 50 units to the inch, 20 of padding, y measured down from the top of a 15 inch bed
        line = re.search(r'<line class="pv-lead-in" x1="([\d.]+)" y1="([\d.]+)"', svg)
        assert float(line.group(1)) == pytest.approx(20 + float(x) * 50, abs=0.01)
        assert float(line.group(2)) == pytest.approx(20 + (15 - float(y)) * 50, abs=0.01)

    def test_preview_part_draws_no_lead_in_without_cutting_parameters(
            self, app, sample_tube_job, add_job, sample_end_mill, machine_settings):
        """The tube material has no end mill parameters, so nothing could be generated."""
        add_job(sample_tube_job.part, 'Cut', 'cut', sample_end_mill,
                [f.circle(0.5, f.single(5, 1))])
        svg = run('preview_part', {'part_id': sample_tube_job.part_id}).svg
        assert 'class="pv-feature"' in svg
        assert 'class="pv-lead-in"' not in svg

    def test_preview_part_not_found(self, app):
        with pytest.raises(OpNotFound):
            run('preview_part', {'part_id': 'nonexistent'})

    def test_validate_part_reports_each_job(
            self, app, sample_job, sample_part, add_job, machine_settings):
        empty = add_job(sample_part, 'Empty', 'drill', None, [])

        result = run('validate_part', {'part_id': sample_part.id})

        assert result.valid is False
        assert [(job.job_id, job.name, job.valid) for job in result.jobs] == [
            (sample_job.id, 'Drill', True), (empty.id, 'Empty', False)]
        assert 'No drill tool selected' in result.jobs[1].errors

    def test_validate_part_with_unsaved_jobs(self, app, sample_job, machine_settings):
        """What is checked is what was sent: the hole, the name and the missing tool."""
        result = run('validate_part', {
            'part_id': sample_job.part_id,
            'jobs': [{'job_id': sample_job.id, 'name': 'Renamed', 'tool_id': None,
                      'operations': [f.drill(f.single(99.0, 1.0))]}],
        })

        assert result.valid is False
        job = result.jobs[0]
        assert job.name == 'Renamed'
        assert 'No drill tool selected' in job.errors
        assert any('exceeds machine bounds' in error for error in job.errors)
        assert run('validate_part', {'part_id': sample_job.part_id}).valid is True

    def test_validate_part_says_where_each_problem_is(
            self, app, sample_job, sample_part, add_job, sample_end_mill, machine_settings):
        cut = add_job(sample_part, 'Cut', 'cut', sample_end_mill, [
            f.circle(1.0, f.single(5, 5), f.linear(13, 5, 'x+', 2, 3)),
            f.line(f.straight(1, 1), f.straight(99, 1)),
        ])

        issues = run('validate_part', {'part_id': sample_part.id}).jobs[1].issues

        circles, path = cut.operations
        row = circles['points'][1]['id']
        # The row's second and third circles are off the 15 x 15 bed; its first is not
        assert [(issue.operation_id, issue.point_id) for issue in issues] == [
            (circles['id'], row), (circles['id'], row), (path['id'], None)]
        assert all(issue.severity == 'error' for issue in issues)
        assert 'Circle at (15.0, 5.0)' in issues[0].message

    def test_validate_part_problem_with_the_whole_job_names_no_operation(
            self, app, sample_part, add_job, machine_settings):
        add_job(sample_part, 'Empty', 'drill', None, [])
        issues = run('validate_part', {'part_id': sample_part.id}).jobs[0].issues
        assert [(issue.message, issue.operation_id) for issue in issues] == [
            ('No drill tool selected', None), ('Job has no operations', None)]

    def test_get_cutting_params(self, app, sample_material, sample_tool):
        params = run('get_cutting_params', {
            'material_id': sample_material.id, 'tool_id': sample_tool.id
        })
        assert params.spindle_speed == 1000
        assert params.pecking_depth == 0.05
        assert params.material_depth == 0.125

    def test_get_cutting_params_missing_combination(self, app, sample_tube_material, sample_end_mill):
        with pytest.raises(OpNotFound, match='Cutting parameters'):
            run('get_cutting_params', {
                'material_id': sample_tube_material.id, 'tool_id': sample_end_mill.id
            })

    def test_generate_gcode(self, app, sample_job, machine_settings, general_settings):
        result = run('generate_gcode', {'job_id': sample_job.id})
        assert 'G90' in result.main_gcode
        assert result.folder_name == 'Test_Part_Drill'

    def test_generate_gcode_needs_material_and_tool(self, app, season, sample_tool, project):
        part = run('create_part', {'project_id': project.id, 'name': 'No Material', 'category': 'Intake'})
        job = run('create_job', {
            'part_id': part.id, 'job_type': 'drill', 'tool_id': sample_tool.id})
        with pytest.raises(OpInvalid, match='material'):
            run('generate_gcode', {'job_id': job.id})

    @staticmethod
    def _lowest_z(gcode) -> float:
        """The deepest Z a generated job reaches, following its subroutine calls."""
        state = {'z': 0.0, 'lowest': 0.0, 'relative': False}

        def follow(lines):
            for line in lines:
                call = re.search(r'(\d+)\.nc\) L(\d+)', line)
                if call:
                    name = next(key for key in gcode.subroutines if call.group(1) in str(key))
                    for _ in range(int(call.group(2))):
                        follow(gcode.subroutines[name].splitlines())
                    continue
                if line.startswith(('G90', 'G91')):
                    state['relative'] = line.startswith('G91')
                z = re.search(r'Z(-?[\d.]+)', line)
                if z:
                    state['z'] = float(z.group(1)) + (state['z'] if state['relative'] else 0)
                    state['lowest'] = min(state['lowest'], state['z'])

        follow(gcode.main_gcode.splitlines())
        return state['lowest']

    @pytest.mark.parametrize('operation', [
        f.circle(1.0, f.single(5, 5), depth=0.05),
        f.circle(1.0, f.single(5, 5), depth=0.05, lead_in={'type': 'ramp'}),
        f.circle(1.0, f.single(5, 5), depth=0.05, lead_in={'type': 'none'}),
        f.hexagon(1.0, f.single(5, 5), depth=0.05),
        f.hexagon(1.0, f.single(5, 5), depth=0.05, lead_in={'type': 'none'}),
        f.line(f.straight(1, 1), f.straight(3, 1), depth=0.05),
        f.line(f.straight(1, 1), f.straight(3, 1), depth=0.05, lead_in={'type': 'ramp'}),
        f.line(f.straight(1, 1), f.straight(3, 1), depth=0.05,
               pattern={'axis': 'y+', 'spacing': 1, 'count': 2}),
    ])
    @pytest.mark.parametrize('shop_circle_lead_in', ['trace', 'ramp'])
    def test_generate_gcode_stops_at_an_operations_depth(
            self, app, sample_part, add_job, sample_end_mill, machine_settings, general_settings,
            operation, shop_circle_lead_in):
        """A cut with a depth goes that deep and no deeper; one without goes through."""
        general_settings.circle_lead_in_type = shop_circle_lead_in
        partial = add_job(sample_part, 'Partial', 'cut', sample_end_mill, [operation])
        through = add_job(sample_part, 'Through', 'cut', sample_end_mill,
                          [{**operation, 'depth': None}])

        lowest = self._lowest_z(run('generate_gcode', {'job_id': partial.id}))
        assert lowest == pytest.approx(-0.05, abs=0.0005)
        # The material is 0.125 thick
        assert self._lowest_z(run('generate_gcode', {'job_id': through.id})) <= -0.125

    def test_generate_gcode_circles_of_different_depths_share_no_subroutine(
            self, app, sample_part, add_job, sample_end_mill, machine_settings, general_settings):
        """Same size, different depth per pass: each has its own passes."""
        job = add_job(sample_part, 'Cut', 'cut', sample_end_mill, [
            f.circle(1.0, f.single(3, 5), depth=0.1),    # Four passes of 0.025
            f.circle(1.0, f.single(6, 5), depth=0.09),   # Four passes of 0.0225
            f.circle(1.0, f.single(9, 5), depth=0.1),
        ])
        assert len(run('generate_gcode', {'job_id': job.id}).subroutines) == 2

    def test_a_depth_deeper_than_the_material_is_not_generated(
            self, app, sample_part, add_job, sample_end_mill, machine_settings, general_settings):
        """The material is 0.125 thick. A depth may be all of it, and no more."""
        job = add_job(sample_part, 'Cut', 'cut', sample_end_mill, [
            f.circle(1.0, f.single(3, 5), depth=0.125),
            f.hexagon(1.0, f.single(6, 5), depth=0.126),
        ])

        issues = run('validate_part', {'part_id': sample_part.id}).jobs[0].issues
        assert [(issue.operation_id, issue.severity) for issue in issues] == [
            (job.operations[1]['id'], 'error')]
        assert 'deeper than the material is thick (0.125")' in issues[0].message
        with pytest.raises(OpError, match='deeper than the material'):
            run('generate_gcode', {'job_id': job.id})

    def test_preview_part_tints_a_cut_that_stops_part_way(
            self, app, sample_part, add_job, sample_end_mill, machine_settings, general_settings):
        add_job(sample_part, 'Cut', 'cut', sample_end_mill, [
            f.circle(1.0, f.single(3, 5), depth=0.05), f.circle(1.0, f.single(6, 5))])
        svg = run('preview_part', {'part_id': sample_part.id}).svg
        assert svg.count('class="pv-feature pv-partial"') == 1
        assert svg.count('class="pv-feature"') == 1

    def test_download_gcode_returns_a_file(self, app, sample_job, machine_settings, general_settings):
        result = run('download_gcode', {'job_id': sample_job.id})
        assert isinstance(result, FileOutput)
        assert result.filename == 'Test_Part_Drill.zip'
        assert result.mimetype == 'application/zip'
        assert result.content[:2] == b'PK'

    def test_download_part_returns_a_file(self, app, sample_job, machine_settings, general_settings):
        result = run('download_part', {'part_id': sample_job.part_id})
        assert isinstance(result, FileOutput)
        assert result.filename == 'Test_Part.zip'
        assert result.content[:2] == b'PK'

    def test_download_part_reports_the_job_that_blocks_it(
            self, app, sample_job, machine_settings, general_settings):
        run('create_job', {'part_id': sample_job.part_id, 'job_type': 'cut', 'name': 'Profile'})
        with pytest.raises(OpError, match="Job 'Profile' can't be generated"):
            run('download_part', {'part_id': sample_job.part_id})

    def test_download_part_not_found(self, app):
        with pytest.raises(OpNotFound):
            run('download_part', {'part_id': 'nonexistent'})


class TestMaterialOps:

    def test_list_materials(self, app, sample_material):
        materials = run('list_materials').materials
        assert materials[0].display_name == 'Test Aluminum 1/8"'
        assert materials[0].thickness == 0.125

    def test_cutting_parameters_keep_their_number_types(self, app, sample_material):
        standards = run('get_material', {'material_id': sample_material.id}).gcode_standards
        assert isinstance(standards['drill']['0.125']['spindle_speed'], int)
        assert isinstance(standards['drill']['0.125']['feed_rate'], float)

    def test_get_material_not_found(self, app):
        with pytest.raises(OpNotFound):
            run('get_material', {'material_id': 'nonexistent'})

    def test_create_material_coerces_form_strings(self, app):
        run('create_material', {
            'id': 'poly_025', 'display_name': 'Poly 1/4"', 'base_material': 'polycarbonate',
            'form': 'sheet', 'thickness': '0.25',
        })
        assert Material.query.get('poly_025').thickness == 0.25

    def test_create_material_rejects_duplicate_id(self, app, sample_material):
        with pytest.raises(OpConflict):
            run('create_material', {
                'id': sample_material.id, 'display_name': 'Again',
                'base_material': 'aluminum', 'form': 'sheet',
            })

    def test_create_material_rejects_non_numeric_thickness(self, app):
        with pytest.raises(OpInvalid, match='thickness'):
            run('create_material', {
                'id': 'bad', 'display_name': 'Bad', 'base_material': 'aluminum',
                'form': 'sheet', 'thickness': 'thick',
            })

    def test_update_material(self, app, sample_material):
        updated = run('update_material', {
            'material_id': sample_material.id, 'display_name': 'Renamed', 'thickness': None,
        })
        assert updated.display_name == 'Renamed'
        assert updated.thickness is None
        assert updated.base_material == 'aluminum'
        assert 'drill' in updated.gcode_standards

    def test_delete_material(self, app, sample_material):
        run('delete_material', {'material_id': sample_material.id})
        assert Material.query.get(sample_material.id) is None

    def test_delete_material_in_use(self, app, sample_part):
        with pytest.raises(OpConflict, match='in use'):
            run('delete_material', {'material_id': sample_part.material_id})

    def test_delete_material_not_found(self, app):
        with pytest.raises(OpNotFound):
            run('delete_material', {'material_id': 'nonexistent'})


class TestCuttingParamsTableOps:

    DRILL = {'material_id': 'test_aluminum_0125', 'tool_type': 'drill', 'size': '0.125'}

    def change(self, param, value, **overrides):
        return {**self.DRILL, 'param': param, 'value': value, **overrides}

    def update(self, *changes):
        return run('update_cutting_params', {'changes': list(changes)})

    def stored(self, material_id='test_aluminum_0125'):
        return Material.query.get(material_id).gcode_standards

    def test_table_lists_columns_tools_and_materials(self, app, sample_material, sample_tool):
        table = run('get_cutting_params_table')
        drill = table.tool_types[0]
        assert drill.key == 'drill'
        assert [p.name for p in drill.params] == [
            'spindle_speed', 'feed_rate', 'plunge_rate', 'pecking_depth']
        assert drill.depth_param == 'pecking_depth'
        assert [(t.size, t.description) for t in drill.tools] == [('0.125', '1/8" test drill')]
        assert [t.tools for t in table.tool_types[1:]] == [[], []]
        material = table.materials[0]
        assert material.gcode_standards['drill']['0.125']['feed_rate'] == 2.0
        assert material.depth_known is True

    def test_table_depth_adds_drill_tip_and_cut_through_buffer(
            self, app, sample_material, sample_tool, sample_end_mill, general_settings):
        Tool.query.get(sample_tool.id).tip_compensation = 0.05
        general_settings.cut_through_buffer = 0.02
        depths = run('get_cutting_params_table').materials[0].cut_depths
        assert depths['drill']['0.125'] == pytest.approx(0.175)
        assert depths['end_mill_1flute']['0.125'] == pytest.approx(0.145)

    def test_table_flags_a_material_with_no_thickness(self, app, sample_material, sample_tool):
        Material.query.get(sample_material.id).thickness = None
        material = run('get_cutting_params_table').materials[0]
        assert material.depth_known is False
        assert material.cut_depths['drill']['0.125'] == 0.125

    def test_table_lists_one_tool_per_size(self, app, sample_material, sample_tool):
        run('create_tool', {'tool_type': 'drill', 'size': 0.125, 'description': 'Spare'})
        assert len(run('get_cutting_params_table').tool_types[0].tools) == 1

    def test_update_changes_only_the_named_parameters(self, app, sample_material, sample_tool):
        table = self.update(self.change('feed_rate', 3.5))
        assert table.materials[0].gcode_standards['drill']['0.125']['feed_rate'] == 3.5
        assert self.stored() == {
            'drill': {'0.125': {
                'spindle_speed': 1000, 'feed_rate': 3.5, 'plunge_rate': 1.0, 'pecking_depth': 0.05}},
            'end_mill_1flute': {'0.125': {
                'spindle_speed': 12000, 'feed_rate': 12.0, 'plunge_rate': 2.0, 'pass_depth': 0.025}},
        }

    def test_update_spans_materials(self, app, sample_material, sample_tube_material, sample_tool):
        self.update(
            self.change('feed_rate', 3.0),
            self.change('feed_rate', 4.0, material_id='test_tube_2x1'),
        )
        assert self.stored()['drill']['0.125']['feed_rate'] == 3.0
        assert self.stored('test_tube_2x1')['drill']['0.125']['feed_rate'] == 4.0

    def test_update_keeps_spindle_speed_whole(self, app, sample_material, sample_tool):
        self.update(self.change('spindle_speed', 6500.4))
        speed = self.stored()['drill']['0.125']['spindle_speed']
        assert speed == 6500 and isinstance(speed, int)

    def test_update_sets_a_new_row(self, app, sample_tube_material, sample_end_mill):
        row = {'material_id': 'test_tube_2x1', 'tool_type': 'end_mill_1flute', 'size': '0.125'}
        values = {'spindle_speed': 11000, 'feed_rate': 25.0, 'plunge_rate': 6.5, 'pass_depth': 0.045}
        self.update(*[{**row, 'param': param, 'value': value} for param, value in values.items()])
        assert self.stored('test_tube_2x1')['end_mill_1flute']['0.125'] == values

    def test_update_clearing_a_whole_row_removes_it(self, app, sample_material, sample_tool):
        self.update(*[
            self.change(param, None)
            for param in ['spindle_speed', 'feed_rate', 'plunge_rate', 'pecking_depth']
        ])
        assert 'drill' not in self.stored()
        assert 'end_mill_1flute' in self.stored()

    def test_update_rejects_a_half_set_row(self, app, sample_material, sample_tool):
        with pytest.raises(OpInvalid) as error:
            self.update(self.change('feed_rate', None))
        assert error.value.details == [
            {'field': 'changes.0', 'message': 'Also set Feed Rate, or clear the whole row'}]
        assert self.stored()['drill']['0.125']['feed_rate'] == 2.0

    def test_update_is_all_or_nothing(self, app, sample_material, sample_tool):
        with pytest.raises(OpInvalid) as error:
            self.update(
                self.change('feed_rate', 9.0),
                self.change('feed_rate', 9.0, material_id='nonexistent'),
                self.change('feed_rate', 9.0, size='0.5'),
                self.change('pass_depth', 0.1),
            )
        assert [d['field'] for d in error.value.details] == ['changes.1', 'changes.2', 'changes.3']
        assert self.stored()['drill']['0.125']['feed_rate'] == 2.0

    @pytest.mark.parametrize('value', [0, -1, 'fast'])
    def test_update_rejects_values_that_are_not_positive_numbers(
            self, app, sample_material, sample_tool, value):
        with pytest.raises(OpInvalid) as error:
            self.update(self.change('feed_rate', value))
        assert error.value.details[0]['field'] == 'changes.0.value'

    def test_update_needs_at_least_one_change(self, app):
        with pytest.raises(OpInvalid):
            run('update_cutting_params', {'changes': []})


class TestToolOps:

    def test_list_tools(self, app, sample_tool, sample_end_mill):
        assert len(run('list_tools').tools) == 2

    def test_list_tools_by_type(self, app, sample_tool, sample_end_mill):
        tools = run('list_tools', {'tool_type': 'drill'}).tools
        assert [t.tool_type for t in tools] == ['drill']

    def test_create_tool(self, app):
        tool = run('create_tool', {'tool_type': 'end_mill_2flute', 'size': '0.25'})
        assert tool.size == 0.25
        assert tool.size_unit == 'in'
        assert tool.tip_compensation == 0.0

    def test_create_tool_rejects_unknown_type(self, app):
        with pytest.raises(OpInvalid, match='tool_type'):
            run('create_tool', {'tool_type': 'laser', 'size': 0.25})

    def test_update_tool(self, app, sample_tool):
        updated = run('update_tool', {'tool_id': sample_tool.id, 'tip_compensation': 0.04})
        assert updated.tip_compensation == 0.04
        assert updated.description == '1/8" test drill'

    def test_update_tool_not_found(self, app):
        with pytest.raises(OpNotFound):
            run('update_tool', {'tool_id': 999, 'description': 'X'})

    def test_delete_tool(self, app, sample_tool):
        tool_id = sample_tool.id
        run('delete_tool', {'tool_id': tool_id})
        assert Tool.query.get(tool_id) is None


class TestSettingsOps:

    def test_get_machine_settings(self, app, machine_settings):
        settings = run('get_machine_settings')
        assert settings.name == 'Test CNC'
        assert settings.max_x == 15.0
        assert settings.supports_subroutines is True

    def test_update_machine_settings_changes_only_sent_fields(self, app, machine_settings):
        updated = run('update_machine_settings', {'max_x': '20.0', 'supports_subroutines': False})
        assert updated.max_x == 20.0
        assert updated.supports_subroutines is False
        assert updated.name == 'Test CNC'

    def test_update_machine_settings_rejects_unknown_field(self, app, machine_settings):
        with pytest.raises(OpInvalid, match='supports_loops'):
            run('update_machine_settings', {'supports_loops': True})

    def test_get_general_settings(self, app, general_settings):
        settings = run('get_general_settings')
        assert settings.safety_height == 0.5
        assert settings.spindle_warmup_seconds == 2

    def test_update_general_settings(self, app, general_settings):
        updated = run('update_general_settings', {'safety_height': 1.0, 'travel_height': None})
        assert updated.safety_height == 1.0
        assert updated.travel_height == 0.2

    def test_update_general_settings_saves_arc_slowdown(self, app, general_settings):
        run('update_general_settings', {'arc_slowdown_enabled': False, 'arc_feed_factor': 0.6})
        settings = SettingsService.get_general_settings()
        assert settings.arc_slowdown_enabled is False
        assert settings.arc_feed_factor == 0.6

    def test_every_general_setting_round_trips(self, app, general_settings):
        """A field in the schema that the service forgets to save fails here."""
        values = {
            'safety_height': 0.6, 'travel_height': 0.3, 'spindle_warmup_seconds': 4,
            'circle_lead_in_type': 'ramp', 'hexagon_lead_in_type': 'none',
            'line_lead_in_type': 'trace', 'ramp_angle': 4.0,
            'first_pass_feed_factor': 0.6, 'max_stepdown_factor': 0.4,
            'corner_slowdown_enabled': False, 'corner_feed_factor': 0.4,
            'arc_slowdown_enabled': False, 'arc_feed_factor': 0.7,
            'allow_negative_coordinates': True, 'cut_through_buffer': 0.02,
        }
        assert set(values) == set(run('get_general_settings').model_dump())
        run('update_general_settings', values)
        assert run('get_general_settings').model_dump() == values

    def test_every_machine_setting_round_trips(self, app, machine_settings):
        values = {
            'name': 'New CNC', 'max_x': 24.0, 'max_y': 12.0, 'units': 'mm',
            'controller_type': 'grbl', 'supports_subroutines': False,
            'supports_canned_cycles': False, 'gcode_base_path': 'D:\\GCode',
        }
        assert set(values) == set(run('get_machine_settings').model_dump())
        run('update_machine_settings', values)
        assert run('get_machine_settings').model_dump() == values


class TestUserOps:

    PASSWORD = 'correct-horse'

    @pytest.fixture
    def lead(self, add_user):
        return add_user('Lead', email='lead@example.com', is_mentor=True)

    @pytest.fixture
    def as_mentor(self, lead):
        ctx = OpContext(source=SOURCE_WEB, user_id=lead.id, mentor=True)
        return lambda name, data=None: run_op(name, data, ctx)

    @pytest.mark.parametrize('name', ['list_users', 'create_user', 'update_user',
                                      'set_user_password', 'delete_user'])
    def test_managing_users_is_for_mentors(self, app, name):
        with pytest.raises(OpDenied, match='mentor'):
            run(name, {'not': 'looked at'})

    def test_list_users_is_by_name(self, as_mentor, add_user):
        add_user('zoe', email='zoe@example.com')
        add_user('Adam', email='adam@example.com')

        assert [u.name for u in as_mentor('list_users').users] == ['Adam', 'Lead', 'zoe']

    def test_create_google_user(self, as_mentor):
        user = as_mentor('create_user', {'name': ' Sam ', 'email': ' Sam@School.Example '})

        assert (user.name, user.email, user.username, user.is_mentor) == (
            'Sam', 'sam@school.example', None, False)

    def test_create_password_user_stores_a_hash(self, as_mentor):
        user = as_mentor('create_user', {'name': 'Pat', 'username': 'Pat', 'password': self.PASSWORD})

        stored = User.query.get(user.id)
        assert user.username == 'pat'
        assert stored.password_hash and self.PASSWORD not in stored.password_hash
        assert not hasattr(user, 'password_hash')

    @pytest.mark.parametrize('data, problem', [
        ({'name': 'Pat'}, 'needs a Google address'),
        ({'name': ' ', 'email': 'pat@example.com'}, 'needs a name'),
        ({'name': 'Pat', 'username': 'pat'}, 'needs a password'),
        ({'name': 'Pat', 'email': 'pat@example.com', 'password': 'correct-horse'}, 'needs a username'),
        ({'name': 'Pat', 'username': 'pat', 'password': 'short'}, 'at least 8'),
    ])
    def test_create_user_rules(self, as_mentor, data, problem):
        with pytest.raises(OpInvalid, match=problem):
            as_mentor('create_user', data)
        assert User.query.count() == 1

    def test_create_user_rejects_an_address_or_username_in_use(self, as_mentor):
        as_mentor('create_user', {'name': 'Pat', 'username': 'pat', 'password': self.PASSWORD})

        with pytest.raises(OpConflict, match='already a user'):
            as_mentor('create_user', {'name': 'Other', 'email': 'LEAD@example.com'})
        with pytest.raises(OpConflict, match='already taken'):
            as_mentor('create_user', {'name': 'Other', 'username': 'PAT', 'password': self.PASSWORD})

    def test_update_user_changes_only_what_is_sent(self, as_mentor, add_user):
        sam = add_user('Sam', email='sam@example.com')

        assert as_mentor('update_user', {'user_id': sam.id, 'is_mentor': True}).name == 'Sam'
        renamed = as_mentor('update_user', {'user_id': sam.id, 'name': 'Samuel'})
        assert (renamed.name, renamed.is_mentor) == ('Samuel', True)

    def test_a_mentor_cannot_demote_or_remove_themselves(self, as_mentor, lead):
        with pytest.raises(OpInvalid, match='another mentor'):
            as_mentor('update_user', {'user_id': lead.id, 'is_mentor': False})
        with pytest.raises(OpInvalid, match='another mentor'):
            as_mentor('delete_user', {'user_id': lead.id})
        assert lead.is_mentor is True

    def test_set_user_password(self, as_mentor):
        pat = as_mentor('create_user', {'name': 'Pat', 'username': 'pat', 'password': self.PASSWORD})

        as_mentor('set_user_password', {'user_id': pat.id, 'password': 'a-new-password'})

        assert UserService.check_password('pat', self.PASSWORD) is None
        assert UserService.check_password('pat', 'a-new-password').id == pat.id

    def test_set_user_password_unlocks_a_locked_username(self, as_mentor):
        pat = as_mentor('create_user', {'name': 'Pat', 'username': 'pat', 'password': self.PASSWORD})
        for _ in range(5):
            UserService.check_password('pat', 'wrong-password')

        as_mentor('set_user_password', {'user_id': pat.id, 'password': 'a-new-password'})

        assert UserService.check_password('pat', 'a-new-password').id == pat.id

    def test_set_user_password_needs_a_username(self, as_mentor, lead):
        with pytest.raises(OpInvalid, match='signs in with Google'):
            as_mentor('set_user_password', {'user_id': lead.id, 'password': self.PASSWORD})

    def test_delete_user(self, as_mentor, add_user):
        sam = add_user('Sam', email='sam@example.com')

        as_mentor('delete_user', {'user_id': sam.id})

        assert [u.name for u in as_mentor('list_users').users] == ['Lead']
        with pytest.raises(OpNotFound, match='User'):
            as_mentor('delete_user', {'user_id': sam.id})

    def test_change_password_is_for_your_own_and_takes_the_current_one(self, as_mentor):
        pat = as_mentor('create_user', {'name': 'Pat', 'username': 'pat', 'password': self.PASSWORD})
        as_pat = OpContext(source=SOURCE_WEB, user_id=pat.id)

        with pytest.raises(OpInvalid, match='current password'):
            run_op('change_password',
                   {'current_password': 'not-it', 'new_password': 'another-password'}, as_pat)
        with pytest.raises(OpInvalid, match='at least 8'):
            run_op('change_password',
                   {'current_password': self.PASSWORD, 'new_password': 'short'}, as_pat)
        run_op('change_password',
               {'current_password': self.PASSWORD, 'new_password': 'another-password'}, as_pat)

        assert UserService.check_password('pat', 'another-password').id == pat.id

    def test_change_password_needs_a_signed_in_user_with_a_password(self, app, lead):
        data = {'current_password': 'x', 'new_password': 'another-password'}

        with pytest.raises(OpDenied):
            run('change_password', data)
        with pytest.raises(OpInvalid, match='sign in with Google'):
            run_op('change_password', data, OpContext(source=SOURCE_WEB, user_id=lead.id))


class TestTubeOps:

    def test_set_tube_side_and_what_get_part_then_says(self, app, sample_tube_job):
        part = run('set_tube_side', {'part_id': sample_tube_job.part_id, 'side': 3, 'answer': 'same'})

        assert [(side.side, side.answer, side.opposite) for side in part.tube_sides] == [
            (1, 'cuts', 3), (2, None, 4), (3, 'same', 1), (4, None, 2)]
        with pytest.raises(OpInvalid, match='has jobs'):
            run('set_tube_side', {'part_id': part.id, 'side': 1, 'answer': 'none'})

    def test_which_way_a_tube_lies(self, app, sample_tube_job, sample_job):
        part_id = sample_tube_job.part_id
        assert run('get_part', {'part_id': part_id}).tube_axis == 'y'
        assert run('update_part', {'part_id': part_id, 'tube_axis': 'x'}).tube_axis == 'x'
        assert run('update_part', {'part_id': part_id, 'name': 'Rail'}).tube_axis == 'x'
        with pytest.raises(OpInvalid):
            run('update_part', {'part_id': part_id, 'tube_axis': 'z'})
        assert run('get_part', {'part_id': sample_job.part_id}).tube_axis is None

    def test_a_job_is_put_on_a_side(self, app, sample_tube_job, sample_tool):
        job = run('create_job', {'part_id': sample_tube_job.part_id, 'job_type': 'drill',
                                 'tool_id': sample_tool.id, 'tube_side': 4})
        assert job.tube_side == 4
        assert run('update_job', {'job_id': job.id, 'tube_side': 2}).tube_side == 2
        with pytest.raises(OpInvalid):
            run('update_job', {'job_id': job.id, 'tube_side': 5})

    def test_cut_off_tube_adds_a_cut_to_every_side(self, app, sample_tube_job, sample_end_mill):
        part = run('cut_off_tube', {'part_id': sample_tube_job.part_id, 'x': 12, 'keep': 'start',
                                    'tool_id': sample_end_mill.id})

        assert [side.answer for side in part.tube_sides] == ['cuts'] * 4
        assert sorted(job.tube_side for job in part.jobs if job.job_type == 'cut') == [1, 2, 3, 4]

    def test_validate_part_says_which_sides_are_not_decided(
            self, app, sample_tube_job, machine_settings, general_settings):
        result = run('validate_part', {'part_id': sample_tube_job.part_id})

        assert [warning[:6] for warning in result.warnings] == ['Side 2', 'Side 3', 'Side 4']

    def test_a_sheet_part_has_no_sides(self, app, sample_job, machine_settings, general_settings):
        assert run('get_part', {'part_id': sample_job.part_id}).tube_sides == []
        assert run('validate_part', {'part_id': sample_job.part_id}).warnings == []

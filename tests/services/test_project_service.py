"""Projects: filing parts in them, moving parts, and where a deleted or Onshape part belongs."""
import pytest

from tests.services.test_print_service import WEB, add, onshape  # noqa: F401
from web.extensions import db
from web.mcp.render import render
from web.models import DeletedPart, OnshapeLink, PrintedPart
from web.ops import SOURCE_MCP, OpContext, OpDenied, OpInvalid, OpNotFound, run_op
from web.routes.parts_page import by_category
from web.services.errors import ConflictError, InvalidError, NotFoundError
from web.services.onshape_library import OnshapeLibrary
from web.services.part_service import PartService
from web.services.project_service import ProjectService
from web.services.settings_service import SettingsService


class TestProjects:

    def test_listed_by_latest_season_then_name(self, app, project):
        ProjectService.create('arm rig')
        ProjectService.create('Robot', SettingsService.create_season('2028').id)
        assert [(p.season.name, p.name) for p in ProjectService.get_all()] == [
            ('2028', 'Robot'), ('2027', 'arm rig'), ('2027', 'Robot')]
        assert len(ProjectService.get_all(project.season_id)) == 2

    def test_a_name_is_used_once_in_a_season(self, app, project):
        with pytest.raises(ConflictError, match="2027 already has a project named 'Robot'"):
            ProjectService.create(' ROBOT ')
        other = ProjectService.create('Robot', SettingsService.create_season('2028').id)
        with pytest.raises(ConflictError):
            ProjectService.update(other.id, {'season_id': project.season_id})
        assert ProjectService.update(project.id, {'name': 'robot'}).name == 'robot'     # Its own

    def test_needs_a_name_and_a_season(self, app):
        with pytest.raises(InvalidError, match='no current season'):
            ProjectService.create('Robot')
        with pytest.raises(NotFoundError, match='Season'):
            ProjectService.create('Robot', 999)
        SettingsService.create_season('2027')
        with pytest.raises(InvalidError, match='name'):
            ProjectService.create('  ')

    def test_only_an_empty_one_is_deleted(self, app, project, sample_part):
        with pytest.raises(ConflictError, match='still has parts'):
            ProjectService.delete(project.id)

    def test_the_list_says_what_is_in_each(self, onshape, sample_part):  # noqa: F811
        add()
        ProjectService.create('Shop')
        robot, shop = run_op('list_projects', {}, WEB).projects
        assert run_op('update_project', {'project_id': robot.id, 'name': 'Robot'}, WEB) == robot
        assert (robot.cut_count, robot.print_count, shop.cut_count, shop.modified_at) == (1, 1, 0, None)
        assert robot.modified_at == max(sample_part.modified_at, PrintedPart.query.one().model_from)


class TestMove:

    def test_parts_to_cut_and_to_print_together(self, onshape, sample_part):  # noqa: F811
        printed, shop, changed = add(), ProjectService.create('Shop'), sample_part.modified_at
        moved = run_op('move_parts', {
            'part_ids': [sample_part.id], 'printed_part_ids': [printed.id],
            'project_id': shop.id, 'category': 'CNC'}, WEB)
        assert moved.count == 2
        for name, key in (('list_parts', 'project_id'), ('list_printed_parts', 'project_id')):
            [part] = run_op(name, {key: shop.id}, WEB).parts
            assert (part.project.name, part.category.name) == ('Shop', 'CNC')
        assert (sample_part.version, sample_part.modified_at) == (2, changed)

    def test_what_is_not_sent_stays(self, app, sample_part, project):
        run_op('move_parts', {'part_ids': [sample_part.id], 'category': 'CNC'}, WEB)
        assert (sample_part.project_id, sample_part.category.name) == (project.id, 'CNC')

    def test_every_part_keeps_its_date(self, app, add_part):
        parts, shop = [add_part('Hood'), add_part('Rail', category='Shooter')], ProjectService.create('Shop')
        dates = [part.modified_at for part in parts]
        ids = [part.id for part in parts]
        db.session.expire_all()     # As in a new request
        run_op('move_parts', {'part_ids': ids, 'project_id': shop.id}, WEB)
        db.session.expire_all()
        assert [part.modified_at for part in parts] == dates

    def test_all_or_none(self, app, sample_part, project):
        shop = ProjectService.create('Shop')
        with pytest.raises(OpNotFound):
            run_op('move_parts', {'part_ids': [sample_part.id], 'printed_part_ids': ['gone'],
                                  'project_id': shop.id}, WEB)
        assert sample_part.project_id == project.id
        with pytest.raises(OpInvalid, match='at least one'):
            run_op('move_parts', {'project_id': shop.id}, WEB)

    def test_ai_may_sort_parts_but_not_delete_a_project(self, app, project, sample_part):
        ai = OpContext(source=SOURCE_MCP)
        shop = run_op('create_project', {'name': 'Shop'}, ai)
        run_op('update_project', {'project_id': project.id, 'name': 'SVP'}, ai)
        moved = run_op('move_parts', {'part_ids': [sample_part.id], 'project_id': shop.id}, ai)
        assert render('move_parts', moved, {}) == 'count: 1'
        listed = render('list_projects', run_op('list_projects', {}, ai), {})
        assert '|Shop|' in listed and '|SVP|' in listed
        with pytest.raises(OpDenied):
            run_op('delete_project', {'project_id': project.id}, ai)


class TestRestore:

    def test_goes_back_to_its_project(self, app, sample_part, project):
        id = sample_part.id
        PartService.delete(id)
        assert PartService.restore(id).project_id == project.id

    def test_its_project_has_gone(self, app, sample_part, project):
        id = sample_part.id
        PartService.delete(id)
        ProjectService.delete(project.id)
        assert ProjectService.create('Shop').id != project.id     # The id isn't used again
        part = PartService.restore(id)
        assert (part.project.name, part.season.name) == ('Restored', '2027')

    def test_deleted_before_there_were_projects(self, app, sample_part):
        id, old = sample_part.id, SettingsService.create_season('2026')
        PartService.delete(id)
        kept = db.session.get(DeletedPart, id)
        data = {key: value for key, value in kept.data['part'].items() if key != 'project_id'}
        kept.data = {**kept.data, 'part': {**data, 'season_id': old.id}}
        db.session.commit()
        part = PartService.restore(id)
        assert (part.project.name, part.season.name) == ('Restored', '2026')


class TestSuggest:

    def test_by_the_documents_name(self, onshape, project):  # noqa: F811
        assert ProjectService.suggest('e.J/D') == {'project_id': project.id, 'category': ''}

    def test_by_its_other_parts_first(self, onshape, sample_part):  # noqa: F811
        shop = ProjectService.create('Shop')
        run_op('add_printed_part', {'onshape_id': 'e.J/D', 'name': 'A', 'project_id': shop.id,
                                    'category': 'CNC'}, WEB)
        assert ProjectService.suggest('e.J/D')['project_id'] == shop.id

    def test_by_a_linked_part(self, onshape, project, sample_part):  # noqa: F811
        ProjectService.update(project.id, {'name': 'SVP'})
        assert ProjectService.suggest('e.J/D')['project_id'] is None
        db.session.add(OnshapeLink(part_id=sample_part.id, document_id='d', workspace_id='w'))
        db.session.commit()
        assert ProjectService.suggest('e.J/D')['project_id'] == project.id

    def test_the_category_is_the_folder(self, onshape, category, client):  # noqa: F811
        contents = OnshapeLibrary._contents('d')
        contents['parts'][0]['tab_folder'] = 'DRIVETRAIN'
        OnshapeLibrary._save('document-d.json', contents)
        assert ProjectService.suggest('e.J/D')['category'] == 'Drivetrain'
        html = client.get('/prints/tab?document=d&id=e').get_data(as_text=True)
        assert 'value="Drivetrain"' in html and 'selected>Robot</option>' in html


def test_a_folder_has_both_kinds_in_natural_order(onshape, add_part):  # noqa: F811
    for name in ('Raceway 10', 'raceway 9'):
        add_part(name, category='Shooter')
    add(name='Raceway 9b')
    add_part('Rail')
    parts = run_op('list_parts', {}, WEB).parts, run_op('list_printed_parts', {}, WEB).parts
    assert [(name, [part.name for part in inside]) for name, inside in by_category(*parts)] == [
        ('Drivetrain', ['Rail']), ('Shooter', ['raceway 9', 'Raceway 9b', 'Raceway 10'])]

"""A project's page: its description and links, and its build list."""
import json
import re
from datetime import UTC, datetime, timedelta

from tests.services.test_build_list_service import GEAR, SAM, printed  # noqa: F401
from web.extensions import db
from web.models import BoughtItem, PrintRun
from web.ops import run_op


def page(client, project):
    return client.get(f'/projects/{project.id}').get_data(as_text=True)


def embedded(html):
    """What the page gives build-list.js."""
    return json.loads(re.search(r'const BUILD_LIST_DATA = (.*);\n', html).group(1))


def count(client, project, **form):
    return client.post(f'/projects/{project.id}/counting', data=form)


def test_description_and_links(client, project):
    assert 'Add a description' in page(client, project)
    client.post(f'/projects/{project.id}/about', data={
        'description': 'Tests <b>sensors</b>.', 'link_name': ['Build guide', 'Gone', ''],
        'link_url': ['https://docs.google.com/x', '', ''], 'link_note': ['Start here', '', '']})
    html = page(client, project)
    assert 'Tests &lt;b&gt;sensors&lt;/b&gt;.' in html and 'Gone' not in html
    assert '<a href="https://docs.google.com/x" target="_blank" rel="noopener">Build guide' in html
    client.post(f'/projects/{project.id}/about', data={'description': ''})
    assert 'Add a description' in page(client, project)


def test_a_link_that_is_not_a_web_page_is_refused(client, project):
    client.post(f'/projects/{project.id}/about', data={
        'description': '', 'link_name': ['x'], 'link_url': ['javascript:alert(1)'], 'link_note': ['']})
    html = page(client, project)
    assert 'whole web address' in html and 'href="javascript' not in html


def test_counting_is_off_until_it_is_started(client, project, sample_job):
    html = page(client, project)
    assert 'Start Counting Parts' in html and 'build-list.js' not in html and 'Test Part' in html
    count(client, project, counting='yes')
    html = page(client, project)
    data = embedded(html)
    assert 'build-list.js' in html and [line['name'] for line in data['list']['lines']] == ['Test Part']
    part = data['parts'][sample_job.part_id]
    assert part['page'] == f'/parts/{sample_job.part_id}' and part['material'] == 'Test Aluminum 1/8"'
    assert 'download_part' in part['download'] and data['me'] == 'Test Mentor'
    count(client, project)
    assert 'build-list.js' not in page(client, project)


def test_an_empty_project_can_count(client, project):
    count(client, project, counting='yes')
    assert embedded(page(client, project))['list']['lines'] == []


def test_things_to_buy_are_not_lost_when_counting_stops(client, project):
    run_op('add_bought_items', {'project_id': project.id, 'items': [
        {'name': 'Gear </script>', 'category': 'Shooter', 'url': GEAR}]}, SAM)
    html = page(client, project)
    assert 'Gear </script>' not in html and embedded(html)['list']['lines'][0]['name'] == 'Gear </script>'
    assert '1 to buy' in client.get('/').get_data(as_text=True)
    count(client, project)
    html = page(client, project)
    assert '1 thing to buy' in html and 'Delete (only when empty)' in html
    found = client.get('/search?q=gear&fragment=1').get_data(as_text=True)
    assert 'Gear &lt;/script&gt;' in found and 'No parts match' not in found


def test_move_ticked_items(client, project, sample_part):
    run_op('add_bought_items', {'project_id': project.id, 'items': [{'name': 'Gear', 'category': 'Shooter'}]}, SAM)
    item = BoughtItem.query.one()
    client.post(f'/projects/{project.id}/move', data={
        'item': [item.id], 'part': [sample_part.id], 'project_id': project.id, 'category': 'Arm'})
    assert (item.category.name, sample_part.category.name) == ('Arm', 'Arm')


def test_a_finished_print_is_asked_about_on_its_page(client, project, printed):  # noqa: F811
    count(client, project, counting='yes')
    run = PrintRun(printed_part_id=printed.id, part_name='Hub', printer_name='A1', sent_by='Sam', file='f', spool=0,
                   copies=4, seconds=1, grams=1, state='done', changed_at=datetime.now(UTC) + timedelta(seconds=1))
    db.session.add(run)
    db.session.commit()
    assert 'How many are good?' in client.get(f'/prints/{printed.id}').get_data(as_text=True)
    client.post(f'/prints/{printed.id}/good', data={'print_id': run.id, 'good': '3'})
    assert 'How many are good?' not in client.get(f'/prints/{printed.id}').get_data(as_text=True)
    line, = embedded(page(client, project))['list']['lines']
    assert (line['have'], line['to_get']) == (3, 0)


class TestSheet:
    """The list on paper."""

    def sheet(self, client, project, show=''):
        html = client.get(f'/projects/{project.id}/sheet{show}').get_data(as_text=True)
        return ' '.join(re.sub('<[^>]+>', ' ', html.split('class="paper"')[1].split('</table>')[0]).split())

    def test_each_line_says_how_it_stands(self, client, project, sample_part, printed):  # noqa: F811
        gear, belt, shaft, nut = run_op('add_bought_items', {'project_id': project.id, 'items': [
            {'name': 'Gear', 'category': 'Shooter', 'need': 4, 'check_lab': False, 'note': 'Hex <bore>'},
            {'name': 'Belt', 'category': 'Shooter'},
            {'name': 'Shaft', 'category': 'Shooter', 'need': 3, 'unit': 'ft', 'check_lab': False},
            {'name': 'Nut', 'category': 'Shooter', 'check_lab': False}]}, SAM).items
        run_op('record_order', {'store': 'AndyMark', 'number': '77', 'lines': [{'item_id': gear.id, 'quantity': 3}]}, SAM)
        run_op('start_order', {'item_ids': [shaft.id]}, SAM)
        run_op('put_in_bin', {'kind': 'buy', 'id': nut.id, 'count': 1}, SAM)
        said = self.sheet(client, project)
        for words in ('Gear Hex &lt;bore&gt; 4 0 Buy 1, 3 on order AndyMark 77', 'Belt 1 0 Check the lab',
                      'Shaft 3 ft 0 Sam is ordering 3 ft', 'Nut 1 1 In the bin',
                      'Test Part Cut, Test Aluminum 1/8&#34; 1 0 Make 1', 'Hub 3D print 1 0 Print 1'):
            assert words in said, words
        assert '1 in the bins, 1 to check in the lab, 2 to make, 2 to buy, 1 on order' in said

    def test_only_what_is_in_the_bin_is_ticked(self, client, project):
        nut, _, spare = run_op('add_bought_items', {'project_id': project.id, 'items': [
            {'name': 'Nut', 'category': 'Shooter', 'check_lab': False},
            {'name': 'Gear', 'category': 'Shooter', 'check_lab': False},
            {'name': 'Spare', 'category': 'Shooter', 'check_lab': False}]}, SAM).items
        run_op('set_need', {'lines': [{'kind': 'buy', 'id': spare.id, 'need': 0}]}, SAM)
        run_op('put_in_bin', {'kind': 'buy', 'id': nut.id, 'count': 1}, SAM)
        html = client.get(f'/projects/{project.id}/sheet').get_data(as_text=True)
        ticked = {re.search(r'<td>(\w+)', row).group(1): 'class="ticked"' in row
                  for row in html.split('<tr>')[1:] if 'class="paper-box"' in row}
        assert ticked == {'Nut': True, 'Gear': False, 'Spare': False}

    def test_a_part_of_it(self, client, project, sample_part):
        run_op('add_bought_items', {'project_id': project.id, 'items': [{'name': 'Belt', 'category': 'Shooter'}]}, SAM)
        assert 'Belt' in self.sheet(client, project, '?show=check')
        assert 'Test Part' not in self.sheet(client, project, '?show=check')
        assert 'Belt' not in self.sheet(client, project, '?show=make')
        assert 'Belt' in self.sheet(client, project, '?show=nonsense')

    def test_not_for_strangers_or_projects_that_are_not_there(self, client, anon_client, project):
        assert client.get('/projects/999/sheet').status_code == 404
        assert anon_client.get(f'/projects/{project.id}/sheet').status_code == 302


def test_on_a_phone_the_menu_has_what_is_hidden_from_the_top(client, project):
    html = page(client, project)
    menu = html.split('dropdown-menu dropdown-menu-end">')[-1]
    assert 'data-bs-target="#partFormModal"' in menu and f'/prints/new?project_id={project.id}' in menu
    # Only there: the page with every project keeps its search on a phone
    assert 'class="mb-3" role="search"' in client.get('/').get_data(as_text=True)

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

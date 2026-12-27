"""The guides: public pages, plain Markdown, Claude's tools, and the files themselves."""
import html
import re

import pytest

from web.mcp.render import render
from web.ops import SOURCE_MCP, OpContext, OpNotFound, run_op
from web.routes.guides import GROUPS, START
from web.services.guide_service import FOLDER, GuideService

NAMES = sorted(path.stem for path in FOLDER.glob('*.md'))
MCP = OpContext(source=SOURCE_MCP)


def test_anyone_can_read_them_without_signing_in(anon_client):
    page = anon_client.get('/guides/')
    assert page.status_code == 200 and 'Shop standards' in page.get_data(as_text=True)
    assert anon_client.get('/guides', follow_redirects=True).status_code == 200
    assert 'Settings' not in page.get_data(as_text=True)      # nothing that needs signing in


@pytest.mark.parametrize('name', NAMES)
def test_each_is_a_page_and_plain_markdown(anon_client, name):
    page = anon_client.get(f'/guides/{name}').get_data(as_text=True)
    guide = GuideService.get(name)
    assert f'<h1>{guide["title"]}</h1>' in page
    assert '.md"' not in page.split('<article')[1].split('As Markdown')[0].rsplit('<p class="text-muted small', 1)[0]
    plain = anon_client.get(f'/guides/{name}.md')
    assert plain.mimetype == 'text/markdown'
    assert plain.get_data(as_text=True).startswith(f'# {guide["title"]}\n')


def test_the_index_says_when_to_read_each(anon_client):
    index = anon_client.get('/guides/index.md').get_data(as_text=True)
    assert 'Read only the guide you need' in index
    for guide in GuideService.list_guides():
        assert f'({guide["name"]}.md): {guide["when"]}' in index


def test_the_page_offers_the_start_file_then_every_guide_under_its_heading(anon_client):
    page = anon_client.get('/guides/').get_data(as_text=True)
    assert f'href="/guides/{START}.md" download="FPRO-GPRO.md"' in page
    copied = html.unescape(re.search(r'<textarea[^>]*>(.*?)</textarea>', page, re.S).group(1))
    assert copied == anon_client.get(f'/guides/{START}.md').get_data(as_text=True)
    for guide in GuideService.list_guides():
        if guide['name'] != START:
            section = page.split(f'id="group-{guide["group"]}"')[1].split('</section>')[0]
            assert f'href="/guides/{guide["name"]}"' in section


def test_an_old_start_file_sends_claude_to_the_newest():
    text = GuideService.get(START)['text']
    assert '`start-here` with `read_guide`' in text
    assert '.md)' not in text, 'A downloaded file needs whole addresses'


@pytest.mark.parametrize('name', ['nothing', '../CLAUDE', '..%2FCLAUDE', 'Standards', 'a/b', '.env'])
def test_nothing_else_can_be_read(anon_client, name):
    assert anon_client.get(f'/guides/{name}').status_code == 404
    assert anon_client.get(f'/guides/{name}.md').status_code == 404
    with pytest.raises(OpNotFound):
        run_op('read_guide', {'name': name}, MCP)


def test_claude_gets_the_list_then_one_guide_as_it_is_written(app):
    listed = render('list_guides', run_op('list_guides', {}, MCP), {})
    assert 'making-parts' in listed and 'Pick the way' not in listed
    assert GuideService.get('making-parts')['about'] not in listed      # for people
    text = render('read_guide', run_op('read_guide', {'name': 'standards'}, MCP), {})
    assert text == GuideService.as_markdown(GuideService.get('standards'))
    assert run_op('read_guide', {'name': 'standards.md'}, MCP).name == 'standards'


class TestFiles:
    """Rules for the guides themselves. If one fails, fix the guide (docs/usage/README-GUIDES.md)."""

    @pytest.mark.parametrize('name', NAMES)
    def test_each_is_short_enough_to_read_in_one_go(self, name):
        assert len(GuideService.get(name)['text']) < 6000, 'Split it in two'

    @pytest.mark.parametrize('name', NAMES)
    def test_links_go_to_guides_that_exist(self, name):
        links = re.findall(r'\]\(([^)]+)\)', GuideService.get(name)['text'])
        for link in links:
            assert link.startswith('https://') or link.removesuffix('.md') in NAMES, link

    @pytest.mark.parametrize('name', NAMES)
    def test_nothing_private_is_in_them(self, name):
        text = (FOLDER / f'{name}.md').read_text()
        assert not re.search(r'[\w.]+@[\w.]+\.\w+', text), 'An email address'
        assert 'cad.onshape.com/documents' not in text, 'A link to a document'

    def test_each_is_in_a_group_the_page_shows(self):
        for guide in GuideService.list_guides():
            assert guide['group'] in GROUPS or guide['name'] == START, guide['name']

    def test_each_has_its_own_place_in_the_list(self):
        orders = [guide['order'] for guide in GuideService.list_guides()]
        assert len(orders) == len(set(orders)) == len(NAMES)

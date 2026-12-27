"""The team's guides: Markdown files in guides/, for people and for Claude.

Each starts with a few ``key: value`` lines between two ``---``: its title, what it is
about (for people), when to read it (for Claude), its group and place in the list, and
whether it is still a draft.
"""
import re
from pathlib import Path
from typing import Dict, List

from web.services.errors import NotFoundError

FOLDER = Path(__file__).resolve().parents[2] / 'guides'
_NAME = re.compile(r'^[a-z]+(-[a-z]+)*$')

INTRO = ('How FPRO designs and makes parts, for people and for Claude. '
         'Read only the guide you need: each says when it is worth reading.')


class GuideService:

    @staticmethod
    def list_guides() -> List[Dict]:
        """Every guide, in order, without its text."""
        guides = [GuideService._read(path) for path in FOLDER.glob('*.md')]
        return [{key: value for key, value in guide.items() if key != 'text'}
                for guide in sorted(guides, key=lambda guide: (guide['order'], guide['name']))]

    @staticmethod
    def get(name: str) -> Dict:
        """One guide, its 'text' as Markdown."""
        # A name is letters and hyphens, so it can't lead to any other file
        path = FOLDER / f'{name}.md'
        if not _NAME.match(name) or not path.is_file():
            raise NotFoundError('Guide')
        return GuideService._read(path)

    @staticmethod
    def _read(path: Path) -> Dict:
        _, head, text = path.read_text(encoding='utf-8').split('---\n', 2)
        about = dict(line.split(': ', 1) for line in head.strip().splitlines())
        return {'name': path.stem, 'title': about['title'], 'about': about['about'],
                'when': about['when'], 'group': about['group'], 'order': int(about['order']),
                'draft': about.get('status') == 'draft', 'text': text.strip()}

    @staticmethod
    def as_markdown(guide: Dict) -> str:
        """A guide on its own, as Claude reads it."""
        draft = '\n\nDRAFT: a mentor has not agreed this yet.' if guide['draft'] else ''
        return f'# {guide["title"]}{draft}\n\n{guide["text"]}\n'

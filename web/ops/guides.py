"""Guide ops: the team's guides on making parts, and its shop standards.

The files are in guides/ and anyone can read them, at /guides (web/routes/guides.py).
"""
from typing import List

from pydantic import Field

from web.ops.core import NoInput, OpContext, OpInput, OpKind, OpOutput, op
from web.services.guide_service import INTRO, GuideService


class GuideSummary(OpOutput):
    name: str
    title: str
    about: str = Field(description='What it is, for people.')
    when: str = Field(description='When Claude should read it.')
    group: str
    draft: bool


class GuideList(OpOutput):
    intro: str
    guides: List[GuideSummary]


class Guide(OpOutput):
    """``text`` is the guide without its title, and ``markdown`` the whole of it."""
    name: str
    title: str
    draft: bool
    text: str
    markdown: str


class GuideRef(OpInput):
    name: str = Field(description='From list_guides, e.g. making-parts.')


@op(
    name='list_guides',
    description="The team's guides and shop standards, and when to read each. Read only those the work needs.",
    kind=OpKind.READ,
    input=NoInput,
    output=GuideList,
)
def list_guides(params: NoInput, ctx: OpContext):
    return {'intro': INTRO, 'guides': GuideService.list_guides()}


@op(
    name='read_guide',
    description='Read one guide. Start with making-parts before making or changing a part.',
    kind=OpKind.READ,
    input=GuideRef,
    output=Guide,
)
def read_guide(params: GuideRef, ctx: OpContext):
    guide = GuideService.get(params.name.removesuffix('.md'))
    return {**guide, 'markdown': GuideService.as_markdown(guide)}

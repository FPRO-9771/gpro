# Plan: One Guide for Everyone's Claude

Built: `guides/`, shown at https://cnc.fpro.team/guides. The guides are drafts until a mentor agrees them.
How it works and how to edit it: [README-GUIDES.md](../../docs/usage/README-GUIDES.md).

## Goal

A team member asks their own Claude for a part. Wherever they are and whichever account
they use, Claude follows the same current rules, takes the cheapest way, and the part
ends up in GPRO (ready for G-code) and in Onshape.

"Cheapest" means time, tokens and Onshape API calls.

## How it works

| Layer | What it holds | When Claude sees it |
|---|---|---|
| GPRO's connector instructions | Rules it must never miss, and "read making-parts first" | Every session, by itself |
| `list_guides`, `read_guide` | The guides, one at a time | When the work needs one |
| `/guides` | The same text | When a person opens it, or an AI without the connector |

## Decisions

| Question | Decision |
|---|---|
| GPRO or fpro.team? | GPRO: the connector people design with is already there, and its repository is public. This replaces the earlier plan for `get_guide` on fpro.team |
| Sign in to read? | No. Nothing in them is secret |
| Who edits? | The code team, in git |
| One long guide or several? | Several short ones, so Claude opens only what it needs. Shop standards are apart from how to make a part |

## To agree

- [ ] The values marked **(?)** in [standards.md](../../guides/standards.md)
- [ ] [hole-sizes.md](../../guides/hole-sizes.md), against the screws and drills in the shop
- [ ] The drills GPRO needs for that chart:

| Drill | For |
|---|---|
| 0.201" (#7) | #10 clearance, 1/4-20 tap |
| 0.177" (#16) | #8 clearance. Also covers the 0.1695", 0.172" and 0.175" holes on existing parts |
| 0.257" (F) | 1/4" clearance. Existing parts already use it |
| 0.159" (#21) | #10-32 tap; 0.156" is 0.003" small |
| 0.136" (#29) | If we tap #8-32: 0.14" is 0.004" big |
| #30, #20, #11 | The ones for rivets we use |

Which are in GPRO is on Settings > Tools.

Clearance sizes are standard ones: the free fit for #8 and #10, and the close fit for 1/4",
because that is what the team already draws. Tap sizes are the usual ones for aluminum.

**For Brian and the build coach:**

- [ ] #10 bolt holes: buy the #7 drill, or make the #9's 0.196" the standard? Imported 0.201" holes get no drill without the #7
- [ ] The F drill (0.257"), with its speeds and feeds
- [ ] The lines marked **(?)** in the robot guides: small screws and fuses chosen before the build guide; one
      assembly finished as the pattern; electronics in its own document; picture style agreed first; an early test PDF

## Next

- [ ] A shared home for the picture and PDF scripts, now only in the SVP project's files. Then say how to run them in
      [build-guide-pictures.md](../../guides/build-guide-pictures.md)

- [x] The start file is in GPRO (`guides/start-here.md`), downloaded from `/guides`; the page sorts the guides
      by who they are for
- [x] Let Claude upload to Onshape over MCP, with a person's yes each time
- [ ] Pilot: one student follows [setup.md](../../guides/setup.md) alone and makes a plate and a
      tube. Note time and calls, and what confused them
- [ ] Changes live without a deploy? A merged edit waits for one
- [ ] fpro.team's own connector instructions may be longer than the 2,048 characters Claude Code
      keeps: the calendar rules at the end are lost

## Open questions

- Which Claude app and plan does each designer have? Connectors and the Chrome extension
  depend on it.
- Is a shared library of FeatureScript features still wanted? It was planned
  before GPRO could send parts to Onshape. It would now be for bent or 3D parts only.

# Plan: One Guide for Everyone's Claude

**Status:** The library is built (24 December 2026): `guides/`, shown at
https://cnc.fpro.team/guides once deployed. The guides are drafts until a mentor agrees them.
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

## Decisions (24 December 2026)

| Question | Decision |
|---|---|
| GPRO or fpro.team? | GPRO: the connector people design with is already there, and its repository is public. This replaces the earlier plan for `get_guide` on fpro.team |
| Sign in to read? | No. Nothing in them is secret |
| Who edits? | The code team, in git |
| One long guide or several? | Several short ones, so Claude opens only what it needs. Shop standards are apart from how to make a part |

## To agree

- [ ] The values marked **(?)** in [standards.md](../../guides/standards.md)
- [ ] [hole-sizes.md](../../guides/hole-sizes.md), against the screws and drills in the shop
- [ ] Drills to add to GPRO for that chart:

| Drill | In GPRO? | Why |
|---|---|---|
| 0.201" (#7) | **No longer** (30 December). The #9, 0.196", is there, with settings for 1/8" aluminum sheet, 2 x 1 tube and 1 x 1 tube | #10 clearance, 1/4-20 tap |
| 0.177" (#16) | **Add** | #8 clearance. Also covers the 0.1695", 0.172" and 0.175" holes on existing parts |
| 0.257" (F) | **Add** | 1/4" clearance. Existing parts already use it |
| 0.159" (#21) | Yes, for 1/8" sheet and 2 x 1 tube | #10-32 tap; 0.156" is 0.003" small |
| 0.136" (#29) | Add if we tap #8-32 | 0.14" is 0.004" big |
| #30, #20, #11 | Add the ones for rivets we use | |

Clearance sizes are standard ones: the free fit for #8 and #10, and the close fit for 1/4",
because that is what the team already draws. Tap sizes are the usual ones for aluminum.

**Open since 30 December 2026, for Brian and the build coach:**

- [ ] #10 bolt holes: buy the #7 drill, or make the #9's 0.196" the standard? Imported 0.201" holes get no drill until then
- [ ] The F drill (0.257"), with its speeds and feeds
- [ ] The five lines marked **(?)** in the robot guides: small screws and fuses chosen before the build guide; one
      assembly finished as the pattern; electronics in its own document; picture style agreed first; an early test PDF

## Next

- [ ] A shared home for the picture and PDF scripts, now only in the SVP project's files. Then say how to run them in
      [build-guide-pictures.md](../../guides/build-guide-pictures.md)

- [ ] Deploy
- [x] The start file is in GPRO (`guides/start-here.md`), downloaded from `/guides`; the page sorts the guides
      by who they are for (27 December 2026)
- [x] Let Claude upload to Onshape over MCP, with a person's yes each time
- [ ] Pilot: one student follows [setup.md](../../guides/setup.md) alone and makes a plate and a
      tube. Note time and calls, and what confused them
- [ ] Changes live without a deploy? Today a merged edit waits for one
- [ ] fpro.team's own connector instructions are 2,540 characters, and Claude Code cuts them at
      2,048: the calendar rules at the end are lost

## Open questions

- Which Claude app and plan does each designer have? Connectors and the Chrome extension
  depend on it.
- Is a shared library of FeatureScript features still wanted? It was planned on 22
  December, before GPRO could send parts to Onshape. It would now be for bent or 3D parts only.

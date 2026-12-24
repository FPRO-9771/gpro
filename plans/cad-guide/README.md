# Plan: One Guide for Everyone's Claude

**Status:** Drafted 24 December 2026. Nothing is served yet. The draft guide is
[making-parts.md](making-parts.md).

## Goal

A team member asks their own Claude for a part. Wherever they are and whichever account
they use, Claude follows the same current rules, takes the cheapest route, and the part
ends up in GPRO (ready for G-code) and in Onshape.

"Cheapest" means time, tokens and Onshape API calls.

## How it works

One source, in git, served by the website. Nobody is sent a file.

| Layer | Where | What it holds | When Claude sees it |
|---|---|---|---|
| **1. Pointer** | The FPRO connector's instructions | A few must-follow rules, and "call `get_guide` before making a part" | Every session, by itself |
| **2. Guide** | `get_guide` tool on the FPRO connector | The full guide, one topic at a time | When the work needs it |
| **3. Tool facts** | GPRO's connector instructions and tool descriptions | How GPRO works: jobs, origin, tube sides | Every session with GPRO on |
| **4. Page** | `fpro.team/guides/...` | The same text as layer 2, for people | When someone reads it |

- **The source** is Markdown files in the `fpro-website` repository. Pushing to its `main`
  deploys, so an edit reaches everyone at their next session.
- **Each fact lives in one layer.** The guide says which route to take and what the shop's
  standards are. It doesn't repeat how GPRO's tools work.
- **`CLAUDE.md` files stay** for people changing the code. They are not for making parts.
- **Topics** to begin with: `making-parts`, `setup`. Later: `standards`, if it outgrows
  the first, and `onshape-by-hand`.

### Limits found

- **Claude Code cuts a connector's instructions at 2,048 characters** (seen 24 December
  2026). Whether other Claude apps do is not known, so treat it as the limit everywhere.
  - FPRO's are 2,540 characters: the calendar rules at the end are being lost now.
  - GPRO's were 2,920, so its safety rules were being lost. Fixed 24 December 2026: under
    2,000, rules first, with a test.
  - So: most important first, both under 2,000, and a test in each repository.
- **GPRO's tool list was about 27,600 tokens** for a student, mostly the operations schema
  repeated in several tools. Cut by about 70% on 24 December 2026. Claude apps that load tools only when needed pay less.
- **FPRO's tools are all for admins today.** `get_guide` must be open to anyone signed in;
  the `@tool` decorator already allows that.

### On each person's side

One Claude project, "FPRO CAD", with the FPRO and GPRO connectors on, and this as its
instructions, as a fallback:

> Before making or changing a part, call `get_guide` on the FPRO connector with topic
> `making-parts`, and follow it.

Then a new chat for each part.

## What the guide can't fix yet

The last step to Onshape needs a person. `check_onshape_upload` and
`upload_part_to_onshape` are off the MCP allow list, so Claude makes the part and the
person presses the **Onshape** button. Two choices:

| | For | Against |
|---|---|---|
| **Keep the button** | A person looks before it goes to Onshape. No call is spent by accident | One more step |
| **Let Claude upload** | "Make me this part" ends in both places | A loop could spend calls. Needs a daily limit, and Claude to ask first |

Suggested: allow the two that cost nothing (`check_onshape_upload`, `get_onshape_link`)
now, and the upload after a daily limit exists.

## Tasks

- [ ] Agree the draft: the route table, and the numbers under "Shop standards"
- [ ] A mentor checks [hole-sizes.md](../../docs/usage/hole-sizes.md) against the shop
- [ ] `fpro-website`: `get_guide`, the guide files, the page; instructions under 2,000
      characters, pointing at the guide first
- [x] GPRO: instructions under 2,000 characters, with a test
- [ ] Deploy GPRO: the live site has no tubes and nothing for Onshape
- [ ] Decide on uploading over MCP (above)
- [ ] Write the `setup` topic
- [ ] Pilot: one student follows `setup` alone and makes a plate and a tube. Note time and
      calls, and what confused them
- [ ] Move this folder's guide to `fpro-website` and leave a link here

## Open questions

- Which Claude app and plan does each designer have? Connectors and the Chrome extension
  depend on it.
- Whose Onshape calls does each route spend? GPRO's all come from its one key. Onshape's
  own MCP servers spend the signed-in person's.
- Is a shared library of FeatureScript features still wanted? It was planned on 22
  December, before GPRO could send parts to Onshape. GPRO now covers plates and tubes, so
  it would be for bent or 3D parts only.

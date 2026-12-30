# The Guides

How FPRO designs and makes parts, at **https://cnc.fpro.team/guides**. Anyone can read them without
signing in. Claude reads the same text.

| Address | What |
|---|---|
| `/guides` | The start file to download, then the list, as a page. **Send the team here** |
| `/guides/standards` | One guide, as a page |
| `/guides/standards.md` | The same as plain Markdown |
| `/guides/index.md` | The list as Markdown: give this address to an AI that isn't connected to GPRO |

## The start file

`guides/start-here.md` is what a team member gives Claude at the start of a new chat. They download it from
`/guides` as `FPRO-GPRO.md`, or copy its text. It has to work before GPRO is connected, so it says how to
connect, and its links are full addresses.

**Old copies look after themselves.** The file tells Claude to read `start-here` from GPRO first and go by
that. Keep that step in it.

## What goes where

Each fact has one home, so two places can't disagree.

| Kind | Home | Who changes it |
|---|---|---|
| How a chat starts, and getting connected | `guides/start-here.md` | Code team |
| How we make parts: which way, in what order, when to ask | `guides/` | Code team |
| What we prefer: units, sizes, screws, names, folders | `guides/standards.md`, `guides/hole-sizes.md` | A mentor decides, the code team edits |
| What is in the shop: materials, drills, end mills, speeds and feeds | GPRO, under Settings | Mentors |
| How GPRO's tools work, and rules Claude must never miss | GPRO's connector (`docs/architecture/README-MCP.md`) | Whoever changes the tools |
| How to change GPRO's code | `CLAUDE.md`, `docs/` | Code team |

## Changing a guide

1. Edit the file in `guides/`. Ask Claude Code, or use the pencil on GitHub.
2. Run `pytest tests/routes/test_guides.py`.
3. Open a pull request. For a standard, have the mentor who decided it look at it.
4. It is live **after the next deploy** (`docs/deploy.md`), not when it is merged.

## Adding a guide

Add `guides/<name>.md`, with a name of small letters and hyphens. It is listed by itself. It starts with:

```
---
title: Shop standards
about: The sizes, screws, stock, names and folders we use unless someone says otherwise.
when: Choosing any size, material, screw, corner or name that the person didn't give, or organizing an Onshape document.
group: shop
order: 4
status: draft
---
```

- **`about`** is what people see on the page: one plain sentence.
- **`group`** is who it is for: `team` (steps a person does), `shop` (sizes to look up), `robot` (designing
  a whole robot, and its build guide) or `claude` (how Claude works). The headings are `GROUPS` in `web/routes/guides.py`.
- **`when`** is how Claude decides whether to open it. Say what someone is doing, not what the guide has in it.
- **`status: draft`** shows a badge, and tells Claude it isn't agreed. Take the line out once a mentor agrees.
- **Link** to another guide by its file: `[Hole sizes](hole-sizes.md)`.
- **Keep it short.** The tests stop at 6,000 characters: split it, so nobody reads what they don't need.
- **It is public.** No names, email addresses, keys, or links to our Onshape documents. The tests catch some of these.

# MCP: GPRO in Claude

Anyone who can sign in to GPRO can add it to Claude (or another AI app that speaks the
Model Context Protocol) as a connector, and ask it to make, change and check parts, or
to look up and change materials, tools and cutting parameters. The connector address is `https://cnc.fpro.team/mcp`.

The instructions for people are https://fpro.team/connect, the one page for all the team's
connectors (in the `fpro-website` repo: "Offer a site in Claude" in its `docs/patterns.md`).
The card on the **Account** page links there. GPRO's name, address and description on that page
are in that repo's `fpro/site.py`.

It is built the way ScoutPro's is (that project's `docs/mcp.md`): a plain Flask route,
no MCP library and no second server.

## Files

```
web/mcp/
├── protocol.py   # The JSON-RPC messages a tools-only server answers; tools come from the op registry
├── render.py     # Input schemas made compact, and answers as Markdown
└── oauth.py      # GPRO as a small OAuth server: clients, codes and tokens, all signed values
web/routes/
├── mcp.py        # POST /mcp
└── oauth.py      # /.well-known/..., /oauth/register, /oauth/authorize, /oauth/token
templates/oauth/  # The "Allow" page and the "can't connect" page
tests/mcp/        # Sign-in, protocol, tool list and calls
```

## What Claude can do

Exactly the ops named in `web/ops/mcp_allowlist.py` (`README-OPS.md`, "The MCP allow
list"). No tool is written by hand:

- **The tool list** is `tool_definitions(SOURCE_MCP)`: each op's name, description and
  input schema, made compact (`compact_schema`). Mentors-only ops are left out for anyone who isn't a mentor.
- **A call** is `run_op(name, arguments, ctx)` with `source=SOURCE_MCP` and the
  signed-in user's `user_id`, `mentor` and `actor` ("Claude for Sam"). So it gets the
  same validation and errors as the site.
- **An op that isn't offered** (off the allow list, or unknown) is refused as an unknown
  tool. `run_op` would refuse it too.
- **What the caller got wrong** (bad input, a missing part, a broken rule) comes back as
  a tool result marked `isError`, in words Claude can read and correct.
- **Answers** are Markdown ("What a tool says", below).
- **To give AI a new ability**, add the op's name to the allow list. To take one away,
  remove it. Nothing here changes.

`INSTRUCTIONS` in `protocol.py` is what Claude is told about GPRO when it connects: to read the
`making-parts` guide before making a part (`docs/usage/README-GUIDES.md`), the
rules (check its own work, never guess a speed or feed, treat the shared library
with care), then how to make a part, then geometry. Claude Code cuts instructions at
2,048 characters, so a test keeps them under 2,000. Another keeps them from naming a tool
that isn't offered.

A user may make 120 calls a minute (`CALLS_PER_MINUTE`), so a runaway loop can't flood
a part. The count is in memory, which is right for one process.

`/mcp` is an ordinary Flask request in the one process, so a write through it is saved
to the bucket like any other (`web/db_backup.py`).

## What a tool says

Everything here is read by Claude, and most of it in every conversation, so it is short
and every tool says it the same way. `tests/mcp/test_render.py` holds the limits.

**Descriptions** (written on the op, in `web/ops/`):

1. One sentence, starting with a verb: what the tool does.
2. Then only what its fields can't say: "Only the fields sent change.", "for every part
   that uses it", "Mentors only.", "Lengths are inches."

**Fields:** say where an id comes from ("From list_tools."), what leaving it out does
("Default: the current season.") and what null does ("Null to clear."). Don't repeat the
name, the type, the choices or the range: the schema has them. General facts about GPRO
go in `INSTRUCTIONS`, once.

**The operation schema** is the largest thing in the list, so only `update_job` and
`save_part_jobs` carry it. The preview and validate tools point at those two for the shape
of unsaved work. What is sent is still validated in full.

**Answers** (`render.py`):

| What | How |
|------|-----|
| A record | `key: value` lines, leaving out what is empty |
| A list | A table, leaving out columns that are all empty |
| A part or job, read | In full. Each operation is a line of JSON without its defaults, the shape `update_job` takes back |
| A part or job, after a write | A summary: ids, settings, and how many operations or points |
| `list_materials` | Which tools have cutting parameters; `get_material` has the numbers |
| `update_cutting_params` | Only the rows that changed |
| Validation | A verdict, then a line per error or warning with the ids it is about |
| A drawing | The SVG without its grid, axis numbers, sequence numbers and path vertices. More than four holes from one point are drawn as two at opposite corners, with `data-count`. `detail: 'full'` gives the whole SVG, but one over 20,000 characters answers with its estimated size instead, for Claude to ask the user; `'full_confirmed'` then draws it |

A new op with a flat answer needs nothing: `_record` renders it. Add a renderer only for
one that is nested or wordy. The web pages and the JSON API are not affected.

### Onshape

Looking around is free: `browse_onshape` finds documents, and parts by name; `get_onshape_document` lists a document's
tabs, their folders and their parts. Both read GPRO's saved copy. `add_onshape_document`
adds one document to it from its link, or loads one that is listed, for up to 4 calls. `load_onshape_document` loads
one, or refreshes it for a mentor, for 2. The whole list of documents only a person can refresh.

Adding, loading, uploading and updating spend the team's limited calls, so they are refused without `approved_calls`
(`NeedsApproval` and `require_approval` in `web/ops/onshape_usage.py`: use both on any op that spends calls), and an update that would undo someone's work in Onshape is refused
until it names it (`web/ops/onshape_export.py`, `plans/onshape-json/sync.md`). What Claude is told, warnings first, is
in `web/mcp/render.py` ("Onshape"). A search that finds nothing points Claude to `add_onshape_document`.

### 3D printed parts

`list_printed_parts` and `get_printed_part` let Claude see them: name, size, page, and whether the model may be out of
date as of the last check. With a person's yes to the calls, `check_printed_parts` looks for changes (1 a document) and
`add_printed_parts` gets or updates any number of one tab's parts (2 a tab). The cheapest way to update many:

1. `load_onshape_document` with `refresh`, so GPRO has the tabs' change ids and the parts' ids as they are now.
2. For each tab, `list_prints_of_onshape_tab` (free) says which print is which part. Send those `onshape_id`s, and no
   others, to `add_printed_parts`. Parts already in GPRO keep their names, places and pages.

**A file someone sent** needs no Onshape: `start_model_upload` gives an address, and Claude sends the STL or STEP file
to it with `curl` (`README-PRINTING.md`, "From a file"). That takes an app with a shell that can reach GPRO, such as
Claude Code. For any other, the answer has a page to give the person, filled in but for the file.

Making the print file, printing and removing a part are a person's.

### Sorting parts

Claude can make and rename projects and move parts of both kinds between them (`create_project`, `update_project`,
`move_parts`). It can't delete a project. How to name them is in the tools and in `guides/standards.md`.

### A project's page

Claude can write a project's description and links, and its build list: what is needed, what to buy, and orders a
person has placed, from a pasted confirmation say. It can do all that a person can on the list: say what is in a bin, what
came, start an order, and undo. It can't see a bin, so the tools and `guides/project-list-for-claude.md` tell it to write
down only what the person said. An order it starts is the person's (`OpContext.person`), and they can finish it on the page. What it does is
in each line's history as "Claude for Sam".

It can list a project's documents, rename, remove and put them back, and get an address to send a file to, like
`start_model_upload`. It can't go back to an older version. It can't read one:
their addresses open for a signed-in person. The access token carries the person's fpro.team pass for this.

### Not built yet

- **A picture of the part.** Claude gets the drawing as SVG text (`preview_part`).
  Turning it into a PNG needs a library that draws SVG; none is installed, and Cairo
  needs a system package the source build doesn't have. Choosing one is open
  (`plans/mcp-access.md`).
- **G-code.** `generate_gcode` and the downloads are off the allow list until that is
  decided. An op that returns a file would be refused over MCP in any case.
- Version checks, undo, comments and live updates in an open editor arrive with
  `plans/foundation.md`.

## How signing in works

MCP has no credentials of its own. GPRO is a small OAuth server
(`web/mcp/oauth.py`, `web/routes/oauth.py`) in front of its ordinary sign-in
(`web/auth.py`, `README-SERVER.md`):

1. Claude calls `/mcp`, gets a 401, and reads `/.well-known/oauth-protected-resource`
   and `/.well-known/oauth-authorization-server`.
2. Claude registers itself at `/oauth/register` and opens `/oauth/authorize` in the
   person's browser.
3. If they aren't signed in to GPRO, they go to fpro.team to sign in and come back.
4. A page asks whether the app may use GPRO as them. **Allow** sends Claude a code,
   which it swaps at `/oauth/token` for an access token (1 hour) and a refresh token
   (30 days).

- **Nothing is stored.** Client ids, codes and tokens are values signed with
  `SECRET_KEY`, each kind under its own salt. Changing `SECRET_KEY` disconnects
  everyone.
- **fpro.team is asked again every hour.** The tokens carry who the person is, and a pass
  from fpro.team that outlives their browser (`lasting_pass` in `web/fpro_sign_in.py`).
  When Claude renews its access token the pass is shown to fpro.team. So someone who was
  switched off, or is off the team, is out within the hour, and a changed role shows by
  then. Signing out of the site does not disconnect Claude. While fpro.team can't be
  reached, Claude carries on.
- **Only `claude.ai`, `claude.com`, `chatgpt.com` and programs on the person's own
  computer** (Claude Code) can be sent a code.
- **The Allow page is the consent.** Someone already signed in to GPRO who is sent an
  authorize link gets nothing handed over until they press Allow, and the session
  cookie is not sent with a form posted from another site.
- The code goes back with `iss` (RFC 9207), which ChatGPT needs. ChatGPT is untried.
- There is nothing to set up.

## Tests

`tests/mcp/test_render.py`: the length limits, the schemas and each kind of answer.

`tests/mcp/test_mcp.py`: the sign-in from registration to refresh, the protocol
messages, the tool list being the allow list (less mentor ops for a student), every
op off the allow list being refused, and the call limit. Policy on the allow list
itself is in `tests/ops/test_core.py`.

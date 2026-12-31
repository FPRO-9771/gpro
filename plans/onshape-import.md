# Plan: Onshape → G-code

**Status:** **It works on real flat plates** (22 December 2026). A rough version of the
whole path runs locally: browse the team's parts in GPRO, click one, get jobs and
G-code. Nothing has been cut from it. Not yet tried: pockets, tubes, splines.

This is the only plan for Onshape to G-code; [onshape-json/](onshape-json/README.md) goes
the other way. On 22 December 2026 it replaced two that overlapped:
`onshape-to-gcode.md` (branch `claude/compassionate-ritchie-qui9gg`, never merged) and
the earlier version of this file. [dxf-import.md](dxf-import.md) is the fallback.

## Goal

A student draws a part in Onshape and gets G-code from GPRO without retyping a single
coordinate:

```
Onshape part ──► A. get the data ──► B. turn it into ──► C. import wizard ──► part screen ──► G-code
                   (Onshape API)       jobs and ops        (only the choices     (check it)     (download)
                                                            GPRO couldn't make)
```

| Stage | What | Status |
|---|---|---|
| **A** | Read a part's geometry from an Onshape link | Works on flat plates; pockets, tubes and splines to check |
| **B** | Work out how real parts become jobs and operations | Rough rules work on 11 real parts |
| **C** | Pick a part in GPRO, answer only the open questions, get a Part | Rough: one page, asks name, category and material |
| **D** | An Onshape Library that browses the team's parts inside GPRO | Rough version works: folders like Onshape's, from saved files. **Now the main way in**, ahead of pasting a link |

## Where we are

- [x] Read Onshape's API guides and its published specification.
- [x] `scripts/onshape_probe.py`: Onshape link in, geometry and likely operations out.
- [x] API key in `.env` (`ONSHAPE_ACCESS_KEY`, `ONSHAPE_SECRET_KEY`). It was meant to be
      read-only but **can also write** (found 23 December 2026). Make a read-only one
      before this is deployed.
- [x] Run it on real plates.
- [x] Rough test of the whole idea, from library to G-code (below).
- [ ] Look over the imported parts with someone who knows them, then **cut one in scrap**.
- [ ] Run it on a part with a pocket or counterbore, a tube, and one with a spline.
- [ ] Decide: build it properly, or DXF.

### The rough test (22 December 2026)

11 real parts from `Robot 2026` and `Test_Cut` were read and turned into jobs with no
numbers typed. Their cut jobs all make G-code; drill jobs do once the drill and its
settings are in GPRO. What we learned:

- **Listing is cheap but slow.** One call lists every part in a document, with links to
  pictures. For `Robot 2026` that is 426 parts, and it took over a minute. So GPRO must
  browse a saved copy, as planned, but refreshing costs 2 calls a document, not 1 per
  Part Studio.
- **Each picture is a separate request.** All 426 would be 426 requests. Whether they
  count against the yearly allowance is not confirmed; assume they do.
- **Material is not set:** 3 of 426 parts have one. The student always has to choose.
  Offering only sheets of the right thickness makes it a short list.
- **Names don't help much.** Most parts are called "Part 1", so the library shows the
  Part Studio's name. Bought parts (motors, gears, WCP and REV items) and old copies
  fill the list. A real version needs a way to show only what the team machines.
- **The part can't sit at 0,0.** GPRO refuses a cut that goes past zero, and an outside
  cut always does. The import leaves a 0.5" border of stock.
- **Small round holes are drill holes.** The first version milled any hole without an
  exact drill, which was wrong. Now every round through-hole up to 0.27" becomes a drill
  job. A drill is chosen if it is at most 0.01" over or 0.003" under the hole; if not,
  the job has no drill and GPRO won't generate it until someone picks one.
- **We are short of drills.** Nothing suits 0.1695", 0.172", 0.175" or 0.257" holes, which
  are common on team parts. The 0.201" drill has no settings for 1/8" aluminum.
- **Validation misses a drill with no settings** for the material: the job looks fine
  until G-code is made, then fails. To fix in GPRO generally.
- **An end mill needs room.** One nearly as wide as the hole just plunges, so the import
  uses a mill at most 80% of the hole.
- **Only FPro's documents.** Documents owned by anyone else are never kept, and a
  student can only open what is in the copy.

### Hole patterns (23 December 2026)

The import groups drilled holes into rows and grids (`find_patterns` in
`src/pattern_expander.py`), which are easier to edit and are drilled by a loop. The
Baseplate went from 1,178 holes listed one by one to 33 rows, and its drill program from
11,789 lines to about 1,000, with the same holes at the same depths. Bolt circles
stay single holes, and so do milled circles. Not tried on the machine yet.

Re-importing the Baseplate also showed an engine bug, now fixed: a path made mostly of
arcs and drawn clockwise was cut on the wrong side of its line. Parts typed in by hand
could have it too. Every part read from Onshape so far has since been measured, tool
path against outline.

### The folder view (23 December 2026)

The library now opens on FPro's top level and is browsed like Onshape: folders, then
documents, then parts, with a trail back up and a search over a folder or everything.

- **Copying all of FPro's folders took 10 calls** and about five seconds: 97 documents in
  4 folders. It is a button for mentors.
- **A document's parts load the first time someone presses Load Parts,** then stay. Only
  a mentor can refresh them. If the document changed, geometry read before is dropped.
- **Pictures come only when asked for,** at most 40 at a time, and never for bought parts.
- **Hiding a folder** hides everything in it from everyone but mentors, by any route. A
  document that is not in a folder can't be hidden: move it into one in Onshape.
- **Folder names come from a call that Onshape's site uses but its published API doesn't
  list** (`/globaltreenodes/folder/{id}`). Without it, only the names are lost.
- A folder with no documents in it, at any depth, doesn't show.

**Now a tab of the Parts page** (later the same day), not a page of its own: GPRO and Onshape
look alike, in two colours, with one search over both. Lists stay apart because Onshape's
would bury GPRO's: `Robot 2026` alone has 425 parts, 320 of them bought. Those are folded
away by name, and a Part Studio with several parts is one row.

**A part's page says what the part is** even if GPRO can't import it: size, a drawing of each
flat face, and its holes. It comes from the geometry already read, so it costs no more calls.

The rough code: `src/onshape_geometry.py`; `onshape_client.py`, `onshape_library.py` (the
copy) and `onshape_service.py` (part to jobs) in `web/services/`; `web/ops/onshape.py`;
`web/routes/onshape.py`; `templates/onshape/`; `static/js/onshape.js`. Before real use it
needs: tables in the database in place of files under `output/` (they don't last on
Cloud Run), a longer way to load big documents than one web request.
Requests are signed, and calls are counted and limited by person, since 24 December 2026
(`web/services/onshape_usage.py`).

## Decisions

Where the two old plans differed, this is what we go with.

| Question | Decision |
|---|---|
| API or DXF? | API first: depths are included and there is no export step. DXF is the fallback. |
| API key or student sign-in (OAuth)? | One read-only API key. Sign-in adds work and no extra calls: a private app's calls all count against its owner. |
| Review screen on every import? | No. A simple part goes straight to the part screen, which already shows the result live. The wizard appears only for questions GPRO can't answer. |
| Workspace or version? | Whichever the link points at. Record the microversion that was read. |
| Origin | 0.5" of stock left of and below the part's outline, changeable in the wizard. |
| Re-import when the design changes? | GPRO says that it changed, and never overwrites a student's edits by itself. |
| Available to Claude over MCP? | Not to start with: each read spends shared quota. |
| Findings | Written in this file, not in separate notes. |

**Out, for now:** writing back to Onshape; assemblies; listing GPRO in the Onshape App
Store; Onshape's own FeatureScript MCP server (it spends the same quota).

---

## A. Get the data

### The call

`GET /partstudios/d/{did}/{wvm}/{wvmid}/e/{eid}/bodydetails` returns every part in the
Part Studio in one call. A link
`cad.onshape.com/documents/{did}/w/{wid}/e/{eid}` holds all the ids it needs (`v` in
place of `w` for a version). For each part it gives:

- **Name and material,** if a material is set in Onshape.
- **Faces:** surface type (plane, cylinder, cone...), area, and loops marked outer or
  inner. Each loop lists its edges with a direction flag.
- **Edges:** line, circle, ellipse or spline, with start, quarter, mid and end points.
  Circles have a centre and radius; arcs have fields for sweep and direction. The
  specification has control points and knots for splines.
- **The microversion:** the exact state that was read.

Lengths are in **metres**, says the specification.

### The script

```bash
python scripts/onshape_probe.py "ONSHAPE LINK"
```

It flattens the largest flat face to X and Y in inches, joins the edges of each loop,
measures thickness and depths, and names the likely GPRO operation. `--part` picks one
part and `--face` another face (for tubes). Responses are saved in `output/onshape/`
(not in git) and reused, so looking again costs no call.

### What to check

Everything above comes from the specification. A real part has to confirm it:

- [x] The call works with our account's key.
- [x] **Units:** metres. Real parts come out at round sizes (100 mm, 1.125", 1/4" thick).
- [x] **A round hole:** one full circle.
- [x] **A rounded corner:** right radius, right direction.
- [x] **Loop order:** Onshape's direction flags join the edges end to start.
- [ ] **Depth:** the pocket or counterbore's floor and depth are right. Do chamfers,
      countersinks and filleted edges confuse it?
- [x] **Thickness** matches the stock (1/8" and 1/4" sheet).
- [x] **A tube:** every face with holes is there, each side its own face with its holes one
      wall deep. A tube is now imported a side at a time: [tubes.md](tubes.md).
- [ ] **A spline:** is there enough to approximate it?
- [x] **Material:** does the team set it? Almost never.
- [ ] **Quota:** what Onshape shows as used after these calls.

### Call limits

| Onshape plan | Calls a year |
|---|---|
| Free, Standard, EDU Student | 2,500 per user |
| EDU Educator | 2,500 per classroom |
| Professional | 5,000 per user |
| EDU Enterprise | 10,000 |

Only successful calls count. When they run out, Onshape answers 402 until the cycle
resets; more can be bought. There are also short-term limits (429), not published.
This is why a search box must never be wired straight to Onshape.

### If it fails

No usable geometry, no API access on our plan, or too few calls: build
[dxf-import.md](dxf-import.md). B and C still apply; only "get the data" differs. We
don't fetch DXF *through* the API: that is undocumented, and forum reports of it are
about sheet metal or failures.

---

## B. Work out how real parts become jobs

Take 5–10 real team parts: a plain plate with holes, lightening cutouts, slots, a part
drawn in mm, a pocket, a spline if any exist, a tube.

| Onshape | GPRO | What may need a person |
|---|---|---|
| Outer loop of the cutting face | `line` path, `exterior` | Lead-in side |
| Inner loop, round, through, up to 0.27" | `drill` point in a drill job | Which drill, if none suits |
| Inner loop, round, bigger or part-way down | `circle` in the cut job | Which end mill? |
| Inner loop, regular hexagon, point-up | `hexagon` | — |
| Hexagon at another angle | `line` path, `interior` | — |
| Any other inner loop | `line` path, `interior` | — |
| Rounded corner between two lines | `straight` point with `corner_radius` | — |
| Other arcs | `arc` point, by radius | — |
| Evenly spaced holes | `linear` or `grid` point | — |
| Walls that stop part-way down | `depth` on that operation | See pockets, below |
| Spline | Not supported | Approximate with arcs or lines, or refuse? |

**Pockets.** An operation can already stop at a `depth`, which is enough for a
counterbore the tool can cover in one lap. The tool only follows the outline, though:
nothing clears the middle of a wider pocket. **That is an engine to-do, not a blocker**
(decided 22 December 2026; listed in [README.md](README.md) under "Engine: what is
left"). Import goes ahead without it: the rest of the part comes in as normal, and a
wide pocket is flagged so nobody cuts it expecting a clean floor. Once the engine can
clear pockets, the importer uses that and the flag goes.

**Also to settle:**

- **Angle.** A part drawn at an angle in Onshape arrives at that angle. Turn it so its
  longest straight edge lies along X, or ask?
- **Stock size:** the part's outline plus a margin, or what the student has.
- **Jobs:** one drill job per drill size, then a cut job per end mill, with the outer
  profile last so the part stays held.
- **Material:** match Onshape's material and thickness to a GPRO material.
- **Tolerance** for matching a hole to a drill.

**Done when:**

- [ ] Each part has its saved response and the operations it should produce, in
      `tests/fixtures/onshape/`. **The GPRO repo is public:** take out document ids and
      names, and check the team is happy for each part to be public.
- [ ] The rules, defaults and list of questions only a person can answer are written
      here. That list is the wizard's screens.

---

## C. The import wizard

1. **Paste a link** on the parts home screen ("New Part from Onshape"). If the Part
   Studio has several parts, pick one from small drawings.
2. **GPRO reads and maps it,** with a best guess for each thing it can't be sure of.
3. **Only screens with open questions are shown,** with the features in question
   highlighted on the drawing. "Accept all guesses" is always there. A simple part
   shows none.
4. **The Part is created** and opens on the part screen, where everything is editable.

### Screens, each shown only when needed

- **Material and stock:** material missing or unmatched; stock size and origin.
- **Face:** a tube, or a part with features on more than one side.
- **Drill holes:** "These 7 holes are 0.172". Are they drill holes, and which drill?"
  Asked once per hole size, when no drill in GPRO is an exact match.
  - Offers the closest drills, each with how far off it is: "0.1875", 0.016" bigger";
    "0.156", 0.016" smaller: a bolt may not fit".
  - The best guess is already picked, when there is a close one.
  - Other answers: "mill them instead", or "we need to get this drill", which leaves the
    job without one.
  - Says when a drill has no cutting settings for the material.
  - Could check against the shop's chart, [hole-sizes.md](../guides/hole-sizes.md)
    (draft): "0.172" isn't one of our sizes. Did you mean a #8 hole, 0.177"?"
  - An exact match is not asked about. Until this is built, the import picks a close
    drill or leaves it blank with a warning.
- **Tools:** several end mills would work, or none fits a cutout's corner.
- **Jobs:** one cut job, or cutouts and profile apart?
- **What GPRO can't cut as drawn:** splines, wide pockets, holes smaller than any tool.
  Approximate, skip or cancel. Never dropped silently.
- **Summary:** jobs, tools and counts, only if something was asked.

### Built from

- **Onshape client** (`web/services/onshape_client.py`): the only place that calls
  Onshape. Counts every call and turns its errors into GPRO's.
- **Geometry reader** (`src/`, no web imports): response → flat loops with depths.
  Starts from the script's code.
- **Mapping service** (`web/services/`): loops → operations and questions. Knows
  nothing about Onshape, so DXF import can use it.
- **Ops** (`web/ops/onshape.py`): `read_onshape_part` (saves nothing) and
  `import_onshape_part`.
- **Wizard drawing:** `static/js/part-editor-preview.js`.

### Tasks

- [ ] API key as a Cloud Run secret (`docs/deploy.md`). Onshape calls plain key sign-in
      fit for local testing only, so the server signs its requests.
- [x] Onshape client, with a table of calls made.
- [ ] Geometry reader and mapping service, tested on B's fixtures.
- [ ] Source on the Part: link ids, microversion, when (migration).
- [ ] Ops, then the wizard, starting with the no-questions path.
- [ ] "Changed in Onshape since import" check (one call, only when asked).
- [ ] Docs: `docs/usage/` how-to; `docs/architecture/`; the key in `docs/deploy.md`.

---

## D. The Onshape tab

A page listing the team's Onshape parts, with search and an Import button on each. It
reads **a copy kept in GPRO's database**, so browsing costs no calls.

- Tables for documents, Part Studios and parts: ids, name, thumbnail, last refreshed.
- **Refresh is a button,** never on page load or a timer.
- A mentor picks which folders or documents are copied (this season's robot), not
  everything the key's owner can see.
- A mentor page shows calls used against the limit, with a warning near the end.

| Action | Calls (estimate) |
|---|---|
| Refresh the document list | 1 per page of results |
| Add one document by its link, with its parts | 3, or 4 if its folder is new to GPRO |
| Refresh one document's parts | 2, plus 1 per new picture |
| Import a part, or check it for changes | 1 |

Calls it would use: `GET /documents`, `GET /documents/d/{did}/{wvm}/{wvmid}/elements`,
`GET /parts/d/{did}/{wvm}/{wvmid}?withThumbnails=true`. Onshape webhooks don't
count against the quota and might keep the copy fresh; not looked into.

## Later

- Update a GPRO part from its changed design, keeping hand edits where possible.
- Several parts at once from one Part Studio.

## Open questions

- **Whose key in production?** Every GPRO user would see what that account can see, and
  the calls are that account's. Which account, and what plan is it on?
- **Configurations:** a part with several sizes under one link. Import the one in the
  link, or ask?
- **When the calls run out mid-season:** buy more, or DXF for the rest of the year?

## Sources

- API specification: https://cad.onshape.com/api/openapi
- Part Studios: https://onshape-public.github.io/docs/api-adv/partstudios
- Import and export: https://onshape-public.github.io/docs/api-adv/translation
- Limits: https://onshape-public.github.io/docs/auth/limits
- API keys: https://onshape-public.github.io/docs/auth/apikeys
- OAuth: https://onshape-public.github.io/docs/auth/oauth
- Education plans: https://www.onshape.com/en/education/plans
- Forum, on DXF through the API:
  [flat pattern fails](https://forum.onshape.com/discussion/30834/dxf-flat-pattern-export-via-partstudios-translations-fails-with-generic-1-failed-to-translate),
  [STEP works, DXF does not](https://forum.onshape.com/discussion/24791/rest-api-exporting-a-part-to-step-works-but-exporting-to-dxf-does-not),
  [sketch as DXF](https://forum.onshape.com/discussion/12104/how-to-export-sketch-as-dxf-using-the-api)
- Forum, [quota used up by an MCP server](https://forum.onshape.com/discussion/comment/132894/)

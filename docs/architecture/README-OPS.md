# Ops Architecture

An **op** is one thing GPRO can do: list materials, save a part's jobs, generate G-code.
Every op is declared exactly once, in `web/ops/`, in the same shape. The web pages, the
JSON API and the MCP server (`README-MCP.md`) are all thin callers of the same ops.

```
 HTML form posts ─┐
 /api/ops/<name> ─┼─▶ run_op(name, input, ctx) ─▶ handler ─▶ web/services/ ─▶ DB / G-code engine
 POST /mcp      ──┘        │
                           └─ allow list · input validation · error reporting · output shaping
```

## Files

```
web/ops/
├── core.py          # The funnel: op() to register, run_op() to execute, errors, policy check
├── mcp_allowlist.py # The one place that says what AI may do
├── web_adapter.py   # How Flask routes call ops (run_web_op, flash_op, form_data)
├── operations.py    # The shape of a job's operations (models only, no ops)
├── build_list.py    # what a project needs, has and has on order; things to buy, bins, carts and orders
├── parts.py         # seasons, projects, categories; list/get/create/update/move/duplicate/delete part
├── jobs.py          # get/create/update/move/reorder/delete job, save_part_jobs
├── documents.py     # a project's documents, which fpro.team keeps
├── gcode.py         # preview, validate, cutting params, generate, download (job and part)
├── library.py       # materials, tools and the cutting parameter table
├── settings.py      # machine and general settings
├── guides.py        # the public guides: list_guides, read_guide
├── onshape_export.py # upload a part to Onshape, and its link
├── onshape_usage.py # Onshape calls: how many are left, who used them, the limits; `spending`
├── print_runs.py    # sending prints to a printer; the print helper's own ops (none for AI)
├── printers.py      # the team's 3D printers (changed by mentors; none for AI)
└── printing.py      # 3D printing: parts to print, slicing, print files (AI may look at the parts and get their models)
```

## The shape of an op

```python
@op(
    name='get_part',                                      # snake_case verb_noun, unique
    description='Get one part with all of its jobs, in run order, and their operations.',
    kind=OpKind.READ,                                     # read | write | destructive | output
    input=PartRef,                                        # pydantic OpInput subclass
    output=Part,                                          # pydantic OpOutput subclass
)
def get_part(params: PartRef, ctx: OpContext):
    return require(PartService.get(params.part_id), 'Part')
```

- **Handlers hold no business logic.** They call a service and translate "nothing came
  back" into an op error. Logic lives in `web/services/`.
- **Services report failures by raising** `NotFoundError`, `InvalidError` or
  `ConflictError` (`web/services/errors.py`). `run_op` turns each into the matching op
  error, so a handler doesn't catch them.
- **Input models** extend `OpInput`: unknown fields are rejected, and every field must
  have a `description`.
- **Output models** extend `OpOutput`. A handler can return an ORM object, a dict or a
  model; the funnel shapes it into the output model. Always an object, never a bare list.
- **Update ops** change only the fields that were sent.
- These four things (name, description, input schema, output schema) are exactly an MCP
  tool definition. `Op.tool_definition()` exports it.

## The two funnels

**`op()` is the only way to register an op.** It raises at import time if the definition
doesn't meet the standard: bad name, duplicate name, missing description, input or output
that isn't a typed model, or an input field with no description. A malformed op can't be
exposed because the app won't start.

**`run_op(name, raw_input, ctx)` is the only way to execute an op.** In order:

1. Look up the op (`OpNotFound` if unknown).
2. Check the allow list for `ctx.source` (`OpDenied`), and that the caller is a mentor
   if the op is `mentor_only` (`OpDenied`).
3. Validate the input against the input model (`OpInvalid`, with per-field details).
4. Call the handler. A `ServiceError` it raises becomes the matching op error.
5. Shape the result into the output model.

| Error | Code | HTTP | Meaning |
|-------|------|------|---------|
| `OpInvalid` | `invalid_input` | 400 | Bad input, a broken rule (service `InvalidError`), or the record isn't in a state the op needs |
| `OpDenied` | `denied` | 403 | This caller may not run this op: not on the MCP allow list, or mentors only; or has to sign in again (service `DeniedError`) |
| `OpNotFound` | `not_found` | 404 | Unknown op, or a record it refers to doesn't exist (service `NotFoundError`) |
| `OpConflict` | `conflict` | 409 | Blocked by other data, e.g. material in use (service `ConflictError`) |
| `OpError` | `failed` | 400 | The G-code engine refused; message is the engine's |

## The MCP allow list

`web/ops/mcp_allowlist.py` holds one set of op names, `MCP_ALLOWED_OPS`.

- The web UI (`SOURCE_WEB`) can run every op.
- MCP (`SOURCE_MCP`) can run only the names in the set. Anything else is left out of
  `tool_definitions(SOURCE_MCP)` and refused by `run_op`.
- **New ops are denied to MCP until added to the set.** The diff of that file is the
  full record of what AI gained or lost.
- The source is set by the transport adapter, never by the caller.

`tool_definitions(SOURCE_MCP)` plus `run_op(name, args, OpContext(source=SOURCE_MCP))` is
everything the MCP server uses (`web/mcp/protocol.py`, `README-MCP.md`).

## Who is calling

`OpContext` carries the caller: `source`, and for a signed-in user `user_id`, `actor`
(their name) and `mentor`. `run_web_op` fills these from the session (`web/auth.py`), so
a handler never reads the session itself.

An op registered with `mentor_only=True` is refused unless `ctx.mentor` is true: changing 3D
printers and Onshape limits, and seeing who used the Onshape calls. None is on the MCP allow list, and
a test holds that. There are no ops about people: they are kept on fpro.team (`README-SERVER.md`).

## Callers

### JSON API (`web/routes/api.py`)

| Route | Purpose |
|-------|---------|
| `GET /api/ops` | Every op as a tool definition |
| `POST /api/ops/<name>` | Run an op; JSON body is the op's input |
| `GET /api/ops/<name>?...` | Same, for `read` and `output` ops only, input from the query string (so downloads work as links) |

Responses: `{"status": "ok", "data": <output>}` or
`{"status": "error", "message": ..., "code": ..., "details": [...]}`. An op whose output is
a `FileOutput` (G-code ZIP) is sent as a file download.

From JavaScript: `await API.op('update_part', {part_id, name})` returns the output
or throws with the error message. A third argument, `{signal}`, takes an `AbortSignal`
to cancel a call that a newer one replaces. `API.opUrl(name, params)` builds a GET link.

### Pages and forms (`web/routes/parts.py`, `settings.py`, `main.py`)

Page routes read through `run_web_op(name, data)` and pass the output models to
templates. Form posts use `form_data(...)` to collect fields and `flash_op(name, data,
'Saved')` to run the op and flash success or the error. Number and checkbox parsing is
done by the op's input model, not by the route.

## Parts and jobs

| Op | Kind | MCP | What |
|----|------|-----|------|
| `list_seasons`, `list_projects`, `list_categories` | read | allow | Lookups for filing parts. `list_seasons` also gives `current_season_id`; `list_projects` what is in each, for every season unless `season_id` is sent |
| `create_project`, `update_project` | write | allow | `update_project` renames it, moves it to another season with its parts, and sets its description, links (all of them at once) and whether its parts are counted |
| `get_project` | read | allow | Its description and links |
| `delete_project` | destructive | deny | Only when it is empty |
| `move_parts` | write | allow | Parts to cut and to 3D print, and things to buy, any number, to another project or category: all or none. They keep their dates |
| `suggest_onshape_place` | read | deny | The project and category an Onshape part most likely belongs in. Fills in the import forms |
| `create_season`, `set_current_season`, `rename_category` | write | deny | Shop-wide |
| `list_parts` | read | allow | The parts of one project, or of one season (the current one by default), by category then name, without jobs |
| `get_part` | read | allow | A part with its jobs in run order and their operations |
| `create_part`, `update_part`, `duplicate_part` | write | allow | `category` is a **name**: matched ignoring case, created if new. `project_id` is from `list_projects` and never guessed: `create_part` needs it. `duplicate_part` can copy into another project |
| `delete_part` | destructive | **allow** | Deletes its jobs too. Kept for `restore_part`. AI must send the name with the id |
| `list_deleted_parts` | read | allow | |
| `restore_part` | write | allow | With its jobs and its Onshape link |
| `get_job` | read | allow | |
| `create_job` | write | allow | Empty with a `job_type`, or a copy (`copy_from_job_id`) of a job in the same part. Goes last |
| `update_job` | write | allow | Sending `operations` replaces all of the job's operations |
| `save_part_jobs` | write | allow | Every job of a part in one step (order, settings, operations): all saved or none. The part screen's Save |
| `move_job`, `reorder_jobs` | write | allow | To another part; run order within a part |
| `delete_job` | destructive | **allow** | Not kept |
| `preview_job`, `validate_job` | read | allow | Both take optional unsaved `operations` |
| `preview_part`, `validate_part` | read | allow | Every job of a part: one drawing, one check per job. Both take optional unsaved `jobs`, in the shape `save_part_jobs` takes, and save nothing. `validate_part` also returns `issues`: each error and warning with the `operation_id` and `point_id` it is about |
| `generate_gcode`, `download_gcode` | output | deny | One job |
| `download_part` | output | deny | Every job, one ZIP, a folder per job numbered in run order |

- **Operations have one schema.** `web/ops/operations.py` defines an operation (type,
  shared settings, points) as pydantic models. Every input that takes operations uses
  `List[Operation]`, so the browser, the API and MCP are validated the same way and a
  bad value is reported by its path (`operations.0.circle.points.1.linear.axis`). See
  `README-DATA.md` for the shape.
- **Unsaved changes are checked as a save would check them.** `preview_part` and
  `validate_part` run the same checks as `save_part_jobs` (`JobService.drafts`), then
  draw or validate the result without storing it.
- **The drawing carries ids.** In the SVG from `preview_part` (and `preview_job`) each
  job is a `<g data-job>`, each operation a `<g data-op>` inside it, and each point's
  shapes have `data-point`. `data-fit` on the root is the view box that shows the part
  and the origin. `preview_part` also returns each job's colour and, for tube stock,
  the side it is on. A tube is drawn as four strips, one a side; a side that is the same
  as its opposite shows that side's shapes mirrored, under the same ids.
- **Tubes.** `get_part` gives a tube's four sides (`tube_sides`: width, answer, job
  count). `set_tube_side` says a side has no cuts or is the same as its opposite;
  `cut_off_tube` adds a cut across every side. `tube_axis` (`create_part`,
  `update_part`) is the machine axis it lies along: it turns the G-code and nothing else. `validate_part` has `warnings` about the
  part as a whole: a side with nothing decided.
- **Ids are optional on the way in.** Operations and points sent without an id get one
  when saved; ids that are sent are kept.
- **Every write raises the part's `version`.** It isn't checked yet (see
  `plans/foundation.md`).
- **Output folder names.** One job's files go in `<part>_<job>`; in a part download
  each folder is `<n>_<part>_<job>`. The name is also in every M98 path
  (`GCodeService.output_name`).

## The build list

What a project needs to make and to buy (`README-DATA.md`, "The build list"). A line is found by its `kind`
('cut', 'print', 'buy') and id.

| Op | Kind | MCP | What |
|----|------|-----|------|
| `get_build_list` | read | allow | Every line with need, have, on order and to get; carts, open orders, and prints nobody has counted |
| `set_need` | write | allow | How many are needed, of any lines |
| `add_bought_items`, `update_bought_item` | write | allow | Adding starts the project counting. With no `store`, the link says which |
| `record_order` | write | allow | An order a person placed without starting it in GPRO. Refused if someone else has one of its items in a cart |
| `correct_order` | write | allow | The store, number or amounts of an order already placed. No fewer than have come |
| `put_in_bin`, `record_lab_check`, `count_bin`, `receive_order`, `count_good_prints`, `keep_older_parts` | write | allow | What is in the bins. Claude gives only what the person said |
| `undo_build_change` | write | allow | Takes back a change, and what went with it |
| `start_order`, `take_off_order`, `take_over_order`, `place_order`, `stop_waiting_for_items` | write | allow | An order is a person's, also when Claude starts it. Only its owner can place it or take things off it |
| `delete_bought_item` | destructive | **allow** | Only one that was never ordered and isn't in a bin |
| `get_build_line_history`, `list_build_changes`, `list_stores`, `search_bought_items` | read | allow | |

## Documents

`README-SERVER.md`, "Documents", says how they work.

| Op | Kind | MCP | What |
|----|------|-----|------|
| `list_documents` | read | allow | A project's, or its removed ones |
| `start_document_upload` | write | allow | An address at fpro.team to send one file to: a new document, or a newer version |
| `rename_document` | write | allow | |
| `remove_document` | destructive | **allow** | It can be put back |
| `put_back_document` | write | allow | |
| `use_document_version` | write | deny | A person looks at both versions first |

## Cutting parameters: one schema, two ops

A material stores cutting parameters per tool type and tool size (`gcode_standards`).
What those parameters are is defined once, in `src/constants.py`: `CUTTING_PARAMS`
(label, unit, whole number or not) and `TOOL_TYPE_INFO` (each tool type's label, its
parameters in column order, and which one is the depth per pass or peck). Nothing else
lists the fields.

| Op | What |
|----|------|
| `get_cutting_params_table` | Every material's parameters plus the layout: per tool type its columns and tools, per material the depth each tool is driven to (`cut_depths`, from `GCodeService.get_cut_depth`, the same function generation uses) |
| `update_cutting_params` | Changes individual values across any number of materials. Only the values named are touched, all changes apply or none do, and it returns the table again |

`update_cutting_params` rejects a change set that would leave a material and tool pair
with some parameters but not all. Each rejected change is reported in the error
`details` as `changes.<index>`, so a caller can point at the exact value.

## Adding an op

1. Put the logic in a service method in `web/services/`.
2. In the matching `web/ops/` module, define the input and output models and register
   the handler with `@op(...)`. (A new module must also be imported in
   `web/ops/__init__.py`, or its ops never register.)
3. Call it: `API.op(...)` from JS, `run_web_op` / `flash_op` from a page route. **Do not
   add a route in `api.py`**; `/api/ops/<name>` already serves it.
4. Add tests in `tests/ops/test_ops.py`.
5. Only if AI should be able to use it, add the name to `MCP_ALLOWED_OPS`. Leaving it
   out is the safe default.

### Worked example

Adding "archive a part":

```python
# web/services/part_service.py: the logic
@staticmethod
def archive(part_id: str) -> Part:
    part = PartService.require(part_id)   # raises NotFoundError
    part.archived = True
    PartService.touch(part)
    db.session.commit()
    return part
```

```python
# web/ops/parts.py: the op. PartRef and Part already exist; reuse them.
@op(
    name='archive_part',
    description='Hide a part from the part list without deleting it.',
    kind=OpKind.WRITE,
    input=PartRef,
    output=Part,
)
def archive_part(params: PartRef, ctx: OpContext):
    return PartService.archive(params.part_id)
```

```javascript
// static/js: call it
const part = await API.op('archive_part', { part_id: this.partId });
```

```python
# tests/ops/test_ops.py
def test_archive_part(self, app, sample_part):
    assert run('archive_part', {'part_id': sample_part.id}).archived is True

def test_archive_part_not_found(self, app):
    with pytest.raises(OpNotFound):
        run('archive_part', {'part_id': 'nonexistent'})
```

### Conventions

| Topic | Rule |
|-------|------|
| Name | `verb_noun`: `list_`, `get_`, `create_`, `update_`, `duplicate_`, `delete_`, `preview_`, `validate_`, `generate_` |
| Kind | `READ` changes nothing; `WRITE` creates or edits; `DESTRUCTIVE` deletes; `OUTPUT` produces G-code |
| Input by id | Reuse the `...Ref` models (`PartRef`, `JobRef`, `MaterialRef`, `ToolRef`) |
| Descriptions | Short, in one pattern: `README-MCP.md`, "What a tool says" |
| Input fields | Every field has `Field(description=...)`, saying only what its name, type and range don't. Use `Literal[...]` for fixed choices and `gt=`/`ge=` for ranges |
| Output | Always a model with named fields. Lists are wrapped: `PartList(parts=[...])` |
| Output types | Keep them loose (`str`, `Optional[...]`): output is built from whatever is in the database, and a too-strict type makes old rows unreadable |
| Update ops | Send-only-what-changes. Declare `name: str = Field(default=None, ...)` for a field that can be left out but not nulled, `Optional[float] = Field(default=None, ...)` for one where null means "clear". Read changes with `params.model_dump(exclude_unset=True)` |
| Shared fields | When an output and an update input have the same fields, list them once in a `...Fields` base class (see `web/ops/settings.py`) |
| Not found | `require(ServiceCall(...), 'Part')` turns `None` into `OpNotFound`; or the service raises `NotFoundError` |
| Other failures | The service raises `InvalidError` (a broken rule) or `ConflictError` (blocked by other data); a handler may raise `OpInvalid` / `OpConflict` itself. Never return an error as data |
| G-code engine calls | Wrap in `_engine_errors()` (`web/ops/gcode.py`) so engine messages reach the user |
| Files | Return `FileOutput(filename, mimetype, content)`; the API sends it as a download |
| Handler size | A few lines. If it needs an `if` about business rules, that belongs in the service |

## Tests

- `tests/ops/test_core.py`: the registration standards, the funnel, and policy (MCP tool
  list equals the allow list, every allow-list name is a real op, new ops default to
  deny, the only destructive ops allowed over MCP are deleting a part or a job and removing a document, and no mentors-only op is).
- `tests/ops/test_ops.py`: each op's behaviour. The build list's are in `tests/services/test_build_list_service.py`.
- `tests/factories.py`: builders for operations (`f.drill(f.single(1, 1))`); the
  `sample_part`, `sample_job`, `add_part` and `add_job` fixtures are in `tests/conftest.py`.
- `tests/routes/test_api.py`: the HTTP adapter (envelopes, status codes, GET rules,
  download).

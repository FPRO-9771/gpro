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
opcore/              # What an op is, defined once: OpKind, OpInput, OpOutput, the errors,
                     # and Registry (op() to register, run_op() to execute). No GPRO data,
                     # no Flask. Shared with the machine agent (README-MACHINE.md)
web/ops/
├── core.py          # The site's registry: its policy check, and service errors as op errors
├── mcp_allowlist.py # The one place that says what AI may do
├── machine_key_ops.py # The one place that says what the machine key opens
├── work_zero.py     # where work zero was set, and saved places
├── web_adapter.py   # How Flask routes call ops (run_web_op, flash_op, form_data)
├── operations.py    # The shape of a job's operations (models only, no ops)
├── parts.py         # seasons, categories; list/get/create/update/duplicate/delete part
├── jobs.py          # get/create/update/move/reorder/delete job, save_part_jobs
├── gcode.py         # preview, validate, cutting params, generate, download (job and part)
├── library.py       # materials, tools and the cutting parameter table
├── settings.py      # machine and general settings
├── users.py         # who may sign in (mentors only), and changing your own password
└── machine.py       # what the site knows of the CNC: the switch, status reports, cut history
```

## The shape of an op

```python
@op(
    name='get_part',                                      # snake_case verb_noun, unique
    description='Get one part with all of its jobs, in run order, and their operations.',
    kind=OpKind.READ,                                     # read | write | destructive | output | machine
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

Both are methods of a `Registry` (`opcore/`). The site has one registry, made in
`web/ops/core.py`, which gives it the two things that are the site's own: who may run
an op (the policy below) and which service error becomes which op error. `op`,
`run_op`, `get_op`, `all_ops`, `is_allowed` and `tool_definitions` in `web.ops` are that
registry's methods. The machine agent has a registry of its own, for the ops that act
on the CNC (`machine/server/ops.py`); nothing registers there from the site, or here
from the agent.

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
| `OpDenied` | `denied` | 403 | This caller may not run this op: not on the MCP allow list, or mentors only |
| `OpNotFound` | `not_found` | 404 | Unknown op, or a record it refers to doesn't exist (service `NotFoundError`) |
| `OpConflict` | `conflict` | 409 | Blocked by other data, e.g. material in use (service `ConflictError`) |
| `OpError` | `failed` | 400 | The G-code engine refused; message is the engine's |

## The MCP allow list

`web/ops/mcp_allowlist.py` holds one set of op names, `MCP_ALLOWED_OPS`.

- The web UI (`SOURCE_WEB`) can run every op but the few that are the machine agent's
  (see "The machine on the site").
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

**To keep one field of an open op for mentors, give it an op of its own**
(`set_machine_control`, `update_probe_settings`): who may do a thing is said once, on
the op, never by a check inside a handler.

An op registered with `mentor_only=True` is refused unless `ctx.mentor` is true. The
user ops are the only ones so far:

| Op | Kind | What |
|----|------|------|
| `list_users` | read, mentors | Everyone who may sign in, by name |
| `create_user` | write, mentors | A Google address (`email`), or a `username` and `password` |
| `update_user` | write, mentors | Name, or whether they are a mentor. Not your own mentor flag |
| `set_user_password` | write, mentors | A new password for a username: how a forgotten one is dealt with |
| `delete_user` | destructive, mentors | Signed out at once. Not yourself |
| `change_password` | write | Your own, given the current one (`ctx.user_id`) |

`list_users`, `create_user` and `update_user` are on the MCP allow list, so a mentor
can keep the list from their AI; nobody else's AI is offered them. The destructive and
password ops are not, and tests hold both lines. A user's password is never in an output. Signing in is not an op: it is how a caller comes to
have a user at all (`README-SERVER.md`).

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
| `list_seasons`, `list_categories` | read | allow | Lookups for filing parts. `list_seasons` also gives `current_season_id` |
| `create_season`, `set_current_season`, `rename_category` | write | deny | Shop-wide |
| `list_parts` | read | allow | One season's parts (the current one by default), by category then name, without jobs |
| `get_part` | read | allow | A part with its jobs in run order and their operations |
| `create_part`, `update_part`, `duplicate_part` | write | allow | `category` is a **name**: matched ignoring case, created if new. `duplicate_part` can copy into another season |
| `create_proving_part` | write | deny | A "Proving" part in the current season for a material, a drill and an end mill: the proving set (`README-GCODE.md`), for testing a machine or controller |
| `delete_part` | destructive | deny | Deletes its jobs too |
| `get_job` | read | allow | |
| `create_job` | write | allow | Empty with a `job_type`, or a copy (`copy_from_job_id`) of a job in the same part. Goes last |
| `update_job` | write | allow | Sending `operations` replaces all of the job's operations |
| `save_part_jobs` | write | allow | Every job of a part in one step (order, settings, operations): all saved or none. The part screen's Save |
| `move_job`, `reorder_jobs` | write | allow | To another part; run order within a part |
| `delete_job` | destructive | deny | |
| `preview_job`, `validate_job` | read | allow | Both take optional unsaved `operations` |
| `preview_part`, `validate_part` | read | allow | Every job of a part: one drawing, one check per job. Both take optional unsaved `jobs`, in the shape `save_part_jobs` takes, and save nothing. `validate_part` also returns `issues`: each error and warning with the `operation_id` and `point_id` it is about |
| `generate_gcode`, `download_gcode` | output | deny | One job, in the dialect of the machine's controller. `generate_gcode` returns `dialect` |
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
  and the origin. `preview_part` also returns each job's colour, and for tube stock
  which face it is on and whether it was drawn (one face per drawing).
- **Ids are optional on the way in.** Operations and points sent without an id get one
  when saved; ids that are sent are kept.
- **Every write raises the part's `version`.** It isn't checked yet (see
  `plans/foundation.md`).
- **Output folder names.** One job's files go in `<part>_<job>`; in a part download
  each folder is `<n>_<part>_<job>`. The name is also in every M98 path
  (`GCodeService.output_name`).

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
| Input fields | Every field has `Field(description=...)`, written for someone who has never seen the UI. Use `Literal[...]` for fixed choices and `gt=`/`ge=` for ranges |
| Output | Always a model with named fields. Lists are wrapped: `PartList(parts=[...])` |
| Output types | Keep them loose (`str`, `Optional[...]`): output is built from whatever is in the database, and a too-strict type makes old rows unreadable |
| Update ops | Send-only-what-changes. Declare `name: str = Field(default=None, ...)` for a field that can be left out but not nulled, `Optional[float] = Field(default=None, ...)` for one where null means "clear". Read changes with `params.model_dump(exclude_unset=True)` |
| Shared fields | When an output and an update input have the same fields, list them once in a `...Fields` base class (see `web/ops/settings.py`) |
| Not found | `require(ServiceCall(...), 'Part')` turns `None` into `OpNotFound`; or the service raises `NotFoundError` |
| Other failures | The service raises `InvalidError` (a broken rule) or `ConflictError` (blocked by other data); a handler may raise `OpInvalid` / `OpConflict` itself. Never return an error as data |
| G-code engine calls | Wrap in `_engine_errors()` (`web/ops/gcode.py`) so engine messages reach the user |
| Files | Return `FileOutput(filename, mimetype, content)`; the API sends it as a download |
| Handler size | A few lines. If it needs an `if` about business rules, that belongs in the service |

## Ops that act on the machine

`OpKind.MACHINE` marks an op that acts on the CNC machine itself. **AI never moves the
machine**, and this does not rest on the allow list alone: the site's policy refuses a
`MACHINE` op over MCP whatever the list says, and the agent's own registry answers only
to a page of the site. `tests/ops/test_machine_ops.py` holds both, and that no name of
any agent op is on the allow list.

## The machine on the site

The site never talks to a machine. The agent on the shop laptop tells it what the
machine is doing; every page reads that back (`web/ops/machine.py`,
`web/services/machine_service.py`). None of these is on the MCP allow list.

| Op | Kind | Who | What |
|----|------|-----|------|
| `set_machine_control` | write | mentors | The switch: `off` (nothing shown), `status` (the CNC menu item and read-only page), `on` (controls too, in the shop laptop's browser). Off until turned. Not part of `update_general_settings`, so nobody else's save can change it |
| `report_machine_status` | write | machine key | The agent's `StatusReport` (`machine/report.py`), kept **in memory** as the latest. No database write |
| `get_machine_status` | read | anyone signed in | The switch, the latest report, when it arrived, its age, and `fresh` (false with no report for 60 seconds, or never one) |
| `start_machine_run`, `finish_machine_run` | write | machine key | Cut history, one `MachineRun` a job cut. The agent makes the `run_id`, so either can arrive twice, or late, and change nothing: the first ending stands |
| `record_work_zero` | write | machine key | One `WorkZero` each time any axis is zeroed. Safe to send twice, or late |
| `update_probe_settings` | write | mentors | The puck's height and the probe's reach. Read with `get_machine_settings`; not part of `update_machine_settings`, which is open |
| `get_part_zero` | read | any user | The part's zero: the newest set with a job of it loaded, or none |
| `list_machine_places` | read | any user | Saved places: fence zeros, the tool change place, the check mark |
| `save_machine_place`, `rename_machine_place`, `delete_machine_place` | write | mentors | Saving with `place_id` measures a place again. The numbers come from the machine's status, through the page |
| `list_machine_runs` | read | anyone signed in | Newest first, for one part or all. Each has a `state`: `finished`, `stopped`, `failed`; `cutting` only while the status says the machine is on that job; otherwise `not_reported` |

**The machine key.** The agent has no user. It sends `X-Machine-Key` (`MACHINE_KEY` on
the service) to `/api/ops/<name>` in place of a session, and its call runs with the
source `SOURCE_MACHINE_KEY`. `web/ops/machine_key_ops.py` names the ops that source
may run, and the funnel holds both directions: the key runs nothing else, and nobody
else (a signed-in mentor, AI) runs those. So what the site shows about the machine
can only have come from the agent. A request with the key is the agent's even in a
signed-in browser; a wrong key, or any key when the site has none, is a 401
(`bad_machine_key`). `tests/ops/test_machine_site_ops.py` and `TestMachineKey` in
`tests/routes/test_api.py` hold this.

To see it with no agent: `MACHINE_KEY=dev-key flask run`, switch machine control to
"Status only" (Settings, General), then
`python scripts/fake_machine_reports.py --key dev-key` posts a tour of every state.

## Tests

- `tests/ops/test_core.py`: the registration standards, the funnel, and policy (MCP tool
  list equals the allow list, every allow-list name is a real op, new ops default to
  deny, no destructive or password op is allowed over MCP).
- `tests/ops/test_ops.py`: each op's behaviour.
- `tests/factories.py`: builders for operations (`f.drill(f.single(1, 1))`); the
  `sample_part`, `sample_job`, `add_part` and `add_job` fixtures are in `tests/conftest.py`.
- `tests/routes/test_api.py`: the HTTP adapter (envelopes, status codes, GET rules,
  download).

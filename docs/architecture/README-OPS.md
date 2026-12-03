# Ops Architecture

An **op** is one thing GPRO can do: list materials, save a project, generate G-code.
Every op is declared exactly once, in `web/ops/`, in the same shape. The web pages, the
JSON API and (soon) the MCP server are all thin callers of the same ops.

```
 HTML form posts ─┐
 /api/ops/<name> ─┼─▶ run_op(name, input, ctx) ─▶ handler ─▶ web/services/ ─▶ DB / G-code engine
 MCP (planned)  ──┘        │
                           └─ allow list · input validation · output shaping
```

## Files

```
web/ops/
├── core.py          # The funnel: op() to register, run_op() to execute, errors, policy check
├── mcp_allowlist.py # The one place that says what AI may do
├── web_adapter.py   # How Flask routes call ops (run_web_op, flash_op, form_data)
├── projects.py      # list/get/create/update/duplicate/delete project
├── gcode.py         # preview, validate, cutting params, generate, download
├── library.py       # materials, tools and the cutting parameter table
└── settings.py      # machine and general settings
```

## The shape of an op

```python
@op(
    name='get_project',                                   # snake_case verb_noun, unique
    description='Get one project with all of its operations.',
    kind=OpKind.READ,                                     # read | write | destructive | output
    input=ProjectRef,                                     # pydantic OpInput subclass
    output=Project,                                       # pydantic OpOutput subclass
)
def get_project(params: ProjectRef, ctx: OpContext):
    return require(ProjectService.get(params.project_id), 'Project')
```

- **Handlers hold no business logic.** They call a service and translate "nothing came
  back" into an op error. Logic lives in `web/services/`.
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
2. Check the allow list for `ctx.source` (`OpDenied`).
3. Validate the input against the input model (`OpInvalid`, with per-field details).
4. Call the handler.
5. Shape the result into the output model.

| Error | Code | HTTP | Meaning |
|-------|------|------|---------|
| `OpInvalid` | `invalid_input` | 400 | Bad input, or the record isn't in a state the op needs |
| `OpDenied` | `denied` | 403 | This caller may not run this op |
| `OpNotFound` | `not_found` | 404 | Unknown op, or a record it refers to doesn't exist |
| `OpConflict` | `conflict` | 409 | Blocked by other data (e.g. material in use) |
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
everything an MCP server needs; see `plans/mcp-access.md`.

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

From JavaScript: `await API.op('update_project', {project_id, name})` returns the output
or throws with the error message. `API.opUrl(name, params)` builds a GET link.

### Pages and forms (`web/routes/projects.py`, `settings.py`, `main.py`)

Page routes read through `run_web_op(name, data)` and pass the output models to
templates. Form posts use `form_data(...)` to collect fields and `flash_op(name, data,
'Saved')` to run the op and flash success or the error. Number and checkbox parsing is
done by the op's input model, not by the route.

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

Adding "archive a project":

```python
# web/services/project_service.py: the logic
@staticmethod
def archive(project_id: str) -> Optional[Project]:
    project = Project.query.get(project_id)
    if not project:
        return None
    project.archived = True
    db.session.commit()
    return project
```

```python
# web/ops/projects.py: the op. ProjectRef and Project already exist; reuse them.
@op(
    name='archive_project',
    description='Hide a project from the project list without deleting it.',
    kind=OpKind.WRITE,
    input=ProjectRef,
    output=Project,
)
def archive_project(params: ProjectRef, ctx: OpContext):
    return require(ProjectService.archive(params.project_id), 'Project')
```

```javascript
// static/js: call it
const project = await API.op('archive_project', { project_id: this.projectId });
```

```python
# tests/ops/test_ops.py
def test_archive_project(self, app, sample_project):
    assert run('archive_project', {'project_id': sample_project.id}).archived is True

def test_archive_project_not_found(self, app):
    with pytest.raises(OpNotFound):
        run('archive_project', {'project_id': 'nonexistent'})
```

### Conventions

| Topic | Rule |
|-------|------|
| Name | `verb_noun`: `list_`, `get_`, `create_`, `update_`, `duplicate_`, `delete_`, `preview_`, `validate_`, `generate_` |
| Kind | `READ` changes nothing; `WRITE` creates or edits; `DESTRUCTIVE` deletes; `OUTPUT` produces G-code |
| Input by id | Reuse the `...Ref` models (`ProjectRef`, `MaterialRef`, `ToolRef`) |
| Input fields | Every field has `Field(description=...)`, written for someone who has never seen the UI. Use `Literal[...]` for fixed choices and `gt=`/`ge=` for ranges |
| Output | Always a model with named fields. Lists are wrapped: `ProjectList(projects=[...])` |
| Output types | Keep them loose (`str`, `Optional[...]`): output is built from whatever is in the database, and a too-strict type makes old rows unreadable |
| Update ops | Send-only-what-changes. Declare `name: str = Field(default=None, ...)` for a field that can be left out but not nulled, `Optional[float] = Field(default=None, ...)` for one where null means "clear". Read changes with `params.model_dump(exclude_unset=True)` |
| Shared fields | When an output and an update input have the same fields, list them once in a `...Fields` base class (see `web/ops/settings.py`) |
| Not found | `require(ServiceCall(...), 'Project')` turns `None` into `OpNotFound` |
| Other failures | Raise `OpInvalid` (wrong state), `OpConflict` (blocked by other data). Never return an error as data |
| G-code engine calls | Wrap in `_engine_errors()` (`web/ops/gcode.py`) so engine messages reach the user |
| Files | Return `FileOutput(filename, mimetype, content)`; the API sends it as a download |
| Handler size | A few lines. If it needs an `if` about business rules, that belongs in the service |

## Tests

- `tests/ops/test_core.py`: the registration standards, the funnel, and policy (MCP tool
  list equals the allow list, every allow-list name is a real op, new ops default to
  deny, no destructive op is allowed over MCP).
- `tests/ops/test_ops.py`: each op's behaviour.
- `tests/routes/test_api.py`: the HTTP adapter (envelopes, status codes, GET rules,
  download).

# UX Sub-plan 1: Live Editor

**Status:** Ready to start

## Goal

Edit on the left, see the part on the right, updated as you type. No save-and-switch.

## Background

- `templates/project/edit.html` + `static/js/project-editor.js` (~1500 lines) drive the
  editor today; operations are added/edited through modals.
- The preview endpoint `POST /api/projects/<id>/preview` (`web/routes/api.py`) already
  accepts unsaved `operations` in the request body and returns SVG. So live preview
  doesn't need new server work, just wiring.
- `unsaved-changes.js` already tracks dirty state.

## Approach

- Split layout: operations list/editor on the left, preview fixed on the right
  (sticky), full width on large screens, stacked on small ones.
- On any input change: debounce ~300ms, POST current (unsaved) operations to the
  preview endpoint, swap the SVG. Show a subtle "updating" state; never block typing.
- Replace modal-per-operation with inline editing in the left panel (expand an
  operation to edit it). Modals hide the preview, which defeats the point.
- Highlight: hovering/selecting an operation (or a single point row) highlights it in
  the preview. Needs operation/point ids as SVG attributes in `preview_service.py`.
- Show validation inline next to the offending field (out of bounds, too small for
  tool, etc.), reusing `static/js/validation.js` and the server validate endpoint.
- Keep explicit Save (plus the unsaved-changes guard). Autosave can come later.
- **Live updates from others:** subscribe to the Part's change events
  ([../foundation.md](../foundation.md)). When Claude (via MCP) or another student
  changes the part, refresh the list and preview and highlight what changed ("Claude
  added 4 holes"). If you have unsaved edits, show the conflict instead of overwriting.
- **Comments panel:** see and add comments on the Part or a specific operation; Claude
  reads and replies through MCP.

## Tasks

- [ ] New two-pane editor layout (reuse existing partials where possible).
- [ ] Debounced live preview using the existing endpoint; cancel in-flight requests.
- [ ] Inline operation editing (replace modals).
- [ ] Add ids/data attributes to preview SVG elements; hover/select highlighting.
- [ ] Inline validation messages.
- [ ] Subscribe to change events; live refresh + change highlight; conflict handling.
- [ ] Comments panel.
- [ ] Preview: show stock outline, origin marker, and tool-width toolpath so students
      can see what actually gets cut.
- [ ] Tests for the preview endpoint with unsaved operations (some exist; extend).

## Later / maybe

- Click on the preview to add a point; drag points to move them. Probably needs
  client-side rendering — decide after phase 1 is in students' hands.
- Undo/redo.

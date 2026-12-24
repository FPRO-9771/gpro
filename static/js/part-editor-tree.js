/**
 * Part Screen: the accordion
 * Jobs, their operations and their points as nested rows, edited in place.
 * See part-editor.js for how the editor is split.
 *
 * render() draws the rows from the editor's jobs. It runs when rows are
 * added, removed, moved, opened or closed. Typing in a field never redraws:
 * decorate() updates the text worked out from the data (summaries, counts,
 * problems) in place, so the field being typed in keeps the cursor.
 *
 * A row is found by its id: .pj-job[data-job], .pj-op[data-op],
 * .pj-pt[data-point]. A control names the field it edits in data-field
 * ("x", "lead_in.type"); the row it is in says what it belongs to.
 */

const COMPENSATION_LABELS = { interior: 'Inside', exterior: 'Outside', none: 'On the line' };
const AXIS_LABELS = { 'x+': '→ +X', 'x-': '← −X', 'y+': '↑ +Y', 'y-': '↓ −Y' };
const LEAD_IN_LABELS = { trace: 'Trace', ramp: 'Ramp', none: 'Plunge' };
const ARC_DIRECTION_LABELS = { cw: '↻ Clockwise', ccw: '↺ Counter-clockwise' };
// Choosing a lead-in or a repeat adds its other settings, starting from these
const GROUP_DEFAULTS = { lead_in: { approach_angle: 90 }, pattern: { spacing: 1, count: 2 } };

class PartTree {
    constructor(editor, element) {
        this.editor = editor;
        this.element = element;
        this.settingsOpen = new Set();  // Operations whose hold time and lead-in are showing
        this.bindEvents();
        this.bindSorting(element, 'jobs', 'jobs');
    }

    static escape(text) {
        return API.escapeHtml(String(text ?? '')).replace(/"/g, '&quot;');
    }

    static plural(count, word) {
        return `${count} ${word}${count === 1 ? '' : 's'}`;
    }

    // --- What each row says, worked out from the data ---

    /** How many holes or cuts a point is: one, or a row or grid of them. */
    static places(point) {
        if (point.type === 'linear') return point.count || 0;
        if (point.type === 'grid') return (point.x_count || 0) * (point.y_count || 0);
        return 1;
    }

    static operationPlaces(operation) {
        return operation.points.reduce((sum, point) => sum + PartTree.places(point), 0);
    }

    /** A path is closed when it ends where it starts. */
    static isClosed(operation) {
        const first = operation.points[0];
        const last = operation.points[operation.points.length - 1];
        return operation.points.length > 2 && first.x === last.x && first.y === last.y;
    }

    /**
     * The smallest radius an arc from one point to another can have: a half
     * circle, rounded up so that it is enough. 1 if they are in the same place.
     */
    static smallestArcRadius(from, to) {
        const half = Math.hypot(to.x - from.x, to.y - from.y) / 2;
        return half ? Math.ceil(half * 10000 - 1e-6) / 10000 : 1;
    }

    static hasOverrides(operation) {
        return Boolean(operation.lead_in || operation.hold_time || operation.pattern || operation.depth);
    }

    static operationSummary(operation) {
        const places = PartTree.operationPlaces(operation);
        if (operation.type === 'drill') return PartTree.plural(places, 'hole');
        const side = COMPENSATION_LABELS[operation.compensation].toLowerCase()
            + (operation.depth ? ` · ${operation.depth} deep` : '');
        if (operation.type === 'circle') {
            return `⌀${operation.diameter ?? '?'} ${side} · ${PartTree.plural(places, 'place')}`;
        }
        if (operation.type === 'hexagon') {
            return `${operation.flat_to_flat ?? '?'} flats ${side} · ${PartTree.plural(places, 'place')}`;
        }
        return `${PartTree.plural(operation.points.length, 'point')} · `
            + `${PartTree.isClosed(operation) ? 'closed' : 'open'} · ${side}`
            + (operation.pattern ? ` · ×${operation.pattern.count ?? '?'}` : '');
    }

    toolLabel(tool) {
        return tool.description || `${tool.size}"`;
    }

    jobSummary(job) {
        const tool = this.editor.tools.find(candidate => candidate.id === job.tool_id);
        const places = job.operations.reduce((sum, operation) =>
            sum + (operation.type === 'line' ? 1 : PartTree.operationPlaces(operation)), 0);
        return `${tool ? this.toolLabel(tool) : 'No tool'} · `
            + `${PartTree.plural(job.operations.length, 'operation')} · `
            + PartTree.plural(places, job.job_type === 'drill' ? 'hole' : 'cut');
    }

    // --- Drawing the rows ---

    render() {
        // Keep the cursor where it is if its field is still there afterwards
        const active = document.activeElement;
        const focused = this.element.contains(active) && active.dataset.field
            ? { id: PartTree.rowIds(active), field: active.dataset.field } : null;

        const editor = this.editor;
        if (editor.isTube) {
            // A tube is run a side at a time, so that is the order its jobs are kept in
            editor.jobs.forEach(job => { job.tube_side = job.tube_side || 1; });
            editor.jobs.sort((a, b) => a.tube_side - b.tube_side);
        }
        const jobs = side => editor.jobs.map((job, index) =>
            (side === undefined || job.tube_side === side ? this.jobHtml(job, index) : '')).join('');
        this.element.innerHTML = (editor.isTube
            ? editor.sides.map(side => this.sideHtml(side, jobs(side.side))).join('') : jobs())
            || `<div class="empty-state">
                    <i class="bi bi-list-check"></i>
                    <h4>No jobs yet</h4>
                    <p>A job is one setup with one tool. Add a drill job for holes or a cut job for circles, hexagons and paths.</p>
                </div>`;
        this.element.querySelectorAll('[data-sort]').forEach(list =>
            this.bindSorting(list, list.dataset.sort, list.dataset.group));
        this.decorate();

        if (focused) this.row(focused.id)?.querySelector(`[data-field="${focused.field}"]`)?.focus();
    }

    /** The ids of the rows an element is in. */
    static rowIds(element) {
        return {
            point: element.closest('.pj-pt')?.dataset.point,
            op: element.closest('.pj-op')?.dataset.op,
            job: element.closest('.pj-job')?.dataset.job,
        };
    }

    /** The innermost row that ids name: a point's, else an operation's, else a job's. */
    row(ids) {
        if (ids.point) return this.element.querySelector(`.pj-pt[data-point="${ids.point}"]`);
        if (ids.op) return this.element.querySelector(`.pj-op[data-op="${ids.op}"]`);
        return this.element.querySelector(`.pj-job[data-job="${ids.job}"]`);
    }

    eyeHtml(id) {
        const off = this.editor.hidden.has(id);
        return `<button type="button" class="pj-icon-btn ${off ? 'off' : ''}" data-action="eye"
                        title="${off ? 'Show' : 'Hide'} in the preview">
                    <i class="bi ${off ? 'bi-eye-slash' : 'bi-eye'}"></i></button>`;
    }

    numberHtml(field, value, whole = false, placeholder = '') {
        return `<input class="form-control form-control-sm ${whole ? 'int' : 'num'}" inputmode="decimal"
                       data-field="${field}" data-kind="${whole ? 'int' : 'num'}" value="${value ?? ''}"
                       placeholder="${placeholder}">`;
    }

    /** A select. The option with an empty key stands for null. */
    selectHtml(field, value, options, kind = '') {
        return `<select class="form-select form-select-sm sm" data-field="${field}" data-kind="${kind}">
            ${Object.entries(options).map(([key, label]) =>
                `<option value="${key}" ${String(value ?? '') === key ? 'selected' : ''}>${PartTree.escape(label)}</option>`).join('')}
        </select>`;
    }

    /** Tube parts: one of the four sides, with what is decided about it and its jobs. */
    sideHtml(side, jobsHtml) {
        const other = `side ${side.opposite}`;
        const mirrored = this.editor.jobs.filter(job => job.tube_side === side.opposite);
        // A side with jobs has its own cuts. Without, it is what was last saved for it
        const answer = jobsHtml ? 'cuts' : side.answer === 'cuts' ? null : side.answer;
        const what = answer === 'cuts' ? '' : `
            <select class="form-select form-select-sm sm" data-side-answer="${side.side}"
                    title="What is cut on this side">
                ${[['', 'Not decided'], ['none', 'No cuts'], ['same', `Same as ${other}`]].map(([value, label]) =>
                    `<option value="${value}" ${(answer || '') === value ? 'selected' : ''}>${label}</option>`).join('')}
            </select>`;
        const note = {
            cuts: '',
            none: 'Nothing is cut on this side.',
            same: mirrored.length
                ? `Cut as ${other}, mirrored across the face: ${mirrored.map(job => PartTree.escape(job.name)).join(', ')}.`
                : `Same as ${other}, which has no jobs yet.`,
            null: `Drag a job here, or choose: no cuts, or the same as ${other}.`,
        }[answer];
        return `
        <div class="pj-side ${answer === null ? 'pj-side-open' : ''}" data-side="${side.side}">
            <div class="pj-side-row">
                <strong>Side ${side.side}</strong>
                <span class="pj-meta">${side.width}" across</span>
                <span class="pj-spacer"></span>
                ${what}
            </div>
            <div class="pj-side-jobs" data-sort="jobs" data-group="jobs">${jobsHtml}</div>
            ${note ? `<div class="pj-side-note">${note}</div>` : ''}
        </div>`;
    }

    jobHtml(job, index) {
        const editor = this.editor;
        const escape = PartTree.escape;
        const isDrill = job.job_type === 'drill';
        const open = editor.open.has(job.id);
        const tools = Object.fromEntries(editor.tools
            .filter(tool => (tool.tool_type === 'drill') === isDrill)
            .map(tool => [tool.id, this.toolLabel(tool)]));
        const body = !open ? '' : `
            <div class="pj-body">
                <div class="pj-settings">
                    <label>Name <input class="form-control form-control-sm pj-name-input" data-field="name"
                                       maxlength="200" value="${escape(job.name)}"></label>
                    <label>${isDrill ? 'Drill' : 'End mill'}
                        ${this.selectHtml('tool_id', job.tool_id, { '': 'No tool', ...tools }, 'int')}</label>
                    ${editor.isTube ? `
                    <label>Side ${this.selectHtml('tube_side', job.tube_side, Object.fromEntries(
                        editor.sides.map(side => [side.side, `${side.side} (${side.width}" across)`])), 'int')}</label>` : ''}
                </div>
                <div class="pj-ops" data-sort="ops" data-group="ops-${job.job_type}">
                    ${job.operations.map(operation => this.operationHtml(operation)).join('')}
                </div>
                <div class="pj-add">
                    ${OPERATIONS_BY_JOB_TYPE[job.job_type].map(type => `
                    <button type="button" class="btn btn-outline-primary" data-action="add-operation" data-type="${type}">
                        <i class="bi bi-plus-lg"></i> ${OPERATION_TYPES[type].name}</button>`).join('')}
                </div>
            </div>`;
        const item = (action, icon, label, cls = '') => `
            <li><button type="button" class="dropdown-item ${cls}" data-action="${action}">
                <i class="bi ${icon}"></i> ${label}</button></li>`;
        return `
        <div class="pj-job ${open ? 'open' : ''} ${editor.hidden.has(job.id) ? 'pj-hidden-row' : ''}" data-job="${job.id}">
            <div class="pj-row pj-job-row" data-action="toggle">
                <i class="bi bi-grip-vertical pj-grip" data-grip="jobs" title="Drag to change the run order"></i>
                ${this.eyeHtml(job.id)}
                <i class="bi bi-chevron-right pj-chevron"></i>
                <span class="pj-swatch" data-swatch>${index + 1}</span>
                <span class="pj-job-name" data-job-name>${escape(job.name)}</span>
                <span class="badge ${isDrill ? 'bg-primary' : 'bg-info'}">${isDrill ? 'Drill' : 'Cut'}</span>
                <span class="pj-meta" data-summary></span>
                <span class="pj-spacer"></span>
                <span data-status></span>
                <div class="dropdown">
                    <button type="button" class="pj-icon-btn" data-menu data-bs-toggle="dropdown" aria-label="Job actions">
                        <i class="bi bi-three-dots"></i></button>
                    <ul class="dropdown-menu dropdown-menu-end">
                        ${item('move-up', 'bi-arrow-up', 'Run earlier')}
                        ${item('move-down', 'bi-arrow-down', 'Run later')}
                        <li><hr class="dropdown-divider"></li>
                        ${item('download-job', 'bi-download', 'Download this job')}
                        ${item('duplicate-job', 'bi-copy', 'Duplicate')}
                        ${item('move-job', 'bi-box-arrow-right', 'Move to part...')}
                        <li><hr class="dropdown-divider"></li>
                        ${item('delete-job', 'bi-trash', 'Delete', 'text-danger')}
                    </ul>
                </div>
            </div>
            ${body}
        </div>`;
    }

    operationHtml(operation) {
        const editor = this.editor;
        const open = editor.open.has(operation.id);
        const type = OPERATION_TYPES[operation.type];
        const isCut = operation.type !== 'drill';
        return `
        <div class="pj-op ${open ? 'open' : ''} ${editor.hidden.has(operation.id) ? 'pj-hidden-row' : ''}" data-op="${operation.id}">
            <div class="pj-row pj-op-row" data-action="toggle">
                <i class="bi bi-grip-vertical pj-grip" data-grip="ops"></i>
                ${this.eyeHtml(operation.id)}
                <i class="bi bi-chevron-right pj-chevron"></i>
                <i class="bi ${type.icon} text-muted" title="${type.name}"></i>
                <input class="pj-label" data-field="label" value="${PartTree.escape(operation.label)}"
                       placeholder="${type.name}" title="Name this operation" maxlength="100">
                <span class="pj-meta" data-summary></span>
                <span class="pj-spacer"></span>
                <span data-status></span>
                ${isCut ? `
                <button type="button" class="pj-icon-btn" data-action="settings"
                        title="Hold time, lead-in${operation.type === 'line' ? ', repeat' : ''}">
                    <i class="bi bi-gear" data-gear></i></button>` : ''}
                <button type="button" class="pj-icon-btn" data-action="delete-operation" title="Delete this operation">
                    <i class="bi bi-x-lg"></i></button>
            </div>
            ${open ? `
            <div class="pj-body">
                ${isCut ? this.operationSettingsHtml(operation) : ''}
                <div class="pj-pts" data-sort="points" data-group="points-${operation.type}">
                    ${operation.points.map((point, index) => this.pointHtml(operation, point, index)).join('')}
                </div>
                <div class="pj-add">${this.addPointButtonsHtml(operation)}</div>
            </div>` : ''}
        </div>`;
    }

    /** A cut's shared settings: its size and side, and (behind the gear) depth, hold time, lead-in and repeat. */
    operationSettingsHtml(operation) {
        const isPath = operation.type === 'line';
        const size = operation.type === 'circle'
            ? `<label>Diameter ${this.numberHtml('diameter', operation.diameter)}</label>`
            : operation.type === 'hexagon'
                ? `<label>Across flats ${this.numberHtml('flat_to_flat', operation.flat_to_flat)}</label>` : '';

        const leadIns = { '': 'Shop default', ...LEAD_IN_LABELS };
        // A traced path starts at its first point, so it has no angle to choose
        const hasAngle = operation.lead_in && !(isPath && operation.lead_in.type === 'trace');
        const more = !this.settingsOpen.has(operation.id) ? '' : `
            <div class="pj-settings pj-more">
                <label title="How deep to cut, for a counterbore or pocket. Leave empty to cut through.">Depth
                    ${this.numberHtml('depth', operation.depth, false, 'through')}</label>
                <label>Hold ${this.numberHtml('hold_time', operation.hold_time)} s</label>
                <label>Lead-in ${this.selectHtml('lead_in.type', operation.lead_in?.type, leadIns)}</label>
                ${hasAngle ? `
                <label>from ${this.numberHtml('lead_in.approach_angle', operation.lead_in.approach_angle, true)}°
                    <span class="text-muted small">0 top, 90 right</span></label>` : ''}
                ${isPath ? `
                <label>Repeat ${this.selectHtml('pattern.axis', operation.pattern?.axis, { '': 'Off', ...AXIS_LABELS })}</label>
                ${operation.pattern ? `
                <label>every ${this.numberHtml('pattern.spacing', operation.pattern.spacing)}</label>
                <label>× ${this.numberHtml('pattern.count', operation.pattern.count, true)}</label>` : ''}` : ''}
            </div>`;
        return `
            <div class="pj-settings">${size}
                <label>Tool runs ${this.selectHtml('compensation', operation.compensation, COMPENSATION_LABELS)}</label>
            </div>${more}`;
    }

    pointHtml(operation, point, index) {
        const label = text => `<span class="lbl">${text}</span>`;
        const xy = `${label('X')}${this.numberHtml('x', point.x)}${label('Y')}${this.numberHtml('y', point.y)}`;
        let fields = xy;
        if (operation.type === 'line') {
            // The first point of a path is where it starts, however it is typed
            const isArc = point.type === 'arc' && index > 0;
            // A corner is where two lines meet, so the start has none to round
            // (one set on it another way still shows, so it can be cleared)
            const canRound = !isArc && (index > 0 || point.corner_radius != null);
            fields = (index === 0 ? '<span class="lbl pj-start">Start at</span>'
                : this.selectHtml('type', point.type, { straight: 'Line to', arc: 'Arc to' })) + xy
                + (!canRound ? '' : `
                <span class="grp" title="Round this corner: type the sharp corner as X and Y, and the radius here. Leave empty for a sharp corner.">
                    ${label('round')}${this.numberHtml('corner_radius', point.corner_radius, false, 'sharp')}</span>`)
                + (!isArc ? '' : this.arcHtml(point, label));
        } else if (point.type === 'linear') {
            fields = `${xy}
                <span class="grp">${this.selectHtml('axis', point.axis, AXIS_LABELS)}${label('every')}
                    ${this.numberHtml('spacing', point.spacing)}${label('×')}${this.numberHtml('count', point.count, true)}
                    <span class="eq" data-places></span></span>`;
        } else if (point.type === 'grid') {
            fields = `${xy}
                <span class="grp">${label('every')}${this.numberHtml('x_spacing', point.x_spacing)}
                    ${label('×')}${this.numberHtml('x_count', point.x_count, true)}${label('across')}</span>
                <span class="grp">${label('every')}${this.numberHtml('y_spacing', point.y_spacing)}
                    ${label('×')}${this.numberHtml('y_count', point.y_count, true)}${label('up')}
                    <span class="eq" data-places></span></span>`;
        }
        return `
        <div class="pj-pt" data-point="${point.id}">
            <i class="bi bi-grip-vertical pj-grip" data-grip="points"></i>
            <span class="pj-pt-n">${index + 1}</span>
            <div class="pj-fields">${fields}</div>
            <button type="button" class="pj-icon-btn" data-action="delete-point" title="Delete" tabindex="-1">
                <i class="bi bi-x"></i></button>
        </div>`;
    }

    /**
     * What an arc has besides its end: its radius and which way round it
     * goes. An arc saved by its centre that has no radius (its centre is not
     * the same distance from both ends, or it is a half circle with no
     * direction) still shows its centre.
     */
    arcHtml(point, label) {
        if (point.radius == null && point.center_x != null) {
            return `
                <div class="pj-arc">${label('centre X')}${this.numberHtml('center_x', point.center_x)}
                    ${label('Y')}${this.numberHtml('center_y', point.center_y)}
                    ${this.selectHtml('direction', point.direction, { '': 'Shortest way', cw: 'Clockwise', ccw: 'Counter-clockwise' })}
                </div>`;
        }
        return `
                <div class="pj-arc">${label('radius')}${this.numberHtml('radius', point.radius)}
                    ${this.selectHtml('direction', point.direction, ARC_DIRECTION_LABELS)}
                    <label class="lbl" title="Go the long way round the circle: more than half of it">
                        <input type="checkbox" class="form-check-input mt-0" data-field="long_way"
                               ${point.long_way ? 'checked' : ''}> long way</label>
                </div>`;
    }

    addPointButtonsHtml(operation) {
        const button = (kind, label) => `
            <button type="button" class="btn btn-outline-secondary" data-action="add-point" data-kind="${kind}">
                <i class="bi bi-plus"></i> ${label}</button>`;
        if (operation.type === 'line') {
            const canClose = operation.points.length > 2 && !PartTree.isClosed(operation);
            return button('straight', 'Point') + button('arc', 'Arc') + (canClose ? button('close', 'Close the path') : '')
                + `<label class="pj-round-all" title="Give every corner between two straight lines this radius. 0 makes them all sharp.">
                    Round every corner <input class="form-control form-control-sm num" inputmode="decimal"
                                              data-round-all placeholder="radius"></label>`;
        }
        return button('single', operation.type === 'drill' ? 'Hole' : 'Place') + button('linear', 'Row')
            + (operation.type === 'drill' ? button('grid', 'Grid') : '');
    }

    /** Update everything that is worked out from the data, without touching the fields. */
    decorate() {
        const editor = this.editor;
        const statusHtml = (errors, warnings, ready = '') => {
            const icon = (cls, messages) =>
                `<i class="bi ${cls}" title="${PartTree.escape(messages.join('\n'))}"></i>`;
            if (errors.length) return icon('bi-x-octagon-fill text-danger', errors);
            if (warnings.length) return icon('bi-exclamation-triangle-fill text-warning', warnings);
            return ready;
        };
        const messages = (issues, severity) =>
            issues.filter(issue => issue.severity === severity).map(issue => issue.message);

        editor.jobs.forEach(job => {
            const row = this.row({ job: job.id });
            if (!row) return;
            const result = editor.validation[job.id];
            const issues = result?.issues ?? [];
            row.querySelector('[data-summary]').textContent = this.jobSummary(job);
            row.querySelector('[data-job-name]').textContent = job.name;
            row.querySelector('[data-swatch]').style.background = editor.colors[job.id] || '';
            row.querySelector('[data-status]').innerHTML =
                (result ? statusHtml(result.errors, result.warnings,
                    '<i class="bi bi-check-circle-fill text-success" title="Ready to generate"></i>') : '');

            job.operations.forEach(operation => {
                const operationRow = this.row({ op: operation.id });
                if (!operationRow) return;
                const own = issues.filter(issue => issue.operation_id === operation.id);
                operationRow.querySelector('[data-summary]').textContent = PartTree.operationSummary(operation);
                operationRow.querySelector('[data-status]').innerHTML =
                    statusHtml(messages(own, 'error'), messages(own, 'warning'));
                const gear = operationRow.querySelector('[data-gear]');
                if (gear) gear.className = `bi ${PartTree.hasOverrides(operation) ? 'bi-gear-fill text-primary' : 'bi-gear'}`;

                operation.points.forEach(point => {
                    const pointRow = this.row({ point: point.id });
                    if (!pointRow) return;
                    const problems = own.filter(issue => issue.point_id === point.id).map(issue => issue.message);
                    pointRow.classList.toggle('has-issue', problems.length > 0);
                    pointRow.title = problems.join('\n');
                    const places = pointRow.querySelector('[data-places]');
                    if (places) {
                        places.textContent =
                            `= ${PartTree.plural(PartTree.places(point), OPERATION_TYPES[operation.type].place)}`;
                    }
                });
            });
        });
    }

    // --- Editing ---

    bindEvents() {
        const element = this.element;
        element.addEventListener('input', event => this.onInput(event.target));
        element.addEventListener('change', event => {
            // Choices that add or remove fields need the rows drawn again
            if (['type', 'lead_in.type', 'pattern.axis', 'tube_side'].includes(event.target.dataset.field)) this.render();
            // What a side of a tube is, is saved as it is chosen
            if (event.target.dataset.sideAnswer) {
                this.editor.setSide(Number(event.target.dataset.sideAnswer), event.target.value || null);
            }
            if (event.target.matches('[data-round-all]')) {
                this.roundAll(this.target(event.target), event.target.value);
            }
        });
        element.addEventListener('click', event => this.onClick(event));
        element.addEventListener('keydown', event => this.onKey(event));
        element.addEventListener('mouseover', event => this.editor.preview.setFocus(PartTree.rowIds(event.target)));
        element.addEventListener('mouseleave', () => this.editor.preview.setFocus(null));
    }

    /** The point, operation or job that the row of a control stands for. */
    target(control) {
        const ids = PartTree.rowIds(control);
        if (ids.point) return this.editor.point(ids.point).point;
        if (ids.op) return this.editor.operation(ids.op).operation;
        return this.editor.job(ids.job);
    }

    onInput(control) {
        const field = control.dataset.field;
        if (!field) return;
        const kind = control.dataset.kind;
        // No depth: cut through. No corner radius: a sharp corner
        const optional = ['tool_id', 'depth', 'corner_radius'].includes(field);
        let value = control.type === 'checkbox' ? control.checked : control.value;
        let invalid = false;
        if (kind === 'num' || kind === 'int') {
            value = control.value.trim() === '' ? null : Number(control.value);
            if (kind === 'int' && value !== null && !Number.isInteger(value)) value = NaN;
            if (field === 'corner_radius' && value < 0) value = NaN;
            invalid = Number.isNaN(value) || (!optional && value === null);
        } else if (value === '' && field !== 'label') {
            value = null;
            invalid = field === 'name';
        }
        control.classList.toggle('is-invalid', invalid);

        const target = this.target(control);
        const [group, key] = field.split('.');
        if (!key) {
            target[field] = value;
            if (field === 'type' && value === 'arc') {
                // Starts as a half circle from the point before, the smallest arc there is
                const points = this.editor.point(target.id).operation.points;
                Object.assign(target, {
                    radius: PartTree.smallestArcRadius(points[points.indexOf(target) - 1], target),
                    direction: 'cw', long_way: false,
                });
                delete target.corner_radius;
            } else if (field === 'type') {
                ['radius', 'direction', 'long_way', 'center_x', 'center_y'].forEach(key => delete target[key]);
            }
        } else if (key === 'type' || key === 'axis') {
            // The field that turns a group on: "Shop default" or "Off" removes the whole group
            target[group] = value === null ? null : { ...GROUP_DEFAULTS[group], ...target[group], [key]: value };
        } else {
            target[group][key] = value;
        }
        this.decorate();
        this.editor.changed();
    }

    onClick(event) {
        const actor = event.target.closest('[data-action], [data-menu], input, select, label');
        // A click in a field or on a menu button is not a click on its row
        if (!actor?.dataset.action) return;
        const editor = this.editor;
        const action = actor.dataset.action;
        const ids = PartTree.rowIds(actor);

        switch (action) {
            case 'toggle': {
                const id = ids.op || ids.job;
                editor.open.has(id) ? editor.open.delete(id) : editor.open.add(id);
                break;
            }
            case 'eye': {
                const id = ids.op || ids.job;
                editor.hidden.has(id) ? editor.hidden.delete(id) : editor.hidden.add(id);
                editor.preview.applyHidden();
                break;
            }
            case 'settings':
                this.settingsOpen.has(ids.op) ? this.settingsOpen.delete(ids.op) : this.settingsOpen.add(ids.op);
                if (this.settingsOpen.has(ids.op)) editor.open.add(ids.op);
                break;
            case 'add-operation':
                this.addOperation(editor.job(ids.job), actor.dataset.type);
                return;
            case 'delete-operation': {
                const { job, operation } = editor.operation(ids.op);
                job.operations.splice(job.operations.indexOf(operation), 1);
                editor.changed();
                break;
            }
            case 'add-point':
                this.addPoint(editor.operation(ids.op).operation, actor.dataset.kind);
                return;
            case 'delete-point': {
                const { operation, point } = editor.point(ids.point);
                operation.points.splice(operation.points.indexOf(point), 1);
                editor.changed();
                break;
            }
            case 'move-up': this.move({ job: ids.job }, -1); return;
            case 'move-down': this.move({ job: ids.job }, 1); return;
            case 'download-job': editor.downloadJob(ids.job); return;
            case 'duplicate-job': editor.duplicateJob(ids.job); return;
            case 'move-job': editor.askMoveJob(ids.job); return;
            case 'delete-job': editor.deleteJob(ids.job); return;
            default: return;
        }
        editor.saveView();
        this.render();
    }

    onKey(event) {
        // Alt with an arrow moves the row the cursor is in
        if (event.altKey && (event.key === 'ArrowUp' || event.key === 'ArrowDown')) {
            event.preventDefault();
            this.move(PartTree.rowIds(event.target), event.key === 'ArrowUp' ? -1 : 1);
            return;
        }
        // Enter moves down the column; on the last row it adds a row like it
        if (event.key !== 'Enter' || !event.target.matches('.pj-pt input')) return;
        event.preventDefault();
        const row = event.target.closest('.pj-pt');
        const next = row.nextElementSibling;
        if (next) {
            (next.querySelector(`[data-field="${event.target.dataset.field}"]`) || next.querySelector('input')).select();
        } else {
            const { operation, point } = this.editor.point(row.dataset.point);
            this.addPoint(operation, operation.type === 'line' ? 'straight' : point.type);
        }
    }

    addOperation(job, type) {
        const newPoint = (pointType, x, y) => ({ id: PartEditor.newId('pt'), type: pointType, x, y });
        const operation = { id: PartEditor.newId('op'), type, label: '', points: [newPoint('single', 1, 1)] };
        if (type !== 'drill') Object.assign(operation, { hold_time: 0, depth: null, lead_in: null, compensation: 'interior' });
        if (type === 'circle') operation.diameter = 0.5;
        if (type === 'hexagon') operation.flat_to_flat = 0.5;
        if (type === 'line') {
            Object.assign(operation, { compensation: 'none', pattern: null });
            operation.points = [newPoint('straight', 1, 1), newPoint('straight', 2, 1)];
        }
        // Operations are kept in the order they run, so that is where a new one goes
        const order = OPERATIONS_BY_JOB_TYPE[job.job_type];
        const before = job.operations.filter(other => order.indexOf(other.type) <= order.indexOf(type)).length;
        job.operations.splice(before, 0, operation);

        this.editor.open.add(job.id).add(operation.id);
        this.editor.saveView();
        this.render();
        this.editor.changed();
        this.row({ op: operation.id }).querySelector('.pj-label').focus();
    }

    /**
     * Add a row after the last. It starts where the last row is, so the
     * drawing stays whole while the new position is typed.
     * @param {string} kind - A point type, or 'close' to end a path where it starts
     */
    addPoint(operation, kind) {
        const last = operation.points[operation.points.length - 1] || { x: 0, y: 0 };
        const point = { id: PartEditor.newId('pt'), type: kind, x: last.x, y: last.y };
        if (kind === 'linear') Object.assign(point, { axis: 'x+', spacing: 0.5, count: 2 });
        if (kind === 'grid') Object.assign(point, { x_spacing: 0.5, y_spacing: 0.5, x_count: 2, y_count: 2 });
        if (kind === 'arc') Object.assign(point, { radius: 1, direction: 'cw', long_way: false });
        if (kind === 'close') Object.assign(point, { type: 'straight', x: operation.points[0].x, y: operation.points[0].y });
        operation.points.push(point);

        this.render();
        this.editor.changed();
        this.row({ point: point.id }).querySelector('input').select();
    }

    /**
     * Give every corner of a path one radius. A corner can be rounded where
     * two straight lines meet; on a closed path the last point is one too.
     * @param {string} text - The radius as typed; 0 makes every corner sharp
     */
    roundAll(operation, text) {
        const radius = Number(text);
        if (text.trim() === '' || Number.isNaN(radius) || radius < 0) return;
        const points = operation.points;
        const closed = PartTree.isClosed(operation);
        points.forEach((point, index) => {
            const next = points[index + 1] ?? (closed ? points[1] : null);
            if (index === 0) delete point.corner_radius;
            else if (point.type === 'straight' && next?.type === 'straight') point.corner_radius = radius || null;
        });
        this.render();
        this.editor.changed();
    }

    // --- Reordering: by dragging, or from the keyboard ---

    /**
     * Move a row one place up or down its list.
     * @param {object} ids - The row: the innermost of point, op and job that is set
     */
    move(ids, step) {
        const editor = this.editor;
        let list, item;
        if (ids.point) {
            const found = editor.point(ids.point);
            [list, item] = [found.operation.points, found.point];
        } else if (ids.op) {
            const found = editor.operation(ids.op);
            [list, item] = [found.job.operations, found.operation];
        } else {
            [list, item] = [editor.jobs, editor.job(ids.job)];
        }
        const from = list.indexOf(item);
        const to = from + step;
        // An operation can't pass one of another type: they run circles, hexagons, paths
        if (to < 0 || to >= list.length || (ids.op && !ids.point && list[to].type !== item.type)) return;
        // On a tube a job stays among the jobs of its side
        if (list === editor.jobs && list[to].tube_side !== item.tube_side) return;
        list.splice(from, 1);
        list.splice(to, 0, item);
        this.render();
        editor.changed();
    }

    /**
     * Make the rows of a list draggable by their grips. Lists in the same
     * group take each other's rows: a point can go to another operation of
     * the same type, an operation to another job of the same type.
     */
    bindSorting(list, level, group) {
        new Sortable(list, {
            group, handle: `[data-grip="${level}"]`, animation: 120,
            onEnd: () => {
                this.readOrder();
                this.render();
                this.editor.changed();
            },
        });
    }

    /** After a drop, put the jobs, operations and points in the order their rows are in. */
    readOrder() {
        const editor = this.editor;
        const operations = new Map();
        const points = new Map();
        editor.jobs.forEach(job => job.operations.forEach(operation => {
            operations.set(operation.id, operation);
            operation.points.forEach(point => points.set(point.id, point));
        }));
        const rows = (list, selector) => [...list.querySelectorAll(`:scope > ${selector}`)];

        // On a tube the jobs are in a list for each side, and a job dropped in one is on that side
        const jobRows = [...this.element.querySelectorAll('.pj-job')];
        editor.jobs = jobRows.map(jobRow => {
            const job = editor.job(jobRow.dataset.job);
            const side = jobRow.closest('.pj-side')?.dataset.side;
            if (side) job.tube_side = Number(side);
            const operationList = jobRow.querySelector('.pj-ops');
            if (!operationList) return job;  // Closed: its rows aren't on the page to be moved
            const order = OPERATIONS_BY_JOB_TYPE[job.job_type];
            job.operations = rows(operationList, '.pj-op').map(operationRow => {
                const operation = operations.get(operationRow.dataset.op);
                const pointList = operationRow.querySelector('.pj-pts');
                if (pointList) {
                    operation.points = rows(pointList, '.pj-pt').map(pointRow => points.get(pointRow.dataset.point));
                }
                return operation;
            }).sort((a, b) => order.indexOf(a.type) - order.indexOf(b.type));  // Stable: keeps the dropped order within a type
            return job;
        });
    }

    /** Open the rows down to a job, operation or point, scroll to it and mark it. */
    reveal(ids) {
        const editor = this.editor;
        editor.open.add(ids.job);
        if (ids.op) editor.open.add(ids.op);
        editor.saveView();
        this.render();
        const row = this.row(ids);
        if (!row) return;
        row.scrollIntoView({ block: 'center', behavior: 'smooth' });
        (ids.point ? row : row.querySelector('.pj-row')).classList.add('row-hot');
        if (ids.point) row.querySelector('input')?.select({ preventScroll: true });
    }
}

/**
 * Part Screen: the preview
 * One live drawing of every job, the validation list under it, and pointing
 * between rows and shapes. See part-editor.js for how the editor is split.
 *
 * The drawing comes from the preview_part op, which is sent the unsaved jobs,
 * so the tool compensation and arc maths stay on the server. In its SVG each
 * job is a <g data-job>, each operation a <g data-op> and each point's shapes
 * have data-point, so hiding and highlighting are classes added here, with no
 * new drawing. validate_part is sent the same unsaved jobs.
 */

const PREVIEW_DELAY_MS = 300;       // Wait this long after the last edit before redrawing
const PREVIEW_UNITS_PER_INCH = 50;  // The scale PreviewService draws at
const LABEL_MIN_INCH_PX = 60;       // Numbers and coordinates show once an inch is this wide on screen

class PartPreview {
    constructor(editor) {
        this.editor = editor;
        this.box = document.getElementById('previewBox');
        this.note = document.getElementById('previewNote');
        this.validationList = document.getElementById('previewValidation');
        this.coordsMode = document.getElementById('previewCoords');
        this.svg = null;
        this.view = null;     // The rectangle of the drawing on show, kept across redraws
        this.zoom = 1;        // Screen pixels per unit of the drawing
        this.fitZoom = 1;     // The zoom that fits the part, shown as 100%
        this.fitted = true;   // The view is the fitted one: nobody has zoomed or panned since
        this.face = null;     // Tube parts: the face on show; null for the first job's
        this.request = null;  // The redraw that is on its way
        this.timer = null;
        this.bindEvents();
    }

    // --- Drawing ---

    /** Redraw soon, once the typing pauses. */
    schedule() {
        clearTimeout(this.timer);
        this.timer = setTimeout(() => this.refresh(), PREVIEW_DELAY_MS);
    }

    /** Draw and check the jobs as they are on screen. The last good drawing stays if this one can't be made. */
    async refresh() {
        clearTimeout(this.timer);
        const editor = this.editor;
        const jobs = editor.payload();
        if (!jobs) {
            this.showNote('Fill in the highlighted fields to update the drawing.');
            return;
        }

        // A newer edit replaces a redraw that is still on its way
        this.request?.abort();
        const request = this.request = new AbortController();
        const input = { part_id: editor.part.id, jobs };
        try {
            const [preview, validation] = await Promise.all([
                API.op('preview_part', { ...input, coords_mode: this.coordsMode.value, face: this.face },
                    { signal: request.signal }),
                API.op('validate_part', input, { signal: request.signal }),
            ]);
            this.showNote(null);
            preview.jobs.forEach(job => {
                editor.colors[job.job_id] = job.color;
                editor.drawn[job.job_id] = job.drawn;
            });
            editor.validation = Object.fromEntries(validation.jobs.map(job => [job.job_id, job]));
            this.showDrawing(preview.svg);
            this.showValidation(validation);
            editor.tree.decorate();
        } catch (error) {
            if (error.name === 'AbortError') return;
            this.showNote(`Drawing not updated: ${error.message}`);
        }
    }

    showNote(text) {
        this.note.textContent = text || '';
        this.note.hidden = !text;
    }

    showDrawing(markup) {
        this.svg?.remove();
        this.box.insertAdjacentHTML('afterbegin', markup);
        this.svg = this.box.querySelector('svg');
        // The box sets the size; the view box sets what is seen
        this.svg.removeAttribute('width');
        this.svg.removeAttribute('height');
        this.applyHidden();
        // The view stays where it is while the part is edited
        if (this.view) {
            this.applyView();
        } else {
            this.fit();
        }
    }

    /** Tube parts: draw the jobs cut on another face. */
    showFace(face) {
        this.setFace(face);
        this.refresh();
    }

    /** Tube parts: choose the face the next drawing shows. */
    setFace(face) {
        this.face = face;
        this.view = null;  // Another face is another outline
    }

    /** Hide the jobs and operations whose eye is off. */
    applyHidden() {
        this.svg?.querySelectorAll('[data-job], [data-op]').forEach(group =>
            group.classList.toggle('pv-hidden', this.editor.hidden.has(group.dataset.job || group.dataset.op)));
    }

    // --- Validation ---

    showValidation(validation) {
        const line = (issue, jobId) => {
            const error = issue.severity === 'error';
            return `
            <div class="${error ? 'text-danger' : 'text-warning-emphasis'} ${issue.operation_id ? 'pv-issue-link' : ''}"
                 data-job="${jobId}" data-op="${issue.operation_id || ''}" data-point="${issue.point_id || ''}">
                <i class="bi ${error ? 'bi-x-octagon-fill' : 'bi-exclamation-triangle-fill'} me-1"></i>${PartTree.escape(issue.message)}
            </div>`;
        };
        this.validationList.innerHTML = validation.jobs.map(job => `
            <div class="mb-1">
                <span class="pv-issue-link fw-bold" data-job="${job.job_id}">${PartTree.escape(job.name)}</span>
                ${job.issues.length ? '' : '<span class="text-success ms-1"><i class="bi bi-check-circle-fill"></i> Ready to generate</span>'}
                ${job.issues.map(issue => line(issue, job.job_id)).join('')}
            </div>`).join('');
    }

    // --- The view: zoom, pan and fit ---

    /** Show the whole part, with the origin. */
    fit() {
        if (!this.svg) return;
        this.fitRect = this.svg.dataset.fit.split(' ').map(Number);
        this.showFit();
    }

    /** Show what fit() last showed, at the box's present size. */
    showFit() {
        const [x, y, w, h] = this.fitRect;
        this.view = { x, y, w, h };
        this.fitted = true;
        this.applyView();
        this.fitZoom = this.zoom;
        this.applyView();
    }

    applyView() {
        if (!this.svg || !this.view || !this.box.clientHeight) return;
        const view = this.view;
        // Widen or heighten the view to the box's proportions, so one zoom factor describes it
        const aspect = this.box.clientWidth / this.box.clientHeight;
        if (view.w / view.h < aspect) {
            const w = view.h * aspect;
            view.x -= (w - view.w) / 2;
            view.w = w;
        } else {
            const h = view.w / aspect;
            view.y -= (h - view.h) / 2;
            view.h = h;
        }
        this.zoom = this.box.clientWidth / view.w;
        this.svg.setAttribute('viewBox', `${view.x} ${view.y} ${view.w} ${view.h}`);
        // The drawing's own styles use this to keep text the same size on screen
        this.svg.style.setProperty('--pv-zoom', this.zoom);
        this.box.classList.toggle('pv-far', this.zoom * PREVIEW_UNITS_PER_INCH < LABEL_MIN_INCH_PX);
        document.getElementById('previewZoomLabel').textContent = `${Math.round(this.zoom / this.fitZoom * 100)}%`;
    }

    /** Zoom by a factor, keeping the drawing still under a point of the box (its centre by default). */
    zoomBy(factor, px = this.box.clientWidth / 2, py = this.box.clientHeight / 2) {
        if (!this.view) return;
        this.fitted = false;
        const view = this.view;
        const x = view.x + px / this.zoom;
        const y = view.y + py / this.zoom;
        view.w /= factor;
        view.h /= factor;
        view.x = x - px / (this.zoom * factor);
        view.y = y - py / (this.zoom * factor);
        this.applyView();
    }

    bindEvents() {
        const box = this.box;
        document.getElementById('previewZoomIn').addEventListener('click', () => this.zoomBy(1.4));
        document.getElementById('previewZoomOut').addEventListener('click', () => this.zoomBy(1 / 1.4));
        document.getElementById('previewFit').addEventListener('click', () => this.fit());
        this.coordsMode.addEventListener('change', () => this.refresh());
        document.getElementById('previewNumbers').addEventListener('change', event =>
            box.classList.toggle('pv-no-seq', !event.target.checked));
        // The box changes size with the window and with the validation list under it
        new ResizeObserver(() => (this.fitted && this.view ? this.showFit() : this.applyView())).observe(box);

        box.addEventListener('wheel', event => {
            event.preventDefault();
            const bounds = box.getBoundingClientRect();
            this.zoomBy(Math.exp(-event.deltaY * 0.002), event.clientX - bounds.left, event.clientY - bounds.top);
        }, { passive: false });

        // Drag to pan. A press that doesn't move is a click on whatever is under it.
        let drag = null;
        box.addEventListener('pointerdown', event => {
            drag = { x: event.clientX, y: event.clientY, moved: false };
            box.setPointerCapture(event.pointerId);
        });
        box.addEventListener('pointermove', event => {
            if (!drag || !this.view) return;
            const dx = event.clientX - drag.x;
            const dy = event.clientY - drag.y;
            if (!drag.moved && Math.hypot(dx, dy) < 4) return;
            drag.moved = true;
            this.fitted = false;
            box.classList.add('panning');
            this.view.x -= dx / this.zoom;
            this.view.y -= dy / this.zoom;
            drag.x = event.clientX;
            drag.y = event.clientY;
            this.applyView();
        });
        const endDrag = event => {
            box.classList.remove('panning');
            if (drag && !drag.moved && event.type === 'pointerup') {
                const ids = this.shapeIds(document.elementFromPoint(event.clientX, event.clientY));
                if (ids) this.editor.tree.reveal(ids);
            }
            drag = null;
        };
        box.addEventListener('pointerup', endDrag);
        box.addEventListener('pointercancel', endDrag);

        box.addEventListener('mouseover', event => this.setFocus(this.shapeIds(event.target), true));
        box.addEventListener('mouseleave', () => this.setFocus(null));

        // A problem in the list opens the row it is about
        this.validationList.addEventListener('click', event => {
            const link = event.target.closest('.pv-issue-link');
            if (!link) return;
            const { job, op, point } = link.dataset;
            this.editor.tree.reveal({ job, op: op || undefined, point: point || undefined });
        });
    }

    // --- Pointing at things, in both directions ---

    /** The job, operation and point a shape of the drawing belongs to, or null if it is not one. */
    shapeIds(element) {
        const operation = element?.closest?.('[data-op]');
        if (!operation) return null;
        return {
            point: element.closest('[data-point]')?.dataset.point,
            op: operation.dataset.op,
            job: operation.closest('[data-job]').dataset.job,
        };
    }

    /**
     * Pick out a job, operation or point in the drawing and dim the rest.
     * @param {object|null} focus - {job, op, point}: the innermost that is set is picked out
     * @param {boolean} markRow - Also mark its row (when the pointer is on the drawing)
     */
    setFocus(focus, markRow = false) {
        const hidden = this.editor.hidden;
        document.querySelectorAll('.pv-lit, .pv-hot, .row-hot').forEach(element =>
            element.classList.remove('pv-lit', 'pv-hot', 'row-hot'));
        // Pointing at something that is hidden picks nothing out
        if (!focus?.job || hidden.has(focus.job) || hidden.has(focus.op)) focus = null;
        this.svg?.classList.toggle('pv-focus', Boolean(focus));
        if (!focus || !this.svg) return;

        const lit = focus.op ? `[data-op="${focus.op}"]` : `[data-job="${focus.job}"] .pv-op`;
        this.svg.querySelectorAll(lit).forEach(group => group.classList.add('pv-lit'));
        if (focus.point) {
            this.svg.querySelectorAll(`[data-point="${focus.point}"]`).forEach(shape => shape.classList.add('pv-hot'));
        }
        if (markRow) {
            const tree = this.editor.tree;
            const row = (focus.point && tree.row(focus))
                || tree.row({ op: focus.op })?.querySelector('.pj-row')
                || tree.row({ job: focus.job })?.querySelector('.pj-row');
            row?.classList.add('row-hot');
        }
    }
}

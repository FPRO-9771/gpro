/**
 * Part Screen Controller
 * One part: its jobs, operations and points, edited in place beside one live
 * drawing of the whole part (templates/part/view.html).
 *
 * The editor is split by concern:
 *   part-editor.js          PartEditor: the state, saving, and the page's own buttons
 *   part-editor-tree.js     PartTree: the accordion and everything typed or dragged in it
 *   part-editor-preview.js  PartPreview: the drawing, its view, validation and pointing
 *
 * State is the part's jobs, exactly as the save_part_jobs op takes and returns
 * them. UnsavedChanges holds the saved copy; everything on screen is worked
 * out from the two. Nothing is saved until Save.
 */

/** How each operation type is shown. Which types a job may hold, and the shape of each, is web/ops/operations.py. */
const OPERATION_TYPES = {
    drill: { icon: 'bi-record-circle', name: 'Holes', place: 'hole' },
    circle: { icon: 'bi-circle', name: 'Circles', place: 'place' },
    hexagon: { icon: 'bi-hexagon', name: 'Hexagons', place: 'place' },
    line: { icon: 'bi-bezier2', name: 'Path', place: 'cut' },
};
/** The order operations run in: a cut job runs circles, then hexagons, then paths. */
const OPERATIONS_BY_JOB_TYPE = { drill: ['drill'], cut: ['circle', 'hexagon', 'line'] };

class PartEditor {
    /**
     * @param {object} data - From the page: part (output of get_part), tools
     *     (list_tools) and material (the part's material, or null)
     */
    constructor(data) {
        this.part = data.part;
        this.tools = data.tools;
        this.material = data.material;
        this.isTube = data.material?.form === 'tube';
        // A tube's four sides, as get_part gives them. What is decided about a
        // side is saved at once, by set_tube_side; which side a job is on is
        // saved with the jobs
        this.sides = data.part.tube_sides || [];

        // What the last drawing and check said about each job, by job id
        this.colors = {};
        this.validation = {};

        // What is open and what is hidden: kept per part in this browser, not saved to the part
        const stored = JSON.parse(localStorage.getItem(this.viewKey()) || 'null');
        this.open = new Set(stored?.open ?? this.part.jobs.map(job => job.id));
        this.hidden = new Set(stored?.hidden ?? []);
        // An empty job (a new one) is open, ready for its first operation
        this.part.jobs.filter(job => !job.operations.length).forEach(job => this.open.add(job.id));

        this.unsaved = new UnsavedChanges();
        this.tree = new PartTree(this, document.getElementById('partTree'));
        this.preview = new PartPreview(this);
        this.bindPage();
        this.load(this.part.jobs);
    }

    // --- State ---

    /** Take jobs from the server as the new saved state. */
    load(jobs) {
        this.jobs = jobs;
        this.unsaved.setOriginal(jobs);
        this.tree.render();
        this.preview.refresh();
    }

    job(id) {
        return this.jobs.find(job => job.id === id);
    }

    /** An operation and the job it is in. */
    operation(id) {
        for (const job of this.jobs) {
            const operation = job.operations.find(candidate => candidate.id === id);
            if (operation) return { job, operation };
        }
        return {};
    }

    /** A point, with the operation and job it is in. */
    point(id) {
        for (const job of this.jobs) {
            for (const operation of job.operations) {
                const point = operation.points.find(candidate => candidate.id === id);
                if (point) return { job, operation, point };
            }
        }
        return {};
    }

    static newId(prefix) {
        return `${prefix}_${Math.random().toString(16).slice(2, 10).padEnd(8, '0')}`;
    }

    /** Something was edited: show it as unsaved and redraw soon. */
    changed() {
        this.unsaved.update(this.jobs);
        this.preview.schedule();
    }

    viewKey() {
        return `partEditor.view.${this.part.id}`;
    }

    saveView() {
        localStorage.setItem(this.viewKey(),
            JSON.stringify({ open: [...this.open], hidden: [...this.hidden] }));
    }

    /**
     * The jobs as the save_part_jobs, preview_part and validate_part ops take
     * them, or null while a name or a number is missing.
     */
    payload() {
        let complete = true;
        const check = value => {
            if (value === null || Number.isNaN(value)) complete = false;
        };
        const jobs = this.jobs.map(job => {
            if (!job.name) complete = false;
            job.operations.forEach(operation => {
                [operation.diameter, operation.flat_to_flat, operation.hold_time,
                    operation.lead_in?.approach_angle, operation.pattern?.spacing, operation.pattern?.count]
                    .forEach(value => value !== undefined && check(value));
                if (Number.isNaN(operation.depth)) complete = false;  // Empty is fine: cut through
                operation.points.forEach(point => {
                    // A corner may have no radius. An arc has a radius, or else
                    // a centre and perhaps no direction
                    const optional = ['corner_radius', 'direction',
                        ...(point.center_x == null ? ['center_x', 'center_y'] : ['radius'])];
                    Object.entries(point).forEach(([field, value]) =>
                        check(optional.includes(field) ? value ?? 0 : value));
                });
            });
            const sent = {
                job_id: job.id, name: job.name, tool_id: job.tool_id, operations: job.operations,
            };
            if (this.isTube) sent.tube_side = job.tube_side || 1;
            return sent;
        });
        return complete ? jobs : null;
    }

    // --- Saving ---

    /**
     * Save every job in one step.
     * @returns {Promise<boolean>} - Whether everything is now saved
     */
    async save() {
        if (!this.unsaved.hasChanges()) return true;
        const jobs = this.payload();
        if (!jobs) {
            Notify.error('Fill in the highlighted fields before saving');
            return false;
        }
        try {
            const saved = await API.op('save_part_jobs', { part_id: this.part.id, jobs });
            // A job put on a side settles what that side is
            if (this.isTube) this.sides = (await API.op('get_part', { part_id: this.part.id })).tube_sides;
            this.load(saved.jobs);
            Notify.success('Part saved');
            return true;
        } catch (error) {
            Notify.error(`Could not save: ${error.message}`);
            return false;
        }
    }

    async discard() {
        if (!await Notify.confirm('Discard all unsaved changes?', { confirmText: 'Discard', danger: true })) return;
        this.jobs = this.unsaved.discard();
        this.tree.render();
        this.preview.refresh();
    }

    /**
     * Before something that works on the saved part (a download, adding or
     * deleting a job, editing the part): offer to save what is unsaved.
     * @returns {Promise<boolean>} - Whether to go ahead
     */
    async savedFirst() {
        if (!this.unsaved.hasChanges()) return true;
        const save = await Notify.confirm(
            'This part has unsaved changes. Save them first?', { confirmText: 'Save and continue' });
        return save && this.save();
    }

    // --- The page's own buttons, and the job menus ---

    bindPage() {
        // Forms on the page (new job, edit, duplicate or delete the part) reload it, so save first
        document.addEventListener('submit', async event => {
            if (!this.unsaved.hasChanges()) return;
            event.preventDefault();
            event.stopPropagation();
            if (await this.savedFirst()) event.target.requestSubmit(event.submitter);
        }, true);

        // Ask before one of those forms is opened in a modal, not on top of it once it is filled in
        document.addEventListener('show.bs.modal', async event => {
            const modal = event.target;
            if (!this.unsaved.hasChanges() || !modal.querySelector('form')) return;
            event.preventDefault();
            if (await this.savedFirst()) bootstrap.Modal.getOrCreateInstance(modal).show();
        });

        // Downloads are generated from the saved part
        document.addEventListener('click', async event => {
            const link = event.target.closest('a[data-download]');
            if (!link || !this.unsaved.hasChanges()) return;
            event.preventDefault();
            event.stopPropagation();
            if (await this.savedFirst()) link.click();
        }, true);

        document.getElementById('moveJobForm').addEventListener('submit', event => {
            event.preventDefault();
            event.stopPropagation();
            this.moveJobToPart(event.target.dataset.jobId, event.target.elements.part_id.value);
        }, true);
    }

    /** Run an op that changes which jobs the part has, then show the part it leaves. */
    async changeJobs(name, params, goTo = null) {
        if (!await this.savedFirst()) return;
        try {
            await API.op(name, params);
        } catch (error) {
            Notify.error(error.message);
            return;
        }
        if (goTo) {
            window.location.href = goTo;
        } else {
            window.location.reload();
        }
    }

    /**
     * Tube parts: say what a side with no jobs is.
     * @param {string|null} answer - 'none', 'same', or null for not decided
     */
    setSide(side, answer) {
        this.changeJobs('set_tube_side', { part_id: this.part.id, side, answer });
    }

    duplicateJob(jobId) {
        this.changeJobs('create_job', { part_id: this.part.id, copy_from_job_id: jobId });
    }

    async deleteJob(jobId) {
        const confirmed = await Notify.confirm(
            `Delete the job "${this.job(jobId).name}"? This cannot be undone.`,
            { confirmText: 'Delete', danger: true });
        if (confirmed) this.changeJobs('delete_job', { job_id: jobId });
    }

    /** Open the Move to part modal for a job. */
    askMoveJob(jobId) {
        const form = document.getElementById('moveJobForm');
        form.dataset.jobId = jobId;
        form.querySelector('[data-job-name]').textContent = this.job(jobId).name;
        bootstrap.Modal.getOrCreateInstance(document.getElementById('moveJobModal')).show();
    }

    moveJobToPart(jobId, partId) {
        bootstrap.Modal.getInstance(document.getElementById('moveJobModal'))?.hide();
        this.changeJobs('move_job', { job_id: jobId, part_id: partId },
            window.location.pathname.replace(this.part.id, partId));
    }

    async downloadJob(jobId) {
        if (!await this.savedFirst()) return;
        API.download(API.opUrl('download_gcode', { job_id: jobId }))
            .catch(error => Notify.error(error.message));
    }
}

// Initialize when page loads
let partEditor;
document.addEventListener('DOMContentLoaded', () => {
    partEditor = new PartEditor(PART_EDITOR_DATA);
});

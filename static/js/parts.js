/**
 * Parts home screen and part page
 *
 * Small behaviours for templates/index.html and templates/part/view.html.
 * Each one starts only if the page has the element it works on.
 */

const Parts = {
    init() {
        this.initAutoSubmit();
        this.initFilter();
        this.initTubeLength();
        this.initJobCards();
    },

    /** A select with data-auto-submit submits its form when changed (the season selector). */
    initAutoSubmit() {
        document.querySelectorAll('select[data-auto-submit]').forEach(select => {
            select.addEventListener('change', () => select.form.submit());
        });
    },

    /** Home screen: show only the parts whose name contains what is typed, and hide empty categories. */
    initFilter() {
        const input = document.getElementById('part-filter');
        if (!input) return;

        input.addEventListener('input', () => {
            const query = input.value.trim().toLowerCase();
            let shown = 0;
            document.querySelectorAll('.part-category').forEach(card => {
                let shownInCard = 0;
                card.querySelectorAll('.part-row').forEach(row => {
                    const matches = row.dataset.name.includes(query);
                    row.classList.toggle('d-none', !matches);
                    if (matches) shownInCard++;
                });
                card.classList.toggle('d-none', shownInCard === 0);
                shown += shownInCard;
            });
            document.getElementById('part-filter-empty').classList.toggle('d-none', shown > 0);
        });
    },

    /** Part form: the tube length field is shown only when the chosen material is a tube. */
    initTubeLength() {
        document.querySelectorAll('select[data-part-material]').forEach(select => {
            const field = select.form.querySelector('[data-tube-only]');
            const update = () => {
                const isTube = select.selectedOptions[0]?.dataset.form === 'tube';
                field.classList.toggle('d-none', !isTube);
            };
            select.addEventListener('change', update);
            update();
        });
    },

    /** Part page: draw each job and say whether it is ready to generate. */
    initJobCards() {
        document.querySelectorAll('.job-card').forEach(card => {
            const jobId = card.dataset.jobId;
            this.loadPreview(jobId, card.querySelector('[data-job-preview]'));
            this.loadValidation(jobId, card.querySelector('[data-job-validation]'));
        });
    },

    async loadPreview(jobId, container) {
        try {
            const preview = await API.op('preview_job', { job_id: jobId });
            container.innerHTML = preview.svg;
            // The drawing is the whole machine bed with the origin at the bottom left,
            // which is where parts are, so start there
            container.scrollTop = container.scrollHeight;
            container.scrollLeft = 0;
        } catch (error) {
            container.replaceChildren(this.message('text-muted', `No preview: ${error.message}`));
        }
    },

    async loadValidation(jobId, container) {
        let result;
        try {
            result = await API.op('validate_job', { job_id: jobId });
        } catch (error) {
            container.replaceChildren(this.message('text-danger', error.message));
            return;
        }
        const lines = [
            ...result.errors.map(text => this.message('text-danger', text, 'bi-x-octagon-fill')),
            ...result.warnings.map(text => this.message('text-warning-emphasis', text, 'bi-exclamation-triangle-fill')),
        ];
        if (result.valid) {
            lines.unshift(this.message('text-success', 'Ready to generate', 'bi-check-circle-fill'));
        }
        container.replaceChildren(...lines);
    },

    /** One line of text with an optional icon. The text is inserted as text, never as HTML. */
    message(className, text, icon = null) {
        const line = document.createElement('div');
        line.className = className;
        if (icon) {
            const symbol = document.createElement('i');
            symbol.className = `bi ${icon} me-1`;
            line.appendChild(symbol);
        }
        line.appendChild(document.createTextNode(text));
        return line;
    }
};

document.addEventListener('DOMContentLoaded', () => Parts.init());

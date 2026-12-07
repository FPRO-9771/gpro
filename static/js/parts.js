/**
 * Parts home screen and the part form
 *
 * Small behaviours for templates/index.html and the part form modal, which is
 * also on the part screen. The part screen's editor is static/js/part-editor.js.
 * Each one starts only if the page has the element it works on.
 */

const Parts = {
    init() {
        this.initAutoSubmit();
        this.initFilter();
        this.initTubeLength();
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
    }
};

document.addEventListener('DOMContentLoaded', () => Parts.init());

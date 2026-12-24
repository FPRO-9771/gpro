/**
 * Parts page and the part form
 *
 * Small behaviours for templates/parts_base.html and the part form modal, which is
 * also on the part screen. The part screen's editor is static/js/part-editor.js.
 * Each one starts only if the page has the element it works on.
 */

const Parts = {
    init() {
        this.initAutoSubmit();
        this.initSearch();
        this.initTubeLength();
    },

    /** A select with data-auto-submit submits its form when changed (the season selector). */
    initAutoSubmit() {
        document.querySelectorAll('select[data-auto-submit]').forEach(select => {
            select.addEventListener('change', () => select.form.submit());
        });
    },

    /** Parts page: show what matches in GPRO and Onshape in place of the page, while typing. */
    initSearch() {
        const input = document.getElementById('part-search');
        if (!input) return;
        const page = document.getElementById('parts-page');    // Not there on the search page itself
        const results = document.getElementById('search-results');
        const home = page ? null : '/';
        let pageUrl = null;    // The page's address, while results are shown instead
        let timer = null;
        let latest = 0;

        const search = async (query) => {
            const mine = ++latest;
            if (!query) {
                if (home) { window.location.href = home; return; }
                results.hidden = true;
                page.hidden = false;
                if (pageUrl) history.replaceState(history.state, '', pageUrl);
                pageUrl = null;
                return;
            }
            const url = `/search?${new URLSearchParams({ q: query })}`;
            try {
                const html = await API.html(`${url}&fragment=1`);
                if (mine !== latest) return;    // Typed on since
                results.innerHTML = html;
                results.hidden = false;
                if (page) page.hidden = true;
                pageUrl = pageUrl || window.location.href;
                history.replaceState(history.state, '', url);    // So Back returns to the results
            } catch (error) {
                if (mine === latest) Notify.error(error.message);
            }
        };
        input.addEventListener('input', () => {
            clearTimeout(timer);
            const query = input.value.trim();
            timer = setTimeout(() => search(query), query ? 200 : 0);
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

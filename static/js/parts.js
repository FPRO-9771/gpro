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
        this.initPicking();
        this.initLinks();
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
    },

    /** A project: Select shows a tick box on each part, and a bar to move the ticked ones. */
    initPicking() {
        const list = document.getElementById('project-parts');
        const toggle = list?.querySelector('[data-pick-toggle]');
        if (!toggle) return;
        const bar = list.querySelector('[data-pick-bar]');
        const boxes = () => [...list.querySelectorAll('.pick')];    // The build list draws its rows again

        const count = () => {
            const ticked = boxes().filter(box => box.checked).length;
            bar.querySelector('[data-pick-count]').textContent = ticked;
            bar.querySelector('[data-pick-move]').disabled = !ticked;
        };
        toggle.addEventListener('click', () => {
            const picking = list.classList.toggle('picking');
            toggle.textContent = picking ? 'Done' : 'Select';
            toggle.classList.toggle('btn-primary', picking);
            toggle.classList.toggle('btn-outline-primary', !picking);
            bar.hidden = !picking;
            boxes().forEach(box => { box.checked = false; });
            count();
        });
        list.addEventListener('change', count);
    },

    /** Description and Links: a button for one more empty link. */
    initLinks() {
        const row = document.querySelector('[data-link-row]');
        document.querySelector('[data-add-link]')?.addEventListener('click', event => {
            const added = row.cloneNode(true);
            added.querySelectorAll('input').forEach(input => { input.value = ''; });
            event.currentTarget.before(added);
            added.querySelector('input').focus();
        });
    }
};

document.addEventListener('DOMContentLoaded', () => Parts.init());

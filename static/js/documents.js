/**
 * A project's documents (templates/partials/documents.html). fpro.team keeps them: the list comes from
 * there each time, and a file goes from the browser straight to it, never through GPRO.
 *
 * If fpro.team doesn't answer, the box says so and the rest of the page carries on.
 */
const Documents = (() => {
    const esc = text => API.escapeHtml(text);
    let box, list, add, picker, naming;
    let project;
    let limits = { large: 0, largest: 0 };
    let documents = [];
    let removed = false;        // Whether the removed ones are shown
    let replacing = null;       // The document that the file being chosen is a newer version of

    const ICONS = { pdf: 'bi-file-earmark-pdf', png: 'bi-file-earmark-image', jpg: 'bi-file-earmark-image' };
    const day = time => new Date(time).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
    const sized = size => (size < 100 * 1024 ? `${Math.ceil(size / 1024)} KB` : `${(size / 1024 / 1024).toFixed(1)} MB`);
    const newest = item => item.versions[item.versions.length - 1];
    const find = id => documents.find(item => item.id === id);
    const about = version => `${esc(version.kind)}, ${sized(version.size)}, ${esc(version.by)}, ${day(version.at)}`;
    const icon = version => ICONS[version.kind.toLowerCase()] || 'bi-file-earmark';

    function row(item) {
        const latest = newest(item);
        if (removed) {
            return `<li class="list-group-item d-flex flex-wrap justify-content-between align-items-center gap-2">
                <span><i class="bi ${icon(latest)} text-muted"></i> ${esc(item.name)} <span class="d-block small text-muted">Removed by ${esc(item.removed_by)}</span></span>
                <button type="button" class="btn btn-sm btn-outline-primary" data-document-act="back" data-id="${esc(item.id)}">Put Back</button></li>`;
        }
        const older = item.versions.slice(0, -1).reverse().map(version =>
            `<li class="small">Version ${version.number}: <a href="${esc(version.url)}" target="_blank" rel="noopener">open</a>, ${esc(version.by)}, ${day(version.at)}
                <button type="button" class="btn btn-link btn-sm p-0 align-baseline" data-document-act="use" data-id="${esc(item.id)}" data-version="${version.number}">Go back to this one</button></li>`).join('');
        return `<li class="list-group-item d-flex justify-content-between align-items-start gap-2">
            <div class="document-name"><i class="bi ${icon(latest)} text-muted"></i> <a href="${esc(item.url)}" target="_blank" rel="noopener">${esc(item.name)}</a>
                <div class="small text-muted">${about(latest)}${latest.shown ? '' : ' · downloads'}</div>
                ${older ? `<details class="small"><summary>${item.versions.length - 1} older</summary><ul class="list-unstyled mb-0 mt-1">${older}</ul></details>` : ''}</div>
            <div class="dropdown"><button type="button" class="btn btn-sm btn-outline-primary" data-bs-toggle="dropdown" aria-label="Actions for ${esc(item.name)}"><i class="bi bi-three-dots"></i></button>
                <ul class="dropdown-menu dropdown-menu-end">
                    <li><button type="button" class="dropdown-item" data-document-act="replace" data-id="${esc(item.id)}"><i class="bi bi-upload"></i> Add a Newer Version</button></li>
                    <li><button type="button" class="dropdown-item" data-document-act="rename" data-id="${esc(item.id)}"><i class="bi bi-pencil"></i> Rename</button></li>
                    <li><button type="button" class="dropdown-item" data-document-act="remove" data-id="${esc(item.id)}"><i class="bi bi-trash"></i> Remove</button></li>
                </ul></div></li>`;
    }

    function draw() {
        const empty = removed ? 'Nothing has been removed.' : 'None yet. Add PDFs of drawings, plans or instructions.';
        const rows = documents.length ? `<ul class="list-group list-group-flush">${documents.map(row).join('')}</ul>`
            : `<p class="text-muted px-3 pt-2 mb-0">${empty}</p>`;
        list.innerHTML = `${rows}<p class="small text-muted px-3 py-2 mb-0">${removed ? '' : 'Everyone who can sign in to fpro.team can open and change these, parents too. '}
            <button type="button" class="btn btn-link btn-sm p-0 align-baseline" data-document-act="removed">${removed ? 'Back to the documents' : 'Removed documents'}</button></p>`;
        add.hidden = removed;
        // On the button that unfolds the box on a phone
        const count = document.querySelector('[data-document-count]');
        if (count && !removed) count.textContent = documents.length;
    }

    /** Say why there is no list, with a way on. */
    function fail(error) {
        add.hidden = true;
        const way = error.code === 'denied' || error.code === 'signed_out'
            ? `<a href="/sign-in?next=${encodeURIComponent(location.pathname)}">Sign in</a>`
            : '<button type="button" class="btn btn-link btn-sm p-0 align-baseline" data-document-act="again">Try again</button>';
        list.innerHTML = `<p class="text-muted px-3 py-2 mb-0">${esc(error.message)} ${way}</p>`;
    }

    async function load() {
        try {
            const answer = await API.op('list_documents', { project_id: project, removed });
            documents = answer.documents;
            limits = answer;
            draw();
        } catch (error) {
            fail(error);
        }
    }

    /** Run an op about a document, then show the list as it is now, whether or not it worked. */
    async function run(name, params, done) {
        try {
            await API.op(name, params);
            if (done) Notify.success(done);
        } catch (error) {
            Notify.error(error.message);
        }
        await load();
    }

    async function send(file) {
        const target = replacing;
        if (file.size > limits.largest) {
            Notify.error(`${file.name} is ${sized(file.size)}. The most is ${sized(limits.largest)}.`);
            return;
        }
        if (file.size > limits.large && !await Notify.confirm(
            `${file.name} is ${sized(file.size)}, which is slow to open on a phone. Does it have to be that big? You can export only the part people need, not the whole robot.`,
            { confirmText: 'Add It Anyway' })) return;
        add.disabled = true;
        list.insertAdjacentHTML('afterbegin', `<p class="px-3 py-2 mb-0" data-document-sending><span class="spinner-border spinner-border-sm" role="status"></span> Sending ${esc(file.name)}...</p>`);
        try {
            const address = await API.op('start_document_upload', {
                file_name: file.name, ...(target ? { document_id: target } : { project_id: project }) });
            const reply = await fetch(address.url, { method: 'PUT', body: file });
            const answer = await reply.json();
            if (!reply.ok) throw new Error(answer.error);
            Notify.success(target ? `${answer.name} has a newer version. Its link opens it.` : `${answer.name} is added.`);
        } catch (error) {
            // Without an answer the browser's own words say nothing to anyone
            Notify.error(error instanceof TypeError || error instanceof SyntaxError
                ? `${file.name} did not get there. Check the list, then try again.` : error.message);
        }
        add.disabled = false;
        await load();
    }

    function choose(id) {
        replacing = id;
        picker.value = '';      // So that the same file can be chosen again
        picker.click();
    }

    const ACTS = {
        again: load,
        removed() { removed = !removed; return load(); },
        replace: id => choose(id),
        rename(id) {
            const form = naming.querySelector('form');
            form.dataset.id = id;
            form.elements.name.value = find(id).name;
            bootstrap.Modal.getOrCreateInstance(naming).show();
        },
        async remove(id) {
            const { name } = find(id);
            if (await Notify.confirm(`Remove "${name}"? Links to it will stop working. It can be put back.`, { confirmText: 'Remove', danger: true })) {
                await run('remove_document', { document_id: id }, `${name} is removed.`);
            }
        },
        back: id => run('put_back_document', { document_id: id }, `${find(id).name} is back.`),
        async use(id, version) {
            if (await Notify.confirm(`Go back to version ${version} of "${find(id).name}"? Its link will open that one. The newer one is kept.`, { confirmText: 'Go Back' })) {
                await run('use_document_version', { document_id: id, version: Number(version) });
            }
        },
    };

    function init() {
        box = document.getElementById('documents');
        if (!box) return;
        project = Number(box.dataset.project);
        list = box.querySelector('[data-document-list]');
        add = box.querySelector('[data-document-add]');
        picker = box.querySelector('[data-document-file]');
        naming = document.getElementById('documentNameModal');
        add.addEventListener('click', () => choose(null));
        picker.addEventListener('change', () => { if (picker.files[0]) send(picker.files[0]); });
        box.addEventListener('click', event => {
            const pressed = event.target.closest('[data-document-act]');
            if (pressed) ACTS[pressed.dataset.documentAct](pressed.dataset.id, pressed.dataset.version);
        });
        naming.querySelector('form').addEventListener('submit', event => {
            event.preventDefault();
            const form = event.target;
            bootstrap.Modal.getInstance(naming).hide();
            run('rename_document', { document_id: form.dataset.id, name: form.elements.name.value });
        });
        load();
    }

    document.addEventListener('DOMContentLoaded', init);
    return { load };
})();

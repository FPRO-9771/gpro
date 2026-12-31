/**
 * Parts page, what is in Onshape: the buttons that copy from Onshape or hide a
 * folder, adding a document by its link, and opening a document to see its parts.
 */

// A button with data-onshape-op runs that op, then shows the page again, or the data-then page
document.addEventListener('click', async (event) => {
    const button = event.target.closest('[data-onshape-op]');
    if (!button) return;
    event.preventDefault();
    const { onshapeOp, id, hidden, refresh, busy, then } = button.dataset;
    const params = {};
    if (id) params.id = id;
    if (hidden) params.hidden = hidden === 'true';
    if (refresh) params.refresh = true;

    await runOnshapeOp(button, busy, onshapeOp, params, () => {
        if (then) window.location.href = then;
        else window.location.reload();
    });
});

/** Run an op with its button busy, then done(answer). The button comes back only if it fails. */
async function runOnshapeOp(button, busy, name, params, done) {
    const label = button.innerHTML;
    button.disabled = true;
    if (busy) button.innerHTML = `<span class="spinner-border spinner-border-sm"></span> ${API.escapeHtml(busy)}`;
    try {
        done(await API.op(name, params));
    } catch (error) {
        Notify.error(error.message);
        button.disabled = false;
        button.innerHTML = label;
    }
}

// Add by Link: adds the document, then opens it in its folder
document.getElementById('add-document-form')?.addEventListener('submit', (event) => {
    event.preventDefault();
    const form = event.target;
    const button = form.querySelector('[type="submit"]');
    if (button.disabled) return;
    runOnshapeOp(button, 'Adding...', 'add_onshape_document', { link: form.elements.link.value }, (added) => {
        window.location.href = `${form.dataset.then}?${new URLSearchParams({ id: added.id })}`;
    });
});
document.getElementById('addDocumentModal')?.addEventListener('shown.bs.modal', () => {
    document.getElementById('add-document-link').focus();
});

// A document's parts are fetched the first time it is opened. Which are open is kept in the
// address, so coming back from a part shows them open.
['show', 'hide'].forEach((change) => document.addEventListener(`${change}.bs.collapse`, async (event) => {
    const contents = event.target;
    const id = contents.dataset.document;
    if (!id) return;    // Something inside a document
    const url = new URL(window.location);
    const open = new Set(url.searchParams.getAll('open'));
    if (change === 'show') open.add(id); else open.delete(id);
    url.searchParams.delete('open');
    open.forEach((item) => url.searchParams.append('open', item));
    history.replaceState(history.state, '', url);

    const { from } = contents.dataset;
    if (change !== 'show' || !from) return;
    delete contents.dataset.from;
    try {
        contents.innerHTML = await API.html(from);
    } catch (error) {
        contents.dataset.from = from;    // Opening it again tries again
        contents.innerHTML = `<p class="text-danger px-3 py-2 mb-0">${API.escapeHtml(error.message)}</p>`;
    }
}));

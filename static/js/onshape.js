/**
 * Parts page, what is in Onshape: the buttons that copy from Onshape or hide a
 * folder, and opening a document to see its parts.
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

    const label = button.innerHTML;
    button.disabled = true;
    if (busy) button.innerHTML = `<span class="spinner-border spinner-border-sm"></span> ${API.escapeHtml(busy)}`;
    try {
        await API.op(onshapeOp, params);
        if (then) window.location.href = then;
        else window.location.reload();
    } catch (error) {
        Notify.error(error.message);
        button.disabled = false;
        button.innerHTML = label;
    }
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

/**
 * Onshape Library: the buttons that copy from Onshape or hide a folder, and the
 * filter over a document's parts.
 */

// A button with data-onshape-op runs that op, then shows the page again
document.addEventListener('click', async (event) => {
    const button = event.target.closest('[data-onshape-op]');
    if (!button) return;
    event.preventDefault();
    const { onshapeOp, id, hidden, refresh, busy } = button.dataset;
    const params = {};
    if (id) params.id = id;
    if (hidden) params.hidden = hidden === 'true';
    if (refresh) params.refresh = true;

    const label = button.innerHTML;
    button.disabled = true;
    if (busy) button.innerHTML = `<span class="spinner-border spinner-border-sm"></span> ${API.escapeHtml(busy)}`;
    try {
        await API.op(onshapeOp, params);
        window.location.reload();
    } catch (error) {
        Notify.error(error.message);
        button.disabled = false;
        button.innerHTML = label;
    }
});

// Narrow the parts to those whose name has every word
document.getElementById('library-filter')?.addEventListener('input', (event) => {
    const words = event.target.value.toLowerCase().split(/\s+/);
    let shown = 0;
    document.querySelectorAll('.library-part').forEach((part) => {
        const match = words.every((word) => part.dataset.name.includes(word));
        part.classList.toggle('d-none', !match);
        shown += match;
    });
    document.getElementById('library-empty').classList.toggle('d-none', shown > 0);
});

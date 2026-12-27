/**
 * Guides: a button with data-copy="#id" copies the text of that field.
 */
document.querySelectorAll('[data-copy]').forEach(button => {
    button.addEventListener('click', async () => {
        try {
            await navigator.clipboard.writeText(document.querySelector(button.dataset.copy).value);
            Notify.success('Copied. Paste it into a new Claude chat.');
        } catch {
            Notify.error("Couldn't copy it. Download the file instead.");
        }
    });
});

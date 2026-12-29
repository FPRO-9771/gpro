/**
 * Copy buttons: a button with data-copy="#id" copies the text of that field. data-copied and
 * data-not-copied are what to say afterwards.
 */
document.querySelectorAll('[data-copy]').forEach(button => {
    button.addEventListener('click', async () => {
        const field = document.querySelector(button.dataset.copy);
        try {
            await navigator.clipboard.writeText(field.value);
            Notify.success(button.dataset.copied || 'Copied.');
        } catch {
            field.select();
            Notify.error(button.dataset.notCopied || "Couldn't copy it. Press ⌘C instead.");
        }
    });
});

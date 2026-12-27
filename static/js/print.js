/**
 * 3D print page: slicing the part with the choices made, then offering its print file and the
 * window that says how to send it to a printer.
 */
(() => {
    const form = document.getElementById('print-form');
    if (!form) return;      // too big to print
    const button = form.querySelector('button');
    const ready = document.getElementById('print-ready');

    function time(seconds) {
        const minutes = Math.max(1, Math.round(seconds / 60));
        const hours = Math.floor(minutes / 60);
        return hours ? `${hours} h ${minutes % 60} min` : `${minutes} min`;
    }

    // What is ready is for the choices it was made with
    form.addEventListener('input', () => { ready.hidden = true; });

    // Sending: the file downloads as the window opens, which then follows the printer chosen
    const panels = [...document.querySelectorAll('[data-printer]')];
    document.getElementById('send-print').addEventListener('click', () => {
        if (panels.length) document.getElementById('print-file').click();
    });
    document.getElementById('send-printer')?.addEventListener('change', (event) => {
        panels.forEach((panel) => { panel.hidden = panel.dataset.printer !== event.target.value; });
    });

    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        const params = {
            id: form.dataset.id,
            filament: form.elements.filament.value,
            strength: form.elements.strength.value,
            copies: Number(form.elements.copies.value),
            orient: form.elements.orient.checked,
        };
        const label = button.innerHTML;
        const fields = [...form.elements];
        fields.forEach((field) => { field.disabled = true; });
        button.innerHTML = '<span class="spinner-border spinner-border-sm"></span> Getting it ready...';
        try {
            const print = await API.op('prepare_print', params);
            document.getElementById('print-about').textContent =
                `Takes ${time(print.seconds)} and ${print.grams} g of filament.`;
            document.getElementById('print-file').href = API.opUrl('download_print_file', params);
            ready.hidden = false;
        } catch (error) {
            Notify.error(error.message);
        } finally {
            fields.forEach((field) => { field.disabled = false; });
            button.innerHTML = label;
        }
    });
})();

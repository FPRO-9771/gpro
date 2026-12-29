/**
 * 3D print page: slicing the part with the choices made, then offering its print file and the
 * window that sends it to a printer (print-send.js).
 */
(() => {
    const form = document.getElementById('print-form');
    if (!form) return;      // too big to print
    const button = form.querySelector('button');
    const ready = document.getElementById('print-ready');

    // It is below the choices, and can be off the bottom of the screen, more so with its picture
    const showReady = () => ready.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    document.getElementById('print-picture').addEventListener('load', showReady);

    // What is ready is for the choices it was made with
    form.addEventListener('input', () => { ready.hidden = true; });

    document.getElementById('send-print').addEventListener('click', () => PrintSend.open());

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
                `Takes ${PrintShow.minutes(Math.max(1, Math.round(print.seconds / 60)))} and ${print.grams} g of filament.`;
            PrintShow.picture(document.getElementById('print-picture'), API.opUrl('get_prepared_picture', params));
            document.getElementById('print-file').href = API.opUrl('download_print_file', params);
            PrintSend.ready(params);
            ready.hidden = false;
            showReady();
        } catch (error) {
            Notify.error(error.message);
        } finally {
            fields.forEach((field) => { field.disabled = false; });
            button.innerHTML = label;
        }
    });
})();

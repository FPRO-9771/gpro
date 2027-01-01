/**
 * Choosing a model's file to 3D print (templates/print/_file_fields.html): names the part after it,
 * and, for an STL, shows the size it would be in millimeters and in inches.
 */
(() => {
    const input = document.getElementById('modelFile');
    if (!input) return;
    const form = input.form;
    const units = form.querySelector('[data-units]');
    const button = form.querySelector('button:not([type])');
    const most = Number(input.dataset.mostMb) * 1024 * 1024;

    /** The box an STL fits in, [x, y, z] in its own units, or null if it can't be read. */
    const stlSize = (buffer) => {
        const low = [Infinity, Infinity, Infinity];
        const high = [-Infinity, -Infinity, -Infinity];
        const add = (axis, value) => {
            if (value < low[axis]) low[axis] = value;
            if (value > high[axis]) high[axis] = value;
        };
        const view = new DataView(buffer);
        const count = buffer.byteLength >= 84 ? view.getUint32(80, true) : 0;
        if (count && buffer.byteLength === 84 + 50 * count) {
            for (let triangle = 84; triangle < buffer.byteLength; triangle += 50) {
                for (let n = 0; n < 9; n += 1) add(n % 3, view.getFloat32(triangle + 12 + 4 * n, true));
            }
        } else {
            for (const found of new TextDecoder().decode(buffer).matchAll(/vertex\s+(\S+)\s+(\S+)\s+(\S+)/g)) {
                for (let axis = 0; axis < 3; axis += 1) add(axis, Number(found[axis + 1]));
            }
        }
        const size = high.map((value, axis) => value - low[axis]);
        return size.every(Number.isFinite) ? size : null;
    };

    const inches = (size) => size.map((side) => `${side.toFixed(2)}"`).join(' × ');

    input.addEventListener('change', async () => {
        const file = input.files[0];
        units.hidden = true;
        if (!file) return;
        if (file.size > most) {
            Notify.error(`That file is too big. The most is ${input.dataset.mostMb} MB.`);
            input.value = '';
            return;
        }
        const name = form.elements.name;
        if (name && !name.value) name.value = file.name.replace(/\.[^.]+$/, '');
        if (!/\.stl$/i.test(file.name)) return;
        const size = stlSize(await file.arrayBuffer());
        if (input.files[0] !== file) return;    // Another was chosen since
        units.querySelector('[data-size="mm"]').textContent = size ? inches(size.map((side) => side / 25.4)) : '';
        units.querySelector('[data-size="in"]').textContent = size ? inches(size) : '';
        units.hidden = false;
    });

    form.addEventListener('submit', () => {
        button.disabled = true;
        button.innerHTML = '<span class="spinner-border spinner-border-sm"></span> Uploading...';
    });
    // Back to this page from the next one: the browser may show it as it was left
    window.addEventListener('pageshow', (event) => { if (event.persisted) window.location.reload(); });
})();

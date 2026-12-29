/**
 * Settings > 3D Printers: the Macs that send prints. Shows which are on, and gives a mentor the
 * line that sets one up.
 */
(() => {
    const list = document.getElementById('helper-list');
    const modal = document.getElementById('set-up-mac');
    if (!list || !modal) return;
    const line = document.getElementById('setup-line');
    const copy = document.getElementById('setup-copy');
    const waiting = document.getElementById('setup-waiting');
    let before = null;      // the Macs that were on when the window opened
    let timer = null;

    async function look() {
        clearTimeout(timer);
        try {
            const { helpers } = await API.op('list_print_helpers');
            helpers.forEach((helper) => {
                const on = list.querySelector(`[data-helper="${helper.id}"] [data-is=on]`);
                if (!on) return;
                on.className = `small printer-${helper.on ? 'ok' : 'off'}`;
                on.lastElementChild.textContent = helper.on ? 'On' : 'Off or asleep';
            });
            const isOn = helpers.filter((helper) => helper.on);
            if (before) {
                const fresh = isOn.filter((helper) => !before.has(helper.id));
                if (fresh.length) {
                    const names = fresh.map((helper) => helper.computer).join(', ');
                    waiting.innerHTML = '<i class="bi bi-check-circle-fill text-success"></i> <strong></strong> Paste the same line on the next Mac, or close this.';
                    waiting.querySelector('strong').textContent = `${names} is connected.`;
                }
            }
        } catch (error) {
            // Keep what is on screen: the next look may work
        }
        if (!document.hidden) timer = setTimeout(look, 4000);
    }

    modal.addEventListener('show.bs.modal', async () => {
        document.getElementById('remove-line').textContent = `curl -fsSL ${location.origin}/helper/remove | sudo bash`;
        try {
            const { helpers } = await API.op('list_print_helpers');
            before = new Set(helpers.filter((helper) => helper.on).map((helper) => helper.id));
            const setup = await API.op('start_print_helper_setup');
            line.value = `curl -fsSL ${location.origin}/helper/install | sudo bash -s -- ${setup.code}`;
            document.getElementById('setup-hours').textContent = setup.hours;
            copy.disabled = false;
        } catch (error) {
            Notify.error(error.message);
        }
    });
    // The list on the page has the new Mac in it once it is loaded again
    modal.addEventListener('hidden.bs.modal', () => location.reload());

    copy.addEventListener('click', async () => {
        try {
            await navigator.clipboard.writeText(line.value);
            Notify.success('Copied. Paste it into Terminal.');
        } catch (error) {
            line.select();
            Notify.info('Press ⌘C to copy it.');
        }
    });

    document.addEventListener('visibilitychange', () => { if (!document.hidden) look(); });
    look();
})();

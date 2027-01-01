/**
 * What the 3D printers are doing, on every page: the item in the menu, a pop-up when a print of
 * yours is done or needs help, and the cards of the 3D Printers page.
 *
 * The menu item is quiet, like the CNC's: a dot and a few words. With several printers it speaks
 * for the one that matters most: one that needs help, then your own print, then the rest.
 */
/** The steps for getting a printer back, wherever templates/print/_fix.html is on the page. */
window.PrinterFix = {
    show(place, { printers, helpers }) {
        const box = place.querySelector('[data-fix]');
        if (!box) return;
        const bad = printers.find((printer) => ['computer', 'printer', 'details', 'settings'].includes(printer.trouble));
        const trouble = bad?.trouble === 'computer' && !helpers.length ? 'none' : bad?.trouble;
        const was = !box.hidden;
        box.hidden = !bad;
        box.querySelectorAll('[data-trouble]').forEach((each) => { each.hidden = each.dataset.trouble !== trouble; });
        if (!bad) {
            if (was && printers.every((printer) => !printer.trouble)) Notify.success('Connected again. Nice work!');
            return;
        }
        const say = (name, words) => box.querySelectorAll(`[data-is=${name}]`).forEach((each) => { each.textContent = words; });
        say('name', bad.name);
        // The steps already say what to do if it simply isn't answering
        say('problem', /^It (is not|stopped) answering/.test(bad.problem || '') ? '' : (bad.problem || ''));
        say('ip', bad.ip_address || 'none');
        say('macs', helpers.length ? `These are set up: ${helpers.map((helper) => helper.computer).join(', ')}.` : '');
    },
};

(() => {
    const link = document.getElementById('printer-nav');
    if (!link) return;
    const cards = document.getElementById('printer-cards');
    const SEEN = 'gpro.prints.seen';    // what this tab last knew, so a pop-up comes once
    const SOON = 4000;
    const LATER = 20000;                // nothing is printing, and nobody is looking at the cards
    let timer = null;

    /** Whether it is still warming up and so on, with nothing printed yet. */
    function gettingReady(printer) {
        return Boolean(printer.stage) && printer.stage !== 'print';
    }

    /** A printer's tone, and a word or two for it. */
    function describe(printer) {
        if (printer.trouble === 'connecting') return ['off', 'Connecting...'];
        if (printer.state === 'offline') return ['off', 'Not connected'];
        if (printer.state === 'paused' || printer.problem) return ['help', printer.urgent ? 'Danger' : 'Needs help'];
        if (printer.state === 'printing') return ['busy', gettingReady(printer) ? 'Getting ready' : 'Printing'];
        if (printer.run) return ['busy', 'Starting'];
        return ['ok', 'Ready'];
    }

    // --- The menu item ---

    function showMenu(printers) {
        const name = printers.length > 1 ? '3D Printers' : '3D Printer';
        const toned = printers.map((printer) => ({ printer, tone: describe(printer)[0] }));
        const help = toned.filter(({ tone }) => tone === 'help');
        const busy = toned.filter(({ tone }) => tone === 'busy');
        const mine = busy.filter(({ printer }) => printer.run?.mine);
        const one = mine.length ? mine : busy;      // your own before anyone else's
        let tone = toned.some((each) => each.tone === 'ok') ? 'ok' : 'off';
        let words = [name];
        if (help.length) {
            tone = 'help';
            const worst = (help.find(({ printer }) => printer.urgent) || help[0]).printer;
            const what = worst.urgent ? 'switch it off now' : 'needs help';
            words.push(printers.length > 1 ? `${worst.name}: ${what}` : what);
        } else if (one.length === 1) {
            const { printer } = one[0];
            tone = 'busy';
            words.push(printer.state !== 'printing' ? 'starting'
                : gettingReady(printer) ? 'getting ready' : `${printer.percent || 0}%`);
            if (printer.minutes_left) words.push(PrintShow.minutes(printer.minutes_left));
        } else if (busy.length) {
            tone = 'busy';
            words.push(`${busy.length} printing`);
        } else if (tone === 'off') {
            words.push('not connected');
        }
        link.className = `nav-link printer-nav printer-${tone}`;
        link.lastElementChild.textContent = words.join(' · ');
        link.title = printers.map((printer) => `${printer.name}: ${printer.problem || describe(printer)[1]}`).join('\n');
    }

    // --- Pop-ups ---

    function announce(printers) {
        const now = {};
        printers.forEach((printer) => {
            if (printer.last?.mine) now[printer.last.id] = printer.last.state;
            if (printer.run?.mine) now[printer.run.id] = printer.state === 'paused' ? 'paused' : 'going';
        });
        let before = null;
        try {
            before = JSON.parse(sessionStorage.getItem(SEEN));
            sessionStorage.setItem(SEEN, JSON.stringify(now));
        } catch (error) {
            return;     // no storage: say nothing rather than say it on every page
        }
        // The Send window is already saying it
        if (!before || document.querySelector('#send-modal.show')) return;
        printers.forEach((printer) => {
            const { run, last } = printer;
            // On the 3D Printers page its card says so, and a pop-up would cover it
            if (!cards && run?.mine && now[run.id] === 'paused' && before[run.id] !== 'paused') {
                Notify.warning(`${run.part_name} needs help on ${printer.name}. ${printer.problem || ''} ${printer.fix || ''}`.trim());
            }
            if (!last?.mine || !['going', 'paused'].includes(before[last.id])) return;
            if (last.state === 'done') Notify.success(`${last.part_name} is done! Go and get it from ${printer.name}.${last.ask_good ? ' Then say on its page how many are good.' : ''}`);
            else if (last.state !== 'cancelled') Notify.warning(`${last.part_name} didn't finish on ${printer.name}. ${last.problem || ''}`.trim());
        });
    }

    // --- The cards ---

    function showCard(card, printer) {
        const part = (name) => card.querySelector(`[data-is=${name}]`);
        const [tone, words] = describe(printer);
        part('state').textContent = words;
        part('state').parentElement.className = `printer-state printer-${tone}`;

        const going = ['printing', 'paused'].includes(printer.state);
        // What is on it now; or, when it is free, what was printed last
        const run = printer.run || (going ? null : printer.last);
        PrintShow.picture(part('picture'), PrintShow.ofRun(run));
        // Links to the part, unless it has been removed from GPRO
        const name = part('part');
        name.textContent = run ? run.part_name : (going ? 'Not sent from GPRO' : '');
        if (run?.printed_part_id) name.href = name.dataset.url.replace('PART', run.printed_part_id);
        else name.removeAttribute('href');
        part('onshape').hidden = !run?.onshape_url;
        if (run?.onshape_url) part('onshape').firstElementChild.href = run.onshape_url;
        part('sender').textContent = run ? (run.mine ? 'Yours' : (run.sent_by ? `Sent by ${run.sent_by}` : '')) : '';

        const progress = card.querySelector('[data-progress]');
        progress.hidden = !going;
        PrintShow.progress(progress, printer);

        let detail = '';
        if (printer.trouble === 'computer') detail = '';
        else if (printer.state === 'offline') detail = printer.problem || '';
        else if (printer.problem) detail = '';     // it is said below, with what to do
        else if (going) detail = PrintShow.left(printer);
        else if (printer.run) detail = 'On its way to the printer.';
        else if (run?.state === 'done') detail = 'Done. If it is still on the bed, take it off.';
        else if (run) detail = run.problem || '';
        else detail = 'Nothing printed yet.';
        part('detail').textContent = detail;
        PrintShow.problem(card, printer.state === 'offline' ? {} : printer);
    }

    /** On a part's page: whether it is on a printer now. */
    function showRunning(printers) {
        const banner = document.querySelector('[data-running]');
        if (!banner) return;
        const on = printers.filter((printer) => printer.run?.printed_part_id === banner.dataset.running);
        banner.hidden = !on.length;
        if (on.length) banner.querySelector('[data-is=where]').textContent = on.map((printer) => printer.name).join(' and ');
    }

    async function look() {
        clearTimeout(timer);
        let wait = LATER;
        try {
            const status = await API.op('list_printer_status');
            const { printers } = status;
            showMenu(printers);
            announce(printers);
            printers.forEach((printer) => {
                const card = cards?.querySelector(`[data-printer="${printer.printer_id}"]`);
                if (card) showCard(card, printer);
            });
            showRunning(printers);
            if (cards) PrinterFix.show(document.querySelector('main'), status);
            if (cards || printers.some((printer) => printer.run || printer.state === 'paused')) wait = SOON;
        } catch (error) {
            // Keep what is on screen: the next look may work
        }
        if (!document.hidden) timer = setTimeout(look, wait);
    }

    // A tab nobody is looking at asks nothing
    document.addEventListener('visibilitychange', () => { if (!document.hidden) look(); });
    document.addEventListener('print-sent', look);
    document.addEventListener('hidden.bs.modal', look);
    look();
})();

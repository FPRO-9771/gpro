/**
 * 3D print page: the Send to 3D Printer window. Chooses a printer and filament, sends the print,
 * and follows it to the end.
 *
 * print.js calls PrintSend.ready(params) when a print file is made.
 */
const PrintSend = (() => {
    const modal = document.getElementById('send-modal');
    if (!modal) return null;
    const find = (id) => document.getElementById(`send-${id}`);
    const form = find('form');
    const EVERY = 3000;
    const OVER = ['done', 'failed', 'cancelled', 'expired', 'unknown'];
    const TITLES = {
        waiting: 'Getting the printer\'s attention...',
        sending: 'Sending it to the printer...',
        done: 'It\'s done!',
        failed: 'It didn\'t print',
        cancelled: 'Taken back. Nothing was printed',
        expired: 'It wasn\'t sent',
        unknown: 'Go and look at the printer',
    };
    let params = null;      // what is ready to send
    let printers = [];
    let run = null;         // the print being followed
    let timer = null;

    function show(name) {
        ['loading', 'form', 'progress', 'by-hand'].forEach((part) => { find(part).hidden = part !== name; });
        find('go').hidden = name !== 'form';
        find('cancel').hidden = name !== 'progress' || run?.state !== 'waiting';
        // Not while it is on its way: the first press is still being acted on
        find('another').hidden = name !== 'progress' || ['waiting', 'sending'].includes(run?.state);
    }

    function minutes(count) {
        return count >= 60 ? `${Math.floor(count / 60)} h ${count % 60} min` : `${count} min`;
    }

    function choice(group, value, label, { note = '', color = null, off = false } = {}) {
        const row = document.createElement('div');
        row.className = 'form-check';
        const input = Object.assign(document.createElement('input'), {
            className: 'form-check-input', type: 'radio', name: group, value, required: true,
            id: `send-${group}-${value}`, disabled: off,
        });
        const text = Object.assign(document.createElement('label'), {
            className: 'form-check-label', htmlFor: input.id,
        });
        if (color) {
            const swatch = Object.assign(document.createElement('span'), {
                className: 'd-inline-block rounded-circle border align-middle me-1',
            });
            swatch.style.cssText = `width: 1.1em; height: 1.1em; background: #${color}`;
            text.append(swatch);
        }
        text.append(label);
        if (note) {
            text.append(' ', Object.assign(document.createElement('span'), {
                className: 'text-muted small', textContent: note,
            }));
        }
        row.append(input, text);
        return row;
    }

    // --- Choosing ---

    function busy(printer) {
        if (printer.state === 'offline') return 'Not connected';
        if (printer.run) return `Busy with ${printer.run.part_name}`;
        if (printer.state !== 'free') return 'Busy';
        return '';
    }

    function showPrinters() {
        const chosen = form.elements.printer?.value;
        find('printers').replaceChildren(...printers.map((printer) => {
            const note = busy(printer);
            const left = printer.state === 'printing' && printer.minutes_left ? `, ${minutes(printer.minutes_left)} left` : '';
            return choice('printer', printer.printer_id, printer.name, { note: note + left, off: Boolean(note) });
        }));
        const free = [...form.querySelectorAll('[name=printer]:not(:disabled)')];
        const pick = free.find((input) => input.value === chosen) || free[0];
        if (pick) pick.checked = true;
        showSpools();
    }

    function showSpools() {
        const printer = printers.find((each) => String(each.printer_id) === form.querySelector('[name=printer]:checked')?.value);
        const chosen = form.querySelector('[name=spool]:checked')?.value;
        const wanted = params.filament.toUpperCase();
        const spools = (printer?.spools || []).map((spool) => {
            const wrong = spool.type && spool.type !== wanted;
            return choice('spool', spool.id, spool.name, {
                color: spool.color, off: wrong,
                note: wrong ? `Not ${wanted}` : (spool.type ? '' : `Check it is ${wanted}`),
            });
        });
        find('spools').replaceChildren(...(spools.length ? spools : [document.createTextNode(
            printer ? 'There is no filament in this printer.' : 'Every printer is busy. Try again when one is free.')]));
        const usable = [...form.querySelectorAll('[name=spool]:not(:disabled)')];
        const pick = usable.find((input) => input.value === chosen) || (usable.length === 1 ? usable[0] : null);
        if (pick) pick.checked = true;
        if (printer && spools.length && !usable.length) {
            find('spools').append(`None of it is ${wanted}. Put some in, or go back and choose another filament.`);
        }
        find('go').disabled = !usable.length;
    }

    async function look() {
        const status = await API.op('list_printer_status');
        printers = status.printers;
        if (run) return;
        if (printers.some((printer) => printer.state !== 'offline')) {
            showPrinters();
            show('form');
        } else {
            const connecting = printers.some((printer) => printer.trouble === 'connecting');
            window.PrinterFix?.show(find('by-hand'), status);
            show(connecting ? 'loading' : 'by-hand');
        }
    }

    // --- Following ---

    function showRun() {
        const printing = run.state === 'printing';
        const heading = printing ? (run.paused ? 'The printer needs help' : (run.step || 'Printing')) : TITLES[run.state];
        find('state').textContent = heading;
        const percent = run.state === 'done' ? 100 : (run.percent || 0);
        const bar = find('bar');
        bar.hidden = !(printing || run.state === 'done');
        bar.setAttribute('aria-valuenow', percent);
        bar.firstElementChild.style.width = `${percent}%`;
        bar.firstElementChild.textContent = percent > 8 ? `${percent}%` : '';
        const left = printing && run.minutes_left ? `About ${minutes(run.minutes_left)} left on ${run.printer_name}.` : '';
        find('detail').textContent = run.problem || {
            waiting: 'This takes a few seconds.',
            sending: `Stay by ${run.printer_name} and watch the first layer go down.`,
            printing: run.paused ? 'Go and look at its screen.' : left,
            done: 'Let the bed cool, take your part off, and leave the bed empty.',
        }[run.state] || '';
        find('later').hidden = OVER.includes(run.state);
        show('progress');
    }

    function follow(next) {
        const isNew = run?.id !== next.id;
        run = next;
        if (isNew) {
            const picture = find('picture');
            picture.hidden = true;
            picture.onload = () => { picture.hidden = false; };
            picture.src = API.opUrl('get_print_picture', { print_id: run.id });
        }
        showRun();
    }

    async function tick() {
        clearTimeout(timer);
        try {
            if (run && !OVER.includes(run.state)) follow(await API.op('get_print_run', { print_id: run.id }));
            else if (!run) await look();
        } catch (error) {
            // Keep what is on screen: the next look may work
            if (!find('loading').hidden) show('by-hand');
        }
        if (modal.classList.contains('show') && !(run && OVER.includes(run.state))) timer = setTimeout(tick, EVERY);
    }

    modal.addEventListener('shown.bs.modal', tick);
    modal.addEventListener('hidden.bs.modal', () => clearTimeout(timer));
    form.addEventListener('change', (event) => { if (event.target.name === 'printer') showSpools(); });

    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        const go = find('go');
        go.disabled = true;     // one press, one print
        clearTimeout(timer);
        try {
            follow(await API.op('send_print', {
                ...params,
                printer_id: Number(form.querySelector('[name=printer]:checked').value),
                spool: Number(form.querySelector('[name=spool]:checked').value),
                bed_clear: find('looked').checked,
            }));
            document.dispatchEvent(new Event('print-sent'));
        } catch (error) {
            Notify.error(error.message);
        } finally {
            go.disabled = false;
            find('looked').checked = false;
            tick();
        }
    });

    find('cancel').addEventListener('click', async () => {
        try {
            follow(await API.op('cancel_print', { print_id: run.id }));
        } catch (error) {
            Notify.error(error.message);
        }
    });

    // The one before goes on printing, and is on the 3D Printers page
    find('another').addEventListener('click', () => {
        run = null;
        show('loading');
        tick();
    });

    return {
        /** A print file is made: this is what Send sends. */
        ready(made) {
            params = made;
            find('file').href = API.opUrl('download_print_file', made);
        },
        /** Start afresh, unless a print is still under way. */
        open() {
            if (run && OVER.includes(run.state)) run = null;
            if (!run) show('loading');
            bootstrap.Modal.getOrCreateInstance(modal).show();
        },
    };
})();

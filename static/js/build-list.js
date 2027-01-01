/**
 * A project's build list: what it needs, what is in the bins, what to buy and what is on order.
 *
 * Drawn from the output of the get_build_list op, which does all the arithmetic. Everything someone
 * does here is an op, and then the list is got again, so it also shows what others have done.
 */
const BuildList = (() => {
    const ICONS = {
        cut: ['bi-wrench-adjustable', 'Cut on the CNC'],
        print: ['bi-printer', '3D printed'],
        buy: ['bi-cart3', 'Bought'],
    };
    const FILTERS = {
        all: ['Everything', () => true],
        check: ['Check the lab', line => line.check_lab],
        make: ['To make', line => line.kind !== 'buy' && !line.done],
        buy: ['To buy', line => line.kind === 'buy' && !line.check_lab && line.to_get > 0],
        order: ['On order', line => line.on_order > 0],
    };
    const WEB = /^https?:\/\//i;

    let page, dialog, form, list, data;
    let filter = 'all';
    let save = null;        // What the open window's button does

    // --- Words ---

    const esc = text => String(text ?? '').replace(/[&<>"']/g, character => `&#${character.charCodeAt(0)};`);
    const amount = (number, line) => `${number} ${line.unit || ''}`.trim();
    // The server's times are UTC, and don't say so
    const day = time => new Date(`${time}Z`).toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
    const mine = name => name === data.me;
    const find = id => list.lines.find(line => line.id === id);
    const cartOf = line => list.carts.find(cart => cart.lines.some(each => each.item_id === line.id));
    const ref = line => ({ kind: line.kind, id: line.id });

    /** The site a web address is on, as web/services/web_links.py works it out. */
    function site(url) {
        try {
            const address = new URL(url.trim());
            return WEB.test(address.href) ? address.hostname.replace(/^www\./, '') : '';
        } catch {
            return '';
        }
    }
    const storeOf = url => data.stores.find(store => store.sites.includes(site(url)))?.name || site(url);

    const button = (act, id, text, style = 'outline-primary', more = '') =>
        `<button type="button" class="btn btn-sm btn-${style}" data-act="${act}" data-id="${esc(id)}" ${more}>${text}</button>`;
    const outside = (url, text) =>
        `<a href="${esc(url)}" target="_blank" rel="noopener">${text} <i class="bi bi-box-arrow-up-right small"></i></a>`;

    /** A bought item's product page, or that it has none. */
    function product(line, text) {
        if (line.kind !== 'buy') return '';
        if (line.url) return outside(line.url, esc(text || site(line.url)));
        return line.done ? '' : `<button type="button" class="btn btn-link btn-sm p-0 text-danger" data-act="line" data-id="${esc(line.id)}">No product link</button>`;
    }

    /** What is left to do about a line. */
    function status(line) {
        const waiting = line.on_order ? `${amount(line.on_order, line)} on order` : '';
        if (!line.need) return `Not needed${waiting ? `. ${waiting}: return or keep` : ''}`;
        if (line.done) return '<i class="bi bi-check-circle-fill"></i> Done';
        if (line.check_lab) return ['<strong>Check the lab</strong>', waiting].filter(Boolean).join('<br>');
        const words = [];
        if (line.to_get && line.kind === 'buy') {
            const cart = cartOf(line);
            words.push(cart
                ? `${mine(cart.by) ? 'You are' : `${esc(cart.by || 'Someone')} is`} ordering ${amount(line.to_get, line)} <span class="text-muted small">since ${day(cart.started_at)}</span>`
                : `<strong>Buy ${amount(line.to_get, line)}</strong>`);
        } else if (line.to_get) {
            words.push(`<strong>${line.kind === 'print' ? 'Print' : 'Make'} ${line.to_get}</strong>`);
        }
        return [...words, waiting].filter(Boolean).join('<br>');
    }

    // --- The page ---

    function row(line) {
        const [icon, kind] = ICONS[line.kind];
        const part = data.parts[line.id] || {};
        const name = part.page ? `<a href="${esc(part.page)}">${esc(line.name)}</a>`
            : `<button type="button" class="btn btn-link btn-sm" data-act="line" data-id="${esc(line.id)}">${esc(line.name)}</button>`;
        const field = { cut: 'part', print: 'print', buy: 'item' }[line.kind];
        const badges = [
            part.warning && `<span class="badge text-bg-warning ms-1" title="${esc(part.warning[1])}">${esc(part.warning[0])}</span>`,
            line.from_before && `<span class="badge text-bg-warning ms-1" title="The part has been changed since. Press the numbers to say whether they are still fine">${line.from_before} from before the last change</span>`,
        ].filter(Boolean).join('');
        const under = [...[part.material, line.note].filter(Boolean).map(esc), product(line)].filter(Boolean).join(' · ');
        let action = '';
        if (line.check_lab) action = button('bin', line.id, 'I checked');
        else if (!line.done && line.kind !== 'buy') action = button('bin', line.id, 'Put in the bin');
        else if (line.on_order && !line.done) action = button('arrive', line.id, "It's here");
        if (part.download) action += ` <a href="${esc(part.download)}" class="btn btn-sm btn-outline-success" title="Download G-code for every job" aria-label="Download G-code for ${esc(line.name)}" data-download><i class="bi bi-download"></i></a>`;
        return `<tr class="${line.need ? '' : 'line-off'}">
            <td class="line-name"><input type="checkbox" class="form-check-input pick" form="move-form" name="${field}" value="${esc(line.id)}" aria-label="Select ${esc(line.name)}" autocomplete="off">
                <i class="bi ${icon} part-kind" title="${kind}"></i>${name}
                ${part.onshape ? `<a href="${esc(part.onshape)}" class="ms-1" target="_blank" rel="noopener" title="Open in Onshape" aria-label="Open ${esc(line.name)} in Onshape">${data.onshapeLogo}</a>` : ''}${badges}
                ${under ? `<div class="small text-muted line-under">${under}</div>` : ''}</td>
            <td class="line-count"><button type="button" class="btn btn-link btn-sm" data-act="line" data-id="${esc(line.id)}" title="In the bin, of how many needed" aria-label="${line.have} in the bin of ${esc(amount(line.need, line))} needed: change"><strong>${line.have}</strong> of ${esc(amount(line.need, line))}</button></td>
            <td class="line-left">${status(line)}</td>
            <td class="line-do">${action}</td></tr>`;
    }

    const table = rows => `<table class="table table-hover align-middle line-table mb-0"><tbody>${rows}</tbody></table>`;
    const card = (title, buttons, body) =>
        `<div class="card mb-3 gpro-card"><div class="card-header folder-header flex-wrap gap-2"><span>${title}</span><span class="d-flex flex-wrap gap-2">${buttons}</span></div>${body}</div>`;
    const empty = (title, text = '') => `<div class="empty-state"><h4>${title}</h4><p>${text}</p></div>`;

    function folders() {
        const names = [...new Set(list.lines.map(line => line.category.name))];
        return names.map(name => {
            const all = list.lines.filter(line => line.category.name === name);
            const shown = all.filter(FILTERS[filter][1]);
            if (!shown.length) return '';
            const missing = all.filter(line => !line.done);
            const waiting = missing.slice(0, 3).map(line => `${esc(line.name)} (${esc(amount(line.need - line.have, line))})`);
            if (missing.length > 3) waiting.push(`and ${missing.length - 3} more`);
            const ready = missing.length ? `Waiting on ${waiting.join('; ')}`
                : '<strong><i class="bi bi-check-circle-fill"></i> Ready to build</strong>';
            return card(`<span class="h5 mb-0"><i class="bi bi-folder"></i> ${esc(name)}</span>`, button('count', name, 'Count this bin'),
                (filter === 'all' ? `<div class="folder-ready">${ready}</div>` : '') + table(shown.map(row).join('')));
        }).join('') || empty(list.lines.length ? 'Nothing left here' : 'Nothing in this project yet');
    }

    /** The same item in several folders is one row, if it is the same product. */
    function grouped(lines) {
        const groups = new Map();
        lines.forEach(line => {
            const key = JSON.stringify([line.name.toLowerCase(), line.unit, line.store, line.url]);
            groups.set(key, [...(groups.get(key) || []), line]);
        });
        return [...groups.values()];
    }

    function buyRow(lines, own) {
        const [first] = lines;
        const notes = [...new Set(lines.map(line => line.note).filter(Boolean))].map(esc).join(' · ');
        const total = lines.reduce((sum, line) => sum + line.to_get, 0);
        return `<tr><td class="line-name"><button type="button" class="btn btn-link btn-sm" data-act="line" data-id="${esc(first.id)}">${esc(first.name)}</button>
                <div class="small text-muted">${lines.map(line => `${esc(amount(line.to_get, line))} for ${esc(line.category.name)}${line.asked_by ? `, asked for by ${esc(line.asked_by)}` : ''}`).join('; ')}</div>
                ${notes ? `<div class="small">${notes}</div>` : ''}</td>
            <td class="line-count"><strong>${esc(amount(total, first))}</strong></td>
            <td class="line-left">${product(first, 'Open product page')}</td>
            <td class="line-do">${own ? button('drop', lines.map(line => line.id).join(' '), '<i class="bi bi-x-lg"></i>', 'outline-primary', `title="Take it off this order" aria-label="Take ${esc(first.name)} off this order"`) : ''}</td></tr>`;
    }

    /** What to buy, a store at a time: orders people have going, then what nobody has. */
    function toBuy() {
        const all = list.lines.filter(FILTERS.buy[1]);
        const free = all.filter(line => !cartOf(line));
        const rows = (lines, own) => table(grouped(lines).map(group => buyRow(group, own)).join(''));
        // Carts are looked at whole: what is on one may not be needed any more
        const carts = list.carts.map(cart => {
            const lines = cart.lines.map(each => find(each.item_id));
            const own = mine(cart.by);
            return card(`<strong>${esc(cart.store || 'Store to be chosen')}</strong> · ${own ? 'Your order' : `${esc(cart.by || 'Someone')} is ordering`} <span class="text-muted small">since ${day(cart.started_at)}</span>`,
                own ? button('cancel', cart.id, 'Cancel') + button('placed', cart.id, 'I placed it', 'primary') : button('over', cart.id, 'Take over'),
                rows(lines, own));
        });
        const stores = [...new Set(free.map(line => line.store))].sort((a, b) => !a - !b || a.localeCompare(b));
        const open = stores.map(store => {
            const lines = free.filter(line => line.store === store);
            const going = list.carts.some(cart => mine(cart.by) && cart.store === store);
            return card(`<strong>${esc(store || 'No store yet')}</strong> · <span class="text-danger">Nobody is ordering ${lines.length === 1 ? 'this' : 'these'}</span>`,
                button('start', lines.map(line => line.id).join(' '), going ? 'Add to my order' : 'Start this order', going ? 'outline-primary' : 'primary'),
                rows(lines));
        });
        return [...carts, ...open].join('') || empty('Nothing to buy', 'What is marked Check the lab comes here once someone has looked.');
    }

    function onOrder() {
        return list.orders.map(order => card(
            `<strong>${esc(order.store)}</strong> ${esc(order.number)} <span class="text-muted small">${esc(order.by || '')}, ${day(order.placed_at)}</span>`,
            button('fix', order.id, 'Edit') + button('box', order.id, 'A box came', 'primary'),
            table(order.lines.map(each => {
                const line = find(each.item_id);
                return `<tr><td class="line-name"><button type="button" class="btn btn-link btn-sm" data-act="line" data-id="${esc(line.id)}">${esc(line.name)}</button><div class="small text-muted">${esc(line.category.name)}</div></td>
                    <td class="line-count">${each.came} of ${esc(amount(each.quantity, line))}</td><td class="line-left">${each.came ? 'Some are here' : 'Not here yet'}</td>
                    <td class="line-do">${button('lost', `${order.id} ${line.id}`, 'Not coming')}</td></tr>`;
            }).join('')))).join('') || empty('Nothing on order');
    }

    function draw() {
        const filters = Object.entries(FILTERS).map(([key, [name, test]]) =>
            button('filter', key, `${name} ${list.lines.filter(test).length}`, key === filter ? 'primary' : 'outline-primary', `aria-pressed="${key === filter}"`));
        const prints = list.prints.map(run =>
            `<div class="printer-fix d-flex flex-wrap justify-content-between align-items-center gap-2 mb-3"><span><strong>${mine(run.sent_by) ? 'Your' : `${esc(run.sent_by || 'Someone')}’s`} print of ${esc(run.part_name)} is done: ${run.copies} printed.</strong> How many are good?</span>${button('good', run.id, 'Answer', 'primary')}</div>`);
        page.innerHTML = `${prints.join('')}<div class="d-flex flex-wrap gap-2 mb-3" role="group" aria-label="Show">${filters.join('')}</div>
            ${filter === 'buy' ? toBuy() : filter === 'order' ? onOrder() : folders()}`;
        // There is nothing to tick where lines are by store or by order
        const select = document.querySelector('[data-pick-toggle]');
        if (select) select.hidden = ['buy', 'order'].includes(filter);
        page.dispatchEvent(new Event('change', { bubbles: true }));     // The ticks went with the old rows
    }

    async function refresh() {
        const [lines, { stores }] = await Promise.all([
            API.op('get_build_list', { project_id: data.projectId }), API.op('list_stores')]);
        list = lines;
        data.stores = stores;
        draw();
    }

    /** Run an op from a button on the page, then show the list as it is now, whether or not it worked. */
    async function run(name, params, pressed) {
        if (pressed) pressed.disabled = true;     // Pressed twice, it would be done twice
        let result = null;
        try {
            result = await API.op(name, params);
        } catch (error) {
            Notify.error(error.message);
        }
        try {
            await refresh();
        } catch (error) {
            Notify.error(error.message);
            if (pressed) pressed.disabled = false;
        }
        return result;
    }

    // --- Windows ---

    /**
     * Ask for something in the one window.
     * @param {Function} onSave - Given the form's data, returns the op to run as [name, params], or null
     *     if there is nothing to do. Throws an Error to say what is wrong with what was typed.
     */
    function ask(title, body, confirmText, onSave) {
        form.querySelector('.modal-title').textContent = title;
        form.querySelector('.modal-body').innerHTML = `${body}<div class="text-danger small mt-2" role="alert"></div>`;
        const confirm = form.querySelector('[type=submit]');
        confirm.textContent = confirmText;
        confirm.disabled = false;
        save = onSave;
        dialog.show();
    }

    async function submit(event) {
        event.preventDefault();
        const confirm = form.querySelector('[type=submit]');
        if (confirm.disabled) return;
        confirm.disabled = true;
        try {
            const op = save(new FormData(form));
            if (op) await API.op(...op);
        } catch (error) {
            form.querySelector('[role=alert]').textContent = error.message;
            confirm.disabled = false;
            return;
        }
        dialog.hide();
        refresh().catch(error => Notify.error(error.message));
    }

    function input(name, label, value, help = '', more = '') {
        return `<div class="mb-3"><label class="form-label" for="build-${name}">${label}</label>
            <input class="form-control" id="build-${name}" name="${name}" value="${esc(value)}" autocomplete="off" ${more}>
            ${help ? `<div class="form-text">${help}</div>` : ''}</div>`;
    }
    const options = (id, names) => `<datalist id="${id}">${names.map(name => `<option value="${esc(name)}"></option>`).join('')}</datalist>`;
    const numberInput = (name, label, value, help, least = 0) => input(name, label, value, help, `type="number" min="${least}" max="100000" required`);

    /** A number to fill in, in a list of them. */
    function numberRow(name, label, value, under = '') {
        return `<div class="number-row"><label for="build-${esc(name)}">${esc(label)}${under ? `<span class="d-block small text-muted">${under}</span>` : ''}</label>
            <input class="form-control" type="number" min="0" max="100000" required id="build-${esc(name)}" name="${esc(name)}" value="${value}"></div>`;
    }

    const storeInput = value => input('store', 'Store', value, 'Filled in from the link. Change it if you buy it somewhere else, or type one if there is no link.', 'maxlength="100" list="build-stores"')
        + options('build-stores', data.stores.map(store => store.name));

    const orderFields = order => input('store', 'Store', order.store, '', 'maxlength="100" required list="build-stores"')
        + options('build-stores', data.stores.map(store => store.name))
        + input('number', 'Order number', order.number, '', 'maxlength="100"');

    /** The fields of something to buy. */
    function itemFields(line) {
        return input('name', 'What is it?', line.name, 'With its part number, if it has one.', 'maxlength="200" required')
            + input('url', 'Link to the product page', line.url, 'The exact one, with the size or option chosen. Someone else will probably order it.', 'maxlength="2000"')
            + storeInput(line.store)
            + input('note', 'What to know before ordering', line.note, 'Size, length, color, where it is used, and whether something similar is fine.', 'maxlength="500"')
            + `<div class="row"><div class="col-sm-6">${numberInput('need', 'How many do we need?', line.need, line.id ? '0 if it isn’t needed any more.' : 'Spares included.', line.id ? 0 : 1)}</div>
               <div class="col-sm-6">${input('unit', 'Unit', line.unit, 'Such as ft or pack. Empty for single things.', 'maxlength="20"')}</div></div>`
            + input('category', 'Category', line.category, 'Its folder, and its bin.', 'maxlength="100" required list="build-categories"')
            + options('build-categories', data.categories);
    }

    function itemFrom(values) {
        const item = Object.fromEntries(['name', 'url', 'store', 'note', 'unit', 'category'].map(key => [key, values.get(key).trim()]));
        if (item.url && !WEB.test(item.url)) throw new Error('The link has to start with https://');
        return { ...item, need: Number(values.get('need')) };
    }

    /** Typing a link fills in the store, unless someone typed a store themselves. */
    function fillStore(event) {
        const store = form.elements.store;
        if (event.target === store) store.dataset.typed = store.value ? 'yes' : '';
        if (event.target.name !== 'url' || !store || store.dataset.typed) return;
        // One that was here already is only replaced if it was the old link's
        if (store.value && store.value !== (store.dataset.filled ?? storeOf(event.target.defaultValue))) return;
        store.value = store.dataset.filled = storeOf(event.target.value);
    }

    function changeLine(line) {
        const buying = line.kind === 'buy';
        const fields = buying ? itemFields({ ...line, category: line.category.name })
            : numberInput('need', 'How many do we need?', line.need, '0 if it isn’t needed any more.');
        const older = line.from_before ? `<div class="printer-fix mb-3"><p class="mb-2">${line.from_before} of these ${line.from_before === 1 ? 'was' : 'were'} made before the part was last changed. Are they still fine?</p>
            ${button('keep', line.id, 'They are fine')} <span class="small text-muted">If not, take them out and count the bin.</span></div>` : '';
        ask(line.name, `${older}<p class="text-muted">${ICONS[line.kind][1]}${line.asked_by ? `. Asked for by ${esc(line.asked_by)}` : ''}</p>${fields}
            <div data-history><span class="spinner-border spinner-border-sm" role="status"><span class="visually-hidden">Getting its history</span></span></div>
            ${buying ? `<div class="mt-3">${button('delete', line.id, 'Added by mistake? Delete it', 'outline-danger')}</div>` : ''}`, 'Save', values => {
            if (!buying) return ['set_need', { lines: [{ ...ref(line), need: Number(values.get('need')) }] }];
            return ['update_bought_item', { item_id: line.id, ...itemFrom(values) }];
        });
        const place = form.querySelector('[data-history]');
        API.op('get_build_line_history', ref(line)).then(history => {
            const orders = history.orders.map(order => `<div class="small">${esc(order.store)} ${esc(order.number)}, ${esc(order.by || '')}, ${day(order.placed_at)}</div>`).join('');
            const changes = history.changes.map(change => `<div class="small">${esc(change.by || 'Someone')} ${esc(change.what)} <span class="text-muted">${day(change.at)}</span></div>`).join('');
            place.innerHTML = `${orders ? `<h6>Orders</h6>${orders}` : ''}<h6 class="mt-3">History</h6>${changes || '<div class="small text-muted">Nothing yet</div>'}`;
        }).catch(error => { place.textContent = error.message; });
    }

    /** What came of some lines of an order, and into which bins. */
    function receive(title, order, lines) {
        ask(title, `<p>How many went in each bin? What didn’t come stays on order.</p>${lines.map(each => {
            const line = find(each.item_id);
            return numberRow(line.id, line.name, each.quantity - each.came, `${esc(line.category.name)} bin, from ${esc(order.store)} ${esc(order.number)}`);
        }).join('')}`, 'Put in the Bin', values => ['receive_order', { order_id: order.id,
            lines: lines.map(each => ({ item_id: each.item_id, count: Number(values.get(each.item_id)) })) }]);
    }

    // --- What each button does, given its data-id ---

    const ACTS = {
        filter(key) {
            filter = key;
            history.replaceState(history.state, '', key === 'all' ? location.pathname + location.search : `#${key}`);
            draw();
        },
        line: id => changeLine(find(id)),
        add() {
            ask('Something to Buy', `${itemFields({ name: '', url: '', store: '', note: '', need: 1, unit: '', category: '' })}
                <div class="form-check"><input class="form-check-input" type="checkbox" id="build-check" name="check_lab" checked>
                <label class="form-check-label" for="build-check">We may have it: check the lab first</label></div>`, 'Add',
            values => ['add_bought_items', { project_id: data.projectId, items: [{ ...itemFrom(values), check_lab: values.has('check_lab') }] }]);
        },
        bin(id) {
            const line = find(id);
            const where = `<strong>${esc(line.category.name)}</strong> bin`;
            ask(line.name, (line.check_lab ? `<p>We need ${esc(amount(line.need - line.have, line))} more. Look in the lab, and put what you find in the ${where}.</p>` : `<p>They go in the ${where}.</p>`)
                + numberRow('count', 'How many did you put in the bin?', line.check_lab ? 0 : 1, line.check_lab ? '0 if there are none' : ''), 'Save',
            values => ['put_in_bin', { ...ref(line), count: Number(values.get('count')) }]);
        },
        count(category) {
            const lines = list.lines.filter(line => line.category.name === category);
            ask(`Count the ${category} Bin`, `<p>Change any number that isn’t what is in the bin.</p>${lines.map(line => numberRow(line.id, line.name, line.have, `${esc(amount(line.need, line))} needed`)).join('')}`, 'Save', values => {
                // Only what was changed, so that what someone else added meanwhile isn't undone
                const counted = lines.map(line => ({ ...ref(line), have: Number(values.get(line.id)) }))
                    .filter((each, index) => each.have !== lines[index].have);
                return counted.length ? ['count_bin', { lines: counted }] : null;
            });
        },
        good(id) {
            const print = list.prints.find(each => each.id === id);
            const category = find(print.printed_part_id).category.name;
            ask(print.part_name, `<p>Put the good ones in the <strong>${esc(category)}</strong> bin.</p>${numberRow('good', 'How many are good?', print.copies, `${print.copies} printed`)}`, 'Save',
                values => ['count_good_prints', { print_id: id, good: Number(values.get('good')) }]);
        },
        keep(id, pressed) { dialog.hide(); return run('keep_older_parts', ref(find(id)), pressed); },
        async delete(id, pressed) {
            const line = find(id);
            dialog.hide();
            if (await Notify.confirm(`Delete "${line.name}" from this project?`, { confirmText: 'Delete', danger: true })) {
                await run('delete_bought_item', { item_id: id }, pressed);
            }
        },
        async start(ids, pressed) {
            const started = await run('start_order', { item_ids: ids.split(' ') }, pressed);
            if (started?.taken.length) Notify.warning(`Left out, as someone else is ordering it: ${started.taken.join(', ')}`);
        },
        drop(ids, pressed) {
            const items = ids.split(' ');
            return run('take_off_order', { order_id: cartOf(find(items[0])).id, item_ids: items }, pressed);
        },
        cancel: (id, pressed) => run('take_off_order', { order_id: Number(id) }, pressed),
        over: (id, pressed) => run('take_over_order', { order_id: Number(id) }, pressed),
        placed(id) {
            const cart = list.carts.find(each => each.id === Number(id));
            const lines = cart.lines.map(each => find(each.item_id));
            ask('I Placed This Order', orderFields(cart)
                + `<div class="form-label mb-0">How many of each did you order?</div>${lines.map(line => numberRow(line.id, line.name, line.to_get, `for ${esc(line.category.name)}`)).join('')}
                <div class="form-text">Anything you didn’t order goes back to To buy.</div>`, 'Save', values => {
                const ordered = lines.map(line => ({ item_id: line.id, quantity: Number(values.get(line.id)) })).filter(each => each.quantity);
                if (!ordered.length) throw new Error('Say how many of at least one. If you ordered nothing, cancel the order.');
                return ['place_order', { order_id: cart.id, store: values.get('store').trim(), number: values.get('number').trim(), lines: ordered }];
            });
        },
        box(id) {
            const order = list.orders.find(each => each.id === Number(id));
            receive('A Box Came', order, order.lines);
        },
        fix(id) {
            const order = list.orders.find(each => each.id === Number(id));
            ask('Edit This Order', orderFields(order), 'Save',
                values => ['correct_order', { order_id: order.id, store: values.get('store').trim(), number: values.get('number').trim() }]);
        },
        arrive(id) {
            // The oldest order it is on: that one should come first
            const order = list.orders.find(each => each.lines.some(line => line.item_id === id));
            receive("It's Here", order, order.lines.filter(line => line.item_id === id));
        },
        async lost(ids, pressed) {
            const [order, item] = ids.split(' ');
            const sure = await Notify.confirm(`Stop waiting for "${find(item).name}"? What hasn't come goes back to To buy.`, { confirmText: 'Not Coming' });
            if (sure) await run('stop_waiting_for_items', { order_id: Number(order), item_ids: [item] }, pressed);
        },
    };

    function init() {
        page = document.getElementById('build-list');
        if (!page) return;
        data = BUILD_LIST_DATA;
        list = data.list;
        const element = document.getElementById('buildDialog');
        dialog = new bootstrap.Modal(element);
        form = element.querySelector('form');
        form.addEventListener('submit', submit);
        form.addEventListener('input', fillStore);
        document.addEventListener('click', event => {
            const pressed = event.target.closest('[data-act]');
            if (pressed) ACTS[pressed.dataset.act](pressed.dataset.id, pressed);
        });
        // Someone else may have done something while this tab was out of sight
        document.addEventListener('visibilitychange', () => {
            const busy = document.querySelector('.modal.show') || document.querySelector('#project-parts.picking');
            if (!document.hidden && !busy) refresh().catch(() => {});      // What is shown is still worth having
        });
        const wanted = location.hash.slice(1);
        if (wanted in FILTERS) filter = wanted;
        draw();
    }

    document.addEventListener('DOMContentLoaded', init);
    return { refresh };
})();

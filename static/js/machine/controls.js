/**
 * The CNC screen's controls: working the machine by hand, on the shop laptop.
 *
 * Shown only in the browser marked as the shop laptop's (agent.js), from the
 * agent's event stream. With machine control switched to "On" the buttons are
 * there; with "Status only" the same modules are drawn `readonly`: position,
 * map and inputs, live, and nothing to press.
 *
 * **The rule for everything here: it draws what the status says and works
 * nothing out for itself.** Whether a button can be pressed, and why not, is
 * `status.actions`; what the machine has is `status.capabilities` and the
 * lists of axes and inputs. The page knows the machine only as the contract's
 * MachineStatus and actions (plans/machine-control/contract.md).
 */
const MachineControls = {
    STEPS: ['0.001', '0.01', '0.1', '1', 'hold'],
    HEARTBEAT_MS: 100,   // the agent cancels a held jog after 250 ms of silence
    KEYS: {ArrowLeft: ['x', -1], ArrowRight: ['x', 1], ArrowUp: ['y', 1], ArrowDown: ['y', -1],
           PageUp: ['z', 1], PageDown: ['z', -1]},
    WORDS: {ready: 'Ready', paused: 'Paused', alarm: 'Alarm', disconnected: 'Not connected'},
    ACTIVITIES: {jogging: 'Jogging', homing: 'Homing…', moving: 'Moving', checking: 'Checking a program',
                 running: 'Running a program'},
    // The one button for the next step, by state. It is offered only while the
    // status allows the action, and Home only to a machine that has not been homed
    NEXT: {alarm: ['unlock', 'Unlock'], paused: ['resume', 'Resume'], ready: ['home', 'Home']},

    readonly: true,
    status: null,     // the contract's MachineStatus, as last told
    info: null,       // who the agent is, and which tab is driving
    lost: false,      // the stream has dropped
    step: '0.1',
    holding: null,    // the held jog: {axis, direction}
    axesDrawn: '',

    $(id) { return document.getElementById(id); },

    init({ readonly, mentor }) {
        this.readonly = readonly;
        this.mentor = mentor;
        this.root = this.$('machine-live');
        this.root.classList.toggle('machine-readonly', readonly);
        this.bind();
        this.stop = Agent.follow({
            status: status => { this.status = status; this.lost = false; this.render(); },
            agent: info => { this.info = info; this.render(); },
            lost: () => { this.lost = true; this.endHold(false); this.render(); },
            found: () => { this.lost = false; this.render(); },
        });
        if (!readonly) {
            // Let go of the machine as the page closes, so another tab can drive
            window.addEventListener('pagehide', () => {
                this.endHold();
                Agent.op('release_control', {}, {keepalive: true}).catch(() => {});
            });
            window.addEventListener('blur', () => this.endHold());
        }
    },

    // --- Asking the agent ---

    /** Ask for an action. The status it returns is drawn at once; a refusal is said. */
    async act(name, input = {}) {
        try {
            const status = await Agent.op(name, input);
            if (status && status.state) this.status = status;
            this.render();
            return true;
        } catch (error) {
            Notify.error(error.message);
            return false;
        }
    },

    /** May this action be asked for now, and if not, why: from the status alone. */
    may(action) {
        const said = this.status && this.status.actions[action];
        return said || {allowed: false, reason: ''};
    },

    /** Is another tab the one driving. */
    watching() {
        return Boolean(this.info && this.info.driver && this.info.driver !== Agent.clientId());
    },

    /** Enable a button, or grey it out with the contract's reason. */
    gate(button, action) {
        const { allowed, reason } = this.may(action);
        const blocked = this.lost || this.watching();
        button.disabled = blocked || !allowed;
        button.title = blocked ? '' : (allowed ? '' : reason || '');
    },

    // --- Events of the page ---

    bind() {
        this.root.addEventListener('click', event => {
            const button = event.target.closest('[data-do]');
            if (button && !button.disabled) this.clicked(button);
        });
        // Hold to move: down starts it, anything else ends it
        this.root.addEventListener('pointerdown', event => {
            const button = event.target.closest('[data-jog-axis]');
            if (button && !button.disabled && this.step === 'hold') {
                button.setPointerCapture(event.pointerId);
                this.startHold(button.dataset.jogAxis, Number(button.dataset.jogDirection));
            }
        });
        for (const kind of ['pointerup', 'pointercancel', 'lostpointercapture']) {
            this.root.addEventListener(kind, () => this.endHold());
        }
        this.$('jog-speed').addEventListener('input', () => this.drawJogSpeed());
        document.addEventListener('keydown', event => this.key(event, true));
        document.addEventListener('keyup', event => this.key(event, false));
    },

    clicked(button) {
        const data = button.dataset;
        switch (data.do) {
            case 'stop': return this.act('machine_stop');
            case 'action': return this.act(`machine_${data.action}`);
            case 'zero': return this.act('machine_set_work_zero', {axes: [data.axis]});
            case 'step': this.step = data.step; return this.render();
            case 'jog': return this.step === 'hold' ? null : this.jog(data.jogAxis, Number(data.jogDirection));
            case 'spindle-on': return this.act('machine_spindle_on', {rpm: Number(this.$('spindle-rpm').value)});
            case 'take': return this.take();
            default: return MachineBoard.clicked(data.do);
        }
    },

    async take() {
        try {
            this.info = await Agent.op('take_control');
            this.render();
        } catch (error) {
            Notify.error(error.message);
        }
    },

    // --- Jogging ---

    speed() { return Number(this.$('jog-speed').value); },

    jog(axis, direction) {
        return this.act('machine_jog', {axis, distance: direction * Number(this.step), speed: this.speed()});
    },

    /**
     * A jog button is held. The agent keeps the machine moving while it hears
     * "still held" and stops it when it does not, so a page that dies stops
     * the machine too.
     */
    startHold(axis, direction) {
        if (this.holding) return;
        this.holding = {axis, direction};
        const beat = () => Agent.op('hold_jog', {axis, direction, speed: this.speed()}).catch(error => {
            if (!this.holding) return;
            this.endHold();
            Notify.error(error.message);
        });
        beat();
        this.heartbeat = setInterval(beat, this.HEARTBEAT_MS);
    },

    endHold(cancel = true) {
        if (!this.holding) return;
        clearInterval(this.heartbeat);
        this.holding = null;
        if (cancel) Agent.op('machine_jog_cancel').catch(() => {});
    },

    /** Jogging from the keyboard: only when ticked, and never while typing. */
    key(event, down) {
        const move = this.KEYS[event.key];
        if (!move || this.readonly || !this.$('jog-keys').checked) return;
        if (event.target.closest('input:not([type=checkbox]):not([type=range]), textarea, select')) return;
        const [axis, direction] = move;
        if (!this.status || !this.status.axes.some(known => known.name === axis)) return;
        event.preventDefault();
        if (!down) return this.endHold();
        if (event.repeat || this.lost || this.watching() || !this.may('jog').allowed) return;
        if (this.step === 'hold') this.startHold(axis, direction);
        else this.jog(axis, direction);
    },

    // --- Drawing ---

    render() {
        const status = this.status;
        if (!status) return;
        this.root.hidden = false;
        // With the controls on, this is the screen: the read-only status bar steps aside
        document.body.classList.toggle('machine-driving', !this.readonly);
        this.drawBar(status);
        this.drawPosition(status);
        this.drawJog(status);
        this.drawSpindle(status);
        this.drawInputs(status);
        MachineMap.render(this.$('machine-map'), status);
        MachineBoard.render(status, this.info);
        this.root.querySelectorAll('[data-do="action"]').forEach(button => this.gate(button, button.dataset.action));
        this.root.querySelectorAll('[data-capability]').forEach(part => {
            part.hidden = !status.capabilities[part.dataset.capability];
        });
    },

    /** The state as one big word, what is wrong, the next step, and Stop. */
    drawBar(status) {
        const tone = this.lost ? 'unknown' : {ready: 'ok', moving: 'ok', running: 'busy', paused: 'paused',
                                              alarm: 'alarm', disconnected: 'unknown'}[status.state] || 'unknown';
        let title = this.WORDS[status.state] || this.ACTIVITIES[status.activity] || status.state;
        let line = status.problem ? status.problem.sentence : this.standing(status);
        if (status.state === 'paused' && status.spindle.on) title = 'Paused. The spindle is still on.';
        if (this.lost) {
            title = 'Lost touch with the machine agent';
            line = 'The machine may still be moving. Use the E-stop at the machine.';
        }
        this.$('live-bar').className = `machine-bar machine-${tone}`;
        this.$('live-word').textContent = this.lost ? 'NO AGENT' : status.state.toUpperCase();
        this.$('live-title').textContent = title;
        this.$('live-line').textContent = line;

        const next = this.NEXT[status.state];
        const offered = Boolean(next) && this.may(next[0]).allowed
            && !(next[0] === 'home' && status.homed) && !this.lost && !this.watching();
        const button = this.$('live-next');
        button.hidden = !offered;
        if (offered) [button.dataset.action, button.textContent] = next;
        this.$('live-watching').hidden = !this.watching() || this.readonly;
        this.$('live-update').hidden = !(this.info && this.info.update_available);
        this.$('live-about').textContent = [
            this.info ? this.info.agent.agent_name : '', status.board.identity,
            status.board.kind === 'real' ? '' : `a ${status.board.kind} machine`,
        ].filter(Boolean).join(' · ');
    },

    /** Where the machine stands when nothing is wrong: homed or not, and work zero. */
    standing(status) {
        const zeroed = status.axes.filter(axis => status.work_zero_set[axis.name])
            .map(axis => axis.name.toUpperCase());
        const parts = [];
        if (status.capabilities.can_home) parts.push(status.homed ? 'Homed.' : 'Not homed.');
        if (!status.position_trusted) parts.push('Position not trusted.');
        parts.push(zeroed.length ? `Work zero is set for ${zeroed.join(', ')}.` : 'Work zero is not set.');
        return parts.join(' ');
    },

    /** Work position large, machine position small, a Zero button for each axis. */
    drawPosition(status) {
        const rows = this.$('position-axes');
        const axes = status.axes.map(axis => `${axis.name}:${axis.kind}`).join();
        if (axes !== this.axesDrawn) {
            this.axesDrawn = axes;
            rows.replaceChildren(...status.axes.map(axis => this.axisRow(axis)));
            this.$('jog-pads').replaceChildren(...this.jogPads(status.axes));
        }
        const homing = status.activity === 'homing';
        for (const axis of status.axes) {
            const row = rows.querySelector(`[data-axis-row="${axis.name}"]`);
            const digits = axis.kind === 'rotary' ? 3 : 4;
            // While homing the board is silent: say so rather than look frozen
            row.querySelector('.machine-axis-work').textContent =
                homing ? 'Homing…' : status.position[axis.name].toFixed(digits);
            row.querySelector('.machine-axis-machine').textContent =
                `Machine ${status.machine_position[axis.name].toFixed(digits)}`;
            this.gate(row.querySelector('button'), 'set_work_zero');
        }
        rows.classList.toggle('machine-untrusted', !status.position_trusted);
        this.$('position-untrusted').hidden = status.position_trusted;
    },

    axisRow(axis) {
        const row = document.createElement('div');
        row.className = 'machine-axis';
        row.dataset.axisRow = axis.name;
        row.innerHTML = `
            <span class="machine-axis-letter"></span>
            <div>
                <div><span class="machine-axis-work"></span> <span class="machine-axis-unit"></span></div>
                <div class="machine-axis-machine"></div>
            </div>
            <button type="button" class="btn btn-sm btn-outline-secondary machine-act" data-do="zero"></button>`;
        const letter = axis.name.toUpperCase();
        row.querySelector('.machine-axis-letter').textContent = letter;
        row.querySelector('.machine-axis-unit').textContent = axis.kind === 'rotary' ? 'deg' : 'in';
        const zero = row.querySelector('button');
        zero.dataset.axis = axis.name;
        zero.textContent = `Zero ${letter}`;
        return row;
    },

    /** X and Y as a cross; every other axis as a pair, up and down. */
    jogPads(axes) {
        const button = (axis, direction) => {
            const made = document.createElement('button');
            made.type = 'button';
            made.className = 'machine-jog-button';
            Object.assign(made.dataset, {do: 'jog', jogAxis: axis, jogDirection: direction});
            made.textContent = `${axis.toUpperCase()}${direction > 0 ? '+' : '−'}`;
            return made;
        };
        const gap = () => document.createElement('span');
        const names = axes.map(axis => axis.name);
        const pads = [];
        if (names.includes('x') && names.includes('y')) {
            const cross = document.createElement('div');
            cross.className = 'machine-jog-cross';
            cross.append(gap(), button('y', 1), gap(), button('x', -1), gap(), button('x', 1),
                         gap(), button('y', -1), gap());
            pads.push(cross);
        }
        const crossed = pads.length ? ['x', 'y'] : [];
        for (const name of names.filter(known => !crossed.includes(known))) {
            const pair = document.createElement('div');
            pair.className = 'machine-jog-pair';
            pair.append(button(name, 1), button(name, -1));
            pads.push(pair);
        }
        return pads;
    },

    drawJog(status) {
        const jog = this.may('jog');
        this.$('jog-reason').hidden = jog.allowed || !jog.reason;
        this.$('jog-reason').textContent = jog.reason || '';
        this.root.querySelectorAll('[data-do="step"]').forEach(button => {
            button.classList.toggle('active', button.dataset.step === this.step);
        });
        this.root.querySelectorAll('[data-do="jog"]').forEach(button => {
            this.gate(button, 'jog');
            button.classList.toggle('machine-jog-held',
                Boolean(this.holding && this.holding.axis === button.dataset.jogAxis
                        && this.holding.direction === Number(button.dataset.jogDirection)));
        });
        // No faster than the slowest of the axes can go
        const top = Math.min(...Object.values(status.capabilities.top_speed));
        const slider = this.$('jog-speed');
        if (Number.isFinite(top) && Number(slider.max) !== top) {
            slider.max = top;
            if (Number(slider.value) > top) slider.value = top;
        }
        this.drawJogSpeed();
    },

    drawJogSpeed() {
        this.$('jog-speed-value').textContent = `${this.speed()} in/min`;
    },

    drawSpindle(status) {
        const on = this.$('spindle-on');
        const off = this.$('spindle-off');
        on.classList.toggle('active', status.spindle.on);
        off.classList.toggle('active', !status.spindle.on);
        this.gate(on, 'spindle_on');
        this.gate(off, 'spindle_off');
        const rpm = this.$('spindle-rpm');
        const [lowest, highest] = status.capabilities.spindle_range;
        rpm.min = lowest;
        rpm.max = highest;
        if (!rpm.value) rpm.value = Math.min(highest, Math.max(lowest, 10000));
        this.$('spindle-now').textContent = status.spindle.on
            ? `Turning, asked for ${Math.round(status.spindle.rpm)} rpm` : 'Off';
    },

    /** A light for each input the machine has, lit when it is active. */
    drawInputs(status) {
        this.$('machine-inputs').replaceChildren(...status.inputs.map(input => {
            const light = document.createElement('div');
            const lamp = document.createElement('span');
            light.className = 'machine-input';
            lamp.className = `machine-lamp${input.active ? ' machine-lamp-lit' : ''}`;
            light.append(lamp, input.name);
            return light;
        }));
    },
};

/** The table from above, the tool and work zero. For seeing, not for clicking. */
const MachineMap = {
    WIDTH: 520,

    render(place, status) {
        const table = this.table(status);
        place.closest('[data-map]').querySelector('[data-map-note]').textContent = !table
            ? 'The size of the table is not known yet.'
            : (status.homed ? '' : 'Not homed: where things are on the table is not known yet.');
        place.hidden = !table;
        if (!table) return;

        const [[left, right], [front, back]] = table;
        const scale = (this.WIDTH - 20) / (right - left);
        const height = (back - front) * scale + 20;
        // Machine coordinates to the drawing's: Y runs up the table, down the screen
        const at = (x, y) => [10 + (x - left) * scale, height - 10 - (y - front) * scale];
        const machine = status.machine_position;
        const [toolX, toolY] = at(machine.x, machine.y);
        const [zeroX, zeroY] = at(machine.x - status.position.x, machine.y - status.position.y);
        const zeroed = status.work_zero_set.x && status.work_zero_set.y;

        // Marks keep their size on the screen however the table is scaled to fit
        const mark = Math.max(1, height / 290);
        place.style.setProperty('--mark', mark);
        place.setAttribute('viewBox', `0 0 ${this.WIDTH} ${height}`);
        place.classList.toggle('machine-map-unsure', !status.homed);
        place.innerHTML = `
            <rect x="10" y="10" width="${this.WIDTH - 20}" height="${height - 20}" rx="6" class="machine-map-table"/>
            ${zeroed ? `<path d="M${zeroX} ${zeroY - 9 * mark}v${18 * mark}M${zeroX - 9 * mark} ${zeroY}h${18 * mark}" class="machine-map-zero"/>
                        <text x="${zeroX + 12 * mark}" y="${zeroY + 16 * mark}" font-size="${12 * mark}" class="machine-map-zero-label">Work zero</text>` : ''}
            <circle cx="${toolX}" cy="${toolY}" r="${15 * mark}" class="machine-map-reach"/>
            <circle cx="${toolX}" cy="${toolY}" r="${8 * mark}" class="machine-map-tool"/>`;
    },

    /** The table's edges in machine coordinates, [[left, right], [front, back]], if known. */
    table(status) {
        const { table, travel } = status.capabilities;
        const edges = ['x', 'y'].map(axis => {
            if (table && table[axis]) return table[axis];
            return travel[axis] ? [0, travel[axis]] : null;
        });
        return edges.every(Boolean) && edges.every(([low, high]) => high > low) ? edges : null;
    },
};

/**
 * Diagnostics, Settings, Log and Console: the board passage. What the board
 * says is shown as text and never interpreted here.
 */
const MachineBoard = {
    $(id) { return document.getElementById(id); },
    warned: false,

    render(status, info) {
        const agent = info ? info.agent : null;
        const facts = [
            ['Agent', agent ? agent.agent_name : ''],
            ['Agent version', agent ? agent.agent_version : ''],
            ['Newest version', info && info.latest_version ? info.latest_version : 'not known'],
            ['Contract', agent ? agent.contract_version : ''],
            ['Board', status.board.identity],
            ['Machine', status.board.kind],
            ['G-code', status.capabilities.dialect],
            ['Driving', !info || !info.driver ? 'nobody' : (info.driver === Agent.clientId() ? 'this tab' : 'another tab')],
        ];
        this.$('board-facts').replaceChildren(...facts.flatMap(([name, value]) => {
            const term = document.createElement('dt');
            const detail = document.createElement('dd');
            term.className = 'col-sm-4';
            detail.className = 'col-sm-8';
            term.textContent = name;
            detail.textContent = value;
            return [term, detail];
        }));
    },

    clicked(what) {
        const run = {
            'copy-diagnostics': this.copyDiagnostics, 'read-settings': this.readSettings,
            'save-settings': this.saveSettings, 'read-log': this.readLog, 'send-raw': this.sendRaw,
        }[what];
        if (run) run.call(this).catch(error => Notify.error(error.message));
    },

    async copyDiagnostics() {
        const diagnostics = await Agent.op('get_diagnostics');
        await navigator.clipboard.writeText(JSON.stringify(diagnostics, null, 2));
        Notify.success('Diagnostics copied. Paste them to whoever is helping.');
    },

    async readSettings() {
        const { settings } = await Agent.op('machine_read_settings');
        this.$('board-settings').replaceChildren(...settings.map(setting => {
            const row = document.createElement('tr');
            row.classList.toggle('table-warning', setting.differs);
            for (const text of [setting.id, setting.name, setting.value, setting.unit || '',
                                setting.differs ? 'Differs from the known-good set' : '']) {
                const cell = document.createElement('td');
                cell.textContent = text;
                row.append(cell);
            }
            return row;
        }));
        this.$('board-settings-table').hidden = false;
    },

    async saveSettings() {
        if (!await Notify.confirm("Save the board's settings as they are now as the known-good set?",
                                  {confirmText: 'Save'})) return;
        await Agent.op('machine_save_settings');
        Notify.success('Saved as the known-good set');
        await this.readSettings();
    },

    async readLog() {
        const diagnostics = await Agent.op('get_diagnostics');
        this.$('board-log').textContent = diagnostics.log.join('\n') || 'Nothing yet.';
        this.$('board-traffic').textContent = diagnostics.board_log.join('\n') || 'Nothing yet.';
    },

    async sendRaw() {
        const input = this.$('board-raw');
        const line = input.value.trim();
        if (!line) return;
        if (!this.warned) {
            if (!await Notify.confirm(
                'This sends a line straight to the controller, past every check GPRO makes. '
                + 'It can move the machine. Carry on?', {confirmText: 'Send', danger: true})) return;
            this.warned = true;
        }
        const { lines } = await Agent.op('machine_send_raw', {line});
        const out = this.$('board-console');
        out.textContent += `> ${line}\n${lines.join('\n')}\n`;
        out.scrollTop = out.scrollHeight;
        input.value = '';
    },
};

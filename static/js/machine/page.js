/**
 * The CNC page (templates/machine/cnc.html): what the machine is doing.
 *
 * Each part of the page is one module here, drawn from the same status
 * whatever its source. Today that is the site's reports, read-only on every
 * computer; the controls for the shop laptop's browser are added to these same
 * modules (plans/machine-control/06-cnc-screen.md), which is what `readonly`
 * is for. A module draws what the status says and works nothing out itself.
 */
const el = (id) => document.getElementById(id);

/** The state in large type, what is wrong, and how long is left. */
const MachineStatusBar = {
    render(status, { readonly = true } = {}) {
        const words = MachineStatus.describe(status);
        const report = status.report;
        const bar = el('machine-status-bar');
        bar.className = `machine-status-bar machine-${words.tone}`;
        el('machine-headline').textContent = words.headline;
        el('machine-detail').textContent = words.detail;

        const cutting = status.fresh && report && report.outcome === 'running';
        const left = cutting && report.seconds_remaining !== null;
        el('machine-remaining').hidden = !left;
        if (left) {
            el('machine-remaining-time').textContent = MachineStatus.duration(report.seconds_remaining);
            el('machine-finish').textContent = report.expected_finish
                ? `left, done about ${MachineStatus.clock(report.expected_finish)}` : 'left';
        }
    },
};

/** The job being cut, and how far through it is. */
const MachineJob = {
    render(status, { readonly = true } = {}) {
        const report = status.report;
        const shown = Boolean(status.fresh && report && report.program_name
                              && ['running', 'paused'].includes(report.state));
        el('machine-job').hidden = !shown;
        el('machine-idle').hidden = shown;
        if (!shown) return;

        const job = report.job;
        const name = el('machine-job-name');
        name.textContent = job ? `${job.part_name} · ${job.job_name}` : report.program_name;
        el('machine-job-link').hidden = !job;
        if (job) el('machine-job-link').href = `/parts/${encodeURIComponent(job.part_id)}`;
        el('machine-job-tool').textContent = job && job.tool ? job.tool : '';
        el('machine-job-operation').textContent = report.operation || '';

        const percent = report.percent_done === null ? 0 : report.percent_done;
        const progress = el('machine-progress');
        progress.style.width = `${percent}%`;
        progress.textContent = report.percent_done === null ? '' : `${Math.round(percent)}%`;
        progress.parentElement.setAttribute('aria-valuenow', Math.round(percent));
    },
};

/** Which agent is reporting, and whether its machine is a real one. */
const MachineAgent = {
    render(status) {
        const report = status.report;
        el('machine-agent').hidden = !report;
        if (!report) return;
        const kind = report.agent.machine_kind;
        el('machine-agent-name').textContent = report.agent.agent_name;
        el('machine-agent-seen').textContent = status.source === 'agent'
            ? 'now, on this laptop' : `at ${MachineStatus.clock(status.received_at)}`;
        el('machine-agent-kind').hidden = kind === 'real';
        el('machine-agent-kind').textContent =
            kind === 'real' ? '' : `Not the real machine: a ${kind} one`;
    },
};

/** Recent cuts: cut history, newest first. */
const MachineRuns = {
    async load() {
        try {
            this.render((await API.op('list_machine_runs', {limit: 15})).runs);
        } catch (error) {
            // Keep what is shown
        }
    },

    render(runs) {
        el('machine-runs-empty').hidden = runs.length > 0;
        el('machine-runs-table').hidden = runs.length === 0;
        el('machine-runs').replaceChildren(...runs.map(run => this.row(run)));
    },

    row(run) {
        const [words, colour] = MachineStatus.RUN_STATES[run.state] || [run.state, 'secondary'];
        const row = document.createElement('tr');
        const cell = (content) => {
            const td = document.createElement('td');
            td.append(content);
            row.append(td);
        };
        let part = run.part_name;
        if (run.part_id) {
            part = document.createElement('a');
            part.href = `/parts/${encodeURIComponent(run.part_id)}`;
            part.textContent = run.part_name;
        }
        cell(part);
        cell(run.job_name);
        cell(run.tool || '');
        cell(MachineStatus.when(run.started_at));
        cell(run.finished_at ? MachineStatus.duration(
            (new Date(run.finished_at) - new Date(run.started_at)) / 1000) : '');
        const badge = document.createElement('span');
        badge.className = `badge text-bg-${colour}`;
        badge.textContent = words;
        cell(badge);
        return row;
    },
};

/** Where this picture comes from: reports, or this laptop's own agent. */
const MachineSource = {
    render(status) {
        const live = status.source === 'agent';
        el('machine-banner-text').textContent = live
            ? "Live from this laptop's machine agent. Machine control is switched to status only, "
              + 'so this view is read-only.'
            : 'Controls are on the shop laptop. This view is read-only.';
        const notice = MachineStatus.agentNotice(status);
        el('machine-agent-notice').hidden = !notice;
        el('machine-agent-notice-text').textContent = notice;
    },
};

const MachinePage = {
    POLL_MS: 2500,   // as often as the agent reports while it cuts
    RUNS_MS: 30000,
    readonly: true,
    doing: null,

    init() {
        MachineStatus.onChange(status => this.render(status));
        MachineStatus.start(this.POLL_MS);
        MachineRuns.load();
        setInterval(() => MachineRuns.load(), this.RUNS_MS);
        // In the shop laptop's browser: the live parts of the screen, and with
        // machine control switched on, the controls
        const live = el('machine-live');
        if (Agent.marked()) {
            this.readonly = live.dataset.control !== 'on';
            MachineControls.init({readonly: this.readonly, mentor: live.dataset.mentor === 'yes'});
        }
    },

    render(status) {
        const options = {readonly: this.readonly};
        MachineStatusBar.render(status, options);
        MachineJob.render(status, options);
        MachineAgent.render(status);
        MachineSource.render(status);
        // A cut starting or ending changes the history
        const report = status.report;
        const doing = report ? `${report.state}|${report.outcome}|${report.program_name}` : '';
        if (this.doing !== null && doing !== this.doing) MachineRuns.load();
        this.doing = doing;
    },
};

document.addEventListener('DOMContentLoaded', () => MachinePage.init());

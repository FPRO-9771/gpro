/**
 * The CNC item in the menu of every page, and the pop-ups about the machine.
 *
 * Both follow MachineStatus (status.js). The item is in base.html, at the right
 * of the header beside who is signed in, and is not there at all while machine
 * control is switched off. It is meant to be quiet: a dot and a few words.
 */
const MachineNav = {
    SEEN_KEY: 'gpro.machine.seen',   // what this tab last knew, so a pop-up comes once

    init() {
        this.link = document.getElementById('machine-nav');
        if (!this.link) return;
        MachineStatus.onChange(status => {
            this.render(status);
            this.announce(status);
        });
        if (!MachineStatus.timer) MachineStatus.start();
        document.querySelectorAll('[data-machine-last-cut]').forEach(place => this.lastCut(place));
    },

    /** "Last cut: Holes, today 2:10 PM. Done", wherever a page asks for a part's. */
    async lastCut(place) {
        let runs;
        try {
            runs = (await API.op('list_machine_runs',
                                 {part_id: place.dataset.machineLastCut, limit: 1})).runs;
        } catch (error) {
            return;
        }
        if (!runs.length) return;
        const [run] = runs;
        const [words] = MachineStatus.RUN_STATES[run.state] || [run.state];
        place.textContent = `Last cut: ${run.job_name}, ${MachineStatus.when(run.started_at)}. ${words}`;
        place.hidden = false;
    },

    render(status) {
        const words = MachineStatus.describe(status);
        // Always a small dot in the state's colour and a few quiet words. When the
        // machine is doing something worth a glance the words are a little brighter
        const dot = document.createElement('span');
        const label = document.createElement('span');
        dot.className = 'machine-dot';
        label.className = 'machine-nav-label';
        label.textContent = words.label;
        this.link.className = `nav-link machine-nav machine-${words.tone}`
            + (words.busy ? ' machine-nav-busy' : '');
        this.link.replaceChildren(dot, label);
        this.link.title = [words.headline, words.detail, MachineStatus.agentNotice(status)]
            .filter(Boolean).join('. ');
    },

    /** " Next: Pockets (1/4 end mill)." for the job after this one in its part, or ''. */
    async nextJob(job) {
        try {
            const jobs = (await API.op('get_part', {part_id: job.part_id})).jobs;
            const next = jobs[jobs.findIndex(other => other.id === job.job_id) + 1];
            if (!next || next.id === jobs[0].id) return '';
            const tools = next.tool_id ? (await API.op('list_tools')).tools : [];
            const tool = tools.find(other => other.id === next.tool_id);
            return ` Next: ${next.name}${tool && tool.description ? ` (${tool.description})` : ''}.`;
        } catch (error) {
            return '';   // the part is gone, or the site could not be asked
        }
    },

    /**
     * A pop-up when the machine finishes, pauses or alarms: once, on any page.
     * A click on it opens the CNC page.
     */
    async announce(status) {
        const report = status.report;
        if (!report || !status.fresh) return;
        const now = {state: report.state, outcome: report.outcome, program: report.program_name};
        let before = null;
        try {
            before = JSON.parse(sessionStorage.getItem(this.SEEN_KEY));
            sessionStorage.setItem(this.SEEN_KEY, JSON.stringify(now));
        } catch (error) {
            return;   // no storage: say nothing rather than say it on every page
        }
        if (!before) return;   // the first look: nothing has changed yet
        const job = report.job ? `${report.job.part_name}, ${report.job.job_name}` : report.program_name;
        const open = {href: this.link.href};
        if (now.state === 'alarm' && before.state !== 'alarm') {
            Notify.error(`CNC alarm. ${report.problem ? report.problem.sentence : ''}`.trim(), open);
        } else if (now.state === 'paused' && before.state !== 'paused') {
            Notify.warning(`The CNC is paused${job ? ` on ${job}` : ''} and needs someone at the machine.`,
                           open);
        } else if (before.outcome === 'running' && now.outcome !== 'running' && !report.is_check) {
            const how = {finished: 'is done', stopped: 'was stopped', failed: 'failed'}[now.outcome];
            if (!how) return;
            if (now.outcome === 'finished') {
                const next = report.job ? await this.nextJob(report.job) : '';
                Notify.success(`CNC: ${job || 'the cut'} is done.${next}`, open);
            } else {
                Notify.warning(`CNC: ${job || 'the cut'} ${how}.`, open);
            }
        }
    },
};

document.addEventListener('DOMContentLoaded', () => MachineNav.init());

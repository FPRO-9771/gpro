/**
 * The machine's status, for any page: where it comes from, and what to call it.
 *
 * The site knows the machine only from the reports its agent posts
 * (get_machine_status). This asks for the latest every few seconds and tells
 * whoever is listening.
 *
 * In the browser marked as the shop laptop's (agent.js) the same report is
 * asked of the agent itself as well, which is live, and it takes the place of
 * the site's. A status then also has:
 *   source       'agent' when the report came from this laptop's agent
 *   reporting    the agent the site is hearing from (its identity), if any
 *   agent_error  why this laptop's agent could not be asked, when it could not
 * Every other browser uses the site's reports and never calls the agent.
 *
 * MachineStatus.describe() is the one place that turns a status into words and
 * a tone, so the menu item and the CNC page always say the same thing.
 */
const MachineStatus = {
    POLL_MS: 5000,
    latest: null,
    listeners: [],
    timer: null,

    /** Call fn(status) now, if a status is known, and each time a new one arrives. */
    onChange(fn) {
        this.listeners.push(fn);
        if (this.latest) fn(this.latest);
    },

    /** Start asking, every pollMs. Asking again only changes how often. */
    start(pollMs = this.POLL_MS) {
        clearInterval(this.timer);
        this.timer = setInterval(() => this.refresh(), pollMs);
        return this.refresh();
    },

    async refresh() {
        if (document.hidden) return;   // a tab nobody is looking at does not ask
        let status;
        try {
            status = await API.op('get_machine_status');
        } catch (error) {
            return;   // the site could not be reached: keep what was last known
        }
        status.source = 'site';
        if (Agent.marked()) await this.askAgent(status);
        this.latest = status;
        this.listeners.forEach(fn => fn(status));
    },

    /** In the shop laptop's browser: the agent's own report, in place of the site's. */
    async askAgent(status) {
        try {
            const report = await Agent.op('get_status_report');
            status.reporting = status.fresh && status.report ? status.report.agent : null;
            Object.assign(status, {report, source: 'agent', fresh: true, age_seconds: 0,
                                   received_at: new Date().toISOString()});
        } catch (error) {
            status.agent_error = error.message;
        }
    },

    /**
     * What is wrong between this laptop's agent and the site, in words, or ''.
     * Only ever says anything in the shop laptop's browser.
     */
    agentNotice(status) {
        if (status.agent_error) return status.agent_error;
        if (status.source !== 'agent') return '';
        const here = status.report.agent;
        const kind = here.machine_kind === 'real' ? '' : ` (a ${here.machine_kind} machine)`;
        if (status.reporting && status.reporting.agent_id !== here.agent_id) {
            return `This laptop's agent is "${here.agent_name}"${kind}. Other computers are `
                + `shown the reports of a different one, "${status.reporting.agent_name}".`;
        }
        return '';
    },

    /**
     * A status in words.
     * @returns {{tone: string, busy: boolean, label: string, headline: string, detail: string}}
     *   tone: ok | busy | paused | alarm | unknown. busy: worth a glance (cutting,
     *   checking, paused, alarm). label: for the menu.
     *   headline and detail: for the CNC page.
     */
    describe(status) {
        const report = status && status.report;
        if (!report) {
            return {tone: 'unknown', busy: false, label: 'CNC', headline: 'No word from the machine',
                    detail: 'The shop laptop has not reported yet.'};
        }
        if (!status.fresh) {
            const seen = this.clock(status.received_at);
            return {tone: 'unknown', busy: false, label: `CNC · last seen ${seen}`,
                    headline: `Last seen ${seen}`,
                    detail: 'The shop laptop is off or asleep, or the machine agent has stopped.'};
        }
        const problem = report.problem ? report.problem.sentence : '';
        switch (report.state) {
            case 'ready':
                return {tone: 'ok', busy: false, label: 'CNC', headline: 'Ready', detail: problem};
            case 'moving':
                return {tone: 'ok', busy: false, label: 'CNC', headline: 'In use',
                        detail: problem || 'Someone is at the machine.'};
            case 'running': {
                if (report.is_check) {
                    return {tone: 'busy', busy: true, label: 'CNC · checking', headline: 'Checking',
                            detail: 'Reading the program through. Nothing is moving.'};
                }
                const progress = [
                    report.percent_done === null ? null : `${Math.round(report.percent_done)}%`,
                    report.seconds_remaining === null ? null : this.duration(report.seconds_remaining),
                ].filter(Boolean);
                return {tone: 'busy', busy: true, label: ['CNC', ...progress].join(' · '),
                        headline: 'Cutting', detail: problem};
            }
            case 'paused':
                return {tone: 'paused', busy: true, label: 'CNC · paused', headline: 'Paused',
                        detail: problem || 'Waiting for someone at the machine.'};
            case 'alarm':
                return {tone: 'alarm', busy: true, label: 'CNC · alarm', headline: 'Alarm', detail: problem};
            case 'disconnected':
                return {tone: 'unknown', busy: false, label: 'CNC · control box off',
                        headline: 'Control box off',
                        detail: problem || 'The shop laptop cannot reach the machine.'};
            default:
                // A state a newer agent knows and this page does not
                return {tone: 'unknown', busy: false, label: 'CNC', headline: report.state, detail: problem};
        }
    },

    /** "12 min", "1 h 5 min", "under a minute". */
    duration(seconds) {
        const minutes = Math.ceil(seconds / 60);
        if (seconds < 45) return 'under a minute';
        if (minutes < 60) return `${minutes} min`;
        return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
    },

    /** "today 2:10 PM", "Dec 14, 2:10 PM". */
    when(moment) {
        const date = new Date(moment);
        const time = this.clock(moment);
        if (date.toDateString() === new Date().toDateString()) return `today ${time}`;
        return `${date.toLocaleDateString([], {month: 'short', day: 'numeric'})}, ${time}`;
    },

    // A cut's state in cut history (list_machine_runs): its words, and its colour
    RUN_STATES: {
        finished: ['Done', 'success'], stopped: ['Stopped', 'warning'], failed: ['Failed', 'danger'],
        cutting: ['Cutting now', 'primary'], not_reported: ['Ended, not reported', 'secondary'],
    },

    /** A time of day, as this computer writes it: "2:10 PM". */
    clock(moment) {
        return new Date(moment).toLocaleTimeString([], {hour: 'numeric', minute: '2-digit'});
    },
};

window.MachineStatus = MachineStatus;

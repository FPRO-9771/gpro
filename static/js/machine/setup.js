/**
 * The set-up page (templates/machine/setup.html): marking this browser as the
 * shop laptop's, and the Copy buttons.
 *
 * Nothing here calls the agent until "This is the shop laptop" is pressed, or
 * the browser is already marked: an unmarked browser never looks.
 */
const MachineSetup = {
    init() {
        document.querySelectorAll('[data-copy]').forEach(button => {
            button.addEventListener('click', () => this.copy(button.dataset.copy));
        });
        document.getElementById('setup-mark').addEventListener('click', () => this.mark());
        document.getElementById('setup-check').addEventListener('click', () => this.check());
        document.getElementById('setup-unmark').addEventListener('click', () => this.unmark());
        this.show();
        if (Agent.marked()) this.check();
    },

    async copy(selector) {
        try {
            await navigator.clipboard.writeText(document.querySelector(selector).textContent.trim());
            Notify.success('Copied');
        } catch (error) {
            Notify.error('Could not copy. Select the text and copy it yourself.');
        }
    },

    /** Which of the two halves of the last step shows. */
    show() {
        const marked = Boolean(Agent.marked());
        document.getElementById('setup-unmarked').hidden = marked;
        document.getElementById('setup-marked').hidden = !marked;
    },

    /** What came of asking the agent: who answered, or why none did. */
    result(info, problem) {
        document.getElementById('setup-connected').hidden = !info;
        document.getElementById('setup-problem').hidden = !problem;
        document.getElementById('setup-problem-text').textContent = problem || '';
        if (!info) return;
        const kind = info.agent.machine_kind;
        document.getElementById('setup-agent').textContent =
            `This laptop's agent is "${info.agent.agent_name}"`
            + (kind === 'real' ? '.' : `, with a ${kind} machine, not the real one.`)
            + (info.update_available ? ' A newer agent is available: run the line in step 3 again.' : '');
    },

    async mark() {
        try {
            const info = await Agent.mark();
            this.show();
            this.result(info, null);
        } catch (error) {
            Notify.error(error.message);
        }
    },

    async check() {
        try {
            this.result(await Agent.op('get_agent_info'), null);
        } catch (error) {
            this.result(null, error.message);
        }
    },

    unmark() {
        Agent.unmark();
        this.show();
        Notify.info('This browser no longer looks for a machine agent.');
    },
};

document.addEventListener('DOMContentLoaded', () => MachineSetup.init());

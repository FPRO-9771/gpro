/**
 * The machine agent on this computer, for the one browser that has one.
 *
 * The agent (machine/server) runs on the shop laptop and answers only pages of
 * this site, at ADDRESS. This is the single place in GPRO's JavaScript that
 * knows that address.
 *
 * **Only a browser marked as the shop laptop's ever calls it.** A page that went
 * looking on every computer would make each student's browser ask whether GPRO
 * may connect to apps on their device. The mark is made on the set-up page
 * (/cnc/setup) and kept in this browser's local storage. It means "look for an
 * agent here" and nothing more: it is not what identifies the machine, and it
 * is not security.
 */
const Agent = {
    ADDRESS: 'http://localhost:8765',
    MARK_KEY: 'gpro.machine.shopLaptop',
    CLIENT_KEY: 'gpro.machine.client',
    RETRY_MS: 3000,

    /** The mark, if this browser is the shop laptop's: {agent_id, agent_name, marked_at}. */
    marked() {
        try {
            return JSON.parse(localStorage.getItem(this.MARK_KEY));
        } catch (error) {
            return null;
        }
    },

    /**
     * Mark this browser as the shop laptop's, recording which agent it found.
     * This makes the first call to the agent, so it is where the browser asks
     * its question. Throws, and marks nothing, if no agent answers.
     */
    async mark() {
        const info = await this.op('get_agent_info');
        localStorage.setItem(this.MARK_KEY, JSON.stringify({
            agent_id: info.agent.agent_id,
            agent_name: info.agent.agent_name,
            marked_at: new Date().toISOString(),
        }));
        return info;
    },

    unmark() {
        localStorage.removeItem(this.MARK_KEY);
    },

    /** An id of this tab's own: the agent lets one page drive at a time. */
    clientId() {
        let id = sessionStorage.getItem(this.CLIENT_KEY);
        if (!id) {
            // Letters, digits, - and _ only: what the agent takes as a tab id
            id = crypto.randomUUID ? crypto.randomUUID()
                : `tab-${Date.now()}-${Math.random().toString(36).slice(2)}`;
            sessionStorage.setItem(this.CLIENT_KEY, id);
        }
        return id;
    },

    /**
     * Run one of the agent's ops; shaped like API.op(). Throws with the agent's
     * reason, or with code 'unreachable' when nothing answered: the agent is
     * not running, or the browser has not been allowed to reach it.
     */
    async op(name, input = {}, { keepalive = false } = {}) {
        let response;
        try {
            response = await fetch(`${this.ADDRESS}/machine/api/ops/${name}`, {
                method: 'POST',
                headers: {'Content-Type': 'application/json', 'X-GPRO-Client': this.clientId()},
                body: JSON.stringify(input),
                keepalive,   // for a last word as the page closes
            });
        } catch (failure) {
            const error = new Error('The machine agent is not running on this laptop, '
                                    + 'or this browser has not been allowed to reach it.');
            error.code = 'unreachable';
            throw error;
        }
        const result = await response.json();
        if (!response.ok) {
            // An agent older than this page does not have every op the page knows
            const error = new Error(result.code === 'not_found' && /Unknown op/.test(result.message)
                ? 'The machine agent on this laptop is older than this page. Update it.'
                : result.message || `The machine agent answered ${response.status}`);
            error.code = result.code;
            throw error;
        }
        return result.data;
    },

    /**
     * Follow the agent's event stream: the machine's status now, then each
     * time it changes. **Only the CNC page opens one:** a browser allows about
     * six connections to one address, so a stream in every tab would lock the
     * seventh out.
     * @param {object} handlers - status(machineStatus): the contract's MachineStatus;
     *     agent(info): who the agent is and which tab is driving;
     *     lost(): the stream dropped (it is tried again by itself); found(): it is back
     * @returns {function} - call it to stop following
     */
    follow(handlers) {
        let source = null;
        let retry = null;
        let closed = false;
        const open = () => {
            source = new EventSource(`${this.ADDRESS}/machine/api/events`);
            source.addEventListener('status', event => handlers.status(JSON.parse(event.data)));
            source.addEventListener('agent', event => handlers.agent(JSON.parse(event.data)));
            source.onopen = () => handlers.found && handlers.found();
            source.onerror = () => {
                if (handlers.lost) handlers.lost();
                // Refused outright, the browser gives up: try again ourselves
                if (source.readyState === EventSource.CLOSED && !closed) {
                    clearTimeout(retry);
                    retry = setTimeout(open, this.RETRY_MS);
                }
            };
        };
        open();
        return () => {
            closed = true;
            clearTimeout(retry);
            source.close();
        };
    },
};

window.Agent = Agent;

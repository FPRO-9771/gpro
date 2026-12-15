"""The GPRO half of the agent: the local API on the shop laptop.

Above the contract. It is handed one ``Machine`` when it starts and never
knows what is behind it: this package imports ``machine.contract`` and
``machine.report`` and nothing below the line.

- ``agent.py``     the agent: one machine, who it is, who is driving
- ``ops.py``       one op for every action in the contract
- ``drive.py``     one driver at a time; holding a jog button
- ``events.py``    each new status, handed to every open event stream
- ``api.py``       the local API itself, and who may call it
- ``sender.py``    status reports to the GPRO site
- ``settings.py``  what an install remembers: its id, its name, the site, the key
- ``platform/``    everything that differs by operating system

See ``plans/machine-control/04-gpro-half.md``.
"""

# The agent's code version. A build of the agent package replaces this with a
# hash of what is in the package.
AGENT_VERSION = 'dev'

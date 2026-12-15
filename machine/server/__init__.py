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
- ``awake.py``     the laptop kept awake while a program runs
- ``updates.py``   whether the site has a newer agent
- ``diagnostics.py``  the recent log, for "Copy diagnostics"
- ``service.py``   the agent as something the laptop keeps running: set up, stop, start
- ``platform/``    everything that differs by operating system

See ``plans/machine-control/04-gpro-half.md``.
"""

from pathlib import Path


def _version() -> str:
    """The agent's code version: written into an installed package
    (``machine/package.py``) as a hash of what is in it. A checkout of the
    repository has none, and is ``dev``."""
    stamp = Path(__file__).with_name('VERSION')
    return stamp.read_text().strip() if stamp.is_file() else DEV_VERSION


DEV_VERSION = 'dev'
AGENT_VERSION = _version()

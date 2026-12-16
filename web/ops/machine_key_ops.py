"""What the machine key opens: the one place that says what the agent may do.

The machine agent on the shop laptop has no user and no session. It calls the
site with the **machine key** (``MACHINE_KEY``) instead, and the key opens
only the ops named here: telling the site what the machine is doing, and
recording a cut or where work zero was set. It reads nothing and changes nothing else.

Nobody else runs these: not a signed-in user, not AI. So what the site shows
about the machine can only have come from the agent.
"""

MACHINE_KEY_OPS = frozenset({
    'report_machine_status',
    'start_machine_run',
    'finish_machine_run',
    'record_work_zero',
})

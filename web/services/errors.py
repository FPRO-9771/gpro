"""Failures a service reports to its caller.

A service raises one of these when a request can't be carried out. The op
funnel (``run_op`` in ``web/ops/core.py``) turns each into the matching op
error, so handlers don't translate them one by one.
"""


class ServiceError(Exception):
    """Base for expected, user-facing service failures."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class NotFoundError(ServiceError):
    """A record the request refers to does not exist."""

    def __init__(self, label: str):
        super().__init__(f'{label} not found')


class InvalidError(ServiceError):
    """The request breaks a rule, e.g. an end mill on a drill job."""


class ConflictError(ServiceError):
    """The request is blocked by other data, e.g. a name already in use."""


class DeniedError(ServiceError):
    """The person may not do this, or has to sign in again."""

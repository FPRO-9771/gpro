"""The team's own time: which day it is in the shop, and stored (UTC) times shown there."""
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

ZONE = ZoneInfo('America/Detroit')   # the same as the FPRO website's


def today() -> date:
    return datetime.now(ZONE).date()


def start_of(day: date) -> datetime:
    """The first moment of a day in the shop, as times are stored: UTC, with no zone."""
    return datetime.combine(day, time(), ZONE).astimezone(UTC).replace(tzinfo=None)


def local(stored: datetime) -> datetime:
    """A stored time, as the clock in the shop had it."""
    return stored.replace(tzinfo=UTC).astimezone(ZONE)

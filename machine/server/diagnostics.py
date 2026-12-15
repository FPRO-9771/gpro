"""The agent's recent log, kept in memory for "Copy diagnostics".

A person at the laptop presses one button and pastes what they get to whoever
is helping. It never holds the machine key: nothing logs it.

Imports: the standard library only.
"""
from collections import deque
import logging
from typing import List

KEPT_LINES = 400
FORMAT = '%(asctime)s %(levelname)s %(message)s'


class RecentLog(logging.Handler):

    def __init__(self, kept: int = KEPT_LINES):
        super().__init__()
        self.setFormatter(logging.Formatter(FORMAT))
        self._lines: deque = deque(maxlen=kept)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._lines.append(self.format(record))
        except Exception:
            self.handleError(record)

    def lines(self) -> List[str]:
        return list(self._lines)

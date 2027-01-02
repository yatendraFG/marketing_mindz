"""What buffer.py and meta.py have in common. Only social.py and they use it."""

from datetime import datetime
from typing import NamedTuple

from app.models import Metric


class Problem(Exception):
    """Certainly nothing was done. The message is shown to the user."""

    def __init__(self, message: str, *, temporary: bool = False) -> None:
        super().__init__(message)
        self.temporary = temporary  # trying again soon may help


class Unclear(Exception):
    """Nobody knows whether it was done."""


class Channel(NamedTuple):
    """A real account that a person can choose."""

    id: str
    name: str
    kind: str
    problem: str | None  # why it cannot be used
    organization: str = ""  # only at Buffer


class State(NamedTuple):
    """What became of a post. Neither sent nor error: it is still on its way."""

    is_sent: bool
    url: str | None = None
    error: str | None = None
    needs_person: bool = False  # it can still go out


class Numbers(NamedTuple):
    values: dict[Metric, int]
    measured_at: datetime

"""
The bounds of one call: its sheets, its requests to the sources and its time.

``kartograf server`` runs the calls of others, so it gives each of them a
``CallBounds`` (``call_bounds``, a context of the current thread). The library asks
them where the work grows: ``check_sheets`` while a search collects the sheets of an
area or of a sheet code, before any request is made for them, and ``count_request``
before each request (``transport.http``, beside ``interrupt.check_stop``). Past a bound
both raise ``ValidationError``, which no unit of a request collects as its own failure:
the call ends there. A call of the user's own machine has no such bounds.

An answer read into memory is bounded in every call (``answer_bounds``).
"""

import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from kartograf.exceptions import ValidationError
from kartograf.messages import message

__all__ = [
    "CallBounds",
    "answer_bounds",
    "bounded",
    "call_bounds",
    "carried",
    "check_sheets",
    "count_request",
]

ANSWER_MAX_BYTES = 512 * 1024 * 1024
"""The largest answer read into memory, decoded [bytes] (files are streamed to disk)."""
ANSWER_SECONDS = 1800.0
"""The longest an answer read into memory may take to arrive [s]."""


@dataclass
class CallBounds:
    """What one call may use.

    Attributes
    ----------
    max_sheets : int
        Sheets one search may collect.
    max_requests : int
        Requests to the sources, retries among them.
    seconds : float
        How long after its start the call may still make a request [s].
    answer_max_bytes : int
        The largest answer read into memory, decoded [bytes].
    answer_seconds : float
        The longest such an answer may take to arrive [s].
    """

    max_sheets: int
    max_requests: int
    seconds: float
    answer_max_bytes: int = ANSWER_MAX_BYTES
    answer_seconds: float = ANSWER_SECONDS
    _requests: int = field(default=0, init=False)
    _until: float = field(init=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False)

    def __post_init__(self) -> None:
        """Start the time of the call."""
        self._until = time.monotonic() + self.seconds

    def count_request(self) -> None:
        """Count a request about to be made."""
        with self._lock:
            self._requests += 1
            over = self._requests > self.max_requests
        if over or time.monotonic() > self._until:
            raise ValidationError(
                message(
                    "server.too_many_requests",
                    limit=self.max_requests,
                    seconds=round(self.seconds),
                ),
                allowed=(str(self.max_requests),),
                hint=message("server.too_many_units_hint"),
                reason="too_many_requests",
            )


_current = threading.local()


def _bounds() -> CallBounds | None:
    return getattr(_current, "bounds", None)


def bounded() -> bool:
    """Say whether the current call is one ``kartograf server`` runs for others."""
    return _bounds() is not None


@contextmanager
def call_bounds(bounds: CallBounds | None) -> Iterator[None]:
    """Give the calls of the current thread ``bounds`` within the block."""
    before = _bounds()
    _current.bounds = bounds
    try:
        yield
    finally:
        _current.bounds = before


def carried[T, R](work: Callable[[T], R]) -> Callable[[T], R]:
    """Return ``work`` for the threads of a pool, with the bounds of this thread."""
    bounds = _bounds()

    def run(item: T) -> R:
        with call_bounds(bounds):
            return work(item)

    return run


def check_sheets(count: int) -> None:
    """Raise ``ValidationError`` when a search has more sheets than its call may use.

    Raises
    ------
    ValidationError
        ``reason`` ``too_many_units``, ``allowed`` the bound.
    """
    bounds = _bounds()
    if bounds is not None and count > bounds.max_sheets:
        raise ValidationError(
            message("server.too_many_sheets", limit=bounds.max_sheets),
            allowed=(str(bounds.max_sheets),),
            hint=message("server.too_many_units_hint"),
            reason="too_many_units",
        )


def count_request() -> None:
    """Count a request of the current call; nothing without ``call_bounds``.

    Raises
    ------
    ValidationError
        The call has made all its requests or used its time (``reason``
        ``too_many_requests``, ``allowed`` the bound).
    """
    bounds = _bounds()
    if bounds is not None:
        bounds.count_request()


def answer_bounds() -> tuple[int, float]:
    """Return the largest size [bytes] and the time [s] of an answer in memory."""
    bounds = _bounds()
    if bounds is None:
        return ANSWER_MAX_BYTES, ANSWER_SECONDS
    return bounds.answer_max_bytes, bounds.answer_seconds

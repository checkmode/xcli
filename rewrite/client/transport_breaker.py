"""Passive per-exit transport choice for short operations with a reply deadline."""
from collections import OrderedDict, deque
from math import ceil
from threading import Lock
from time import monotonic


class TransportBreaker:
    """Use one instance per identity, fixed exit and latency class.

    Call begin once per new operation. A ticket selects the primary path,
    None the same-exit secondary. Complete each ticket exactly once after
    validating a reply or observing a transport failure. The caller owns
    deadlines, authentication and cancellation. This object never retries.
    """

    def __init__(self, *, stall=0.45, cooldown=32.0, adaptive=False, late_window=0,
                 limit_jitter=False, clock=monotonic):
        if limit_jitter and not adaptive:
            raise ValueError("jitter limiting requires adaptive timing")
        self._limit_jitter = limit_jitter
        if not 0 < stall < cooldown < float("inf"):
            raise ValueError("expected a finite positive stall below cooldown")
        if not 0 <= late_window < cooldown:
            raise ValueError("late reply window must be shorter than cooldown")
        self._late_window = late_window
        self._late = None
        self._recent = deque(maxlen=32) if adaptive else None
        self._soft = stall
        self._stall = stall
        self._cooldown = cooldown
        self._clock = clock
        self._lock = Lock()
        self._pending = OrderedDict()
        self._last_ok = float("-inf")
        self._until = None
        self._probe = None

    @staticmethod
    def _jitter_bound(recent):
        # The upper quartile follows a sustained shift but tolerates
        # a cold dial and several isolated slow replies in a short history.
        return 1.1 * recent[ceil(len(recent)*0.75)-1]

    def _open(self, now, *, silence=False):
        # One delayed reply may be a slow origin. Never accept old feedback
        # after an explicit failure, multiple outstanding calls or a probe.
        self._late = None
        if silence and self._late_window and len(self._pending) == 1:
            self._late = next(iter(self._pending))
        self._pending.clear()
        self._probe = None
        self._until = now + self._cooldown

    def begin(self):
        with self._lock:
            now = self._clock()
            if self._until is not None:
                if self._probe is not None:
                    if now - self._pending[self._probe] >= self._stall:
                        self._open(now)
                    return None
                if now < self._until:
                    return None
            elif self._pending:
                oldest = next(iter(self._pending.values()))
                silence = now - max(oldest, self._last_ok)
                if silence >= self._stall:
                    self._open(now, silence=True)
                    return None
                if silence >= self._soft:
                    # Divert new work temporarily. A late good reply can
                    # restore the primary without waiting for cooldown.
                    return None
            ticket = object()
            self._pending[ticket] = now
            if self._until is not None:
                self._late = None
                self._probe = ticket
            return ticket

    def finish(self, ticket, *, success):
        with self._lock:
            if ticket is not None and ticket is self._late:
                self._late = None
                now = self._clock()
                if success and now < self._until - self._cooldown + self._late_window:
                    self._until = None
                    self._last_ok = now
                return
            started = self._pending.pop(ticket, None)
            if started is None:
                return  # Late completion from a previous generation or secondary.
            now = self._clock()
            if success:
                if self._recent is not None:
                    self._recent.append(now - started)
                    if len(self._recent) >= 8:
                        recent = sorted(self._recent)
                        estimate = recent[ceil(len(recent)*0.95)-1]
                        if self._limit_jitter:
                            estimate = min(estimate, self._jitter_bound(recent))
                        self._soft = min(self._stall, max(0.05, 1.5 * estimate))
                self._last_ok = now
                self._until = self._probe = None
            elif ticket is self._probe or started >= self._last_ok:
                self._open(now)

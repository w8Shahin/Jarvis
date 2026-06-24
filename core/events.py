"""
Thread-safe publish/subscribe event bus.

The :class:`EventBus` is the backbone of NEXUS's event-driven architecture.
Every subsystem publishes state changes as :class:`Event` objects onto the bus;
interested consumers subscribe to topics and react. This decouples producers
(GUI, monitors, brain, plugins) from consumers and is what lets us grow the
application module-by-module without rewriting glue code.

Design notes
------------
* **Thread-safe.** A monitor thread can publish while the GUI thread iterates
  subscribers. Internally we serialise access with a re-entrant lock.
* **Synchronous delivery.** Handlers run on the publisher's thread. This keeps
  ordering deterministic and avoids a hidden worker pool. Long-running work
  should be dispatched by the handler itself (e.g. to a ``QThreadPool``).
* **Strong references by default.** Subscribers stay alive as long as the bus
  does *unless* they wrap their bound method in :func:`weakref.WeakMethod`,
  which we encourage for Qt widgets via the convenience API.
* **Exception isolation.** One failing handler never breaks others or the
  publisher; errors are logged and swallowed from the caller's perspective.

Public API
----------
:class:`Event`, :class:`EventBus`
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
import weakref
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

from .exceptions import EventBusError

#: Type alias for a subscriber callable. Accepts a single ``Event`` argument.
Handler = Callable[["Event"], None]

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class Event:
    """An immutable message published on the bus.

    Parameters
    ----------
    topic:
        Dotted channel name, ideally one of :class:`core.constants.Topics`.
    payload:
        Arbitrary, ideally JSON-serialisable data associated with the event.
    source:
        Human-readable name of the publishing component (for debugging).
    timestamp:
        Epoch seconds; defaults to *now*.
    id:
        Unique identifier; auto-generated when omitted. Useful for tracing an
        event across handlers/logs.
    """

    topic: str
    payload: Any = None
    source: str = "system"
    timestamp: float = field(default_factory=time.time)
    id: str = field(default_factory=lambda: uuid.uuid4().hex)

    def __post_init__(self) -> None:
        if not isinstance(self.topic, str) or not self.topic:
            raise EventBusError("Event.topic must be a non-empty string")


class _Subscription:
    """Internal bookkeeping for one (topic, handler) registration."""

    __slots__ = ("handler", "weak", "once")

    def __init__(self, handler: Handler, weak: bool, once: bool) -> None:
        if weak:
            # Bound methods need WeakMethod; plain functions/methods use ref.
            try:
                ref: Any = weakref.WeakMethod(handler)  # type: ignore[arg-type]
            except TypeError:
                ref = weakref.ref(handler)
            self.handler: Handler | None = None
            self.weak: Any = ref
        else:
            self.handler = handler
            self.weak = None
        self.once = once

    def resolve(self) -> Handler | None:
        """Return the live handler, or ``None`` if a weak ref has died."""
        if self.weak is not None:
            return self.weak()  # type: ignore[operator]
        return self.handler


class EventBus:
    """A thread-safe in-process pub/sub broker.

    Example
    -------
    >>> bus = EventBus()
    >>> received = []
    >>> bus.subscribe("system.cpu", lambda e: received.append(e.payload))
    >>> bus.publish(Event(topic="system.cpu", payload=0.42))
    >>> received
    [0.42]
    """

    def __init__(self, *, logger: logging.Logger | None = None) -> None:
        self._logger = logger or _LOGGER
        self._subs: dict[str, list[_Subscription]] = defaultdict(list)
        self._lock = threading.RLock()
        # Tracks how many handlers have been registered, ever — handy for
        # diagnostics / health checks.
        self._total_registrations = 0

    # ------------------------------------------------------------------
    # Subscription management
    # ------------------------------------------------------------------

    def subscribe(
        self,
        topic: str,
        handler: Handler,
        *,
        weak: bool = False,
        once: bool = False,
    ) -> None:
        """Register *handler* to be called for every event on *topic*.

        Parameters
        ----------
        weak:
            If ``True``, store a :mod:`weakref` to *handler*. Use this for
            bound methods of long-lived objects (e.g. Qt widgets) so the bus
            does not keep them alive after they are destroyed.
        once:
            If ``True``, the handler is automatically removed after its first
            successful delivery.
        """
        if not callable(handler):
            raise EventBusError(f"handler for {topic!r} is not callable")
        sub = _Subscription(handler, weak=weak, once=once)
        with self._lock:
            self._subs[topic].append(sub)
            self._total_registrations += 1

    def unsubscribe(self, topic: str, handler: Handler) -> bool:
        """Remove the first subscription matching *handler*. Returns success."""
        with self._lock:
            subs = self._subs.get(topic)
            if not subs:
                return False
            for i, sub in enumerate(subs):
                live = sub.resolve()
                if live == handler or live is handler:
                    del subs[i]
                    return True
        return False

    def clear(self, topic: str | None = None) -> None:
        """Drop subscriptions for *topic*, or for *all* topics when ``None``."""
        with self._lock:
            if topic is None:
                self._subs.clear()
            else:
                self._subs.pop(topic, None)

    # ------------------------------------------------------------------
    # Publishing
    # ------------------------------------------------------------------

    def publish(self, event: Event) -> int:
        """Deliver *event* to every matching subscriber synchronously.

        Returns the number of handlers that were actually invoked. Handlers
        that raise are logged and skipped — they never propagate to the
        publisher and never block sibling handlers.
        """
        invoked = 0
        # Snapshot under lock so iteration is safe even if a handler mutates
        # the subscription list (e.g. a ``once`` handler removing itself).
        with self._lock:
            subs = list(self._subs.get(event.topic, ()))

        dead: list[_Subscription] = []
        for sub in subs:
            handler = sub.resolve()
            if handler is None:
                dead.append(sub)
                continue
            try:
                handler(event)
                invoked += 1
            except Exception:  # noqa: BLE001 - isolation is intentional
                self._logger.exception(
                    "EventBus handler raised on topic %s (event %s)",
                    event.topic,
                    event.id,
                )
            finally:
                if sub.once:
                    dead.append(sub)

        if dead:
            self._purge(event.topic, dead)
        return invoked

    # ------------------------------------------------------------------
    # Introspection
    # ------------------------------------------------------------------

    def topic_count(self) -> int:
        """Number of distinct topics that currently have subscribers."""
        with self._lock:
            return sum(1 for subs in self._subs.values() if subs)

    def subscriber_count(self, topic: str) -> int:
        """Live subscriber count for *topic* (excluding dead weak refs)."""
        with self._lock:
            return sum(1 for s in self._subs.get(topic, ()) if s.resolve() is not None)

    def topics(self) -> Iterable[str]:
        """Snapshot of topics that currently have at least one subscriber."""
        with self._lock:
            return [t for t, subs in self._subs.items() if subs]

    @property
    def total_registrations(self) -> int:
        """Cumulative count of ``subscribe`` calls (diagnostic)."""
        return self._total_registrations

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _purge(self, topic: str, dead: list[_Subscription]) -> None:
        with self._lock:
            subs = self._subs.get(topic)
            if not subs:
                return
            # Rebuild the list without the dead subscriptions. We compare by
            # identity because two subscriptions may wrap equal handlers.
            dead_ids = {id(d) for d in dead}
            self._subs[topic] = [s for s in subs if id(s) not in dead_ids]


__all__ = ["Event", "EventBus", "Handler"]

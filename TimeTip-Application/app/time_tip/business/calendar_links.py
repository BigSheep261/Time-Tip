"""Public calendar event contract and Time-Tip's cross-module routing."""
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
import logging

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class CalendarEvent:
    day: date
    title: str
    kind: str
    detail: str = ""
    tooltip: str = ""


class CalendarLinks:
    def __init__(self):
        self._sources: dict[str, Callable[[], Iterable[CalendarEvent]]] = {}
        self._receivers: dict[str, Callable[[tuple[CalendarEvent, ...]], None]] = {}

    def set_source(self, module_id, source):
        self._sources[module_id] = source
        self.refresh()

    def set_receiver(self, module_id, receive):
        self._receivers[module_id] = receive
        self.refresh()

    def remove(self, module_id):
        source = self._sources.pop(module_id, None)
        self._receivers.pop(module_id, None)
        if source is not None:
            self.refresh()

    def refresh(self):
        if not self._receivers:
            return
        events = []
        for module_id, source in tuple(self._sources.items()):
            try:
                events.extend(source())
            except Exception:
                LOG.exception("Calendar event source failed: %s", module_id)
        for module_id, receive in tuple(self._receivers.items()):
            try:
                receive(tuple(events))
            except Exception:
                LOG.exception("Calendar event receiver failed: %s", module_id)

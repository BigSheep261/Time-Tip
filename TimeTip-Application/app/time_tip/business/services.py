"""Application-level services used by Time-Tip's main window."""
from .calendar_links import CalendarLinks


class TimeTipServices:
    def __init__(self, store):
        self._store = store
        self.calendar_links = CalendarLinks()

    def check_database(self):
        self._store.check_connection()

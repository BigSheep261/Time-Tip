"""Reminder scheduling and the calendar's external event input."""
from datetime import datetime

from app.time_tip.business.calendar_links import CalendarEvent


def due_reminders(items, now):
    due = []
    for reminder in items:
        try:
            scheduled = datetime.fromisoformat(reminder["date"] + "T" + reminder.get("time", "09:00"))
        except (TypeError, ValueError):
            continue
        if reminder.get("mode", "notify") == "notify" and scheduled <= now and not reminder.get("notified"):
            due.append(reminder["text"])
            reminder["notified"] = now.isoformat()
    return due


def external_events(events):
    return tuple(event for event in events if isinstance(event, CalendarEvent)
                 and event.title.strip() and event.kind.strip())

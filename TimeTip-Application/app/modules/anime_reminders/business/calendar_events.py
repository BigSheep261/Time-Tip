"""Publish airing dates in the Time-Tip calendar event format."""
from app.time_tip.business.calendar_links import CalendarEvent

from .anime import episode_dates, episode_label


def airing_events(records):
    for record in records:
        try:
            dates = episode_dates(record)
        except ValueError:
            continue
        for day in dates:
            yield CalendarEvent(day, record["title"], "番剧", episode_label(record),
                                record.get("folder") or "未关联本地文件夹")

"""Local storage contract for 日历提醒."""
from app.time_tip.data.database import StorageSchema

SCHEMA = StorageSchema(
    settings=(),
    collections=('reminders',),
    assets=(),
)

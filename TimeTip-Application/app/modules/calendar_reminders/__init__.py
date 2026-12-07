"""Registration for 日历提醒."""
from app.time_tip.presentation.module_runtime import ModuleSpec

from .data import SCHEMA

MODULE = ModuleSpec(
    id="calendar_reminders",
    title="日历提醒",
    factory="app.modules.calendar_reminders.presentation.calendar_page:CalendarModule",
    order=200,
    storage=SCHEMA,
    retain_page=True,
)

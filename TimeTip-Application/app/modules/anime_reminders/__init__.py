"""Registration for 看番提醒."""
from app.time_tip.presentation.module_runtime import ModuleSpec

from .data import SCHEMA

MODULE = ModuleSpec(
    id="anime_reminders",
    title="看番提醒",
    factory="app.modules.anime_reminders.presentation.anime_page:AnimeModule",
    order=600,
    storage=SCHEMA,
    retain_page=True,
)

"""Registration for 番茄钟."""
from app.time_tip.presentation.module_runtime import ModuleSpec

from .data import SCHEMA

MODULE = ModuleSpec(
    id="pomodoro",
    title="番茄钟",
    factory="app.modules.pomodoro.presentation.pomodoro_page:PomodoroModule",
    order=300,
    storage=SCHEMA,
    retain_page=True,
)

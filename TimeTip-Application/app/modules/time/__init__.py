"""Registration for 时间."""
from app.time_tip.presentation.module_runtime import ModuleSpec

from .data import SCHEMA

MODULE = ModuleSpec(
    id="time",
    title="时间",
    factory="app.modules.time.presentation.time_page:TimeModule",
    order=100,
    storage=SCHEMA,
    retain_page=True,
)

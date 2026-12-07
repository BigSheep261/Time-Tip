"""Registration for 备忘录."""
from app.time_tip.presentation.module_runtime import ModuleSpec

from .data import SCHEMA

MODULE = ModuleSpec(
    id="memos",
    title="备忘录",
    factory="app.modules.memos.presentation.memos:MemoModule",
    order=400,
    storage=SCHEMA,
    retain_page=True,
)

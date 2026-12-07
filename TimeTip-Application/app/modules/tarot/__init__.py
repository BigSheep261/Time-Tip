"""Registration for 占卜."""
from app.time_tip.presentation.module_runtime import ModuleSpec

from .data import SCHEMA

MODULE = ModuleSpec(
    id="tarot",
    title="占卜",
    factory="app.modules.tarot.presentation.tarot:TarotModule",
    order=700,
    storage=SCHEMA,
    retain_page=True,
)

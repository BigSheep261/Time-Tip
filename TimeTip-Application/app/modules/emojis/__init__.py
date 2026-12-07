"""Registration for 表情包."""
from app.time_tip.presentation.module_runtime import ModuleSpec

from .data import SCHEMA

MODULE = ModuleSpec(
    id="emojis",
    title="表情包",
    factory="app.modules.emojis.presentation.emojis:EmojiModule",
    order=500,
    storage=SCHEMA,
    retain_page=True,
)

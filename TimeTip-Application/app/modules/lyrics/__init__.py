"""Registration for 歌词学习."""
from app.time_tip.presentation.module_runtime import ModuleSpec

from .data import SCHEMA

MODULE = ModuleSpec(
    id="lyrics",
    title="歌词学习",
    factory="app.modules.lyrics.presentation.lyrics:LyricsModule",
    order=800,
    storage=SCHEMA,
    retain_page=False,
)

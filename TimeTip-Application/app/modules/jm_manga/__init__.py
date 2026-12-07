"""Registration for JM漫画下载."""
from app.time_tip.presentation.module_runtime import ModuleSpec

from .data import SCHEMA

MODULE = ModuleSpec(
    id="jm_manga",
    title="JM漫画下载",
    factory="app.modules.jm_manga.presentation.jm_manga:JMModule",
    order=950,
    storage=SCHEMA,
    retain_page=True, visible=False, manageable=False,
)

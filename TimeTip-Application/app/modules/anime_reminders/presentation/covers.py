"""Load a user cover or the fallback image inside the anime plugin ZIP."""
from functools import cache
from importlib.resources import files

from PyQt6.QtGui import QPixmap


@cache
def _default_cover():
    try:
        return files("app.modules.anime_reminders").joinpath("assets", "anime-default-cover.png").read_bytes()
    except OSError:
        return b""


def load_cover(source=""):
    pixmap = QPixmap(str(source)) if source else QPixmap()
    if pixmap.isNull():
        pixmap.loadFromData(_default_cover(), "PNG")
    return pixmap

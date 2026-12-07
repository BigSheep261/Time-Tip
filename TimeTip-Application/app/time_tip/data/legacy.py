"""Read old TimeTip SQLite, INI and registry profiles for split migration."""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3

from .database import COLLECTIONS, KEY_FIELD, SETTINGS

REGISTRY_KEYS = {
    "work", "break", "salary", "widgets", "window_geometry", "date_format",
    "theme", "target", "target_notified", "memo", "update_auto_check", "module_states",
    "countdowns", "memos",
}
OLD_MODULE_IDS = {
    "calendar": "calendar_reminders", "focus": "pomodoro", "countdowns": "time",
    "anime": "anime_reminders", "jm": "jm_manga",
}


def upgrade(rows, *, from_settings=False):
    settings, collections = rows[SETTINGS], rows[COLLECTIONS]
    # Earlier SQLite versions wrote these JSON settings into the collection table.
    for key in ("salary", "widgets"):
        if key in collections:
            settings[key] = collections.pop(key)
    if from_settings:
        # INI and registry profiles used one key space for both kinds of data.
        for name in ("countdowns", "memos", "reminders", "anime", "anime_groups",
                     "emojis", "emoji_categories", "lyrics_songs", "lyrics_splits",
                     "jm_favorites", "jm_download_history"):
            if name in settings and name not in collections:
                collections[name] = settings.pop(name)

    target = settings.get("target")
    if target and "countdowns" not in collections:
        collections["countdowns"] = json.dumps([{
            "id": "legacy", "title": "我的倒计时", "mode": "standard", "target": target,
            "notified": settings.get("target_notified") == target,
        }], ensure_ascii=False)
    memo = settings.get("memo")
    if memo and "memos" not in collections:
        collections["memos"] = json.dumps(
            [{"id": "legacy", "title": "我的备忘录", "text": memo}], ensure_ascii=False
        )

    try:
        states = json.loads(settings.get("module_states", "{}"))
    except (ValueError, TypeError):
        states = {}
    if isinstance(states, dict):
        for old, new in OLD_MODULE_IDS.items():
            if old in states:
                states.setdefault(new, states.pop(old))
        if "module_states" in settings:
            settings["module_states"] = json.dumps(states, ensure_ascii=False)
    return rows


def legacy_rows(root: Path, profile: Path | None):
    old_database = root / "timetip.sqlite3"
    if old_database.is_file():
        connection = sqlite3.connect(old_database.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            tables = {row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )}
            return upgrade({
                table: dict(connection.execute(f"SELECT {field}, value FROM {table}"))
                if table in tables else {}
                for table, field in KEY_FIELD.items()
            })
        finally:
            connection.close()

    from PyQt6.QtCore import QSettings

    if profile is None:
        source = QSettings("TimeTip", "TimeTip")
        keys = REGISTRY_KEYS
    else:
        source = QSettings(str(profile), QSettings.Format.IniFormat)
        keys = source.allKeys()
    return upgrade({
        SETTINGS: {key: str(source.value(key)) for key in keys if source.contains(key)},
        COLLECTIONS: {},
    }, from_settings=True)

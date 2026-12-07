"""Normalize categories and image records when opening a local library."""
from pathlib import Path


DEFAULT_EMOJI_CATEGORY = {"id": "default", "name": "默认"}


def normalize_library(raw_categories, raw_emojis, root):
    categories = []
    if isinstance(raw_categories, list):
        for source in raw_categories:
            if not isinstance(source, dict):
                continue
            category_id = str(source.get("id", "")).strip()
            name = str(source.get("name", "")).strip()
            if category_id and name and not any(c["id"] == category_id for c in categories):
                categories.append({"id": category_id, "name": name[:40]})
    if not any(c["id"] == "default" for c in categories):
        categories.insert(0, DEFAULT_EMOJI_CATEGORY.copy())
    records = []
    if isinstance(raw_emojis, list):
        category_ids = {c["id"] for c in categories}
        for source in raw_emojis:
            if not isinstance(source, dict):
                continue
            record_id = str(source.get("id", "")).strip()
            relative = str(source.get("path", "")).replace("\\", "/")
            if not record_id or not relative or Path(relative).is_absolute() or ".." in Path(relative).parts:
                continue
            category_id = str(source.get("category_id", "default"))
            if category_id not in category_ids:
                category_id = "default"
            absolute = (root / relative).resolve()
            if not absolute.is_file() or not absolute.is_relative_to(root.resolve()):
                continue
            records.append({"id": record_id, "path": relative, "category_id": category_id})
    return categories, records

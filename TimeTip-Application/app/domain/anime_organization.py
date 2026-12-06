"""Grouping and ordering rules shared by the anime editor and list."""
from __future__ import annotations

from datetime import date
import re

UNGROUPED = "未分组"


def group_name(value) -> str:
    return str(value or "").strip() or UNGROUPED


def assigned_groups(item):
    """Read new multiple assignments together with legacy single-group records."""
    extra = item.get("groups", [])
    values = [item.get("group"), *(extra if isinstance(extra, (list, tuple)) else [])]
    names, seen = [], set()
    for value in values:
        if not isinstance(value, str):
            continue
        name = group_name(value)
        if name != UNGROUPED and name.casefold() not in seen:
            names.append(name)
            seen.add(name.casefold())
    return names or [UNGROUPED]


def assign_groups(item, names):
    """Replace assignments, keeping the primary field readable by old profiles."""
    normalized = assigned_groups({"groups": names})
    item["group"] = normalized[0]
    item["groups"] = normalized


def quarter_group(start_date):
    day = date.fromisoformat(start_date) if isinstance(start_date, str) else start_date
    return f"{day.year}年{'冬春夏秋'[(day.month - 1) // 3]}季"


def group_sort_key(name):
    match = re.fullmatch(r"(\d{4})年([冬春夏秋])季", name)
    if match:
        return (0, int(match[1]), "冬春夏秋".index(match[2]))
    return (1, name.casefold())


def anime_groups(items, saved=()):
    names = {name for item in items for name in assigned_groups(item)}
    names.update(group_name(name) for name in saved if isinstance(name, str))
    names.discard(UNGROUPED)
    return [UNGROUPED, *sorted(names, key=group_sort_key)]


def anime_activity_order(item: dict) -> int:
    """Give legacy entries the same rank so a stable sort preserves their order."""
    order = item.get("activity_order", 0)
    return order if type(order) is int and order > 0 else 0

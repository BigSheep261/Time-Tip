import uuid
from datetime import datetime

from ..business.countdowns import validate_cycle


def load_countdowns(store):
    data = store.read_json("countdowns", [])
    if not isinstance(data, list):
        return []
    items, seen = [], set()
    for source in data:
        if not isinstance(source, dict):
            continue
        item = source.copy()
        item_id = item.get("id")
        if not isinstance(item_id, str) or not item_id or item_id in seen:
            item_id = uuid.uuid4().hex
        item["id"] = item_id
        item["title"] = str(item.get("title", "未命名"))
        try:
            target = datetime.fromisoformat(item["target"])
            if target.tzinfo:
                target = target.astimezone().replace(tzinfo=None)
            item["target"] = target.isoformat()
            item.setdefault("mode", "standard")
            if item["mode"] == "cyclic":
                item.setdefault("cycle_start", "09:30")
                item.setdefault("cycle_end", "17:30")
                item.setdefault("frequency", "daily")
                validate_cycle(item)
                if not isinstance(item.get("notified_cycle", ""), str):
                    item["notified_cycle"] = ""
            elif item["mode"] != "standard":
                raise ValueError("Unknown countdown type")
        except (ValueError, TypeError, KeyError):
            continue
        seen.add(item_id)
        items.append(item)
    if items != data:
        store.write_json("countdowns", items)
    return items



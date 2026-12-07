import uuid


def load_memos(store):
    data = store.read_json("memos", [])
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
        item["text"] = str(item.get("text", ""))
        seen.add(item_id)
        items.append(item)
    if items != data:
        store.write_json("memos", items)
    return items



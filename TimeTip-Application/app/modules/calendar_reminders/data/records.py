"""Load and write the calendar module's own reminder records."""


def load_reminders(store):
    value = store.read_json("reminders", [])
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict) and "date" in item and "text" in item]

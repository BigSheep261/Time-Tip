"""Create memo edit records and their save timestamps."""
from datetime import datetime


def memo_timestamp():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def updated_record(record, title, text, html, edited_at):
    return {**record, "title": title, "text": text, "html": html,
            "saved_at": memo_timestamp(), "edited_at": edited_at}

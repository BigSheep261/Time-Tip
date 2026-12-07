"""Local storage contract for 备忘录."""
from app.time_tip.data.database import StorageSchema

SCHEMA = StorageSchema(
    settings=(),
    collections=('memos',),
    assets=(),
)

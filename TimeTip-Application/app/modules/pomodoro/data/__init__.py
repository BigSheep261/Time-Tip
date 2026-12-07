"""Local storage contract for 番茄钟."""
from app.time_tip.data.database import StorageSchema

SCHEMA = StorageSchema(
    settings=('work', 'break'),
    collections=(),
    assets=(),
)

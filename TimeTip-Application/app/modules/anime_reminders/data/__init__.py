"""Local storage contract for 看番提醒."""
from app.time_tip.data.database import StorageSchema

SCHEMA = StorageSchema(
    settings=(),
    collections=('anime', 'anime_groups'),
    assets=('covers',),
)

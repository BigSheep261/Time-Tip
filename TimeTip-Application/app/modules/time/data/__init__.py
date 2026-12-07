"""Local storage contract for 时间."""
from app.time_tip.data.database import StorageSchema

SCHEMA = StorageSchema(
    settings=('salary', 'date_format'),
    collections=('countdowns',),
    assets=(),
)

"""Local storage contract for 表情包."""
from app.time_tip.data.database import StorageSchema

SCHEMA = StorageSchema(
    settings=("cloud_sync",),
    collections=('emojis', 'emoji_categories'),
    assets=('emojis',),
)

"""Local storage contract for 歌词学习."""
from app.time_tip.data.database import StorageSchema

SONG_FORMAT_VERSION = 1
STORAGE_KEY = "lyrics_songs"
SPLITS_STORAGE_KEY = "lyrics_splits"

SCHEMA = StorageSchema(
    settings=(),
    collections=(STORAGE_KEY, SPLITS_STORAGE_KEY),
    assets=(),
)

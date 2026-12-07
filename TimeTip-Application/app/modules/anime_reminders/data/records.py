"""Persistence for the module's tracking records and local covers."""
from pathlib import Path
import shutil

from ..business.anime_records import normalize_anime_records


def load_anime(store):
    raw = store.read_json("anime", [])
    records = normalize_anime_records(raw)
    if records != raw:
        store.write_json("anime", records)
    return records


def save_cover(store, source, record_id):
    source = Path(source)
    if not source.is_file():
        return ""
    destination = store.asset_root("covers") / (record_id + source.suffix.lower())
    if source.resolve() != destination.resolve():
        # A temporary file leaves a previous cover intact if the copy fails.
        from tempfile import NamedTemporaryFile

        with NamedTemporaryFile(dir=destination.parent, delete=False) as stream:
            pending = Path(stream.name)
        try:
            shutil.copyfile(source, pending)
            pending.replace(destination)
        finally:
            pending.unlink(missing_ok=True)
    return str(destination)

"""Immutable, user-scoped image folders for the TimeTip ZIP interchange format."""
import io
import json
import logging
from pathlib import Path, PureWindowsPath
import re
import shutil
import tempfile
import uuid
import zipfile
import zlib

from PIL import Image

from .config import USER_ROOT


MIB = 1024 * 1024
MAX_ZIP = 256 * MIB
IMAGE_TYPES = ("PNG", "JPEG", "GIF", "WEBP", "BMP")
EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}


class InvalidPackage(ValueError):
    pass


class PackageTooLarge(InvalidPackage):
    pass


def snapshot_dir(user_id, snapshot):
    if type(user_id) is not int or user_id < 1 or not re.fullmatch(r"[a-f0-9]{32}", snapshot):
        raise ValueError("invalid snapshot location")
    return USER_ROOT / str(user_id) / "emojis" / snapshot


def discard(user_id, snapshot):
    # Only remove a generated revision directory, never a client-supplied path.
    try:
        shutil.rmtree(snapshot_dir(user_id, snapshot))
    except FileNotFoundError:
        pass
    except OSError:
        logging.exception("Failed to remove unused emoji snapshot %s", snapshot)


def _field(item, key, limit):
    value = item.get(key) if isinstance(item, dict) else None
    if (not isinstance(value, str) or not 0 < len(value) <= limit or value.strip() != value
            or any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in value)):
        raise InvalidPackage("invalid manifest field")
    return value


def _manifest(archive):
    entries = archive.infolist()
    if (len(entries) > 20001 or len(set(archive.namelist())) != len(entries)
            or sum(e.file_size for e in entries) > 512 * MIB
            or any(e.file_size > 64 * MIB or e.flag_bits & 1
                   or e.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) for e in entries)
            or archive.getinfo("manifest.json").file_size > 8 * MIB):
        raise InvalidPackage("invalid ZIP limits")
    raw = json.loads(archive.read("manifest.json").decode("utf-8"))
    if (not isinstance(raw, dict) or raw.get("format") != "timetip-emojis"
            or type(raw.get("version")) is not int or raw["version"] != 1
            or not isinstance(raw.get("categories"), list) or not isinstance(raw.get("emojis"), list)):
        raise InvalidPackage("invalid manifest")

    categories, records = [], []
    keys, ids, paths = set(), set(), set()
    for item in raw["categories"]:
        key = _field(item, "id", 128)
        if (not re.fullmatch(r"[a-zA-Z0-9_-]+", key) or PureWindowsPath(key).is_reserved()
                or key in keys):
            raise InvalidPackage("invalid category")
        keys.add(key)
        categories.append({"id": key, "name": _field(item, "name", 40)})
    if "default" not in keys:
        raise InvalidPackage("default category required")
    for item in raw["emojis"]:
        key = _field(item, "category_id", 128)
        record_id = _field(item, "id", 128)
        path = _field(item, "path", 512)
        if (key not in keys or record_id in ids or path in paths or ":" in path or "\\" in path
                or any(part in {"", ".", ".."} for part in path.split("/"))
                or Path(path).suffix.lower() not in EXTENSIONS):
            raise InvalidPackage("invalid emoji")
        paths.add(path)
        ids.add(record_id)
        records.append({"id": record_id, "category_id": key, "path": path})
    if set(archive.namelist()) != {"manifest.json", *("emojis/" + p for p in paths)}:
        raise InvalidPackage("ZIP entries differ from manifest")
    return {"format": "timetip-emojis", "version": 1, "categories": categories, "emojis": records}


def _image_path(folder, index, record):
    # Keep the original portable path in the manifest only.
    return folder / record["category_id"] / (str(index) + Path(record["path"]).suffix.lower())


def _validate_image(content):
    try:
        with Image.open(io.BytesIO(content), formats=IMAGE_TYPES) as image:
            if image.width * image.height > 32_000_000:
                raise InvalidPackage("image too large")
            image.verify()
        with Image.open(io.BytesIO(content), formats=IMAGE_TYPES) as image:
            image.load()
    except (OSError, Image.DecompressionBombError, SyntaxError, EOFError, OverflowError) as exc:
        raise InvalidPackage("invalid image") from exc


def stage_upload(user_id, stream):
    """Write a new private folder; callers publish it only after the version check."""
    if stream.seek(0, io.SEEK_END) > MAX_ZIP:
        raise PackageTooLarge("ZIP too large")
    stream.seek(0)
    snapshot = uuid.uuid4().hex
    folder = snapshot_dir(user_id, snapshot)
    folder.mkdir(parents=True)
    try:
        with zipfile.ZipFile(stream) as archive:
            manifest = _manifest(archive)
            for index, record in enumerate(manifest["emojis"]):
                content = archive.read("emojis/" + record["path"])
                _validate_image(content)
                target = _image_path(folder, index, record)
                target.parent.mkdir(exist_ok=True)
                target.write_bytes(content)
        (folder / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        return snapshot
    except (ValueError, KeyError, zipfile.BadZipFile, RuntimeError, EOFError, zlib.error) as exc:
        discard(user_id, snapshot)
        raise InvalidPackage("invalid emoji package") from exc
    except Exception:
        discard(user_id, snapshot)
        raise


def read_manifest(user_id, snapshot):
    path = snapshot_dir(user_id, snapshot) / "manifest.json"
    return json.loads(path.read_text(encoding="utf-8"))


def download_zip(user_id, snapshot, selected=None):
    folder = snapshot_dir(user_id, snapshot)
    manifest = read_manifest(user_id, snapshot)
    categories = [c for c in manifest["categories"] if selected is None or c["id"] in selected]
    keys = {c["id"] for c in categories}
    records = []
    output = tempfile.SpooledTemporaryFile(max_size=4 * MIB)
    try:
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            for index, record in enumerate(manifest["emojis"]):
                if record["category_id"] in keys:
                    records.append(record)
                    archive.write(_image_path(folder, index, record), "emojis/" + record["path"])
            payload = {**manifest, "categories": categories, "emojis": records}
            archive.writestr("manifest.json", json.dumps(payload, ensure_ascii=False).encode())
        output.seek(0)
        return output
    except Exception:
        output.close()
        raise

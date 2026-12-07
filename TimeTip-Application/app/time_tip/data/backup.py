"""Portable backups across independent databases; reads the legacy flat format."""
from contextlib import contextmanager
import json
import os
from pathlib import Path, PurePosixPath
import uuid
import zipfile

from .database import COLLECTIONS, MIGRATION_KEY, SCOPE_NAME, SETTINGS
from .legacy import upgrade

VERSION = 3
ASSET_MODULES = {"covers": ("anime_reminders", "anime", "cover"),
                 "emojis": ("emojis", "emojis", "path")}


def _relative(value):
    if not isinstance(value, str) or not value:
        return None
    relative = PurePosixPath(value.replace("\\", "/"))
    if not relative.parts or relative.is_absolute() or ".." in relative.parts:
        return None
    if any(":" in part for part in relative.parts):
        return None
    return relative


def _referenced_assets(records, root, *, legacy=False, exporting=False):
    for directory, (module, collection, field) in ASSET_MODULES.items():
        scope = records if legacy else records.get(module, {})
        values = scope.get(COLLECTIONS, {})
        if collection not in values:
            continue
        items = json.loads(values[collection])
        if not isinstance(items, list):
            continue
        base = (root / directory).resolve()
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get(field), str):
                continue
            value = item[field]
            if directory == "covers" and exporting:
                path = Path(value).resolve()
                if not path.is_file() or path.parent != base:
                    continue
                relative = PurePosixPath(path.name)
                item[field] = directory + "/" + relative.as_posix()
            elif directory == "covers":
                relative = _relative(value)
                if not relative or len(relative.parts) != 2 or relative.parts[0] != directory:
                    continue
                relative = PurePosixPath(relative.name)
                item[field] = str(base / relative.name)
            else:
                relative = _relative(value)
                if relative is None:
                    continue
            target = (base / Path(*relative.parts)).resolve()
            if target.is_relative_to(base) and target != base:
                yield directory + "/" + relative.as_posix(), target
        values[collection] = json.dumps(items, ensure_ascii=False)


def export(destination, root, snapshots):
    assets = dict(_referenced_assets(snapshots, root, exporting=True))
    for records in snapshots.values():
        records[COLLECTIONS] = {key: json.loads(value) for key, value in records[COLLECTIONS].items()}
    payload = json.dumps({"version": VERSION, "databases": snapshots}, ensure_ascii=False, indent=2)
    temporary = destination.with_name(f".{destination.name}.{uuid.uuid4().hex}.tmp")
    try:
        if destination.suffix.lower() == ".zip":
            with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("data.json", payload)
                for name, source in assets.items():
                    if source.is_file():
                        archive.write(source, name)
        else:
            temporary.write_text(payload, encoding="utf-8")
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


def _validated_rows(value):
    if not isinstance(value, dict):
        raise ValueError("数据文件格式不受支持。")
    settings, collections = value.get(SETTINGS), value.get(COLLECTIONS)
    if not isinstance(settings, dict) or not isinstance(collections, dict):
        raise ValueError("数据文件格式不受支持。")
    if any(isinstance(item, (dict, list)) for item in settings.values()):
        raise ValueError("设置项的格式不正确。")
    if any(not isinstance(item, list) for item in collections.values()):
        raise ValueError("数据集合的格式不正确。")
    return {
        SETTINGS: {key: str(item) for key, item in settings.items() if key != MIGRATION_KEY},
        COLLECTIONS: {key: json.dumps(item, ensure_ascii=False) for key, item in collections.items()},
    }


def _decode(payload):
    if not isinstance(payload, dict):
        raise ValueError("数据文件格式不受支持。")
    version = payload.get("version", 1)
    if type(version) is not int or not 1 <= version <= VERSION:
        raise ValueError("数据文件版本不受支持。")
    if version < VERSION:
        return True, upgrade(_validated_rows(payload))
    databases = payload.get("databases")
    if not isinstance(databases, dict) or any(not SCOPE_NAME.fullmatch(name) for name in databases):
        raise ValueError("备份的模块数据库名称不正确。")
    return False, {name: _validated_rows(rows) for name, rows in databases.items()}


def _write_asset(target, data):
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_bytes(data)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


@contextmanager
def read(source, root):
    if source.suffix.lower() != ".zip":
        legacy, records = _decode(json.loads(source.read_text(encoding="utf-8")))
        tuple(_referenced_assets(records, root, legacy=legacy))
        yield legacy, records, lambda: None
        return
    with zipfile.ZipFile(source) as archive:
        try:
            payload = json.loads(archive.read("data.json"))
        except KeyError as error:
            raise ValueError("导入包缺少 data.json。") from error
        legacy, records = _decode(payload)
        assets = dict(_referenced_assets(records, root, legacy=legacy))
        names = set(archive.namelist())

        def restore_assets():
            for name, target in assets.items():
                if name in names:
                    _write_asset(target, archive.read(name))

        yield legacy, records, restore_assets

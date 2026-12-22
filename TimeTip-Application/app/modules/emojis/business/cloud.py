"""Manual synchronization of one local library with the signed-in account."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import uuid
import zipfile
import zlib

from ..data.emoji_images import emoji_fingerprint
from ..data.emoji_transfer import export_emoji_package, read_emoji_package


@dataclass
class Package:
    categories: list
    records: list
    assets: dict
    fingerprints: dict
    version: int | None


def load_package(path, version=None):
    try:
        categories, records, assets = read_emoji_package(path, online=True)
    except (zipfile.BadZipFile, RuntimeError, EOFError, zlib.error) as exc:
        raise ValueError("云端表情包损坏或格式不支持。") from exc
    ids = {item["id"] for item in categories}
    if (not categories or (version is not None and "default" not in ids)
            or any(not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", key) or Path(key).is_reserved()
                   for key in ids)):
        raise ValueError("云端表情包分类无效。")
    fingerprints = {name: emoji_fingerprint(data) for name, data in assets.items()}
    if not all(fingerprints.values()):
        raise ValueError("云端包含无法读取的图片，已取消导入。")
    return Package(categories, records, assets, fingerprints, version)


def library_digest(categories, records, root):
    digest = hashlib.sha256(json.dumps([categories, records], sort_keys=True).encode())
    root = root.resolve()
    for record in records:
        path = (root / record["path"]).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError("本地图片缺失或路径无效，请检查后再上传。")
        with path.open("rb") as stream:
            digest.update(hashlib.file_digest(stream, "sha256").digest())
    return digest.hexdigest()


class EmojiCloud:
    def __init__(self, account, store, categories, records):
        self.store = store
        self.client = account.client
        self.owner = [self.client.address, account.user_id]
        self.root = store.asset_root("emojis").resolve()
        self.categories, self.records = categories, records
        saved = store.read_json("cloud_sync", {})
        self.state = saved if isinstance(saved, dict) and saved.get("owner") == self.owner else {}

    @property
    def version(self):
        version = self.state.get("version")
        return version if type(version) is int and version > 0 else 0

    def current_digest(self):
        return library_digest(self.categories, self.records, self.root)

    def upload(self, token):
        digest = self.current_digest()
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "emojis.zip"
            export_emoji_package(path, self.categories, self.records, self.root)
            # Local export tolerates missing files. Never publish an incomplete snapshot.
            package = load_package(path, self.version)
            if package.categories != self.categories or package.records != self.records:
                raise ValueError("导出内容与本地不一致，已取消上传。")
            version = self.client.upload(token, path, self.version)
        return {"owner": self.owner, "version": version, "digest": digest}

    def save_upload(self, state):
        self.store.write_json("cloud_sync", state)
        self.state = state

    def download(self, token, code=None):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "emojis.zip"
            if code is not None:
                self.client.receive_share(token, code, path)
                return load_package(path)
            # A dirty library must still be able to restore the same cloud version.
            version = None
            if self.version and self.state.get("digest"):
                try:
                    if self.current_digest() == self.state["digest"]:
                        version = self.version
                except (ValueError, OSError):
                    # A missing local file can be restored by a complete download.
                    pass
            remote = self.client.pull(token, path, version)
            return load_package(path, remote) if remote is not None else None

    def share(self, token, ids, seconds):
        if not self.version or self.current_digest() != self.state.get("digest"):
            raise ValueError("请先上传本地表情包，确保共享的是当前内容。")
        if not ids or not ids.issubset({c["id"] for c in self.categories}):
            raise ValueError("请选择有效的共享分类。")
        return self.client.create_share(token, self.version, ids, seconds)

    def _plan(self, package, replace):
        if replace:
            if package.version is None:
                raise ValueError("共享包只允许合并导入。")
            return package.categories, [], package.records
        categories, records = list(self.categories), list(self.records)
        by_name = {item["name"]: item["id"] for item in categories}
        targets = {}
        for item in package.categories:
            key, name = item["id"], item["name"]
            target = "default" if key == "default" else by_name.get(name)
            if not target:
                target = uuid.uuid4().hex
                categories.append({"id": target, "name": name})
                by_name[name] = target
            targets[key] = target
        seen = set()
        for record in records:
            if record["category_id"] in targets.values():
                source = (self.root / record["path"]).resolve()
                if not source.is_relative_to(self.root):
                    raise ValueError("本地图片路径无效。")
                seen.add((record["category_id"], emoji_fingerprint(source.read_bytes())))
        additions = []
        for record in package.records:
            category = targets[record["category_id"]]
            key = category, package.fingerprints[record["path"]]
            if key not in seen:
                additions.append({**record, "id": uuid.uuid4().hex, "category_id": category})
                seen.add(key)
        return categories, records, additions

    def prepare(self, package, replace=False):
        """Stage files under fresh local names. No remote path is used as a destination."""
        categories, records, additions = self._plan(package, replace)
        files = []
        try:
            for item in additions:
                relative = item["path"]
                path = self.root / (uuid.uuid4().hex + Path(relative).suffix.lower())
                with path.open("xb") as stream:
                    files.append(path)
                    stream.write(package.assets[relative])
                records.append({**item, "path": path.name})
            changes = {"emoji_categories": categories, "emojis": records}
            if package.version is not None:
                changes["cloud_sync"] = {
                    "owner": self.owner, "version": package.version,
                    "digest": library_digest(categories, records, self.root) if replace else None,
                }
            return changes, files
        except Exception:
            self._discard(files)
            raise

    def commit(self, changes, files):
        try:
            self.store.write_json_batch(changes)
        except Exception:
            self._discard(files)
            raise
        self.categories, self.records = changes["emoji_categories"], changes["emojis"]
        if "cloud_sync" in changes:
            self.state = changes["cloud_sync"]

    @staticmethod
    def _discard(files):
        for path in files:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass

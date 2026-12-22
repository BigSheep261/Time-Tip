"""Runtime storage and backup coordination for Time-Tip and its modules."""
from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import sys

from . import backup
from .database import (
    COLLECTIONS, MIGRATION_KEY, SCOPE_NAME, SETTINGS, Database, ModuleData, StorageSchema,
)
from .legacy import legacy_rows

HOST = "time_tip"
HOST_SCHEMA = StorageSchema(settings=("widgets", "window_geometry", "theme",
                                      "update_auto_check", "module_states", "cloud_address"))


class Store:
    def __init__(self, path: str | None = None, *, root: Path | None = None):
        profile = Path(path).resolve() if path else None
        configured = os.environ.get("TIMETIP_DATA_DIR")
        if root is not None:
            self.root = Path(root)
        elif profile is not None:
            self.root = profile.with_name(profile.name + ".data")
        elif configured:
            self.root = Path(configured)
        elif getattr(sys, "frozen", False):
            self.root = Path(sys.executable).resolve().parent / "data"
        else:
            self.root = Path.home() / "AppData/Local/TimeTip/data"
        self.database_dir = self.root / "database"
        self.database_dir.mkdir(parents=True, exist_ok=True)
        self.profile = profile
        self._legacy = None
        self._schemas = {}
        self._databases = {}
        self.register(HOST, HOST_SCHEMA)
        self._host = self.for_module(HOST)

    def register(self, name: str, schema: StorageSchema):
        if not SCOPE_NAME.fullmatch(name):
            raise ValueError("数据库模块名必须是小写 Python 包名。")
        if name in self._schemas and self._schemas[name] != schema:
            raise ValueError(f"模块数据定义冲突：{name}")
        self._schemas[name] = schema

    def _open(self, name):
        database = self._databases.get(name)
        if database is None:
            database = Database(self.database_dir / f"{name}.sqlite3")
            self._databases[name] = database
        return database

    def for_module(self, name):
        schema = self._schemas[name]
        database = self._open(name)
        if database.read(SETTINGS, MIGRATION_KEY) is None:
            if self._legacy is None:
                self._legacy = legacy_rows(self.root, self.profile)
            seed = self._select(name, self._legacy)
            with database.connection:
                database.write_rows(database.connection, seed, replace=False)
                database.write_rows(database.connection, {SETTINGS: {MIGRATION_KEY: "1"}})
        return ModuleData(database, schema, self.root)

    def _select(self, name, snapshot):
        schema = self._schemas[name]
        return {
            SETTINGS: {key: snapshot[SETTINGS][key] for key in schema.settings if key in snapshot[SETTINGS]},
            COLLECTIONS: {key: snapshot[COLLECTIONS][key] for key in schema.collections
                          if key in snapshot[COLLECTIONS]},
        }

    def get(self, key, default=""):
        return self._host.get(key, default)

    def set(self, key, value):
        self._host.set(key, value)

    def read_json(self, key, default):
        return self._host.read_json(key, default)

    def write_json(self, key, value):
        self._host.write_json(key, value)

    def check_connection(self):
        for database in self._databases.values():
            database.connection.execute("SELECT 1").fetchone()

    def export_data(self, path: str):
        for name in self._schemas:
            self.for_module(name)
        snapshots = {}
        for path_on_disk in sorted(self.database_dir.glob("*.sqlite3")):
            name = path_on_disk.stem
            if not SCOPE_NAME.fullmatch(name):
                continue
            snapshot = self._open(name).snapshot()
            snapshot[SETTINGS].pop(MIGRATION_KEY, None)
            snapshots[name] = snapshot
        backup.export(Path(path), self.root, snapshots)

    @contextmanager
    def _attached(self, names):
        """A rollback-journal transaction covers all databases in a restore."""
        host = self._open(HOST)
        connection = host.connection
        aliases = {HOST: "main"}
        try:
            for name in names:
                if name == HOST:
                    continue
                database = self._open(name)
                alias = f"module_{len(aliases)}"
                connection.execute(f"ATTACH DATABASE ? AS {alias}", (str(database.path),))
                aliases[name] = alias
            yield connection, aliases
        finally:
            for alias in reversed(tuple(aliases.values())[1:]):
                connection.execute(f"DETACH DATABASE {alias}")

    def import_data(self, path: str):
        with backup.read(Path(path), self.root) as (legacy, records, restore_assets):
            if legacy:
                records = {name: self._select(name, records) for name in self._schemas}
            else:
                records = {name: self._select(name, values) if name in self._schemas else values
                           for name, values in records.items()}
            records = {name: rows for name, rows in records.items()
                       if rows[SETTINGS] or rows[COLLECTIONS]}
            for name in records:
                if name in self._schemas:
                    self.for_module(name)
            with self._attached(records) as (connection, aliases), connection:
                for name, rows in records.items():
                    Database.write_rows(connection, rows, schema=aliases[name])
                restore_assets()

    def close(self):
        for database in self._databases.values():
            database.close()
        self._databases.clear()

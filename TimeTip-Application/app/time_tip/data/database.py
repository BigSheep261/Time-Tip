"""Shared SQLite connection and key-value format for one Time-Tip scope."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import sqlite3


@dataclass(frozen=True)
class StorageSchema:
    settings: tuple[str, ...] = ()
    collections: tuple[str, ...] = ()
    assets: tuple[str, ...] = ()


SCOPE_NAME = re.compile(r"[a-z][a-z0-9_]*")
SETTINGS = "settings"
COLLECTIONS = "collections"
KEY_FIELD = {SETTINGS: "key", COLLECTIONS: "name"}
MIGRATION_KEY = "_migration.split.v1"


class Database:
    def __init__(self, path: Path):
        self.path = path
        self.connection = sqlite3.connect(path, timeout=5)
        try:
            with self.connection:
                for table, field in KEY_FIELD.items():
                    self.connection.execute(
                        f"CREATE TABLE IF NOT EXISTS {table} "
                        f"({field} TEXT PRIMARY KEY, value TEXT NOT NULL)"
                    )
        except Exception:
            self.connection.close()
            raise

    def read(self, table: str, key: str):
        field = KEY_FIELD[table]
        row = self.connection.execute(
            f"SELECT value FROM {table} WHERE {field}=?", (key,)
        ).fetchone()
        return row[0] if row else None

    def snapshot(self):
        return {
            table: dict(self.connection.execute(
                f"SELECT {field}, value FROM {table}"
            ))
            for table, field in KEY_FIELD.items()
        }

    @staticmethod
    def write_rows(connection, rows, *, schema="main", replace=True):
        for table, values in rows.items():
            field = KEY_FIELD[table]
            conflict = f"ON CONFLICT({field}) DO UPDATE SET value=excluded.value" if replace else ""
            operation = "INSERT" if replace else "INSERT OR IGNORE"
            connection.executemany(
                f"{operation} INTO {schema}.{table} ({field}, value) VALUES (?, ?) {conflict}",
                values.items(),
            )

    def close(self):
        self.connection.close()


class ModuleData:
    """A module receives only its own keys, assets and SQLite connection."""
    def __init__(self, database: Database, schema: StorageSchema, root: Path):
        self._database = database
        self._schema = schema
        self._root = root

    def _table_for(self, key):
        if key in self._schema.settings:
            return SETTINGS
        if key in self._schema.collections:
            return COLLECTIONS
        raise KeyError(f"数据键未在当前模块中声明：{key}")

    def get(self, key, default=""):
        value = self._database.read(self._table_for(key), key)
        return default if value is None else value

    def set(self, key, value):
        table = self._table_for(key)
        with self._database.connection:
            self._database.write_rows(self._database.connection, {table: {key: str(value)}})

    def read_json(self, key, default):
        value = self.get(key, None)
        try:
            return json.loads(value) if value is not None else default
        except (TypeError, ValueError):
            return default

    def write_json(self, key, value):
        self.set(key, json.dumps(value, ensure_ascii=False))

    def write_json_batch(self, values):
        """Commit related collections and their synchronization state together."""
        rows = {}
        for key, value in values.items():
            rows.setdefault(self._table_for(key), {})[key] = json.dumps(value, ensure_ascii=False)
        with self._database.connection:
            self._database.write_rows(self._database.connection, rows)

    def asset_root(self, name: str) -> Path:
        if name not in self._schema.assets:
            raise KeyError(f"资源目录未在当前模块中声明：{name}")
        root = self._root / name
        root.mkdir(parents=True, exist_ok=True)
        return root

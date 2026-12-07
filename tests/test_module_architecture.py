"""Regression checks for module independence, migration and the update boundary."""
import hashlib
import io
import json
import os
from datetime import date, timedelta
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "TimeTip-Application"))

from PyQt6.QtWidgets import QApplication

from app.time_tip.business.registry import discover_modules
from app.time_tip.data.store import Store
from app.time_tip.http import update_client
from app.time_tip.presentation.window import TimeTipWindow

MODULES = {spec.id: spec for spec in discover_modules()}


class ArchitectureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def store(self, root=None):
        store = Store(root=root or self.root)
        self.addCleanup(store.close)
        return store

    def window(self, *names, store=None):
        store = store or self.store()
        window = TimeTipWindow(store, feature_specs=tuple(MODULES[name] for name in names))
        self.assertEqual(window.module_feedback.text(), "")

        def close():
            window.timer.stop()
            window.modules.shutdown()
            window.deleteLater()
            self.app.processEvents()

        self.addCleanup(close)
        return window

    def test_empty_host_has_only_dashboard_and_settings(self):
        window = self.window()
        self.assertEqual(tuple(window.modules.entries), ("dashboard", "settings"))
        self.assertEqual(window.tiles, {})
        self.assertTrue(window.day_label.isHidden())
        self.assertFalse(window.module_contributions_layout.count())
        self.assertEqual({p.name for p in self.root.joinpath("database").iterdir()}, {"time_tip.sqlite3"})

    def test_all_features_start_and_time_is_independent_of_pomodoro(self):
        window = self.window(*MODULES)
        self.assertTrue(all(entry.enabled for entry in window.modules.entries.values()))
        self.assertEqual({p.stem for p in (self.root / "database").glob("*.sqlite3")},
                         {"time_tip", *MODULES})
        self.assertIn("clock", window.tiles)
        self.assertIn("salary", window.tiles)
        self.assertIn("focus", window.tiles)
        self.assertTrue(window.modules.disable("time"))
        self.assertNotIn("clock", window.tiles)
        self.assertNotIn("salary", window.tiles)
        self.assertIn("focus", window.tiles)
        self.assertTrue(window.modules.enable("time"))
        self.assertIn("salary", window.tiles)
        self.assertTrue(window.modules.disable("pomodoro"))
        self.assertNotIn("focus", window.tiles)
        self.assertIn("clock", window.tiles)
        jm = window.modules.entries["jm_manga"]
        for _ in range(5):
            jm.instance.unlock_button.click()
        self.assertTrue(jm.visible)
        self.assertIs(window.pages.currentWidget(), jm.page)
        jm.instance.unlock_button.click()
        self.assertFalse(jm.visible)

    def test_calendar_and_anime_can_each_start_alone(self):
        for module in ("calendar_reminders", "anime_reminders"):
            with self.subTest(module=module):
                store = self.store(self.root / module)
                window = self.window(module, store=store)
                self.assertEqual(set(window.modules.entries), {"dashboard", "settings", module})
                self.assertTrue(window.modules.is_enabled(module))

    def test_time_tip_routes_airing_events_without_sharing_storage(self):
        window = self.window("calendar_reminders", "anime_reminders")
        calendar = window.modules.entries["calendar_reminders"].instance
        anime = window.modules.entries["anime_reminders"].instance
        today = calendar.calendar.selectedDate().toPyDate()
        anime.store.write_json("anime", [{
            "id": "show", "title": "Airing test", "category": "watching",
            "start_date": today.isoformat(), "end_date": (today + timedelta(days=21)).isoformat(),
            "air_days": [today.weekday()], "episode_count": 4, "progress": 0,
        }])
        anime.reload_data()
        self.assertEqual(calendar.external_events[0].title, "Airing test")
        self.assertIn("Airing test", calendar.reminder_list.item(0).text())
        self.assertEqual(calendar.store.read_json("reminders", []), [])
        with self.assertRaises(KeyError):
            calendar.store.read_json("anime", [])
        self.assertTrue(window.modules.disable("anime_reminders"))
        self.assertEqual(calendar.external_events, ())
        self.assertTrue(window.modules.enable("anime_reminders"))
        self.assertTrue(calendar.external_events)
        self.assertTrue(window.modules.unregister("anime_reminders"))
        self.assertEqual(calendar.external_events, ())
        self.assertTrue((self.root / "database/anime_reminders.sqlite3").is_file())

    def test_old_database_is_split_without_overwriting_new_changes(self):
        old = self.root / "timetip.sqlite3"
        with sqlite3.connect(old) as db:
            db.execute("CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            db.execute("CREATE TABLE collections(name TEXT PRIMARY KEY, value TEXT NOT NULL)")
            db.executemany("INSERT INTO settings VALUES (?, ?)", [
                ("theme", "dark"), ("work", "45"), ("date_format", "iso"),
                ("module_states", '{"countdowns": false, "focus": true}')
            ])
            db.executemany("INSERT INTO collections VALUES (?, ?)", [
                ("countdowns", '[{"id":"a","target":"2030-01-01T09:00:00"}]'),
                ("salary", '{"monthly":12000}'), ("widgets", '{"clock":{"visible":false}}'),
                ("memos", '[{"id":"m","title":"M","text":"legacy item"}]'),
                ("jm_download_history", '[{"title":"download"}]'),
            ])
        db.close()
        original = old.read_bytes()
        store = self.store()
        for name in MODULES:
            store.register(name, MODULES[name].storage)
        self.assertEqual(store.get("theme"), "dark")
        self.assertEqual(store.read_json("widgets", {})["clock"], {"visible": False})
        self.assertEqual(store.read_json("module_states", {}), {"time": False, "pomodoro": True})
        time_data = store.for_module("time")
        self.assertEqual(time_data.read_json("salary", {})["monthly"], 12000)
        self.assertEqual(time_data.read_json("countdowns", [])[0]["id"], "a")
        self.assertEqual(store.for_module("pomodoro").get("work"), "45")
        self.assertEqual(store.for_module("memos").read_json("memos", [])[0]["text"], "legacy item")
        self.assertEqual(store.for_module("jm_manga").read_json("jm_download_history", []),
                         [{"title": "download"}])
        time_data.write_json("countdowns", [])
        store.close()
        second = self.store()
        second.register("time", MODULES["time"].storage)
        self.assertEqual(second.for_module("time").read_json("countdowns", None), [])
        self.assertEqual(old.read_bytes(), original)

    def test_backup_round_trip_keeps_scopes_and_referenced_assets(self):
        store = self.store()
        for spec in MODULES.values():
            store.register(spec.id, spec.storage)
        memo_store = store.for_module("memos")
        memo_store.write_json("memos", [{"id": "m", "text": "exported"}])
        anime = store.for_module("anime_reminders")
        cover = anime.asset_root("covers") / "example.png"
        cover.write_bytes(b"cover")
        anime.write_json("anime", [{"id": "a", "cover": str(cover)}])
        output = self.root / "backup.zip"
        store.export_data(str(output))
        copy = self.store(self.root / "restored")
        for spec in MODULES.values():
            copy.register(spec.id, spec.storage)
        copy.import_data(str(output))
        restored = copy.for_module("anime_reminders").read_json("anime", [])
        self.assertEqual(Path(restored[0]["cover"]).read_bytes(), b"cover")
        self.assertEqual(copy.for_module("memos").read_json("memos", [])[0]["text"], "exported")

        legacy = self.root / "legacy.json"
        legacy.write_text(json.dumps({"version": 2, "settings": {"salary": '{"monthly":789}'},
                                      "collections": {"memos": []}}), encoding="utf-8")
        copy.import_data(str(legacy))
        self.assertEqual(copy.for_module("time").read_json("salary", {})["monthly"], 789)
        self.assertEqual(copy.for_module("memos").read_json("memos", None), [])


class UpdateTransportTests(unittest.TestCase):
    def test_update_uses_http_client_for_metadata_and_verified_package(self):
        with patch.object(update_client, "_open", return_value=io.BytesIO(b'{"latest":false}')) as transport:
            self.assertEqual(update_client.fetch_update("https://example.test/check?track=release"),
                             {"latest": False})
            url = transport.call_args.args[0]
            self.assertIn("?track=release&version=", url)
        body = b"installer fixture"
        with tempfile.TemporaryDirectory() as temp:
            response = io.BytesIO(body)
            response.headers = {"Content-Length": str(len(body))}
            metadata = {"filename": "TimeTip-Update.exe", "sha256": hashlib.sha256(body).hexdigest()}
            progress = []
            with patch.object(update_client, "_open", return_value=response), \
                    patch.object(update_client.tempfile, "gettempdir", return_value=temp):
                downloaded = update_client.download_package(
                    "https://example.test/installer", metadata, lambda *status: progress.append(status))
            self.assertEqual(downloaded.read_bytes(), body)
            self.assertEqual(progress, [(len(body), len(body))])
            self.assertFalse(list(downloaded.parent.glob("*.part")))
        with self.assertRaises(ValueError):
            update_client.resolve_download_url("https://example.test", "file:///example")


if __name__ == "__main__":
    unittest.main()

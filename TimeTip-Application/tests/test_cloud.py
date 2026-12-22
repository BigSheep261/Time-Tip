"""Client-only contract and Qt integration tests, using no external service."""
from io import BytesIO
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import QApplication, QDialog, QMessageBox

from app.modules.emojis import MODULE
from app.modules.emojis.business.cloud import EmojiCloud, load_package
from app.modules.emojis.presentation.cloud_dialog import CloudDialog
from app.modules.emojis.presentation.emoji_dialog import EmojiCategorySelectionDialog
from app.time_tip.business.account import Account
from app.time_tip.data.store import Store
from app.time_tip.http.cloud_client import CloudClient, CloudError, service_url
from app.time_tip.presentation.account import AccountDialog
from app.time_tip.presentation.window import TimeTipWindow


BASE = "https://test.invalid"
TOKEN = "test-session-token"


def reply(data, **headers):
    content = data if isinstance(data, bytes) else json.dumps(data).encode()
    stream = BytesIO(content)
    stream.headers = {"Content-Length": str(len(content)), **headers}
    return stream


def failure(status):
    return HTTPError(BASE, status, "error", {}, BytesIO())


def setUpModule():
    global app
    app = QApplication.instance() or QApplication([])


class CloudTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Store(root=self.root)
        self.addCleanup(self.store.close)
        self.store.register("emojis", MODULE.storage)
        self.data = self.store.for_module("emojis")
        self.assets = self.data.asset_root("emojis")
        self.service = CloudClient(BASE)
        self.transport = self.enterContext(patch.object(self.service._opener, "open"))
        self.account = Account(self.store)
        self.account.sign_in(self.service, "test", (42, TOKEN, 3600))
        self.categories = [{"id": "default", "name": "默认"}, {"id": "cats", "name": "猫"}]
        self.records = [{"id": "first", "category_id": "cats", "path": "cat.png"}]
        img = QImage(4, 4, QImage.Format.Format_RGBA8888)
        img.fill(0xff553377)
        self.assertTrue(img.save(str(self.assets / "cat.png")))
        self.data.write_json_batch({"emoji_categories": self.categories, "emojis": self.records})
        self.cloud = EmojiCloud(self.account, self.data, self.categories, self.records)

    def uploaded(self):
        def send(req, timeout):
            body = b"".join(req.data)
            self.assertEqual(len(body), int(req.get_header("Content-length")))
            self.assertEqual(req.get_method(), "PUT")
            self.assertEqual(req.full_url, BASE + "/api/client/emojis/sync")
            self.assertEqual(req.get_header("X-auth-token"), TOKEN)
            self.assertIn(b'name="baseVersion"\r\n\r\n0\r\n', body)
            self.assertIn(b'name="file"; filename="emojis.zip"', body)
            self.archive = body.split(b"application/zip\r\n\r\n", 1)[1].rsplit(b"\r\n--", 1)[0]
            with zipfile.ZipFile(BytesIO(self.archive)) as package:
                manifest = json.loads(package.read("manifest.json"))
                self.assertEqual(manifest["categories"], self.categories)
                self.assertEqual(manifest["emojis"], self.records)
            return reply({"version": 1})
        self.transport.side_effect = send
        self.cloud.save_upload(self.cloud.upload(TOKEN))
        self.transport.side_effect = None

    def test_auth_session_and_backup(self):
        self.account.logout()
        self.transport.side_effect = [reply({"userId": 42, "token": TOKEN, "expiresIn": 3600})
                                      for _ in range(2)]
        for action in ["register", "login"]:
            with patch("app.time_tip.presentation.account.CloudClient", return_value=self.service):
                dialog = AccountDialog(self.account, None)
                dialog.address.setText(BASE)
                dialog.username.setText("tester")
                dialog.password.setText("example-password")
                dialog.submit(action)
                self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
                self.assertEqual(dialog.password.text(), "")
            req = self.transport.call_args.args[0]
            self.assertEqual(req.full_url, BASE + "/api/client/auth")
            self.assertEqual(req.get_method(), "POST")
            self.assertNotIn("X-auth-token", req.headers)
            self.assertEqual(json.loads(req.data), {"action": action, "username": "tester",
                                                    "password": "example-password"})
            self.assertEqual(self.account.token(), TOKEN)
            self.account.logout()
        backup = self.root / "data.json"
        self.store.export_data(str(backup))
        saved = backup.read_text(encoding="utf-8")
        self.assertIn(BASE, saved)
        self.assertNotIn(TOKEN, saved)
        self.assertNotIn("example-password", saved)
        self.assertIsNone(Account(self.store).client)

    def test_https_expiry_and_bad_responses(self):
        for url in ["http://test.invalid", "https://name@host", "https://host/sync",
                    "https://host#anchor", "https://host:80000", "https://host\\path"]:
            with self.assertRaises(CloudError):
                service_url(url)
        self.account._deadline = 0
        with self.assertRaises(CloudError):
            self.account.token()
        self.assertIsNone(self.account.client)
        self.transport.side_effect = [failure(409), failure(401), reply(b"broken"), reply({})]
        for action in ["register", "login", "register", "login"]:
            with self.assertRaises(CloudError):
                self.service.authenticate(action, "user", "password")

    def test_sync_cache_conflict_and_restore(self):
        self.uploaded()
        self.transport.side_effect = [failure(304), failure(409), reply(self.archive, ETag='"2"')]
        self.assertIsNone(self.cloud.download(TOKEN))
        req = self.transport.call_args.args[0]
        self.assertEqual(req.get_header("If-none-match"), '"1"')
        self.categories.reverse()
        with self.assertRaises(CloudError) as caught:
            self.cloud.upload(TOKEN)
        self.assertEqual(caught.exception.status, 409)
        self.assertEqual(self.cloud.version, 1)
        package = self.cloud.download(TOKEN)
        self.assertNotIn("If-none-match", self.transport.call_args.args[0].headers)
        self.cloud.commit(*self.cloud.prepare(package, replace=True))
        self.assertEqual(self.cloud.version, 2)
        self.assertEqual(self.cloud.categories[0]["id"], "default")
        self.assertEqual(self.cloud.records[0]["id"], "first")
        self.assertEqual(self.cloud.current_digest(), self.cloud.state["digest"])
        self.account.sign_in(self.service, "other", (43, TOKEN, 3600))
        other = EmojiCloud(self.account, self.data, self.categories, self.records)
        self.assertEqual(other.version, 0)

    def test_share_preview_duplicate_merge_and_revoke(self):
        self.uploaded()
        self.transport.side_effect = [reply({"code": "a/b?", "expiresIn": 3600}),
                                      reply(self.archive), reply({"ok": True}), failure(404)]
        code, seconds = self.cloud.share(TOKEN, {"cats"}, 3600)
        req = self.transport.call_args.args[0]
        self.assertEqual(req.full_url, BASE + "/api/client/emojis/shares")
        self.assertEqual(json.loads(req.data), {"version": 1, "categoryIds": ["cats"], "expiresIn": seconds})
        package = self.cloud.download(TOKEN, code)
        with self.assertRaises(ValueError):
            self.cloud.prepare(package, replace=True)
        self.cloud.commit(*self.cloud.prepare(package))
        self.assertEqual(self.cloud.records, self.records)
        self.service.revoke_share(TOKEN, code)
        for method, call in zip(["GET", "DELETE"], self.transport.call_args_list[-2:]):
            req = call.args[0]
            self.assertEqual(req.get_method(), method)
            self.assertEqual(req.full_url, BASE + "/api/client/emojis/shares/a%2Fb%3F")
            self.assertEqual(req.get_header("X-auth-token"), TOKEN)
        with self.assertRaisesRegex(CloudError, "过期"):
            self.cloud.download(TOKEN, code)
        self.cloud.categories[1]["name"] = "本地已修改"
        with self.assertRaisesRegex(ValueError, "请先上传"):
            self.cloud.share(TOKEN, {"cats"}, 3600)

    def test_database_failure_keeps_files_and_version(self):
        self.uploaded()
        self.transport.return_value = reply(self.archive, ETag='"2"')
        package = self.cloud.download(TOKEN)
        changes, files = self.cloud.prepare(package, replace=True)
        self.assertTrue(files[0].exists())
        with patch.object(self.data, "write_json_batch", side_effect=sqlite3.OperationalError):
            with self.assertRaises(sqlite3.OperationalError):
                self.cloud.commit(changes, files)
        self.assertFalse(files[0].exists())
        self.assertTrue((self.assets / "cat.png").exists())
        self.assertEqual(self.data.read_json("emojis", []), self.records)
        self.assertEqual(self.data.read_json("cloud_sync", {})["version"], 1)

    def test_bad_package_does_not_touch_local_library(self):
        path = self.root / "bad.zip"
        for category, relative in [("../bad", "cat.png"), ("cats", "../bad.png"), ("cats", "bad.png")]:
            with zipfile.ZipFile(path, "w") as package:
                package.writestr("manifest.json", json.dumps({
                    "format": "timetip-emojis", "version": 1, "categories": [{"id": category, "name": "cat"}],
                    "emojis": [{"id": "id", "category_id": category, "path": relative}]}))
                package.writestr("emojis/" + relative, b"not an image")
            with self.assertRaises(ValueError):
                load_package(path)
        self.assertEqual(list(self.assets.iterdir()), [self.assets / "cat.png"])

    def desktop_dialog(self):
        win = TimeTipWindow(self.store, feature_specs=[MODULE])
        self.addCleanup(win.modules.shutdown)
        self.addCleanup(win.hide)
        self.assertTrue(win.modules.navigate("emojis"))
        page = win.modules.entries["emojis"].instance
        account = win.services.account
        account.sign_in(self.service, "test", (42, TOKEN, 3600))
        self.assertEqual(win.account_card.button.text(), "退出登录")
        return CloudDialog(page, account)

    def test_pull_cancel_and_replace_in_desktop(self):
        self.uploaded()
        self.data.write_json("emoji_categories", list(reversed(self.categories)))
        dialog = self.desktop_dialog()
        self.transport.side_effect = [reply(self.archive, ETag='"2"'), reply(self.archive, ETag='"2"')]

        def select_button(text):
            def click(box):
                next(button for button in box.buttons() if button.text() == text).click()
            return click

        with patch.object(QMessageBox, "exec", select_button("取消")):
            dialog.execute(dialog.pull)
        self.assertEqual(dialog.cloud.version, 1)
        self.assertEqual(dialog.page.emoji_categories[0]["id"], "cats")
        original = (self.assets / "cat.png").read_bytes()
        with patch.object(QMessageBox, "exec", select_button("替换本地")):
            dialog.execute(dialog.pull)
        self.assertEqual(dialog.cloud.version, 2)
        self.assertEqual(dialog.page.emoji_categories, self.categories)
        self.assertEqual((self.assets / dialog.page.emojis[0]["path"]).read_bytes(), original)
        self.assertFalse((self.assets / "cat.png").exists())

    def test_receive_selected_category_into_empty_library(self):
        self.uploaded()
        self.data.write_json_batch({"emojis": [], "emoji_categories": self.categories[:1]})
        dialog = self.desktop_dialog()
        self.transport.side_effect = [reply(self.archive), reply(self.archive)]
        dialog.code.setText("test-code")

        def select_cats(selector):
            selector.category_list.item(0).setCheckState(Qt.CheckState.Unchecked)
            return QDialog.DialogCode.Accepted

        with patch.object(EmojiCategorySelectionDialog, "exec", select_cats):
            dialog.execute(dialog.receive)
            dialog.execute(dialog.receive)
        self.assertEqual(len(dialog.page.emojis), 1)
        self.assertEqual(dialog.page.emoji_categories[1]["name"], "猫")
        self.assertEqual(dialog.page.emoji_categories[1]["id"], dialog.page.emojis[0]["category_id"])
        self.assertIn("跳过 1 张", dialog.feedback.text())
        self.assertEqual(dialog.cloud.version, 1)

    def test_desktop_controls_with_mock_service(self):
        dialog = self.desktop_dialog()
        account, page = dialog.account, dialog.page
        self.transport.side_effect = [reply({"version": 1}), failure(304),
                                      reply({"code": "demo", "expiresIn": 86400}),
                                      reply({"ok": True}), failure(401)]
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Yes):
            dialog.execute(dialog.upload)
            self.assertEqual(dialog.cloud.version, 1)
            dialog.execute(dialog.pull)
            self.assertIn("版本一致", dialog.feedback.text())
            def choose(selector):
                self.assertFalse(selector.selected_category_ids())
                selector._toggle_all(True)
                return QDialog.DialogCode.Accepted
            with patch.object(EmojiCategorySelectionDialog, "exec", choose):
                dialog.execute(dialog.share)
            self.assertEqual(dialog.code.text(), "demo")
            dialog.execute(dialog.revoke)
            self.assertEqual(dialog.code.text(), "")
            dialog.execute(dialog.pull)
        self.assertIsNone(account.client)
        self.assertIn("登录已失效", page.emoji_feedback.text())


if __name__ == "__main__":
    unittest.main()

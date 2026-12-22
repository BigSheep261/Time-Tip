"""Exercise desktop routes against a disposable SQLite database and real image files."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZIP_DEFLATED

from PIL import Image

from service_core import auth, db, emoji_storage
from service_core.app import app


AUTH = "/api/client/auth"
SYNC = "/api/client/emojis/sync"
SHARES = "/api/client/emojis/shares"


def image_bytes(color):
    stream = BytesIO()
    Image.new("RGB", (8, 8), color).save(stream, "PNG")
    return stream.getvalue()


def package(color="blue", path="cats/cat.png", category="cats", broken=False):
    data = BytesIO()
    manifest = {
        "format": "timetip-emojis", "version": 1,
        "categories": [{"id": category, "name": "猫咪"}, {"id": "default", "name": "默认"}],
        "emojis": [
            {"id": "one", "category_id": category, "path": path},
            {"id": "two", "category_id": "default", "path": "other.png"},
        ],
    }
    with ZipFile(data, "w", ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        archive.writestr("emojis/" + path, b"broken" if broken else image_bytes(color))
        archive.writestr("emojis/other.png", image_bytes("green"))
    return data.getvalue()


def unzip(response):
    try:
        with ZipFile(BytesIO(response.data)) as archive:
            names = set(archive.namelist())
            manifest = json.loads(archive.read("manifest.json"))
            return manifest, {name: archive.read(name) for name in names if name != "manifest.json"}
    finally:
        response.close()


def put(client, headers, version, data):
    return client.put(SYNC, headers=headers, data={
        "baseVersion": str(version), "file": (BytesIO(data), "emojis.zip")
    })


class ClientApiTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.enterContext(patch.object(db, "DB_PATH", self.root / "service.sqlite3"))
        self.enterContext(patch.object(emoji_storage, "USER_ROOT", self.root / "users"))
        self.enterContext(patch.dict(app.config, TESTING=True))
        db.init_db()
        self.client = app.test_client()
        self.alice = self.register("小明")
        self.bob = self.register("小红")

    def register(self, username):
        response = self.client.post(AUTH, json={"action": "register", "username": username, "password": "示例密码"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["expiresIn"], 259200)
        return {"X-Auth-Token": response.json["token"]}

    def share(self):
        result = self.client.post(SHARES, headers=self.alice,
                                  json={"version": 1, "categoryIds": ["cats"], "expiresIn": 3600})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json["expiresIn"], 3600)
        return SHARES + "/" + result.json["code"]

    def test_login_sessions_and_admin_separation(self):
        creds = {"username": "小明", "password": "示例密码"}
        self.assertEqual(self.client.post(AUTH, json={**creds, "action": "register"}).status_code, 409)
        self.assertEqual(self.client.post(AUTH, json={**creds, "action": "signup"}).status_code, 400)
        wrong = dict(creds, action="login", password="incorrect")
        self.assertEqual(self.client.post(AUTH, json=wrong).status_code, 401)
        login = self.client.post(AUTH, json={**creds, "action": "login"})
        self.assertEqual(login.json["userId"], 1)
        self.assertNotEqual(login.json["token"], self.alice["X-Auth-Token"])
        with db.connection() as conn:
            user = conn.execute("SELECT username,password_hash FROM users WHERE id=1").fetchone()
            self.assertEqual(user["username"], "小明")
            self.assertNotIn(creds["password"], user["password_hash"])
            for row in conn.execute("SELECT token_hash FROM user_sessions"):
                self.assertNotEqual(row["token_hash"], login.json["token"])
            conn.execute("UPDATE user_sessions SET expires_at=0 WHERE user_id=1")
        self.assertEqual(self.client.get(SYNC, headers=self.alice).status_code, 401)
        self.assertEqual(self.client.get(SYNC, headers={"X-Auth-Token": auth.issue_token()}).status_code, 401)
        self.assertEqual(self.client.get("/api/admin/packages", headers=self.bob).status_code, 401)
        for method, path in [("GET", SYNC), ("PUT", SYNC), ("POST", SHARES),
                             ("GET", SHARES + "/code"), ("DELETE", SHARES + "/code")]:
            self.assertEqual(self.client.open(path, method=method).status_code, 401)

    def test_isolation_roundtrip_and_cache(self):
        self.assertEqual(self.client.get(SYNC, headers=self.alice).status_code, 404)
        self.assertEqual(put(self.client, self.alice, 0, package()).json, {"version": 1})
        self.assertEqual(self.client.get(SYNC, headers=self.bob).status_code, 404)
        self.assertEqual(put(self.client, self.bob, 0, package("red")).json, {"version": 1})
        db.init_db()
        for owner, headers, color in [(1, self.alice, "blue"), (2, self.bob, "red")]:
            folder = self.root / "users" / str(owner) / "emojis"
            self.assertEqual(next(folder.glob("*/cats/*.png")).read_bytes(), image_bytes(color))
            response = self.client.get(SYNC, headers=headers)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["ETag"], '"1"')
            self.assertEqual(response.mimetype, "application/zip")
            manifest, files = unzip(response)
            self.assertEqual([item["id"] for item in manifest["categories"]], ["cats", "default"])
            self.assertEqual([item["id"] for item in manifest["emojis"]], ["one", "two"])
            self.assertEqual(files["emojis/cats/cat.png"], image_bytes(color))
        unchanged = self.client.get(SYNC, headers={**self.alice, "If-None-Match": '"1"'})
        self.assertEqual((unchanged.status_code, unchanged.data), (304, b""))
        conflict = put(self.client, self.alice, 0, package("purple"))
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json["currentVersion"], 1)

    def test_snapshot_filter_revocation_and_expiry(self):
        put(self.client, self.alice, 0, package())
        url, other = self.share(), self.share()
        self.assertNotEqual(url, other)
        self.assertEqual(put(self.client, self.alice, 1, package("red")).json["version"], 2)
        self.assertEqual(self.client.delete(url, headers=self.bob).status_code, 403)
        manifest, files = unzip(self.client.get(url, headers=self.bob))
        self.assertEqual([c["id"] for c in manifest["categories"]], ["cats"])
        self.assertEqual([r["id"] for r in manifest["emojis"]], ["one"])
        self.assertEqual(files, {"emojis/cats/cat.png": image_bytes("blue")})
        self.assertEqual(self.client.get(SYNC, headers=self.bob).status_code, 404)
        self.assertTrue(self.client.delete(url, headers=self.alice).json["ok"])
        self.assertEqual(self.client.get(url, headers=self.bob).status_code, 404)
        self.assertEqual(self.client.delete(url, headers=self.alice).status_code, 404)
        unzip(self.client.get(other, headers=self.bob))
        with db.connection() as conn:
            conn.execute("UPDATE emoji_shares SET expires_at=0")
        self.assertEqual(self.client.get(other, headers=self.bob).status_code, 404)
        self.assertEqual(len(list((self.root / "users/1/emojis").iterdir())), 1)
        _, files = unzip(self.client.get(SYNC, headers=self.alice))
        self.assertEqual(files["emojis/cats/cat.png"], image_bytes("red"))

    def test_bad_inputs_preserve_previous_version(self):
        put(self.client, self.alice, 0, package())
        for bad in [b"not zip", package(broken=True), package(path="../outside.png"),
                    package(category="../outside"), package(category="default")]:
            self.assertEqual(put(self.client, self.alice, 1, bad).status_code, 400)
        self.assertEqual(len(list((self.root / "users/1/emojis").iterdir())), 1)
        self.assertFalse((self.root / "outside.png").exists())
        params = {"version": 1, "categoryIds": ["cats"], "expiresIn": 60}
        for diff in [{"categoryIds": []}, {"categoryIds": ["missing"]}, {"expiresIn": False},
                     {"expiresIn": 0}, {"expiresIn": -1}, {"version": "1"}]:
            response = self.client.post(SHARES, headers=self.alice, json={**params, **diff})
            self.assertEqual(response.status_code, 400)
        result = self.client.post(SHARES, headers=self.alice, json={**params, "version": 2})
        self.assertEqual(result.status_code, 409)
        self.assertEqual(result.json["currentVersion"], 1)

    def test_concurrent_upload_and_rollback(self):
        gate = Barrier(2)
        original = emoji_storage.stage_upload

        def stage(*args):
            result = original(*args)
            gate.wait(timeout=5)
            return result

        def race(color):
            return put(app.test_client(), self.alice, 0, package(color)).status_code

        with patch.object(emoji_storage, "stage_upload", stage), ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(race, ("red", "blue"))), [200, 409])
        with db.connection() as conn:
            conn.execute("CREATE TRIGGER fail BEFORE UPDATE ON emoji_libraries "
                         "BEGIN SELECT RAISE(ABORT, 'rollback test'); END")
        with patch.object(app.logger, "exception"):
            self.assertEqual(put(self.client, self.alice, 1, package("yellow")).status_code, 503)
        self.assertEqual(len(list((self.root / "users/1/emojis").iterdir())), 1)
        response = self.client.get(SYNC, headers=self.alice)
        self.assertEqual(response.headers["ETag"], '"1"')
        unzip(response)

    def test_existing_update_tables_preserved(self):
        with db.connection() as conn:
            conn.execute("INSERT INTO packages(version,filename,source,path,created_at) "
                         "VALUES('V1.2.3','test.exe','manual','unused',?)", (db.utc_now(),))
        db.init_db()
        result = self.client.get("/api/client/update/check?version=1.0.0")
        self.assertEqual(result.json["version"], "V1.2.3")
        self.assertTrue(self.client.get("/api/health").json["ok"])
        admin = {"X-Auth-Token": auth.issue_token()}
        self.assertEqual(len(self.client.get("/api/admin/packages", headers=admin).json["items"]), 1)


if __name__ == "__main__":
    unittest.main()

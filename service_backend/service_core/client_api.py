"""Desktop account, emoji synchronization and sharing endpoints."""
from functools import wraps
import hashlib
import json
import re
import secrets
import sqlite3
import time

from flask import Blueprint, current_app, g, jsonify, make_response, request, send_file
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.security import check_password_hash, generate_password_hash

from . import emoji_storage as storage
from .config import TOKEN_TTL_SECONDS
from .db import connection, utc_now


client_api = Blueprint("client_cloud", __name__, url_prefix="/api/client")


def _digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _error(message, status=400):
    return jsonify(error=message), status


def _conflict(current):
    return jsonify(error="version conflict", currentVersion=current), 409


@client_api.before_request
def limit_request():
    request.max_content_length = storage.MAX_ZIP + 65536 if request.method == "PUT" else 1024 * 1024
    request.max_form_parts = 2


@client_api.after_request
def private_response(response):
    response.headers["Cache-Control"] = "private, no-store"
    return response


@client_api.errorhandler(RequestEntityTooLarge)
def oversized(_exc):
    return _error("request too large", 413)


@client_api.errorhandler(OSError)
@client_api.errorhandler(sqlite3.Error)
def storage_failure(_exc):
    current_app.logger.exception("Client data storage failed")
    return _error("storage unavailable", 503)


def _body():
    try:
        data = request.get_json(silent=True)
    except RecursionError:
        return {}
    return data if isinstance(data, dict) else {}


@client_api.post("/auth")
def authenticate():
    data = _body()
    username = data.get("username")
    password = data.get("password")
    action = data.get("action")
    if (action not in ("register", "login") or not isinstance(username, str)
            or not 1 <= len(username.strip()) <= 128 or not username.isprintable()
            or not isinstance(password, str) or not 1 <= len(password) <= 1024):
        return _error("invalid credentials or action")
    username = username.strip()
    try:
        password.encode("utf-8")
    except UnicodeError:
        return _error("invalid password")

    with connection() as db:
        if action == "register":
            password_hash = generate_password_hash(password, method="scrypt")
            try:
                user_id = db.execute(
                    "INSERT INTO users(username,password_hash,created_at) VALUES(?,?,?)",
                    (username, password_hash, utc_now()),
                ).lastrowid
            except sqlite3.IntegrityError:
                return _error("username already registered", 409)
        else:
            user = db.execute("SELECT id,password_hash FROM users WHERE username=?", (username,)).fetchone()
            if not user or not check_password_hash(user["password_hash"], password):
                return _error("invalid credentials", 401)
            user_id = user["id"]
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        db.execute("DELETE FROM user_sessions WHERE expires_at<=?", (now,))
        db.execute("INSERT INTO user_sessions(token_hash,user_id,expires_at) VALUES(?,?,?)",
                   (_digest(token), user_id, now + TOKEN_TTL_SECONDS))
    return jsonify(userId=user_id, token=token, expiresIn=TOKEN_TTL_SECONDS)


def _unreferenced(db, owner, snapshot):
    return not db.execute(
        "SELECT 1 FROM emoji_libraries WHERE user_id=? AND snapshot=? "
        "UNION ALL SELECT 1 FROM emoji_shares WHERE user_id=? AND snapshot=? LIMIT 1",
        (owner, snapshot, owner, snapshot),
    ).fetchone()


def _expire_shares(now):
    # No timer is needed. Expired codes are also rejected by the lookup itself.
    with connection() as db:
        if not db.execute("SELECT 1 FROM emoji_shares WHERE expires_at<=? LIMIT 1", (now,)).fetchone():
            return
        rows = db.execute("DELETE FROM emoji_shares WHERE expires_at<=? RETURNING user_id,snapshot",
                          (now,)).fetchall()
        affected = {(row["user_id"], row["snapshot"]) for row in rows}
        unused = [(uid, key) for uid, key in affected if _unreferenced(db, uid, key)]
    for uid, key in unused:
        storage.discard(uid, key)


def require_user(handler):
    @wraps(handler)
    def wrapped(*args, **kwargs):
        token = request.headers.get("X-Auth-Token", "")
        now = int(time.time())
        with connection() as db:
            row = db.execute("SELECT user_id FROM user_sessions WHERE token_hash=? AND expires_at>?",
                             (_digest(token), now)).fetchone()
        if not row:
            return _error("unauthorized", 401)
        g.user_id = row["user_id"]
        _expire_shares(now)
        return handler(*args, **kwargs)
    return wrapped


def _library(db):
    return db.execute("SELECT snapshot,version FROM emoji_libraries WHERE user_id=?", (g.user_id,)).fetchone()


def _attachment(stream):
    return send_file(stream, mimetype="application/zip", as_attachment=True, download_name="emojis.zip",
                     conditional=False, etag=False)


@client_api.get("/emojis/sync")
@require_user
def pull():
    with connection() as db:
        # Protect the revision until the temporary ZIP owns all bytes, not during network transfer.
        db.execute("BEGIN")
        row = _library(db)
        if not row:
            return _error("library not found", 404)
        etag = str(row["version"])
        if request.if_none_match.contains_weak(etag):
            response = make_response("", 304)
        else:
            response = _attachment(storage.download_zip(g.user_id, row["snapshot"]))
    response.set_etag(etag)
    return response


@client_api.put("/emojis/sync")
@require_user
def upload():
    base = request.form.get("baseVersion", "")
    file = request.files.get("file")
    if not re.fullmatch(r"[0-9]{1,19}", base) or file is None:
        return _error("baseVersion and file required")
    base = int(base)
    with connection() as db:
        row = _library(db)
        current = row["version"] if row else 0
        if base != current:
            return _conflict(current)
    try:
        snapshot = storage.stage_upload(g.user_id, file.stream)
    except storage.PackageTooLarge:
        return _error("ZIP exceeds 256 MiB", 413)
    except storage.InvalidPackage:
        return _error("invalid emoji package")

    published = False
    old = None
    try:
        with connection() as db:
            # Validate outside the lock, then recheck after acquiring the write lock.
            db.execute("BEGIN IMMEDIATE")
            row = _library(db)
            current = row["version"] if row else 0
            if current != base:
                return _conflict(current)
            db.execute(
                "INSERT INTO emoji_libraries(user_id,version,snapshot) VALUES(?,?,?) "
                "ON CONFLICT(user_id) DO UPDATE SET version=excluded.version,snapshot=excluded.snapshot",
                (g.user_id, current + 1, snapshot),
            )
            if row and _unreferenced(db, g.user_id, row["snapshot"]):
                old = row["snapshot"]
        published = True
    finally:
        if not published:
            storage.discard(g.user_id, snapshot)
    if old:
        storage.discard(g.user_id, old)
    return jsonify(version=current + 1)


@client_api.post("/emojis/shares")
@require_user
def create_share():
    data = _body()
    version, ids, lifetime = data.get("version"), data.get("categoryIds"), data.get("expiresIn")
    now = int(time.time())
    if (type(version) is not int or version < 1 or not isinstance(ids, list) or not ids
            or not all(isinstance(key, str) for key in ids)
            or type(lifetime) is not int or not 0 < lifetime <= 2**63 - 1 - now):
        return _error("invalid share parameters")
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        row = _library(db)
        if not row or row["version"] != version:
            return _conflict(row["version"] if row else 0)
        manifest = storage.read_manifest(g.user_id, row["snapshot"])
        if not set(ids).issubset(c["id"] for c in manifest["categories"]):
            return _error("invalid category")
        code = secrets.token_urlsafe(18)
        db.execute("INSERT INTO emoji_shares(code_hash,user_id,snapshot,category_ids,expires_at) VALUES(?,?,?,?,?)",
                   (_digest(code), g.user_id, row["snapshot"], json.dumps(sorted(set(ids))),
                    now + lifetime))
    return jsonify(code=code, expiresIn=lifetime)


@client_api.route("/emojis/shares/<code>", methods=["GET", "DELETE"])
@require_user
def shared_package(code):
    revoke = request.method == "DELETE"
    with connection() as db:
        db.execute("BEGIN IMMEDIATE" if revoke else "BEGIN")
        share = db.execute(
            "SELECT user_id,snapshot,category_ids FROM emoji_shares WHERE code_hash=? AND expires_at>?",
            (_digest(code), int(time.time())),
        ).fetchone()
        if not share:
            return _error("share not found", 404)
        owner, snapshot = share["user_id"], share["snapshot"]
        if not revoke:
            return _attachment(storage.download_zip(owner, snapshot, set(json.loads(share["category_ids"]))))
        if owner != g.user_id:
            return _error("only the owner can revoke a share", 403)
        db.execute("DELETE FROM emoji_shares WHERE code_hash=?", (_digest(code),))
        unused = _unreferenced(db, owner, snapshot)
    if unused:
        storage.discard(owner, snapshot)
    return jsonify(ok=True)

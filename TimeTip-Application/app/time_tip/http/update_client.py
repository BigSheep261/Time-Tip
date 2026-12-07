"""HTTP transport and download policy for Time-Tip's online update service."""
from __future__ import annotations

from collections.abc import Callable
import hashlib
import json
import os
from pathlib import Path
import tempfile
from urllib import error, parse, request

from app.time_tip.version import APP_VERSION

from .update_security import expected_sha256, safe_update_filename, validated_http_url

DEFAULT_UPDATE_URL = "http://47.116.193.23:8787/api/client/update/check"


class UpdateRequestError(ValueError):
    """A request failed with a message suitable for the settings page."""


class _HTTPRedirects(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, validated_http_url(newurl))


def _open(url, accept, timeout):
    target = request.Request(validated_http_url(url), headers={
        "User-Agent": "TimeTip/" + APP_VERSION,
        "Accept": accept,
    })
    try:
        return request.build_opener(_HTTPRedirects()).open(target, timeout=timeout)
    except error.HTTPError as exc:
        with exc:
            message = f"更新服务暂不可用（HTTP {exc.code}），请联系管理员。"
            try:
                payload = json.loads(exc.read().decode("utf-8"))
                if isinstance(payload, dict):
                    message = str(payload.get("error", payload.get("message", message)))
            except (OSError, ValueError, TypeError):
                pass
        raise UpdateRequestError(message) from exc


def resolve_download_url(service_url: str, path: str) -> str:
    return validated_http_url(parse.urljoin(service_url, path)) if path else ""


def fetch_update(service_url: str) -> dict:
    parts = parse.urlsplit(validated_http_url(service_url))
    version = parse.urlencode({"version": APP_VERSION})
    query = parts.query + "&" + version if parts.query else version
    url = parse.urlunsplit(parts._replace(query=query))
    with _open(url, "application/json", 10) as response:
        payload = json.loads(response.read())
    if not isinstance(payload, dict):
        raise UpdateRequestError("更新服务返回了无效数据。")
    return payload


def download_package(url: str, metadata: dict, progress: Callable[[int, int], None]) -> Path:
    if not url:
        raise UpdateRequestError("更新服务没有提供安装包下载地址。")
    expected_hash = expected_sha256(metadata)
    directory = Path(tempfile.gettempdir()) / "TimeTip-updates"
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / safe_update_filename(metadata.get("filename", "TimeTip-Update.exe"))
    digest = hashlib.sha256()
    received = 0
    partial = None
    try:
        with _open(url, "application/octet-stream", 60) as response:
            total = int(response.headers.get("Content-Length", "0") or 0)
            with tempfile.NamedTemporaryFile(dir=directory, suffix=".part", delete=False) as output:
                partial = Path(output.name)
                while chunk := response.read(1024 * 1024):
                    output.write(chunk)
                    digest.update(chunk)
                    received += len(chunk)
                    progress(received, total)
        if total and received != total:
            raise UpdateRequestError("更新包下载不完整，请重试。")
        if expected_hash and digest.hexdigest() != expected_hash:
            raise UpdateRequestError("更新包完整性校验失败，请勿安装。")
        os.replace(partial, destination)
        return destination
    finally:
        if partial is not None:
            partial.unlink(missing_ok=True)

"""HTTPS transport for desktop accounts and the emoji cloud API."""
from __future__ import annotations

import json
import re
import uuid
from http.client import HTTPException
from pathlib import Path
from urllib import error, parse, request

MAX_PACKAGE = 256 * 1024 * 1024
SYNC = "/api/client/emojis/sync"
SHARES = "/api/client/emojis/shares"


class CloudError(ValueError):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def service_url(value: str) -> str:
    value = value.strip()
    try:
        parts = parse.urlsplit(value)
        if (parts.scheme == "https" and parts.hostname and parts.port != 0
                and parts.username is None and not parts.query and not parts.fragment
                and parts.path in ("", "/") and "\\" not in value
                and not any(c.isspace() or ord(c) < 32 for c in value)):
            return "https://" + parts.netloc.lower()
    except ValueError:
        pass
    raise CloudError("请输入 HTTPS 服务地址，只包含协议、主机名和可选端口。")


class _NoRedirect(request.HTTPRedirectHandler):
    # Never forward passwords or user tokens to a redirect destination.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _positive(data, key):
    value = data.get(key)
    if type(value) is not int or value < 1:
        raise CloudError("服务返回的数值无效，请检查接口配置。")
    return value


def _code(value):
    if (not isinstance(value, str) or not value or len(value) > 2048 or value in (".", "..")
            or not value.isprintable() or value != value.strip()):
        raise CloudError("分享码无效。")
    return parse.quote(value, safe="")


def _status_error(status, path):
    if path == "/api/client/auth":
        messages = {400: "请检查用户名和密码格式。", 401: "用户名或密码错误。", 409: "该用户名已注册，请登录。"}
    else:
        messages = {
            400: "请检查表情包文件、分类和有效期。",
            401: "登录已失效，请重新登录。",
            403: "只有创建者可以撤销共享。",
            404: "云端还没有表情包，请先上传。" if path == SYNC else "分享码不存在、已过期或已撤销。",
            409: "云端版本已变更，请先拉取并确认合并或替换。",
            413: "表情包超出服务端大小限制。",
        }
    return CloudError(messages.get(status, f"云服务请求失败（HTTP {status}）。"), status)


class CloudClient:
    def __init__(self, address):
        self.address = service_url(address)
        self._opener = request.build_opener(_NoRedirect())

    def _request(self, method, path, *, token=None, payload=None, headers=None, body=None, destination=None):
        headers = dict(headers or {})
        headers["Accept"] = "application/zip" if destination else "application/json"
        if token:
            headers["X-Auth-Token"] = token
        if payload is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = request.Request(self.address + path, data=body, headers=headers, method=method)
        try:
            with self._opener.open(req, timeout=60 if destination or method == "PUT" else 15) as response:
                if destination:
                    size = 0
                    with Path(destination).open("wb") as output:
                        while chunk := response.read(1024 * 1024):
                            size += len(chunk)
                            if size > MAX_PACKAGE:
                                raise CloudError("云端压缩包超过 256 MB。")
                            output.write(chunk)
                    length = response.headers.get("Content-Length")
                    if not size or (length and str(size) != length):
                        raise CloudError("表情包下载不完整，请重试。")
                    return response.headers
                raw = response.read(65537)
                if len(raw) <= 65536:
                    data = json.loads(raw)
                    if isinstance(data, dict):
                        return data
        except error.HTTPError as exc:
            with exc:
                if exc.code == 304 and path == SYNC and "If-None-Match" in headers:
                    return None
                raise _status_error(exc.code, path) from exc
        except (OSError, HTTPException) as exc:
            raise CloudError("无法完成传输，请检查服务地址、网络、证书和磁盘空间。") from exc
        except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
            raise CloudError("云服务未返回有效 JSON，请检查服务地址。") from exc
        raise CloudError("云服务响应格式错误。")

    def authenticate(self, action, username, password):
        if action not in ("login", "register") or not username.strip() or not password:
            raise CloudError("请输入用户名和密码。")
        result = self._request("POST", "/api/client/auth", payload={
            "action": action, "username": username.strip(), "password": password,
        })
        token = result.get("token")
        if not isinstance(token, str) or not re.fullmatch(r"[!-~]+", token):
            raise CloudError("登录令牌无效。")
        lifetime = _positive(result, "expiresIn")
        if lifetime > 2**31 - 1:
            raise CloudError("令牌有效期无效。")
        return _positive(result, "userId"), token, lifetime

    def pull(self, token, destination, version=None):
        headers = {"If-None-Match": f'"{version}"'} if version else {}
        result = self._request("GET", SYNC, token=token, headers=headers, destination=destination)
        if result is None:
            return None
        match = re.fullmatch(r'"([1-9][0-9]*)"', result.get("ETag", ""))
        if not match:
            raise CloudError("云端未返回有效的表情包版本。")
        return int(match[1])

    def upload(self, token, path, version):
        boundary = uuid.uuid4().hex
        prefix = (
            f'--{boundary}\r\nContent-Disposition: form-data; name="baseVersion"\r\n\r\n{version}\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="emojis.zip"\r\n'
            'Content-Type: application/zip\r\n\r\n'
        ).encode("ascii")
        suffix = f"\r\n--{boundary}--\r\n".encode("ascii")
        size = Path(path).stat().st_size
        if size > MAX_PACKAGE:
            raise CloudError("上传的压缩包超过 256 MB。")

        def chunks():
            yield prefix
            with Path(path).open("rb") as stream:
                yield from iter(lambda: stream.read(1024 * 1024), b"")
            yield suffix

        result = self._request("PUT", SYNC, token=token, body=chunks(), headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Content-Length": str(len(prefix) + size + len(suffix)),
        })
        new_version = _positive(result, "version")
        if new_version <= version:
            raise CloudError("云端未确认新版本，请重新拉取。")
        return new_version

    def create_share(self, token, version, category_ids, expires_in):
        result = self._request("POST", SHARES, token=token, payload={
            "version": version, "categoryIds": sorted(category_ids), "expiresIn": expires_in,
        })
        _code(result.get("code"))
        return result["code"], _positive(result, "expiresIn")

    def receive_share(self, token, code, destination):
        self._request("GET", SHARES + "/" + _code(code), token=token, destination=destination)

    def revoke_share(self, token, code):
        result = self._request("DELETE", SHARES + "/" + _code(code), token=token)
        if result.get("ok") is not True:
            raise CloudError("服务端未确认撤销，请重试。")

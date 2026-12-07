"""Online update checking and installer download for the Windows build."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from PyQt6.QtCore import QThread, QObject, pyqtSignal

from app.time_tip.http.update_client import (
    DEFAULT_UPDATE_URL, download_package, fetch_update, resolve_download_url,
)
from app.time_tip.http.update_security import safe_update_filename
from app.time_tip.version import APP_VERSION, is_newer


def _source_label(source: str) -> str:
    return {"github": "GitHub 自动获取", "manual": "管理员手动上传"}.get(source, "未知来源")

class _UpdateWorker(QThread):
    checked = pyqtSignal(dict)
    downloaded = pyqtSignal(str)
    progress = pyqtSignal(int, int)
    failed = pyqtSignal(str)

    def __init__(self, mode: str, metadata_url: str, package_url: str = "", metadata: dict | None = None) -> None:
        super().__init__()
        self.mode = mode.strip().lower()
        self.metadata_url = metadata_url.strip()
        self.package_url = package_url.strip()
        self.metadata = metadata or {}

    def _check(self) -> None:
        payload = fetch_update(self.metadata_url)
        current = str(payload.get("currentVersion", APP_VERSION)).strip() or APP_VERSION
        version = str(payload.get("version", current)).strip().lstrip("vV")
        source = str(payload.get("source", "unknown")).strip().lower() or "unknown"
        download_url = resolve_download_url(self.metadata_url, str(payload.get("downloadUrl", "")).strip())
        has_package = bool(version and download_url)
        has_update = bool(payload.get("latest") is False and has_package and is_newer(version, APP_VERSION))
        normalized = dict(payload)
        normalized.update(
            {
                "version": version,
                "currentVersion": current,
                "downloadUrl": download_url,
                "url": download_url,
                "source": source,
                "source_label": _source_label(source),
                "release_notes": str(payload.get("releaseNotes", payload.get("release_notes", ""))).strip(),
                "filename": safe_update_filename(payload.get("filename", "TimeTip-Update.exe")),
                "has_update": has_update,
            }
        )
        self.checked.emit(normalized)

    def _download(self) -> None:
        path = download_package(self.package_url, self.metadata, self.progress.emit)
        self.downloaded.emit(str(path))

    def run(self) -> None:
        try:
            if self.mode == "check":
                self._check()
            elif self.mode == "download":
                self._download()
            else:
                raise ValueError("不支持的更新操作。")
        except (OSError, ValueError, TypeError) as error:
            self.failed.emit(str(error))


class Updater(QObject):
    """Asynchronous client for service_core's public update API."""

    update_available = pyqtSignal(dict)
    no_update = pyqtSignal(dict)
    download_progress = pyqtSignal(int, int)
    download_ready = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, parent: QObject | None = None, metadata_url: str | None = None) -> None:
        super().__init__(parent)
        self.metadata_url = metadata_url or os.environ.get("TIMETIP_UPDATE_URL", DEFAULT_UPDATE_URL)
        self._worker: _UpdateWorker | None = None
        self._workers: set[_UpdateWorker] = set()
        self.metadata: dict = {}

    def check(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        self._worker = _UpdateWorker("check", self.metadata_url)
        self._worker.checked.connect(self._on_checked)
        self._worker.failed.connect(self.failed)
        self._start_worker(self._worker)

    def _on_checked(self, metadata: dict) -> None:
        self.metadata = metadata
        (self.update_available if metadata.get("has_update") else self.no_update).emit(metadata)

    def download(self) -> None:
        if not self.metadata.get("has_update"):
            self.failed.emit("当前没有可下载的新版本。")
            return
        self._worker = _UpdateWorker(
            "download", self.metadata_url, str(self.metadata.get("downloadUrl", "")), self.metadata
        )
        self._worker.progress.connect(self.download_progress)
        self._worker.downloaded.connect(self.download_ready)
        self._worker.failed.connect(self.failed)
        self._start_worker(self._worker)

    def _start_worker(self, worker):
        self._workers.add(worker)
        worker.finished.connect(self._worker_finished)
        worker.start()

    def _worker_finished(self):
        worker = self.sender()
        self._workers.discard(worker)
        if self._worker is worker:
            self._worker = None
        worker.deleteLater()

    def wait(self):
        for worker in tuple(self._workers):
            worker.wait()

    @staticmethod
    def launch_installer(path: str) -> None:
        installer = Path(path).resolve()
        if not installer.is_file():
            raise FileNotFoundError(path)
        subprocess.Popen([str(installer), "/update"], cwd=str(installer.parent), close_fds=True)

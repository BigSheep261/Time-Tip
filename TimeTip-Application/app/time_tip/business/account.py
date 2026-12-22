"""One in-memory desktop session. Only the HTTPS service address is persisted."""
import os
from time import monotonic

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from app.time_tip.http.cloud_client import CloudClient, CloudError


class Account(QObject):
    changed = pyqtSignal()

    def __init__(self, store):
        super().__init__()
        self.store = store
        self.client = None
        self.username = ""
        self.user_id = None
        self._token = None
        self._deadline = 0
        self._expiry = QTimer(self)
        self._expiry.setSingleShot(True)
        self._expiry.timeout.connect(self._check_expiry)

    @property
    def address(self):
        return self.store.get("cloud_address", os.environ.get("TIMETIP_CLOUD_URL", ""))

    def sign_in(self, client: CloudClient, username, result):
        user_id, token, lifetime = result
        self.store.set("cloud_address", client.address)
        self.client, self.username, self.user_id = client, username.strip(), user_id
        self._token = token
        self._deadline = monotonic() + lifetime
        self._check_expiry()
        self.changed.emit()

    def _check_expiry(self):
        remaining = self._deadline - monotonic()
        if remaining <= 0:
            self.logout()
        else:
            self._expiry.start(max(1, int(min(remaining, 86400) * 1000)))

    def token(self):
        if not self._token or monotonic() >= self._deadline:
            self.logout()
            raise CloudError("请先登录账号。", 401)
        return self._token

    def logout(self):
        self._expiry.stop()
        self.client = self.user_id = self._token = None
        self.username = ""
        self._deadline = 0
        self.changed.emit()

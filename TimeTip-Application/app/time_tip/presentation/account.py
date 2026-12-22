"""Account controls and a modal background task for user-initiated transfers."""
import sqlite3

from PyQt6.QtCore import Qt, QThread
from PyQt6.QtWidgets import (
    QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QProgressBar,
    QPushButton, QVBoxLayout,
)

from app.time_tip.http.cloud_client import CloudClient, CloudError
from .theme import set_feedback_state
from .widgets import Card


class _Worker(QThread):
    def __init__(self, task):
        super().__init__()
        self.task = task
        self.result = self.error = None

    def run(self):
        try:
            self.result = self.task()
        except Exception as exc:
            self.error = exc


class _BusyDialog(QDialog):
    def reject(self):
        # Do not tear down a running transfer on Escape.
        pass


def run_transfer(parent, title, task):
    """Keep Qt events running, with the source library locked against edits."""
    dialog = _BusyDialog(parent)
    dialog.setWindowTitle(title)
    dialog.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
    dialog.setMinimumWidth(320)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel(title + "…"))
    progress = QProgressBar()
    progress.setRange(0, 0)
    layout.addWidget(progress)
    worker = _Worker(task)
    worker.finished.connect(dialog.accept)
    worker.start()
    try:
        dialog.exec()
    finally:
        worker.wait()
        dialog.deleteLater()
    if worker.error:
        raise worker.error
    return worker.result


class AccountDialog(QDialog):
    def __init__(self, account, parent):
        super().__init__(parent)
        self.account = account
        self.setWindowTitle("登录或注册 TimeTip")
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.address = QLineEdit(account.address)
        self.address.setPlaceholderText("https://example.com")
        self.username = QLineEdit()
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("服务地址", self.address)
        form.addRow("用户名", self.username)
        form.addRow("密码", self.password)
        layout.addLayout(form)
        self.hint = QLabel("请核对服务地址。只保存地址，退出程序后需要重新登录。", objectName="cardHint")
        self.hint.setTextFormat(Qt.TextFormat.PlainText)
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        buttons = QHBoxLayout()
        buttons.addStretch()
        register = QPushButton("注册并登录", objectName="secondaryButton")
        login = QPushButton("登录", objectName="primaryButton")
        register.setAutoDefault(False)
        login.setDefault(True)
        register.clicked.connect(lambda: self.submit("register"))
        login.clicked.connect(lambda: self.submit("login"))
        buttons.addWidget(register)
        buttons.addWidget(login)
        layout.addLayout(buttons)
        if account.address:
            self.username.setFocus()

    def submit(self, action):
        username, password = self.username.text().strip(), self.password.text()
        try:
            client = CloudClient(self.address.text())
            if not username or not password:
                raise CloudError("请输入用户名和密码。")
            result = run_transfer(self, "正在注册" if action == "register" else "正在登录",
                                  lambda: client.authenticate(action, username, password))
            self.account.sign_in(client, username, result)
        except (ValueError, OSError, sqlite3.Error) as exc:
            self.hint.setText(str(exc))
            set_feedback_state(self.hint, "error")
            return
        self.accept()

    def done(self, result):
        self.password.clear()
        super().done(result)


class AccountCard(Card):
    def __init__(self, account):
        super().__init__()
        self.account = account
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 14, 20, 14)
        labels = QVBoxLayout()
        labels.addWidget(QLabel("TimeTip 账号", objectName="cardTitle"))
        self.status = QLabel(objectName="cardHint")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        labels.addWidget(self.status)
        layout.addLayout(labels, 1)
        self.button = QPushButton(objectName="secondaryButton")
        self.button.clicked.connect(self.manage)
        layout.addWidget(self.button)
        account.changed.connect(self.refresh)
        self.refresh()

    def refresh(self):
        if self.account.client:
            self.status.setText(f"已登录 {self.account.username}    {self.account.client.address}")
            self.button.setText("退出登录")
        else:
            self.status.setText("登录后可手动同步和共享表情包。离线使用无需登录。")
            self.button.setText("登录 / 注册")

    def manage(self):
        if self.account.client:
            self.account.logout()
        else:
            dialog = AccountDialog(self.account, self)
            dialog.exec()
            dialog.deleteLater()

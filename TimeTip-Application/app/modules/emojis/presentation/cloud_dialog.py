"""Manual sync and code-based sharing from the emoji page."""
import sqlite3

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QApplication, QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QVBoxLayout,
)

from app.time_tip.http.cloud_client import CloudError
from app.time_tip.presentation.account import AccountDialog, run_transfer
from app.time_tip.presentation.theme import set_feedback_state
from app.time_tip.presentation.widgets import Card
from ..business.cloud import EmojiCloud
from .emoji_dialog import EmojiCategorySelectionDialog


def open_cloud(page):
    account = page.context.account
    if not account.client:
        login = AccountDialog(account, page)
        result = login.exec()
        login.deleteLater()
        if result != QDialog.DialogCode.Accepted:
            return
    dialog = CloudDialog(page, account)
    dialog.exec()
    dialog.deleteLater()


def _button(text, callback, primary=False):
    button = QPushButton(text, objectName="primaryButton" if primary else "secondaryButton")
    button.setAutoDefault(False)
    button.clicked.connect(callback)
    return button


def _label(text=""):
    item = QLabel(text, objectName="cardHint")
    item.setTextFormat(Qt.TextFormat.PlainText)
    item.setWordWrap(True)
    return item


def _confirm(parent, title, text):
    box = QMessageBox(QMessageBox.Icon.Question, title, "", parent=parent)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(text)
    box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    box.setDefaultButton(QMessageBox.StandardButton.No)
    return box.exec() == QMessageBox.StandardButton.Yes


class CloudDialog(QDialog):
    def __init__(self, page, account):
        super().__init__(page)
        self.page, self.account = page, account
        self.cloud = EmojiCloud(account, page.store, page.emoji_categories, page.emojis)
        self.setWindowTitle("表情包同步与共享")
        self.setMinimumWidth(540)
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.addWidget(_label(f"当前账号    {account.username}    {account.client.address}"))
        sync = Card()
        sync_layout = QVBoxLayout(sync)
        sync_layout.addWidget(QLabel("在线同步", objectName="cardTitle"))
        self.summary = _label()
        sync_layout.addWidget(self.summary)
        self.refresh()
        row = QHBoxLayout()
        row.addWidget(_button("拉取云端", lambda: self.execute(self.pull)))
        row.addWidget(_button("上传本地", lambda: self.execute(self.upload), True))
        sync_layout.addLayout(row)
        layout.addWidget(sync)

        sharing = Card()
        share_layout = QVBoxLayout(sharing)
        share_layout.addWidget(QLabel("表情包共享", objectName="cardTitle"))
        share_layout.addWidget(_label("从已同步的分类生成分享码。请保存分享码，之后可凭码撤销。"))
        create = QHBoxLayout()
        create.addWidget(QLabel("有效期"))
        self.lifetime = QComboBox()
        for label, seconds in [("1 小时", 3600), ("1 天", 86400), ("7 天", 604800), ("30 天", 2592000)]:
            self.lifetime.addItem(label, seconds)
        self.lifetime.setCurrentIndex(1)
        create.addWidget(self.lifetime)
        create.addStretch()
        create.addWidget(_button("选择分类并共享", lambda: self.execute(self.share)))
        share_layout.addLayout(create)
        code_row = QHBoxLayout()
        self.code = QLineEdit()
        self.code.setPlaceholderText("粘贴要领取或撤销的分享码")
        self.code.setMaxLength(2048)
        self.code.setAccessibleName("分享码")
        code_row.addWidget(self.code, 1)
        code_row.addWidget(_button("复制", self.copy_code))
        share_layout.addLayout(code_row)
        actions = QHBoxLayout()
        actions.addWidget(_button("撤销共享", lambda: self.execute(self.revoke)))
        actions.addWidget(_button("领取共享", lambda: self.execute(self.receive), True))
        share_layout.addLayout(actions)
        layout.addWidget(sharing)
        self.feedback = _label("仅在点击操作时连接云端。共享导入不会覆盖本地表情包。")
        layout.addWidget(self.feedback)
        account.changed.connect(self.session_changed)

    def session_changed(self):
        self.page._show_emoji_feedback("登录已失效，请重新登录。")
        self.reject()

    def refresh(self):
        version = self.cloud.version
        state = f"上次同步版本 {version}" if version else "当前账号尚未同步"
        self.summary.setText(f"本地 {len(self.cloud.categories)} 个分类、{len(self.cloud.records)} 张图片。{state}。")

    def message(self, text, error=False):
        self.feedback.setText(text)
        set_feedback_state(self.feedback, "error" if error else "success")

    def execute(self, operation):
        try:
            operation()
        except CloudError as exc:
            if exc.status == 401:
                self.account.logout()
            elif exc.status == 409 and operation != self.pull:
                if _confirm(self, "云端版本冲突", "本地内容已保留。现在拉取最新版本并选择合并或替换吗？"):
                    self.execute(self.pull)
                else:
                    self.message(str(exc), True)
            else:
                self.message(str(exc), True)
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.message(str(exc), True)

    def upload(self):
        message = (f"将本地全部 {len(self.cloud.categories)} 个分类和 {len(self.cloud.records)} 张图片"
                   f"上传至账号 {self.account.username}，替换该账号的云端表情包。继续吗？")
        if not _confirm(self, "上传本地表情包", message):
            return
        token = self.account.token()
        state = run_transfer(self, "正在打包并上传", lambda: self.cloud.upload(token))
        self.cloud.save_upload(state)
        self.refresh()
        self.message(f"已上传，云端版本为 {self.cloud.version}。")

    def pull(self):
        token = self.account.token()
        package = run_transfer(self, "正在拉取云端表情包", lambda: self.cloud.download(token))
        if package is None:
            self.message("本地和云端版本一致。")
            return
        choice = QMessageBox(self)
        choice.setWindowTitle("拉取云端表情包")
        choice.setText(f"云端版本 {package.version}，共 {len(package.categories)} 个分类、{len(package.records)} 张图片。")
        choice.setInformativeText("合并会保留本地内容并按分类去重，之后需手动上传。替换会丢弃本地改动，采用云端内容和排序。")
        merge = choice.addButton("合并到本地", QMessageBox.ButtonRole.AcceptRole)
        replace = choice.addButton("替换本地", QMessageBox.ButtonRole.DestructiveRole)
        cancel = choice.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        choice.setDefaultButton(cancel)
        choice.exec()
        if choice.clickedButton() in (merge, replace):
            self.apply_package(package, choice.clickedButton() == replace)

    def apply_package(self, package, replace=False):
        self.account.token()
        changes, files = run_transfer(self, "正在保存表情包", lambda: self.cloud.prepare(package, replace))
        old_paths = [self.page.emoji_root / item["path"] for item in self.cloud.records] if replace else []
        self.cloud.commit(changes, files)
        self.page.emoji_grid.clear_images()
        self.page.reload_data()
        self.page._remove_emoji_files(old_paths)
        self.refresh()
        if replace:
            self.message("已按云端版本替换本地表情包。")
        else:
            self.message(f"已合并 {len(files)} 张图片，跳过 {len(package.records) - len(files)} 张重复图片。"
                         "如需同步合并结果，请上传本地。")

    def share(self):
        choose = EmojiCategorySelectionDialog(self.cloud.categories, self.cloud.records, "共享", self)
        if choose.exec() != QDialog.DialogCode.Accepted:
            return
        ids, seconds = choose.selected_category_ids(), self.lifetime.currentData()
        token = self.account.token()
        code, lifetime = run_transfer(self, "正在创建共享", lambda: self.cloud.share(token, ids, seconds))
        self.code.setText(code)
        self.code.selectAll()
        duration = self.lifetime.currentText() if lifetime == seconds else f"{lifetime} 秒"
        self.message(f"已生成分享码，{duration}内有效。登录用户可凭码领取所选分类。")

    def copy_code(self):
        if self.code.text().strip():
            QApplication.clipboard().setText(self.code.text().strip())
            self.message("分享码已复制。")
        else:
            self.message("请先生成或输入分享码。", True)

    def receive(self):
        code = self.code.text().strip()
        if not code:
            raise ValueError("请先输入分享码。")
        token = self.account.token()
        package = run_transfer(self, "正在领取共享", lambda: self.cloud.download(token, code))
        choose = EmojiCategorySelectionDialog(package.categories, package.records, "导入", self)
        if choose.exec() != QDialog.DialogCode.Accepted:
            return
        ids = choose.selected_category_ids()
        package.categories = [c for c in package.categories if c["id"] in ids]
        package.records = [r for r in package.records if r["category_id"] in ids]
        self.apply_package(package)

    def revoke(self):
        code = self.code.text().strip()
        if not code:
            raise ValueError("请先输入要撤销的分享码。")
        if not _confirm(self, "撤销共享", "分享码将立即失效，已下载的副本不受影响。确认撤销吗？"):
            return
        token = self.account.token()
        run_transfer(self, "正在撤销共享", lambda: self.cloud.client.revoke_share(token, code))
        self.code.clear()
        self.message("已撤销共享。")

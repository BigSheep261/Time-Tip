"""Custom-group editor for the anime reminder list."""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QVBoxLayout,
)

from app.modules.anime_reminders.business.anime_organization import UNGROUPED, anime_groups, assigned_groups, assign_groups


class AnimeGroupsDialog(QDialog):
    """Edit a draft so Cancel leaves both groups and assignments untouched."""

    def __init__(self, items, groups, parent=None):
        super().__init__(parent)
        self.items = [dict(item) for item in items]
        self.groups = anime_groups(items, groups)
        self.setObjectName("animeDialog")
        self.setWindowTitle("管理番剧分组")
        self.resize(480, 460)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 20, 22, 20)
        outer.setSpacing(12)
        outer.addWidget(QLabel("自定义分组", objectName="animeDialogTitle"))
        hint = QLabel("一部番剧可加入多个分组，在编辑窗口中设置。\n删除分组仅移除该归属；没有其他分组时才归入“未分组”。", objectName="animeDialogHint")
        hint.setWordWrap(True)
        outer.addWidget(hint)
        self.list = QListWidget(objectName="cleanList")
        self.list.setAccessibleName("自定义分组列表")
        outer.addWidget(self.list, 1)
        outer.addWidget(QLabel("分组名称"))
        self.name = QLineEdit()
        self.name.setAccessibleName("分组名称")
        self.name.setPlaceholderText("例如：2026 秋季、收藏、待补番")
        self.name.setMaxLength(80)
        outer.addWidget(self.name)
        actions = QHBoxLayout()
        for label, method in (("新建分组", self.add_group), ("重命名", self.rename_group), ("删除分组", self.delete_group)):
            button = QPushButton(label, objectName="secondaryButton")
            button.clicked.connect(method)
            actions.addWidget(button)
        outer.addLayout(actions)
        self.feedback = QLabel("", objectName="animeDialogError")
        self.feedback.setWordWrap(True)
        self.feedback.hide()
        outer.addWidget(self.feedback)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("保存分组")
        buttons.button(QDialogButtonBox.StandardButton.Save).setObjectName("primaryButton")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setObjectName("secondaryButton")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)
        self.list.currentItemChanged.connect(self._selected)
        self._refresh()

    def _feedback(self, text):
        self.feedback.setText(text)
        self.feedback.setVisible(bool(text))

    def _selected(self, item, previous=None):
        self.name.setText(item.data(Qt.ItemDataRole.UserRole) if item else "")

    def _refresh(self, selected=None):
        self.list.clear()
        for name in self.groups:
            count = sum(name in assigned_groups(item) for item in self.items)
            row = QListWidgetItem(f"{name}  ·  {count} 部")
            row.setData(Qt.ItemDataRole.UserRole, name)
            self.list.addItem(row)
            if name == selected:
                self.list.setCurrentItem(row)

    def _new_name(self, old=None):
        name = self.name.text().strip()
        if not name:
            self._feedback("请填写分组名称。")
        elif name == UNGROUPED:
            self._feedback("“未分组”是系统分组，请使用其他名称。")
        elif any(name.casefold() == group.casefold() for group in self.groups if group != old):
            self._feedback("该分组已存在，请使用其他名称。")
        else:
            self._feedback("")
            return name
        return None

    def add_group(self):
        name = self._new_name()
        if name:
            self.groups.append(name)
            self._refresh(name)

    def _editable_group(self):
        item = self.list.currentItem()
        name = item.data(Qt.ItemDataRole.UserRole) if item else None
        if name is None or name == UNGROUPED:
            self._feedback("请选择一个自定义分组；“未分组”不能重命名或删除。")
            return None
        return name

    def rename_group(self):
        old = self._editable_group()
        if old is None:
            return
        name = self._new_name(old)
        if name:
            self.groups[self.groups.index(old)] = name
            for item in self.items:
                if old in assigned_groups(item):
                    assign_groups(item, [name if value == old else value for value in assigned_groups(item)])
            self._refresh(name)

    def delete_group(self):
        old = self._editable_group()
        if old is None:
            return
        self.groups.remove(old)
        for item in self.items:
            if old in assigned_groups(item):
                assign_groups(item, [value for value in assigned_groups(item) if value != old])
        self._refresh(UNGROUPED)
        self._feedback("分组已从草稿中移除，点击“保存分组”生效。")

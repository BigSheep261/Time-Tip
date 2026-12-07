"""Anime list, organization and editing; legacy page adapter."""
from __future__ import annotations

from pathlib import Path
import uuid

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QTimeEdit, QVBoxLayout, QWidget

from ..business.anime import anime_for_date, episode_label, normalize_tags, validate_anime
from app.modules.anime_reminders.business.anime_organization import anime_activity_order, anime_groups, assigned_groups, assign_groups
from .anime_dialog import AnimeDialog, DEFAULT_ANIME_COVER
from app.modules.anime_reminders.presentation.anime_organization import AnimeGroupsDialog
from app.modules.anime_reminders.presentation.anime_upload import AnimeUploadDialog
from app.modules.anime_reminders.presentation.anime_widgets import AnimeCard, AnimeFolderDialog

from app.time_tip.presentation.chrome import make_app_icon
from app.time_tip.presentation.page_feature import PageFeature

from ..business.calendar_events import airing_events
from ..data.records import load_anime, save_cover


class AnimeModule(PageFeature):
    def create_page(self):
        self.anime = load_anime(self.store)
        return self.wrap(self._anime_page())

    def start(self):
        self.context.calendar_source(lambda: airing_events(self.anime))

    def can_stop(self):
        dialogs = (getattr(self, "_anime_dialog", None), getattr(self, "_anime_upload_dialog", None))
        return all(dialog is None or (not dialog.isVisible() and not getattr(dialog, "busy", False))
                   for dialog in dialogs)

    def reload_data(self):
        self.anime = load_anime(self.store)
        self._refresh_anime_list()
        self.context.calendar_changed()

    def _update_summary(self):
        self.context.calendar_changed()
        self.context.refresh_overview()

    def dashboard_specs(self):
        return (("anime", "番剧更新", (2, 1), "plain"),) if self.anime else ()

    def open_tile(self, key):
        self.activate()

    def render_tile(self, key, tile, now):
        today = anime_for_date(self.anime, now.date())
        cover = next((a.get("cover") for a in today if a.get("cover")), next((a.get("cover") for a in self.anime if a.get("cover")), ""))
        default_cover = DEFAULT_ANIME_COVER
        cover_path = Path(cover) if cover and Path(cover).is_file() else default_cover
        pixmap = QPixmap(str(cover_path)) if cover_path.is_file() else make_app_icon().pixmap(96, 96)
        tile.value_label.setPixmap(pixmap.scaled(96, 96, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        tile.value_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tile.hint_label.setText("、".join(a["title"] for a in today) if today else "今天没有番剧更新")
        tile.detail_label.setText("\n".join(f'{a["title"]} · {episode_label(a)}' for a in today) or "在看番提醒页添加追番。")
        tile.open_button.setText("管理看番提醒  →")

    def _anime_page(self):
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(8, 14, 8, 8); layout.setSpacing(14)
        self._page_header(layout, "看番提醒", "按开始日期、每周更新日和集数自动计算每一话日期；只在日历显示。")

        toolbar = QHBoxLayout(); toolbar.setSpacing(8)
        self.anime_search = QLineEdit(); self.anime_search.setPlaceholderText("搜索番剧名称或文件夹…"); self.anime_search.setClearButtonEnabled(True); self.anime_search.setMinimumWidth(220); self.anime_search.setAccessibleName("搜索番剧")
        self.anime_search.textChanged.connect(lambda: self._refresh_anime_list()); toolbar.addWidget(self.anime_search, 1)
        add = QPushButton("＋ 添加番剧", objectName="primaryButton"); add.clicked.connect(lambda: self.edit_anime(None)); toolbar.addWidget(add)
        layout.addLayout(toolbar)
        toolbar = QHBoxLayout(); toolbar.setSpacing(8)
        self.anime_category_filter = QComboBox(); self.anime_category_filter.setAccessibleName("番剧分类筛选"); self.anime_category_filter.addItem("全部分类", "all")
        for key, label in (("backlog", "补番"), ("watching", "追番"), ("completed", "已看完")): self.anime_category_filter.addItem(label, key)
        self.anime_category_filter.currentIndexChanged.connect(lambda: self._refresh_anime_list()); toolbar.addWidget(self.anime_category_filter)
        self.anime_group_filter = QComboBox(); self.anime_group_filter.setAccessibleName("番剧分组筛选")
        self.anime_group_filter.setMaximumWidth(180)
        self.anime_group_filter.currentIndexChanged.connect(lambda: self._refresh_anime_list()); toolbar.addWidget(self.anime_group_filter)
        self.anime_sort = QComboBox()
        self.anime_sort.setAccessibleName("番剧排序")
        self.anime_sort.addItem("默认排序", "default")
        self.anime_sort.addItem("名称 A–Z", "title")
        self.anime_sort.addItem("更新日期", "date")
        self.anime_sort.currentIndexChanged.connect(lambda: self._refresh_anime_list())
        toolbar.addWidget(self.anime_sort)
        toolbar.addStretch()
        manage = QPushButton("管理分组", objectName="secondaryButton"); manage.clicked.connect(self.manage_anime_groups); toolbar.addWidget(manage)
        layout.addLayout(toolbar)

        self.anime_list = QListWidget(objectName="animeListPanel")
        self.anime_list.setAccessibleName("番剧卡片列表")
        self.anime_list.setMinimumHeight(250)
        self.anime_list.setSpacing(10)
        self.anime_list.setUniformItemSizes(True)
        self.anime_list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.anime_list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        layout.addWidget(self.anime_list, 1)
        self.anime_empty = QLabel("", objectName="cardHint"); self.anime_empty.setWordWrap(True); layout.addWidget(self.anime_empty)
        self.anime_order_hint = QLabel("默认排序会将最近操作的番剧置顶。", objectName="cardHint")
        self.anime_order_hint.setWordWrap(True)
        layout.addWidget(self.anime_order_hint)
        self.anime_feedback = QLabel("添加后会自动在对应日期的日历上显示。", objectName="cardHint"); layout.addWidget(self.anime_feedback)
        # Compatibility fields remain hidden for older integrations; all visible editing uses AnimeDialog.
        self.anime_name = QLineEdit(self); self.anime_update = QTimeEdit(self); self.anime_folder = QLineEdit(self); self.anime_progress = QLineEdit(self); self.anime_day_checks = [QCheckBox(self) for _ in range(7)]
        for widget in [self.anime_name, self.anime_update, self.anime_folder, self.anime_progress, *self.anime_day_checks]: widget.hide()
        layout.addStretch(); return self._scroll_page(page)

    def _refresh_anime_list(self, selected_id=None):
        if not hasattr(self, "anime_list"): return
        current = self.anime_list.currentItem()
        if selected_id is None and current is not None: selected_id = current.data(Qt.ItemDataRole.UserRole)
        self.anime_list.blockSignals(True); self.anime_list.clear()
        query = self.anime_search.text().strip().casefold() if hasattr(self, "anime_search") else ""
        category = self.anime_category_filter.currentData() if hasattr(self, "anime_category_filter") else "all"
        group = self.anime_group_filter.currentData() if hasattr(self, "anime_group_filter") else "all"
        if hasattr(self, "anime_group_filter"):
            current_group = self.anime_group_filter.currentData()
            groups = self._anime_group_names()
            self.anime_group_filter.blockSignals(True)
            self.anime_group_filter.clear(); self.anime_group_filter.addItem("全部分组", None)
            for name in groups: self.anime_group_filter.addItem(name, name)
            self.anime_group_filter.setCurrentIndex(max(0, self.anime_group_filter.findData(current_group)))
            self.anime_group_filter.blockSignals(False)
            group = self.anime_group_filter.currentData()
        items = [item for item in self.anime if (not query or query in str(item.get("title", "")).casefold() or query in str(item.get("folder", "")).casefold() or any(query in tag.casefold() for tag in normalize_tags(item.get("tags", [])))) and (category in (None, "all") or item.get("category", "watching") == category) and (group is None or group in assigned_groups(item))]
        sort_mode = self.anime_sort.currentData() if hasattr(self, "anime_sort") else "default"
        if sort_mode == "title":
            items.sort(key=lambda item: str(item.get("title", "")).casefold())
        elif sort_mode == "date":
            items.sort(key=lambda item: str(item.get("start_date", "")), reverse=True)
        else:
            items.sort(key=anime_activity_order, reverse=True)
        self.anime_order_hint.setVisible(sort_mode == "default" and bool(items))
        self.anime_empty.setText("暂无番剧，点击“添加番剧”开始整理。" if not self.anime else "没有符合筛选条件的番剧，可切换分类、分组或清空搜索。")
        self.anime_empty.setVisible(not items)
        for item in items:
            card = AnimeCard(item)
            card.setToolTip("双击查看详情")
            card.edit_button.clicked.connect(lambda _checked=False, anime_id=item["id"]: self.edit_anime(anime_id))
            card.upload_button.clicked.connect(lambda _checked=False, anime_id=item["id"]: self.upload_anime_videos(anime_id))
            card.delete_button.clicked.connect(lambda _checked=False, anime_id=item["id"]: self.delete_anime_id(anime_id))
            card.opened.connect(lambda anime_id=item["id"]: self.open_anime_details(anime_id))
            row = QListWidgetItem(); row.setData(Qt.ItemDataRole.UserRole, item["id"]); row.setToolTip(item.get("folder", "")); row.setSizeHint(card.sizeHint()); self.anime_list.addItem(row); self.anime_list.setItemWidget(row, card)
        self._select_list_id(self.anime_list, selected_id)
        self.anime_list.blockSignals(False)

    def _anime_group_names(self):
        saved = self.store.read_json("anime_groups", [])
        return anime_groups(self.anime, saved if isinstance(saved, list) else [])

    def manage_anime_groups(self):
        dialog = AnimeGroupsDialog(self.anime, self._anime_group_names(), self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.anime = dialog.items
            self.store.write_json("anime", self.anime)
            self.store.write_json("anime_groups", dialog.groups)
            self._refresh_anime_list()
            self.anime_feedback.setText("分组已保存，番剧的分组归属已同步更新。")

    def _save_anime_activity(self, item):
        # Keep the operation order independent of the clock and the stored list order.
        next_order = max(map(anime_activity_order, self.anime), default=0) + 1
        by_id = {existing["id"]: existing for existing in self.anime}
        by_id[item["id"]] = {**item, "activity_order": next_order}
        items = list(by_id.values())
        self.store.write_json("anime", items)
        self.anime = items
        self._refresh_anime_list(item["id"])

    def _record_anime_activity(self, anime_id):
        item = next((a for a in self.anime if a["id"] == anime_id), None)
        if item is not None:
            self._save_anime_activity(item)

    def edit_anime(self, anime_id=None):
        item = next((a for a in self.anime if a["id"] == anime_id), None)
        dialog = AnimeDialog(item, self, groups=self._anime_group_names())
        if item is None and self.anime_group_filter.currentData() is not None:
            dialog.group.setCurrentText(self.anime_group_filter.currentData())
        self._anime_dialog = dialog
        dialog.submitted.connect(lambda values: self._commit_anime_dialog(dialog, item, values))
        result = dialog.exec()
        self._clear_anime_dialog(dialog)
        return result == QDialog.DialogCode.Accepted

    def _commit_anime_dialog(self, dialog, item, values):
        values["id"] = item["id"] if item else uuid.uuid4().hex
        known_groups = self._anime_group_names()
        canonical_groups = {name.casefold(): name for name in known_groups}
        assign_groups(values, [canonical_groups.get(name.casefold(), name) for name in assigned_groups(values)])
        known_groups = anime_groups([values], known_groups)
        try: validate_anime(values)
        except ValueError as error: self.anime_feedback.setText(str(error)); return False
        if values.get("cover"): values["cover"] = save_cover(self.store, values["cover"], values["id"])
        self._save_anime_activity(values)
        self.store.write_json("anime_groups", known_groups)
        self._update_summary(); self.anime_feedback.setText("已保存，放送日期会自动标记到日历。")

    def _clear_anime_dialog(self, dialog):
        if getattr(self, "_anime_dialog", None) is dialog:
            self._anime_dialog = None

    def new_anime(self): return self.edit_anime(None)

    def save_anime(self):
        # Backward-compatible programmatic save path for older preview integrations.
        item = {"id": getattr(self, "active_anime_id", None) or uuid.uuid4().hex, "title": self.anime_name.text().strip(), "category": "watching", "group": "未分组", "start_date": "2026-01-01", "end_date": "2027-12-31", "air_days": [i for i, c in enumerate(self.anime_day_checks) if c.isChecked()] or [0], "episode_count": 12, "progress": self.anime_progress.text().strip() or "第 0 话", "folder": self.anime_folder.text().strip(), "cover": "", "legacy_compat": True}
        try: validate_anime(item)
        except ValueError as error: self.anime_feedback.setText(str(error)); return False
        self._save_anime_activity(item)
        self.active_anime_id = item["id"]; self._update_summary(); return True

    def browse_anime_folder(self): return None

    def _anime_selected(self, current, previous=None): return None

    def open_anime_details(self, anime_id):
        item = next((a for a in self.anime if a["id"] == anime_id), None)
        if not item: return
        dialog = AnimeFolderDialog(item, self)
        dialog.playbackStarted.connect(lambda: self._record_anime_activity(anime_id))
        dialog.progressSaved.connect(lambda value, anime_id=anime_id: self._save_anime_progress(anime_id, value))
        dialog.exec()

    def upload_anime_videos(self, anime_id):
        item = next((a for a in self.anime if a["id"] == anime_id), None)
        if not item or not item.get("folder"):
            self.anime_feedback.setText("请先编辑番剧并设置本地文件夹，再上传视频。")
            return
        dialog = AnimeUploadDialog(item, self)
        dialog.videosMoved.connect(lambda: self._record_anime_activity(anime_id))
        self._anime_upload_dialog = dialog
        try:
            dialog.exec()
            if dialog.moved_count:
                self.anime_feedback.setText(f"已将 {dialog.moved_count} 个视频移入“{item.get('title', '')}”的本地文件夹。")
        finally:
            self._anime_upload_dialog = None
            dialog.deleteLater()

    def _save_anime_progress(self, anime_id, progress):
        item = next((a for a in self.anime if a["id"] == anime_id), None)
        if not item: return
        self._save_anime_activity({**item, "progress": progress})
        self._update_summary()

    def delete_anime_id(self, anime_id):
        self.anime = [a for a in self.anime if a["id"] != anime_id]
        self.store.write_json("anime", self.anime); self._refresh_anime_list(); self._update_summary()

    def delete_anime(self):
        item = self.anime_list.currentItem()
        if not item: return
        self.delete_anime_id(item.data(Qt.ItemDataRole.UserRole))



"""Calendar reminders and date annotations; legacy page adapter."""
from __future__ import annotations

import uuid
from datetime import datetime

from PyQt6.QtCore import QDate, QTime, Qt
from PyQt6.QtGui import QColor, QFont, QTextCharFormat
from PyQt6.QtWidgets import QBoxLayout, QCalendarWidget, QComboBox, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QTimeEdit, QVBoxLayout, QWidget

from app.time_tip.presentation.page_feature import PageFeature
from app.time_tip.presentation.widgets import Card

from ..business.reminders import due_reminders, external_events
from ..data.records import load_reminders


class CalendarModule(PageFeature):
    def create_page(self):
        self.external_events = ()
        return self.wrap(self._calendar_page(), scroll=True)

    def start(self):
        self.context.calendar_receiver(self.receive_calendar_events)
        self.context.subscribe("theme.changed", lambda _theme: self._refresh_calendar_marks())

    def receive_calendar_events(self, events):
        self.external_events = external_events(events)
        self.reload_data()

    def reload_data(self):
        self._refresh_calendar_marks()
        self._calendar_selected(self.calendar.selectedDate())

    def shown(self):
        self.reload_data()

    def tick(self, now):
        self._check_reminders(now)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        direction = QBoxLayout.Direction.LeftToRight if self.width() >= 1100 else QBoxLayout.Direction.TopToBottom
        self.calendar_content_layout.setDirection(direction)

    def dashboard_specs(self):
        return (("reminders", "日历提醒", (2, 1), "plain"),)

    def open_tile(self, key):
        self.activate()

    def render_tile(self, key, tile, now):
        reminders = load_reminders(self.store)
        pending = [r for r in reminders if not r.get("notified")]
        tile.value_label.setText(f"{len(pending)} 条待提醒")
        next_item = min(pending, key=lambda r: r["date"] + r.get("time", "09:00"), default=None)
        tile.hint_label.setText(next_item["text"] if next_item else "所有安排，心中有数")
        tile.detail_label.setText((next_item["date"] + "  " + next_item.get("time", "09:00")) if next_item else "在日历中添加接下来的安排。")

    def _calendar_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 14, 8, 0)
        layout.setSpacing(14)
        title = QLabel("日历提醒")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        sub = QLabel("选中日期，添加只属于你的提醒。")
        sub.setObjectName("pageSubtitle")
        layout.addWidget(sub)
        content = QVBoxLayout()
        self.calendar_content_layout = content
        content.setDirection(QBoxLayout.Direction.LeftToRight if self.width() >= 1100 else QBoxLayout.Direction.TopToBottom)
        content.setSpacing(14)
        cal_card = Card()
        cal_layout = QVBoxLayout(cal_card)
        cal_layout.setContentsMargins(14, 14, 14, 14)
        self.calendar = QCalendarWidget()
        self.calendar.setGridVisible(False)
        self.calendar.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
        self.calendar.selectionChanged.connect(lambda: self._calendar_selected(self.calendar.selectedDate()))
        cal_layout.addWidget(self.calendar)
        content.addWidget(cal_card, 3)
        form = Card()
        form_layout = QVBoxLayout(form)
        form_layout.setContentsMargins(18, 18, 18, 18)
        self.selected_date_label = QLabel("")
        self.selected_date_label.setObjectName("cardTitle")
        form_layout.addWidget(self.selected_date_label)
        field_label = QLabel("提醒内容")
        field_label.setObjectName("fieldLabel")
        form_layout.addWidget(field_label)
        self.reminder_input = QLineEdit()
        self.reminder_input.setPlaceholderText("例如：给妈妈打电话")
        self.reminder_input.setMinimumHeight(42)
        form_layout.addWidget(self.reminder_input)
        form_layout.addWidget(QLabel("提醒时间（电脑本地时间）", objectName="fieldLabel"))
        self.reminder_time = QTimeEdit(QTime(9, 0))
        self.reminder_time.setDisplayFormat("HH:mm")
        self.reminder_time.setMinimumHeight(38)
        form_layout.addWidget(self.reminder_time)
        form_layout.addWidget(QLabel("提醒模式", objectName="fieldLabel"))
        self.reminder_mode = QComboBox()
        self.reminder_mode.addItem("需要电脑提醒", "notify")
        self.reminder_mode.addItem("仅在日历显示", "calendar")
        self.reminder_mode.setMinimumHeight(38)
        form_layout.addWidget(self.reminder_mode)
        add = QPushButton("添加提醒")
        add.setObjectName("primaryButton")
        add.setMinimumHeight(42)
        add.clicked.connect(self.add_reminder)
        form_layout.addWidget(add)
        form_layout.addSpacing(12)
        list_label = QLabel("已有提醒")
        list_label.setObjectName("fieldLabel")
        form_layout.addWidget(list_label)
        self.reminder_list = QListWidget()
        self.reminder_list.setWordWrap(True)
        self.reminder_list.setObjectName("cleanList")
        form_layout.addWidget(self.reminder_list, 1)
        remove = QPushButton("删除选中提醒")
        remove.setObjectName("secondaryButton")
        remove.clicked.connect(self.remove_reminder)
        form_layout.addWidget(remove)
        content.addWidget(form, 2)
        layout.addLayout(content, 1)
        return page

    def _calendar_selected(self, date: QDate) -> None:
        self.selected_date_label.setText(date.toString("yyyy年MM月dd日"))
        self.reminder_list.clear()
        key = date.toString("yyyy-MM-dd")
        for event in self.external_events:
            if event.day != date.toPyDate():
                continue
            item = QListWidgetItem(" · ".join(filter(None, (event.kind, event.title, event.detail))))
            item.setToolTip(event.tooltip + "\n仅在日历显示，不会主动提醒")
            item.setData(Qt.ItemDataRole.UserRole, None)
            self.reminder_list.addItem(item)
        for reminder in load_reminders(self.store):
            if reminder.get("date") == key:
                mode = reminder.get("mode", "notify")
                state = " · 已提醒" if reminder.get("notified") else ""
                label = "电脑提醒" if mode == "notify" else "仅日历"
                item = QListWidgetItem(reminder.get("time", "09:00") + "  " + reminder.get("text", "") +
                                       f" · {label}" + state)
                item.setData(Qt.ItemDataRole.UserRole, reminder)
                self.reminder_list.addItem(item)

    def add_reminder(self) -> None:
        text = self.reminder_input.text().strip()
        if not text:
            self.reminder_input.setFocus()
            return
        key = self.calendar.selectedDate().toString("yyyy-MM-dd")
        items = load_reminders(self.store)
        items.append({"id": uuid.uuid4().hex, "date": key, "time": self.reminder_time.time().toString("HH:mm"), "text": text, "mode": self.reminder_mode.currentData(), "notified": False})
        self.store.write_json("reminders", items)
        self.reminder_input.clear()
        self._calendar_selected(self.calendar.selectedDate())
        self._refresh_calendar_marks()
        self.context.refresh_overview()

    def remove_reminder(self) -> None:
        current = self.reminder_list.currentItem()
        if not current:
            return
        target = current.data(Qt.ItemDataRole.UserRole)
        if target is None:
            return
        items = load_reminders(self.store)
        if target not in items:
            return
        items.remove(target)
        self.store.write_json("reminders", items)
        self._calendar_selected(self.calendar.selectedDate())
        self._refresh_calendar_marks()
        self.context.refresh_overview()

    def _check_reminders(self, now: datetime) -> None:
        items = load_reminders(self.store)
        due = due_reminders(items, now)
        if due:
            self.store.write_json("reminders", items)
            self.notify("日历提醒：" + "、".join(due))
            self._calendar_selected(self.calendar.selectedDate())

    def _refresh_calendar_marks(self):
        self.calendar.setDateTextFormat(QDate(), QTextCharFormat())
        for reminder in load_reminders(self.store):
            date = QDate.fromString(reminder["date"], "yyyy-MM-dd")
            if date.isValid():
                style = QTextCharFormat()
                style.setForeground(QColor(self.theme.colors["primary"]))
                style.setFontWeight(QFont.Weight.Bold)
                style.setToolTip("有日历提醒")
                self.calendar.setDateTextFormat(date, style)
        for event in self.external_events:
            qday = QDate(event.day.year, event.day.month, event.day.day)
            style = QTextCharFormat()
            style.setForeground(QColor(self.theme.colors["warning"]))
            style.setFontWeight(QFont.Weight.Bold)
            existing = self.calendar.dateTextFormat(qday).toolTip()
            style.setToolTip("\n".join(filter(None, (existing, event.kind + " · " + event.title))))
            self.calendar.setDateTextFormat(qday, style)

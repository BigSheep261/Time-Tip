"""Time module pages and contributions for the clock, countdowns and pay."""
from datetime import datetime

from PyQt6.QtCore import QTime, Qt
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QGridLayout, QHBoxLayout, QLabel,
    QListWidget, QPushButton, QTimeEdit, QVBoxLayout, QWidget,
)

from app.time_tip.presentation.page_feature import PageFeature
from app.time_tip.presentation.theme import set_feedback_state
from app.time_tip.presentation.widgets import Card

from ..business.countdowns import countdown_snapshot
from ..business.dates import DATE_FORMATS, format_dashboard_date
from ..business.salary import DEFAULT_SALARY, salary_snapshot, validate_salary
from ..data.records import load_countdowns
from .countdowns import CountdownPageMixin


class TimeModule(CountdownPageMixin, PageFeature):
    def create_page(self):
        self.countdowns = []
        self.active_countdown_id = None
        self.deleted_countdown = None
        self.overview_add = QPushButton("＋ 倒计时", objectName="secondaryButton")
        self.overview_add.clicked.connect(lambda: self.activate() and self.new_countdown())
        self.time_settings = self._time_settings()
        return self.wrap(self._countdowns_page())

    def start(self):
        self.reload_data()

    def tick(self, now):
        self._update_countdown(now)

    def settings_widgets(self):
        return (self.time_settings,)

    def overview_actions(self):
        return (self.overview_add,)

    def overview_caption(self, now):
        return format_dashboard_date(now, self.date_format_combo.currentData() or "full_cn")

    def _time_settings(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        date_card = Card()
        date_layout = QHBoxLayout(date_card)
        date_layout.addWidget(QLabel("概览日期格式", objectName="cardTitle"))
        self.date_format_combo = QComboBox()
        for key, label in DATE_FORMATS:
            self.date_format_combo.addItem(label, key)
        self.date_format_combo.currentIndexChanged.connect(self._save_date_format)
        date_layout.addWidget(self.date_format_combo, 1)
        layout.addWidget(date_card)
        summary = Card()
        summary_layout = QVBoxLayout(summary)
        summary_layout.setContentsMargins(20, 18, 20, 18)
        row = QHBoxLayout()
        row.addWidget(QLabel("倒计时总览", objectName="cardTitle"), 1)
        manage = QPushButton("管理倒计时  →", objectName="secondaryButton")
        manage.clicked.connect(lambda: self.activate())
        row.addWidget(manage)
        summary_layout.addLayout(row)
        self.settings_summary = QLabel("", objectName="cardHint")
        summary_layout.addWidget(self.settings_summary)
        self.settings_countdown_list = QListWidget(objectName="cleanList")
        self.settings_countdown_list.setMinimumHeight(100)
        self.settings_countdown_list.setMaximumHeight(200)
        self.settings_countdown_list.itemDoubleClicked.connect(lambda item: self.open_tile("countdown:" + item.data(Qt.ItemDataRole.UserRole)))
        summary_layout.addWidget(self.settings_countdown_list)
        layout.addWidget(summary)
        salary = Card()
        form = QVBoxLayout(salary)
        form.setContentsMargins(20, 18, 20, 18)
        form.setSpacing(12)
        form.addWidget(QLabel("每日工资", objectName="cardTitle"))
        note = QLabel("月薪 ÷ 当月所选工作日数 = 每日工资；按有效工作秒数累计。午休、下班和休息日不增长。", objectName="cardHint")
        note.setWordWrap(True)
        form.addWidget(note)
        fields = QGridLayout()
        fields.setHorizontalSpacing(16)
        fields.setVerticalSpacing(8)
        self.monthly_salary = QDoubleSpinBox()
        self.monthly_salary.setRange(0, 100000000)
        self.monthly_salary.setDecimals(2)
        self.monthly_salary.setGroupSeparatorShown(True)
        self.monthly_salary.setPrefix("¥ ")
        self.monthly_salary.setSingleStep(1000)
        self.shift_start = QTimeEdit(QTime(9, 0))
        self.shift_end = QTimeEdit(QTime(18, 0))
        for edit in (self.shift_start, self.shift_end):
            edit.setDisplayFormat("HH:mm")
        for col, (title, widget) in enumerate([("月薪（元）", self.monthly_salary), ("上班时间", self.shift_start), ("下班时间", self.shift_end)]):
            label = QLabel(title, objectName="fieldLabel")
            label.setBuddy(widget)
            fields.addWidget(label, 0, col)
            fields.addWidget(widget, 1, col)
            fields.setColumnStretch(col, 1)
        form.addLayout(fields)
        form.addWidget(QLabel("每周工作日", objectName="fieldLabel"))
        weekdays = QHBoxLayout()
        self.weekday_checks = []
        for index, title in enumerate(["周一", "周二", "周三", "周四", "周五", "周六", "周日"]):
            check = QCheckBox(title)
            check.setChecked(index < 5)
            weekdays.addWidget(check)
            self.weekday_checks.append(check)
        weekdays.addStretch()
        form.addLayout(weekdays)
        pause_row = QHBoxLayout()
        self.salary_break_check = QCheckBox("扣除午休 / 休息时间")
        self.salary_break_check.setChecked(True)
        pause_row.addWidget(self.salary_break_check)
        self.salary_break_start = QTimeEdit(QTime(12, 0))
        self.salary_break_end = QTimeEdit(QTime(13, 0))
        for edit in (self.salary_break_start, self.salary_break_end):
            edit.setDisplayFormat("HH:mm")
            self.salary_break_check.toggled.connect(edit.setEnabled)
        pause_row.addWidget(self.salary_break_start)
        pause_row.addWidget(QLabel("至"))
        pause_row.addWidget(self.salary_break_end)
        pause_row.addStretch()
        form.addLayout(pause_row)
        hint = QLabel("支持跨午夜班次，工资归属上班日期。工作日按星期计算，法定节假日及调休暂不自动识别。", objectName="cardHint")
        hint.setWordWrap(True)
        form.addWidget(hint)
        self.salary_feedback = QLabel("填写后保存，即可在概览查看实时工资。", objectName="cardHint")
        self.salary_feedback.setWordWrap(True)
        form.addWidget(self.salary_feedback)
        save = QPushButton("保存工资设置", objectName="primaryButton")
        save.clicked.connect(self.save_salary_settings)
        form.addWidget(save, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(salary)
        return page

    def _save_date_format(self):
        self.store.set("date_format", self.date_format_combo.currentData() or "full_cn")
        self.context.refresh_overview()

    def reload_data(self):
        self.countdowns = load_countdowns(self.store)
        self.active_countdown_id = None
        self.deleted_countdown = None
        saved = self.store.read_json("salary", {})
        self.salary_config = DEFAULT_SALARY | saved if isinstance(saved, dict) else DEFAULT_SALARY.copy()
        try:
            validate_salary(self.salary_config)
        except (ValueError, TypeError, KeyError):
            self.salary_config = DEFAULT_SALARY.copy()
        self.date_format_combo.blockSignals(True)
        self.date_format_combo.setCurrentIndex(max(0, self.date_format_combo.findData(
            self.store.get("date_format", "full_cn"))))
        self.date_format_combo.blockSignals(False)
        config = self.salary_config
        self.monthly_salary.setValue(float(config["monthly"]))
        self.shift_start.setTime(QTime.fromString(config["start"], "HH:mm"))
        self.shift_end.setTime(QTime.fromString(config["end"], "HH:mm"))
        self.salary_break_check.setChecked(config["break_enabled"])
        self.salary_break_start.setTime(QTime.fromString(config["break_start"], "HH:mm"))
        self.salary_break_end.setTime(QTime.fromString(config["break_end"], "HH:mm"))
        for index, check in enumerate(self.weekday_checks):
            check.setChecked(index in config["weekdays"])
        self._refresh_countdown_lists()

    def save_salary_settings(self):
        config = {"monthly": self.monthly_salary.value(), "start": self.shift_start.time().toString("HH:mm"),
                  "end": self.shift_end.time().toString("HH:mm"), "weekdays": [i for i, c in enumerate(self.weekday_checks) if c.isChecked()],
                  "break_enabled": self.salary_break_check.isChecked(), "break_start": self.salary_break_start.time().toString("HH:mm"),
                  "break_end": self.salary_break_end.time().toString("HH:mm")}
        try:
            validate_salary(config)
        except ValueError as error:
            set_feedback_state(self.salary_feedback, "error")
            self.salary_feedback.setText(str(error))
            return False
        self.salary_config = config
        self.store.write_json("salary", config)
        result = salary_snapshot(config, datetime.now())
        set_feedback_state(self.salary_feedback, "success")
        self.salary_feedback.setText(f"已保存 · 本月 {result['workdays']} 个工作日 · 每日 ¥ {result['daily']:,.2f} · 每秒 ¥ {result['per_second']:.4f}")
        self.context.refresh_overview()
        return True


    def dashboard_specs(self):
        clocks = [("countdown:" + item["id"], item["title"], (2, 2) if i == 0 else (2, 1), "purple")
                  for i, item in enumerate(self.countdowns)]
        clocks.extend((("salary", "今日已赚", (2, 1), "green"), ("clock", "现在", (1, 1), "plain")))
        return clocks

    def open_tile(self, key):
        if key == "salary":
            self.context.show_settings(self.time_settings)
        elif self.activate() and key.startswith("countdown:"):
            self._select_list_id(self.countdown_list, key.split(":", 1)[1])

    def render_tile(self, key, tile, now):
        if key == "clock":
            tile.value_label.setText(now.strftime("%H:%M:%S"))
            tile.hint_label.setText(now.strftime("%m月%d日") + " · 星期" + "一二三四五六日"[now.weekday()])
            tile.detail_label.setText("此刻，也是一个新的开始。")
            tile.open_button.setText("进入时间  →")
        elif key == "salary":
            try:
                result = salary_snapshot(self.salary_config, now)
                tile.value_label.setText(f"¥ {result['earned']:,.2f}")
                tile.title_label.setText("今日已赚" if result["day"] == now.date() else result["day"].strftime("%m月%d日班次已赚"))
                tile.hint_label.setText(result["status"] + " · " + result["detail"])
                tile.detail_label.setText(f"本班次预计 ¥ {result['daily']:,.2f}\n每秒 ¥ {result['per_second']:.4f} · 本月 {result['workdays']} 个工作日")
            except (ValueError, TypeError, KeyError):
                tile.value_label.setText("开启工资时钟")
                tile.hint_label.setText("填写月薪与工作时间")
                tile.detail_label.setText("看见每一秒的付出。仅在设置的工作时段累计。")
            tile.open_button.setText("工资设置  →")
        else:
            item = next((item for item in self.countdowns if key == "countdown:" + item["id"]), None)
            if item:
                snapshot = countdown_snapshot(item, now)
                value = snapshot["text"]
                if tile.width() < 260:
                    value = value.replace("天 ", "天\n")
                tile.value_label.setText(value)
                tile.hint_label.setText(snapshot["hint"])
                tile.detail_label.setText(snapshot["detail"])

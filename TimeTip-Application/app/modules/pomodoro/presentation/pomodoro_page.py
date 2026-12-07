"""The Pomodoro module owns its controls and timer lifecycle."""
from datetime import datetime, timedelta

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout, QWidget

from app.time_tip.presentation.page_feature import PageFeature
from app.time_tip.presentation.widgets import Card

from ..business.timer import next_period, seconds_remaining
from ..data.preferences import duration


class PomodoroModule(PageFeature):
    def create_page(self):
        self.pomodoro_mode = "work"
        self.pomodoro_running = False
        self.pomodoro_remaining = 25 * 60
        self.pomodoro_deadline = None
        page = self.wrap(self._focus_page(), scroll=True)
        self.reload_data()
        return page

    def stop(self):
        if self.pomodoro_running:
            self.toggle_focus()

    def reload_data(self):
        self.work_spin.setValue(duration(self.store, "work", 25))
        self.break_spin.setValue(duration(self.store, "break", 5))
        self.reset_focus()

    def tick(self, now):
        if self.pomodoro_running:
            self.pomodoro_remaining = seconds_remaining(self.pomodoro_deadline, now)
            if self.pomodoro_remaining <= 0:
                self.pomodoro_mode, self.pomodoro_remaining, self.pomodoro_deadline = next_period(
                    self.pomodoro_mode, self.work_spin.value(), self.break_spin.value(), now)
                text = "休息结束，开始新的专注。" if self.pomodoro_mode == "work" else "专注时段结束，休息一下吧。"
                self.notify(text)
            self._render_focus_time()

    def dashboard_specs(self):
        return (("focus", "番茄钟", (1, 1), "plain"),)

    def open_tile(self, key):
        self.activate()

    def render_tile(self, key, tile, now):
        m, sec = divmod(max(0, self.pomodoro_remaining), 60)
        tile.value_label.setText(f"{m:02d}:{sec:02d}")
        tile.hint_label.setText(("专注" if self.pomodoro_mode == "work" else "休息") + ("中" if self.pomodoro_running else " · 待开始"))
        tile.detail_label.setText(f"专注 {self.work_spin.value()} 分钟，休息 {self.break_spin.value()} 分钟。")
        tile.open_button.setText("进入番茄钟  →")

    def _focus_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 14, 8, 0)
        layout.setSpacing(14)
        title = QLabel("番茄钟")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        subtitle = QLabel("把时间切成专注而轻盈的片段。")
        subtitle.setObjectName("pageSubtitle")
        layout.addWidget(subtitle)
        timer_card = Card("focusCard")
        timer_layout = QVBoxLayout(timer_card)
        timer_layout.setContentsMargins(26, 28, 26, 28)
        self.focus_mode_label = QLabel("专注时段")
        self.focus_mode_label.setObjectName("eyebrow")
        self.focus_mode_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        timer_layout.addWidget(self.focus_mode_label)
        self.focus_time_label = QLabel("25:00")
        self.focus_time_label.setObjectName("focusTime")
        self.focus_time_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        timer_layout.addWidget(self.focus_time_label)
        controls = QHBoxLayout()
        controls.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.focus_start = QPushButton("开始专注")
        self.focus_start.setObjectName("primaryButton")
        self.focus_start.setMinimumSize(130, 44)
        self.focus_start.clicked.connect(self.toggle_focus)
        reset = QPushButton("重置")
        reset.setObjectName("secondaryButton")
        reset.setMinimumSize(90, 44)
        reset.clicked.connect(self.reset_focus)
        controls.addWidget(self.focus_start)
        controls.addSpacing(10)
        controls.addWidget(reset)
        timer_layout.addLayout(controls)
        layout.addWidget(timer_card)
        settings_card = Card()
        settings_layout = QVBoxLayout(settings_card)
        settings_layout.setContentsMargins(20, 18, 20, 18)
        settings_layout.addWidget(QLabel("时长设置", objectName="cardTitle"))
        row = QHBoxLayout()
        row.addWidget(QLabel("专注分钟"))
        self.work_spin = QSpinBox()
        self.work_spin.setRange(1, 120)
        self.work_spin.setValue(25)
        row.addWidget(self.work_spin)
        row.addSpacing(22)
        row.addWidget(QLabel("休息分钟"))
        self.break_spin = QSpinBox()
        self.break_spin.setRange(1, 60)
        self.break_spin.setValue(5)
        row.addWidget(self.break_spin)
        row.addStretch()
        save = QPushButton("应用设置")
        save.setObjectName("secondaryButton")
        save.clicked.connect(self.apply_focus_settings)
        row.addWidget(save)
        settings_layout.addLayout(row)
        layout.addWidget(settings_card)
        layout.addStretch()
        return page

    def toggle_focus(self) -> None:
        if self.pomodoro_running:
            self.pomodoro_remaining = seconds_remaining(self.pomodoro_deadline, datetime.now())
        else:
            self.pomodoro_deadline = datetime.now() + timedelta(seconds=self.pomodoro_remaining)
        self.pomodoro_running = not self.pomodoro_running
        self.work_spin.setEnabled(not self.pomodoro_running)
        self.break_spin.setEnabled(not self.pomodoro_running)
        self.focus_start.setText("暂停" if self.pomodoro_running else "继续专注")

    def reset_focus(self) -> None:
        self.pomodoro_running = False
        self.work_spin.setEnabled(True)
        self.break_spin.setEnabled(True)
        self.pomodoro_mode = "work"
        self.pomodoro_remaining = self.work_spin.value() * 60
        self.focus_start.setText("开始专注")
        self._render_focus_time()

    def apply_focus_settings(self) -> None:
        self.store.set("work", str(self.work_spin.value()))
        self.store.set("break", str(self.break_spin.value()))
        self.reset_focus()
        self.context.refresh_overview()

    def _render_focus_time(self) -> None:
        minutes, seconds = divmod(max(0, self.pomodoro_remaining), 60)
        self.focus_time_label.setText(f"{minutes:02d}:{seconds:02d}")
        self.focus_mode_label.setText("专注时段" if self.pomodoro_mode == "work" else "休息时段")



from __future__ import annotations

from datetime import datetime

from PyQt6.QtCore import QByteArray, QEasingCurve, QPoint, QPropertyAnimation, Qt, QTimer
from PyQt6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QMainWindow, QMenu, QMessageBox, QPushButton, QScrollArea, QSizeGrip, QStackedWidget, QVBoxLayout, QWidget, QSystemTrayIcon

from app.time_tip.business.services import TimeTipServices
from app.time_tip.business.registry import discover_modules
from app.time_tip.business.updater import Updater
from app.time_tip.data.store import Store
from app.time_tip.version import DISPLAY_VERSION

from .chrome import TitleBar, make_app_icon
from .layout import WIDGET_SIZES
from .module_runtime import ModuleManager, ModuleSpec
from .page_feature import CorePage, page_header, scroll_page
from .settings_page import SettingsPageMixin
from .theme import APP_NAME, apply_theme, available_themes
from .widgets import DashboardTile, ResizeHandle, WidgetGrid


class TimeTipWindow(SettingsPageMixin, QMainWindow):
    def __init__(self, store: Store | None = None, *, feature_specs=None, plugin_dir=None) -> None:
        super().__init__()
        self.store = store or Store()
        self.services = TimeTipServices(self.store)
        self.services.check_database()
        catalog = discover_modules(plugin_dir) if feature_specs is None else None
        self._feature_specs = catalog.specs if catalog is not None else tuple(feature_specs)
        self.plugin_errors = catalog.errors if catalog is not None else ()
        self._tile_owners = {}
        self._modules_ready = False
        # Apply the persisted theme before constructing widgets so every child starts
        # with the right palette; later changes reuse the same window and widgets.
        self.theme = apply_theme(QApplication.instance(), self.store.get("theme", "light"))
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(make_app_icon())
        self.setMinimumSize(860, 620)
        self.resize(1220, 830)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._load_widget_layout()
        self.tiles = {}
        self.quitting = False
        self.updater = Updater(self)
        self.updater.update_available.connect(self._on_update_available)
        self.updater.no_update.connect(self._on_no_update)
        self.updater.download_progress.connect(self._on_update_progress)
        self.updater.download_ready.connect(self._on_update_downloaded)
        self.updater.failed.connect(self._on_update_failed)
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.tray.setToolTip(APP_NAME)
        menu = QMenu(self)
        menu.addAction("显示 TimeTip", self.restore_window)
        menu.addAction("退出", self.quit_app)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason: self.restore_window() if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()

        self._build_ui()
        self._load_settings(schedule_update=True)
        module_errors = self.modules.restore()
        self._modules_ready = True
        self.modules.changed.connect(self._modules_changed)
        self._modules_changed()
        self.module_feedback.setText("\n".join(module_errors))
        self._setup_resize()
        self._start_timers()
        self._tick()

    def toggle_maximized(self):
        self.showNormal() if self.isMaximized() else self.showMaximized()

    def set_theme(self, theme_id: str) -> None:
        """Switch the theme in place; timers, pages, edits and window state survive."""
        self.theme = apply_theme(QApplication.instance(), theme_id)
        self.store.set("theme", self.theme.id)
        if hasattr(self, "title_bar"):
            self.title_bar.set_theme(self.theme)
        if hasattr(self, "theme_combo"):
            self.theme_combo.blockSignals(True)
            self.theme_combo.setCurrentIndex(max(0, self.theme_combo.findData(self.theme.id)))
            self.theme_combo.blockSignals(False)
            self.theme_description.setText(self.theme.description)
        if self._modules_ready:
            self.modules.publish("theme.changed", self.theme.id)

    def toggle_theme(self) -> None:
        ids = [theme.id for theme in available_themes()]
        current = ids.index(self.theme.id) if self.theme.id in ids else 0
        self.set_theme(ids[(current + 1) % len(ids)])

    def _setup_resize(self):
        E, C = Qt.Edge, Qt.CursorShape
        specs = [(E.LeftEdge, C.SizeHorCursor), (E.RightEdge, C.SizeHorCursor),
                 (E.TopEdge, C.SizeVerCursor), (E.BottomEdge, C.SizeVerCursor),
                 (E.LeftEdge | E.TopEdge, C.SizeFDiagCursor), (E.RightEdge | E.TopEdge, C.SizeBDiagCursor),
                 (E.LeftEdge | E.BottomEdge, C.SizeBDiagCursor), (E.RightEdge | E.BottomEdge, C.SizeFDiagCursor)]
        self.resize_handles = [ResizeHandle(self, edges, cursor) for edges, cursor in specs]
        self.geometry_timer = QTimer(self)
        self.geometry_timer.setSingleShot(True)
        self.geometry_timer.timeout.connect(self.save_window_geometry)
        geometry = self.store.get("window_geometry")
        if geometry:
            self.restoreGeometry(QByteArray.fromBase64(geometry.encode("ascii", errors="ignore")))
        self._position_handles()

    def _position_handles(self):
        if not hasattr(self, "resize_handles"):
            return
        w, h, edge, corner = self.width(), self.height(), 6, 16
        rects = [(0, corner, edge, h - corner * 2), (w-edge, corner, edge, h-corner*2),
                 (corner, 0, w-corner*2, edge), (corner, h-edge, w-corner*2, edge),
                 (0, 0, corner, corner), (w-corner, 0, corner, corner),
                 (0, h-corner, corner, corner), (w-corner, h-corner, corner, corner)]
        for handle, rect in zip(self.resize_handles, rects):
            handle.setGeometry(*rect)
            handle.setVisible(not self.isMaximized())
            handle.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_handles()
        if hasattr(self, "geometry_timer"):
            self.geometry_timer.start(500)

    def moveEvent(self, event):
        super().moveEvent(event)
        if hasattr(self, "geometry_timer"):
            self.geometry_timer.start(500)

    def save_window_geometry(self):
        self.store.set("window_geometry", bytes(self.saveGeometry().toBase64()).decode("ascii"))

    def restore_window(self) -> None:
        if self.isMinimized():
            self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def quit_app(self) -> None:
        if not self.modules.flush():
            return
        if not self.modules.request_shutdown():
            return
        if not self.modules.can_shutdown():
            return
        if not self.modules.shutdown():
            self.notify(self.modules.last_error)
            return
        self.quitting = True
        self.save_window_geometry()
        self.tray.hide()
        QApplication.quit()

    def closeEvent(self, event) -> None:
        if not self.modules.flush():
            event.ignore()
            return
        self.save_window_geometry()
        if not self.quitting and self.tray.isVisible():
            self.hide()
            event.ignore()
        elif self.modules.request_shutdown() and self.modules.can_shutdown():
            if self.modules.shutdown():
                event.accept()
            else:
                self.notify(self.modules.last_error)
                event.ignore()
        else:
            event.ignore()

    def notify(self, text: str) -> None:
        QApplication.beep()
        if self.tray.isVisible():
            self.tray.showMessage(APP_NAME, text, QSystemTrayIcon.MessageIcon.Information, 7000)
        else:
            box = QMessageBox(QMessageBox.Icon.Information, APP_NAME, text, parent=self)
            box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            box.open()
            self.notification_box = box

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("root")
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        self.title_bar = TitleBar(self)
        self.title_bar.set_theme(self.theme)
        root_layout.addWidget(self.title_bar)

        body = QWidget()
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(18, 0, 18, 18)
        body_layout.setSpacing(14)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(152)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_scroll = QScrollArea()
        sidebar_scroll.setWidgetResizable(True)
        sidebar_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sidebar_scroll.setFrameShape(QFrame.Shape.NoFrame)
        sidebar_content = QWidget()
        side_layout = QVBoxLayout(sidebar_content)
        side_layout.setContentsMargins(10, 14, 10, 14)
        side_layout.setSpacing(7)
        side_label = QLabel("工作台")
        side_label.setObjectName("sectionLabel")
        side_layout.addWidget(side_label)
        feature_navigation = QVBoxLayout()
        feature_navigation.setSpacing(7)
        side_layout.addLayout(feature_navigation)
        self.pages = QStackedWidget()
        self.modules = ModuleManager(self, self.pages, feature_navigation)
        core = (
            ModuleSpec("dashboard", "概览", lambda context: CorePage(context, self._dashboard_page),
                       required=True, order=0),
            ModuleSpec("settings", "设置", lambda context: CorePage(context, self._settings_page),
                       required=True, order=900),
        )
        for spec in sorted((*core, *self._feature_specs), key=lambda spec: spec.order):
            self.modules.register(spec)
        side_layout.addStretch()
        hint = QLabel(f"私人效率工具 {DISPLAY_VERSION}\n数据默认保存在本机")
        hint.setObjectName("sideHint")
        side_layout.addWidget(hint)
        sidebar_scroll.setWidget(sidebar_content)
        sidebar_layout.addWidget(sidebar_scroll)
        body_layout.addWidget(sidebar)

        for spec in core:
            self.modules.prepare(spec.id)
        body_layout.addWidget(self.pages, 1)
        root_layout.addWidget(body, 1)
        self.setCentralWidget(root)
        self.modules.entries["dashboard"].button.setChecked(True)

    def _modules_changed(self):
        if not self._modules_ready:
            return
        features = self.modules.active_features()
        self._fill_contributions(self.overview_actions_layout,
                                 (w for feature in features for w in feature.overview_actions()))
        self._fill_contributions(self.module_contributions_layout,
                                 (w for feature in features for w in feature.settings_widgets()))
        self._refresh_overview()
        self._refresh_module_settings()

    @staticmethod
    def _fill_contributions(layout, widgets):
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().hide()
        for widget in widgets:
            layout.addWidget(widget)
            widget.show()

    def _refresh_overview(self):
        self._rebuild_dashboard()
        self._refresh_widget_settings()
        self._render_overview_caption(datetime.now())

    def _load_widget_layout(self):
        saved = self.store.read_json("widgets", {})
        self.widget_config = saved if isinstance(saved, dict) else {}

    def _render_overview_caption(self, now):
        captions = [feature.overview_caption(now) for feature in self.modules.active_features()]
        caption = " · ".join(filter(None, captions))
        self.day_label.setText(caption)
        self.day_label.setVisible(bool(caption))

    def show_module_settings(self, widget):
        if self.modules.navigate("settings"):
            page = self.modules.entries["settings"].page
            page.ensureWidgetVisible(widget)

    _scroll_page = staticmethod(scroll_page)
    _page_header = staticmethod(page_header)

    def _dashboard_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 14, 8, 0)
        layout.setSpacing(14)
        header = QHBoxLayout()
        welcome = QVBoxLayout()
        welcome.addWidget(QLabel("概览", objectName="pageTitle"))
        self.day_label = QLabel("", objectName="pageSubtitle")
        welcome.addWidget(self.day_label)
        header.addLayout(welcome, 1)
        self.overview_actions_layout = QHBoxLayout()
        header.addLayout(self.overview_actions_layout)
        self.edit_layout_button = QPushButton("编辑布局", objectName="secondaryButton")
        self.edit_layout_button.setCheckable(True)
        self.edit_layout_button.toggled.connect(self._toggle_layout_editing)
        header.addWidget(self.edit_layout_button)
        layout.addLayout(header)
        self.layout_hint = QLabel("拖动组件调整位置，点击右上角 ··· 调整大小、顺序或隐藏；隐藏的组件可在设置中恢复。", objectName="pageSubtitle")
        self.layout_hint.setWordWrap(True)
        self.layout_hint.hide()
        layout.addWidget(self.layout_hint)
        self.grid = WidgetGrid()
        self.grid.tileMoved.connect(lambda key, target: self._change_widget(key, "move_to", target))
        self.dashboard_scroll = self._scroll_page(self.grid)
        layout.addWidget(self.dashboard_scroll, 1)
        footer = QHBoxLayout()
        footer.addWidget(QLabel("按你的节奏，安排每一格。", objectName="cardHint"))
        footer.addStretch()
        self.size_grip = QSizeGrip(self)
        self.size_grip.setToolTip("拖动调整窗口大小")
        footer.addWidget(self.size_grip)
        layout.addLayout(footer)
        return page

    def _widget_specs(self):
        self._tile_owners = {}
        specs = []
        for feature in self.modules.active_features():
            for spec in feature.dashboard_specs():
                if spec[0] not in self._tile_owners:
                    self._tile_owners[spec[0]] = feature
                    specs.append(spec)
        return specs

    def _widget_state(self, key, size):
        state = self.widget_config.get(key, {})
        if not isinstance(state, dict):
            state = {}
        if not isinstance(state.get("size"), (list, tuple)) or tuple(state["size"]) not in WIDGET_SIZES:
            state["size"] = list(size)
        state.setdefault("visible", True)
        state.setdefault("order", 10000)
        if not isinstance(state["order"], (float, int)):
            state["order"] = 10000
        self.widget_config[key] = state
        return state

    def _ordered_specs(self):
        specs = self._widget_specs()
        return sorted(specs, key=lambda spec: self._widget_state(spec[0], spec[2])["order"])

    def _rebuild_dashboard(self):
        # Reuse existing tiles so reorder and resize operations animate in place.
        previous = self.tiles
        self.tiles = {}
        for key, title, default_size, tone in self._ordered_specs():
            state = self._widget_state(key, default_size)
            if not state["visible"]:
                continue
            tile = previous.pop(key, None)
            if tile is None:
                tile = DashboardTile(key, title, tuple(state["size"]), tone)
                tile.changed.connect(self._change_widget)
                tile.opened.connect(self._open_widget)
            else:
                tile.update_spec(title, tuple(state["size"]), tone)
            tile.set_editing(self.edit_layout_button.isChecked())
            self.tiles[key] = tile
        for tile in previous.values():
            tile.hide()
            tile.deleteLater()
        self.grid.set_tiles(list(self.tiles.values()))
        self._render_dashboard(datetime.now())

    def _toggle_layout_editing(self, editing):
        self.edit_layout_button.setText("完成布局" if editing else "编辑布局")
        self.layout_hint.setVisible(editing)
        self.grid.set_editing(editing)
        for tile in self.tiles.values():
            tile.set_editing(editing)

    def _change_widget(self, key, action, value):
        state = self.widget_config[key]
        if action == "size" and tuple(value) in WIDGET_SIZES:
            state["size"] = list(value)
        elif action == "visible":
            state["visible"] = bool(value)
        elif action == "move":
            keys = [spec[0] for spec in self._ordered_specs()]
            index = keys.index(key)
            target = max(0, min(len(keys) - 1, index + value))
            keys[index], keys[target] = keys[target], keys[index]
            for order, item_key in enumerate(keys):
                self.widget_config[item_key]["order"] = order
        elif action == "move_to":
            keys = [spec[0] for spec in self._ordered_specs()]
            if key in keys:
                keys.remove(key)
                target = max(0, min(len(keys), int(value)))
                keys.insert(target, key)
                for order, item_key in enumerate(keys):
                    self.widget_config[item_key]["order"] = order
        self.store.write_json("widgets", self.widget_config)
        self._rebuild_dashboard()
        self._refresh_widget_settings()

    def _open_widget(self, key):
        owner = self._tile_owners.get(key)
        if owner is not None:
            owner.open_tile(key)

    def _render_dashboard(self, now):
        for key, tile in self.tiles.items():
            owner = self._tile_owners.get(key)
            if owner is not None:
                owner.render_tile(key, tile, now)

    def _start_timers(self) -> None:
        timer = QTimer(self)
        timer.timeout.connect(self._tick)
        timer.start(1000)
        self.timer = timer

    def _tick(self) -> None:
        now = datetime.now()
        self._render_overview_caption(now)
        self.modules.tick(now)
        self._render_dashboard(now)

    def _switch_page(self, index: int) -> None:
        entry = self.modules.entry_at(index)
        if entry is None or not entry.enabled or not entry.visible:
            return
        current = self.pages.currentIndex()
        if index == current:
            return
        previous = self.modules.entry_at(current)
        if previous and previous.enabled:
            previous.instance.hidden()
        direction = 1 if index > current else -1
        self.pages.setCurrentIndex(index)
        page = self.pages.currentWidget()
        if page is not None:
            if hasattr(self, "_page_animation"):
                self._page_animation.stop()
            page.raise_()
            page.move(self.pages.width() * direction, 0)
            animation = QPropertyAnimation(page, b"pos", self)
            animation.setDuration(240)
            animation.setEasingCurve(QEasingCurve.Type.OutCubic)
            animation.setStartValue(page.pos())
            animation.setEndValue(QPoint(0, 0))
            self._page_animation = animation
            animation.start()
        for candidate in self.modules.entries.values():
            candidate.button.setChecked(candidate is entry)
        entry.instance.shown()



"""Common presentation helpers for independently owned Qt pages."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel, QFrame, QScrollArea, QVBoxLayout, QWidget

from .module_runtime import FeatureModule


def scroll_page(page):
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setWidget(page)
    return scroll


def page_header(layout, title, subtitle):
    layout.addWidget(QLabel(title, objectName="pageTitle"))
    label = QLabel(subtitle, objectName="pageSubtitle")
    label.setWordWrap(True)
    layout.addWidget(label)


def select_list_id(widget, item_id):
    for row in range(widget.count()):
        if widget.item(row).data(Qt.ItemDataRole.UserRole) == item_id:
            widget.setCurrentRow(row)
            return


class PageFeature(QWidget, FeatureModule):
    def __init__(self, context):
        QWidget.__init__(self)
        FeatureModule.__init__(self, context)
        self.store = context.store

    @property
    def theme(self):
        return self.context.theme

    def wrap(self, page, *, scroll=False):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(scroll_page(page) if scroll else page)
        return self

    def activate(self):
        return self.context.navigate()

    def notify(self, text):
        self.context.notify(text)

    def _rebuild_dashboard(self):
        self.context.refresh_overview()

    _page_header = staticmethod(page_header)
    _scroll_page = staticmethod(scroll_page)
    _select_list_id = staticmethod(select_list_id)


class CorePage(FeatureModule):
    def __init__(self, context, builder):
        super().__init__(context)
        self.builder = builder

    def create_page(self):
        return self.builder()

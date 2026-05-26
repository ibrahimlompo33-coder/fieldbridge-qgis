# -*- coding: utf-8 -*-
"""
KoboToolbox FieldBridge -- Main dialog.
Assembles Auth, Forms, Import and Settings tabs into a QTabWidget.

Copyright (C) 2026 LOMPO Ibrahim
License: GNU GPL v2
"""

import logging

try:
    from qgis.PyQt.QtWidgets import (
        QDialog, QVBoxLayout, QTabWidget,
        QDialogButtonBox, QSizePolicy,
    )
    from qgis.PyQt.QtCore import Qt
    from qgis.PyQt.QtGui import QIcon
    QT_AVAILABLE = True
except ImportError:
    QT_AVAILABLE = False

from .auth_tab     import AuthTab
from .forms_tab    import FormsTab
from .import_tab   import ImportTab
from .settings_tab import SettingsTab
from ..core.sync_manager import SyncManager

log = logging.getLogger("KoboToolbox FieldBridge.dialog")

DIALOG_TITLE  = "KoboToolbox FieldBridge — KoboToolbox / ODK Central"
DIALOG_WIDTH  = 560
DIALOG_HEIGHT = 520


class FieldBridgeDialog(QDialog):
    """
    Main plugin dialog.
    Tab order: Auth → Forms → Import → Settings.
    Inter-tab wiring via Qt signals.
    """

    def __init__(self, iface=None, parent=None):
        super().__init__(parent or (iface.mainWindow() if iface else None))
        self._iface = iface
        self._sync  = SyncManager(self)
        self._setup_ui()
        self._wire_signals()

    # ── UI ────────────────────────────────────────────────────────────────────

    def _setup_ui(self):
        self.setWindowTitle(DIALOG_TITLE)
        self.setMinimumSize(DIALOG_WIDTH, DIALOG_HEIGHT)
        self.resize(DIALOG_WIDTH, DIALOG_HEIGHT)
        self.setSizeGripEnabled(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)

        # Tabs
        self._tabs = QTabWidget()
        self._tab_auth     = AuthTab()
        self._tab_forms    = FormsTab()
        self._tab_import   = ImportTab(self._sync, self._iface)
        self._tab_settings = SettingsTab(self._sync)

        self._tabs.addTab(self._tab_auth,     "① Auth")
        self._tabs.addTab(self._tab_forms,    "② Forms")
        self._tabs.addTab(self._tab_import,   "③ Import")
        self._tabs.addTab(self._tab_settings, "⚙ Settings")

        # Lock Forms/Import/Settings until connected
        self._tabs.setTabEnabled(1, False)
        self._tabs.setTabEnabled(2, False)
        self._tabs.setTabEnabled(3, False)

        root.addWidget(self._tabs)

        # Close button
        btn_box = QDialogButtonBox(QDialogButtonBox.Close)
        btn_box.rejected.connect(self.close)
        root.addWidget(btn_box)

    # ── Signal wiring ─────────────────────────────────────────────────────────

    def _wire_signals(self):
        # Auth → unlock Forms tab
        self._tab_auth.connected.connect(self._on_connected)

        # Forms → populate Import tab
        self._tab_forms.form_selected.connect(self._on_form_selected)

        # Import → optional zoom
        self._tab_import.layer_imported.connect(self._on_layer_imported)

        # Settings auto-refresh
        self._tab_settings.settings_changed.connect(self._on_settings_changed)

    # ── Slots ─────────────────────────────────────────────────────────────────

    def _on_connected(self, source: str, client):
        self._tab_forms.set_client(source, client)
        self._tab_import.set_client(source, client)
        self._tabs.setTabEnabled(1, True)
        self._tabs.setTabEnabled(3, True)
        self._tabs.setCurrentIndex(1)

    def _on_form_selected(
        self, source: str, form_meta: dict, geo_field: str, geo_type: str
    ):
        self._tab_import.set_form(source, form_meta, geo_field, geo_type)
        self._tabs.setTabEnabled(2, True)
        self._tabs.setCurrentIndex(2)

    def _on_layer_imported(self, layer):
        if self._iface and self._tab_settings.zoom_after_import():
            self._iface.mapCanvas().setExtent(layer.extent())
            self._iface.mapCanvas().refresh()

    def _on_settings_changed(self):
        pass  # reserved for future reactive settings

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def closeEvent(self, event):
        self._sync.stop_all()
        super().closeEvent(event)

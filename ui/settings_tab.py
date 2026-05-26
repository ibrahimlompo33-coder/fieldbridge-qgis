# -*- coding: utf-8 -*-
"""
KoboToolbox FieldBridge -- Settings tab.
Auto-refresh interval, network proxy, output format preferences.

Copyright (C) 2026 LOMPO Ibrahim
License: GNU GPL v2
"""

import logging

try:
    from qgis.PyQt.QtWidgets import (
        QWidget, QVBoxLayout, QFormLayout, QHBoxLayout,
        QLabel, QSpinBox, QCheckBox, QComboBox,
        QPushButton, QGroupBox, QLineEdit, QSizePolicy,
    )
    from qgis.PyQt.QtCore import pyqtSignal
    from qgis.core import QgsSettings
    QT_AVAILABLE = True
except ImportError:
    QT_AVAILABLE = False

log = logging.getLogger("KoboToolbox FieldBridge.settings_tab")

SETTINGS_NS = "FieldBridge"


class SettingsTab(QWidget):
    """
    Tab 4 — Settings.
    - Auto-refresh: enable + interval (minutes)
    - Output: layer name template, CRS
    - Proxy: override for corporate environments
    """

    settings_changed = pyqtSignal()

    def __init__(self, sync_manager=None, parent=None):
        super().__init__(parent)
        self._sync = sync_manager
        self._setup_ui()
        self._restore()

    # ── UI ────────────────────────────────────────────────────────────────────

    def _setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        # ── Auto-refresh ──────────────────────────────────────────────────────
        refresh_box  = QGroupBox("Auto-refresh")
        refresh_form = QFormLayout(refresh_box)

        self._chk_autorefresh = QCheckBox("Enable auto-refresh")
        self._chk_autorefresh.toggled.connect(self._on_autorefresh_toggled)
        refresh_form.addRow(self._chk_autorefresh)

        self._spin_interval = QSpinBox()
        self._spin_interval.setRange(1, 1440)
        self._spin_interval.setValue(15)
        self._spin_interval.setSuffix(" min")
        self._spin_interval.setEnabled(False)
        refresh_form.addRow("Refresh interval:", self._spin_interval)

        self._lbl_refresh_note = QLabel(
            "<i>Auto-refresh appends new submissions to the existing layer "
            "without reloading. Requires the form layer to be present in the "
            "current QGIS project.</i>"
        )
        self._lbl_refresh_note.setWordWrap(True)
        refresh_form.addRow(self._lbl_refresh_note)

        root.addWidget(refresh_box)

        # ── Output preferences ────────────────────────────────────────────────
        output_box  = QGroupBox("Output layer")
        output_form = QFormLayout(output_box)

        self._name_template = QLineEdit()
        self._name_template.setPlaceholderText("{form_name}_{date}")
        self._name_template.setToolTip(
            "Tokens: {form_name}, {date}, {source}. "
            "Leave empty to use the form name."
        )
        output_form.addRow("Layer name template:", self._name_template)

        self._combo_crs = QComboBox()
        self._combo_crs.addItem("EPSG:4326 — WGS 84 (default)", "EPSG:4326")
        self._combo_crs.addItem("EPSG:32630 — UTM Zone 30N (West Africa)", "EPSG:32630")
        self._combo_crs.addItem("EPSG:32631 — UTM Zone 31N", "EPSG:32631")
        self._combo_crs.addItem("EPSG:32632 — UTM Zone 32N", "EPSG:32632")
        self._combo_crs.addItem("EPSG:3857 — Web Mercator", "EPSG:3857")
        output_form.addRow("Output CRS:", self._combo_crs)

        self._chk_zoom = QCheckBox("Zoom to layer after import")
        self._chk_zoom.setChecked(True)
        output_form.addRow(self._chk_zoom)

        root.addWidget(output_box)

        # ── Network / Proxy ───────────────────────────────────────────────────
        proxy_box  = QGroupBox("Network proxy (optional)")
        proxy_form = QFormLayout(proxy_box)

        self._chk_proxy = QCheckBox("Use custom proxy")
        self._chk_proxy.toggled.connect(self._on_proxy_toggled)
        proxy_form.addRow(self._chk_proxy)

        self._proxy_host = QLineEdit()
        self._proxy_host.setPlaceholderText("proxy.example.org")
        self._proxy_host.setEnabled(False)
        proxy_form.addRow("Host:", self._proxy_host)

        self._proxy_port = QSpinBox()
        self._proxy_port.setRange(1, 65535)
        self._proxy_port.setValue(8080)
        self._proxy_port.setEnabled(False)
        proxy_form.addRow("Port:", self._proxy_port)

        root.addWidget(proxy_box)

        # ── Save button ───────────────────────────────────────────────────────
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self._btn_save = QPushButton("Save settings")
        self._btn_save.setFixedHeight(34)
        self._btn_save.clicked.connect(self._save)
        btn_row.addWidget(self._btn_save)
        root.addLayout(btn_row)

        self._lbl_status = QLabel("")
        root.addWidget(self._lbl_status)
        root.addStretch()

    # ── Slots ─────────────────────────────────────────────────────────────────

    def _on_autorefresh_toggled(self, checked: bool):
        self._spin_interval.setEnabled(checked)

    def _on_proxy_toggled(self, checked: bool):
        self._proxy_host.setEnabled(checked)
        self._proxy_port.setEnabled(checked)

    def _save(self):
        s = QgsSettings()
        s.setValue(f"{SETTINGS_NS}/autorefresh",       self._chk_autorefresh.isChecked())
        s.setValue(f"{SETTINGS_NS}/refresh_interval",  self._spin_interval.value())
        s.setValue(f"{SETTINGS_NS}/name_template",     self._name_template.text().strip())
        s.setValue(f"{SETTINGS_NS}/output_crs",        self._combo_crs.currentData())
        s.setValue(f"{SETTINGS_NS}/zoom_to_layer",     self._chk_zoom.isChecked())
        s.setValue(f"{SETTINGS_NS}/use_proxy",         self._chk_proxy.isChecked())
        s.setValue(f"{SETTINGS_NS}/proxy_host",        self._proxy_host.text().strip())
        s.setValue(f"{SETTINGS_NS}/proxy_port",        self._proxy_port.value())
        self._lbl_status.setText(
            '<span style="color:#2E7D32;font-weight:bold;">Settings saved.</span>'
        )
        self.settings_changed.emit()

    def _restore(self):
        s = QgsSettings()
        self._chk_autorefresh.setChecked(
            s.value(f"{SETTINGS_NS}/autorefresh", False, type=bool))
        self._spin_interval.setValue(
            s.value(f"{SETTINGS_NS}/refresh_interval", 15, type=int))
        self._name_template.setText(
            s.value(f"{SETTINGS_NS}/name_template", "", type=str))

        crs = s.value(f"{SETTINGS_NS}/output_crs", "EPSG:4326", type=str)
        idx = self._combo_crs.findData(crs)
        if idx >= 0:
            self._combo_crs.setCurrentIndex(idx)

        self._chk_zoom.setChecked(
            s.value(f"{SETTINGS_NS}/zoom_to_layer", True, type=bool))
        self._chk_proxy.setChecked(
            s.value(f"{SETTINGS_NS}/use_proxy", False, type=bool))
        self._proxy_host.setText(
            s.value(f"{SETTINGS_NS}/proxy_host", "", type=str))
        self._proxy_port.setValue(
            s.value(f"{SETTINGS_NS}/proxy_port", 8080, type=int))

        # Trigger enabled states
        self._on_autorefresh_toggled(self._chk_autorefresh.isChecked())
        self._on_proxy_toggled(self._chk_proxy.isChecked())

    # ── Public accessors ──────────────────────────────────────────────────────

    def autorefresh_enabled(self) -> bool:
        return self._chk_autorefresh.isChecked()

    def refresh_interval(self) -> int:
        return self._spin_interval.value()

    def output_crs(self) -> str:
        return self._combo_crs.currentData() or "EPSG:4326"

    def zoom_after_import(self) -> bool:
        return self._chk_zoom.isChecked()

    def layer_name(self, form_name: str, source: str) -> str:
        from datetime import date
        tmpl = self._name_template.text().strip()
        if not tmpl:
            return form_name
        return tmpl.format(
            form_name=form_name,
            source=source,
            date=date.today().strftime("%Y%m%d"),
        )

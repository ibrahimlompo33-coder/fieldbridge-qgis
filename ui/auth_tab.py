# -*- coding: utf-8 -*-
"""
KoboToolbox FieldBridge -- Auth tab.
Handles server selection and credential input for Kobo and ODK Central.

Copyright (C) 2026 LOMPO Ibrahim
License: GNU GPL v2
"""

import logging
from typing import Optional

try:
    from qgis.PyQt.QtWidgets import (
        QWidget, QVBoxLayout, QHBoxLayout, QFormLayout,
        QLabel, QLineEdit, QComboBox, QPushButton,
        QGroupBox, QRadioButton, QSizePolicy, QAction,
    )
    from qgis.PyQt.QtCore import Qt, pyqtSignal, QThread, pyqtSlot
    from qgis.PyQt.QtGui import QIcon
    from qgis.core import QgsSettings
    QT_AVAILABLE = True
except ImportError:
    QT_AVAILABLE = False

from ..api.kobo_client import KoboClient, KNOWN_SERVERS
from ..api.odk_client  import ODKClient
from ..api.base_client import FieldBridgeAuthError, FieldBridgeNetworkError

log = logging.getLogger("KoboToolbox FieldBridge.auth_tab")
SETTINGS_NS = "FieldBridge"


class ConnectWorker(QThread):
    """Background auth thread — prevents UI freeze on slow servers."""
    success = pyqtSignal(str, object)   # source, client
    failure = pyqtSignal(str)           # error message

    def __init__(self, source, client):
        super().__init__()
        self._source = source
        self._client = client

    def run(self):
        try:
            if self._source == "kobo":
                profile  = self._client.test_connection()
                username = profile.get("username", "unknown")
                self.success.emit(f"Connected as {username}", self._client)
            else:
                info = self._client.test_connection()
                name = info.get("displayName", "unknown")
                self.success.emit(f"Connected as {name}", self._client)
        except FieldBridgeAuthError as e:
            self.failure.emit(f"Authentication failed: {e}")
        except FieldBridgeNetworkError as e:
            self.failure.emit(f"Network error: {e}")
        except Exception as e:
            self.failure.emit(f"Unexpected error: {e}")


class AuthTab(QWidget):
    """
    Tab 1 — Authentication.
    Improvements:
      - Background thread (no UI freeze)
      - Spinner label during connect
      - Show/hide toggle on all password fields
      - Enter key triggers connect
      - Source-aware credential persistence
    """

    connected = pyqtSignal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._worker: Optional[ConnectWorker] = None
        self._setup_ui()
        self._restore_settings()

    # ── UI ────────────────────────────────────────────────────────────────────

    def _setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        # Source selector
        src_box = QGroupBox("Data source")
        src_lay = QHBoxLayout(src_box)
        self._rb_kobo = QRadioButton("KoboToolbox")
        self._rb_odk  = QRadioButton("ODK Central")
        self._rb_kobo.setChecked(True)
        src_lay.addWidget(self._rb_kobo)
        src_lay.addWidget(self._rb_odk)
        src_lay.addStretch()
        self._rb_kobo.toggled.connect(self._on_source_changed)
        root.addWidget(src_box)

        # ── Kobo ─────────────────────────────────────────────────────────────
        self._kobo_group = QGroupBox("KoboToolbox credentials")
        kf = QFormLayout(self._kobo_group)
        kf.setLabelAlignment(Qt.AlignRight)

        self._kobo_server = QComboBox()
        self._kobo_server.setEditable(True)
        for name, url in KNOWN_SERVERS.items():
            self._kobo_server.addItem(name, url)
        self._kobo_server.currentIndexChanged.connect(self._on_kobo_server_changed)
        kf.addRow("Server:", self._kobo_server)

        self._kobo_url = QLineEdit()
        self._kobo_url.setPlaceholderText("https://kf.kobotoolbox.org")
        self._kobo_url.setToolTip("Base URL of your KoboToolbox instance")
        kf.addRow("URL:", self._kobo_url)

        self._kobo_token = QLineEdit()
        self._kobo_token.setPlaceholderText("Paste your API token here")
        self._kobo_token.setEchoMode(QLineEdit.Password)
        self._kobo_token.setToolTip(
            "Found in KoboToolbox: Account → Security → API Key"
        )
        self._kobo_token.returnPressed.connect(self._on_connect)
        self._add_show_hide(self._kobo_token)
        kf.addRow("API Token:", self._kobo_token)

        root.addWidget(self._kobo_group)

        # ── ODK ──────────────────────────────────────────────────────────────
        self._odk_group = QGroupBox("ODK Central credentials")
        of = QFormLayout(self._odk_group)
        of.setLabelAlignment(Qt.AlignRight)

        self._odk_url = QLineEdit()
        self._odk_url.setPlaceholderText("https://your-odk-server.org")
        self._odk_url.setToolTip("Base URL of your ODK Central instance")
        of.addRow("Server URL:", self._odk_url)

        self._odk_email = QLineEdit()
        self._odk_email.setPlaceholderText("admin@example.org")
        of.addRow("Email:", self._odk_email)

        self._odk_password = QLineEdit()
        self._odk_password.setEchoMode(QLineEdit.Password)
        self._odk_password.setPlaceholderText("••••••••")
        self._odk_password.returnPressed.connect(self._on_connect)
        self._add_show_hide(self._odk_password)
        of.addRow("Password:", self._odk_password)

        self._odk_group.setVisible(False)
        root.addWidget(self._odk_group)

        # ── Connect row ───────────────────────────────────────────────────────
        btn_row = QHBoxLayout()
        self._btn_connect = QPushButton("Connect")
        self._btn_connect.setFixedHeight(34)
        self._btn_connect.setFixedWidth(130)
        self._btn_connect.clicked.connect(self._on_connect)
        btn_row.addWidget(self._btn_connect)

        self._lbl_spinner = QLabel("")
        self._lbl_spinner.setVisible(False)
        btn_row.addWidget(self._lbl_spinner)
        btn_row.addStretch()
        root.addLayout(btn_row)

        self._lbl_status = QLabel("")
        self._lbl_status.setWordWrap(True)
        root.addWidget(self._lbl_status)

        root.addStretch()
        self._on_kobo_server_changed(0)

    # ── Show/hide password toggle ─────────────────────────────────────────────

    @staticmethod
    def _add_show_hide(line_edit: "QLineEdit"):
        """Inject a show/hide eye icon action into a password QLineEdit."""
        action = QAction(line_edit)
        action.setText("Show")
        action.setCheckable(True)
        line_edit.addAction(action, QLineEdit.TrailingPosition)

        def _toggle(checked):
            action.setText("Hide" if checked else "Show")
            line_edit.setEchoMode(
                QLineEdit.Normal if checked else QLineEdit.Password
            )

        action.toggled.connect(_toggle)

    # ── Slots ─────────────────────────────────────────────────────────────────

    def _on_source_changed(self, kobo_checked: bool):
        self._kobo_group.setVisible(kobo_checked)
        self._odk_group.setVisible(not kobo_checked)
        self._lbl_status.setText("")

    def _on_kobo_server_changed(self, idx: int):
        url = self._kobo_server.itemData(idx)
        if url:
            self._kobo_url.setText(url)

    def _on_connect(self):
        if self._worker and self._worker.isRunning():
            return

        self._btn_connect.setEnabled(False)
        self._lbl_spinner.setText("Connecting…")
        self._lbl_spinner.setVisible(True)
        self._lbl_status.setText("")

        try:
            if self._rb_kobo.isChecked():
                url   = self._kobo_url.text().strip()
                token = self._kobo_token.text().strip()
                if not url or not token:
                    self._set_status("Please fill in server URL and API token.", ok=False)
                    self._reset_btn()
                    return
                client = KoboClient(url, token)
                source = "kobo"
            else:
                url      = self._odk_url.text().strip()
                email    = self._odk_email.text().strip()
                password = self._odk_password.text()
                if not url or not email or not password:
                    self._set_status("Please fill in all ODK Central fields.", ok=False)
                    self._reset_btn()
                    return
                client = ODKClient(url, email, password)
                source = "odk"

            self._worker = ConnectWorker(source, client)
            self._worker.success.connect(self._on_connect_success)
            self._worker.failure.connect(self._on_connect_failure)
            self._worker.finished.connect(self._reset_btn)
            self._worker.start()

        except Exception as e:
            self._set_status(f"Error: {e}", ok=False)
            self._reset_btn()

    @pyqtSlot(str, object)
    def _on_connect_success(self, msg: str, client):
        self._set_status(msg, ok=True)
        self._save_settings()
        source = "kobo" if self._rb_kobo.isChecked() else "odk"
        self.connected.emit(source, client)

    @pyqtSlot(str)
    def _on_connect_failure(self, msg: str):
        self._set_status(msg, ok=False)

    def _reset_btn(self):
        self._btn_connect.setEnabled(True)
        self._lbl_spinner.setVisible(False)

    # ── Status ────────────────────────────────────────────────────────────────

    def _set_status(self, msg: str, ok: bool = True):
        color = "#2E7D32" if ok else "#C62828"
        self._lbl_status.setText(
            f'<span style="color:{color};font-weight:bold;">{msg}</span>'
        )

    # ── Settings ──────────────────────────────────────────────────────────────

    def _save_settings(self):
        s = QgsSettings()
        s.setValue(f"{SETTINGS_NS}/kobo_url",   self._kobo_url.text().strip())
        s.setValue(f"{SETTINGS_NS}/kobo_token", self._kobo_token.text().strip())
        s.setValue(f"{SETTINGS_NS}/odk_url",    self._odk_url.text().strip())
        s.setValue(f"{SETTINGS_NS}/odk_email",  self._odk_email.text().strip())
        s.setValue(f"{SETTINGS_NS}/source",
                   "kobo" if self._rb_kobo.isChecked() else "odk")

    def _restore_settings(self):
        s = QgsSettings()
        if s.value(f"{SETTINGS_NS}/source", "kobo") == "odk":
            self._rb_odk.setChecked(True)
        kobo_url = s.value(f"{SETTINGS_NS}/kobo_url", "")
        if kobo_url:
            self._kobo_url.setText(kobo_url)
        self._kobo_token.setText(s.value(f"{SETTINGS_NS}/kobo_token", ""))
        self._odk_url.setText(s.value(f"{SETTINGS_NS}/odk_url", ""))
        self._odk_email.setText(s.value(f"{SETTINGS_NS}/odk_email", ""))

    def active_client(self):
        source = "kobo" if self._rb_kobo.isChecked() else "odk"
        return source, None

    def is_connected(self) -> bool:
        return False

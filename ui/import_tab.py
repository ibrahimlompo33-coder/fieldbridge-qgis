# -*- coding: utf-8 -*-
"""
KoboToolbox FieldBridge -- Import tab.
UX improvements:
  - Clear log button
  - Human-readable form label
  - Summary banner after successful import
  - Retry after error
  - Progress % label beside bar

Copyright (C) 2026 LOMPO Ibrahim
License: GNU GPL v2
"""

import logging
from typing import Optional, Dict

try:
    from qgis.PyQt.QtWidgets import (
        QWidget, QVBoxLayout, QHBoxLayout, QFormLayout,
        QLabel, QPushButton, QDateEdit, QCheckBox,
        QProgressBar, QGroupBox, QTextEdit, QSizePolicy,
        QFrame, QLineEdit, QFileDialog,
    )
    from qgis.PyQt.QtCore import Qt, QDate, pyqtSignal, QThread, pyqtSlot
    from qgis.core import QgsProject, QgsVectorLayer
    QT_AVAILABLE = True
except ImportError:
    QT_AVAILABLE = False

from ..core.layer_builder import LayerBuilder
from ..core.sync_manager  import SyncManager
from ..api.base_client    import FieldBridgeError

log = logging.getLogger("KoboToolbox FieldBridge.import_tab")


class ImportWorker(QThread):
    progress = pyqtSignal(int, int)
    log_msg  = pyqtSignal(str)
    finished = pyqtSignal(object)
    error    = pyqtSignal(str)

    def __init__(self, source, client, form_meta,
                 geo_field, geo_type, date_start=None, date_end=None,
                 schema_fields=None, output_gpkg=None):
        super().__init__()
        self._source        = source
        self._client        = client
        self._form          = form_meta
        self._geo_field     = geo_field
        self._geo_type      = geo_type
        self._date_start    = date_start
        self._date_end      = date_end
        self._schema_fields = schema_fields or []
        self._output_gpkg   = output_gpkg

    def run(self):
        try:
            form_name = self._form.get("name") or self._form.get("xmlFormId") or "FieldBridge"
            form_id   = self._form.get("uid") or self._form.get("xmlFormId", "")
            self.log_msg.emit(f"Form  : {form_name}")
            self.log_msg.emit(f"Field : {self._geo_field} [{self._geo_type}]")
            self.log_msg.emit(
                f"Period: {self._date_start or 'all'} → {self._date_end or 'now'}"
            )
            self.log_msg.emit("Fetching submissions…")

            if self._source == "kobo":
                batches = self._client.get_submissions(
                    form_id, date_start=self._date_start, date_end=self._date_end
                )
            else:
                project_id = self._form.get("_project_id")
                batches = self._client.get_submissions(
                    project_id, form_id,
                    date_start=self._date_start, date_end=self._date_end,
                )

            builder = LayerBuilder(
                form_name=form_name,
                schema_fields=self._schema_fields,
                output_gpkg=self._output_gpkg or None,
            )
            layer   = builder.build(
                batches, self._geo_field, self._geo_type,
                progress_callback=self._on_progress,
            )
            if layer:
                self.log_msg.emit(f"Done — {layer.featureCount()} features imported.")
            else:
                self.log_msg.emit("No valid GPS features found in submissions.")
            self.finished.emit(layer)

        except FieldBridgeError as e:
            self.error.emit(str(e))
        except Exception as e:
            self.error.emit(f"Unexpected error: {e}")

    def _on_progress(self, current: int, total: int):
        self.progress.emit(current, total)


class ImportTab(QWidget):
    """Tab 3 — Import configuration."""

    layer_imported = pyqtSignal(object)

    def __init__(self, sync_manager: SyncManager, iface=None, parent=None):
        super().__init__(parent)
        self._sync   = sync_manager
        self._iface  = iface
        self._source = "kobo"
        self._client = None
        self._form_meta: Optional[Dict] = None
        self._geo_field = ""
        self._geo_type  = ""
        self._worker: Optional[ImportWorker] = None
        self._setup_ui()

    def _setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(8)

        # Form info banner
        self._banner = QFrame()
        self._banner.setFrameShape(QFrame.StyledPanel)
        self._banner.setStyleSheet(
            "QFrame { background: #E3F2FD; border: 1px solid #90CAF9; border-radius: 4px; }"
        )
        banner_lay = QVBoxLayout(self._banner)
        banner_lay.setContentsMargins(10, 8, 10, 8)
        self._lbl_form = QLabel("<i>No form selected — go to ② Forms tab</i>")
        self._lbl_form.setWordWrap(True)
        banner_lay.addWidget(self._lbl_form)
        root.addWidget(self._banner)

        # Date filter
        date_box  = QGroupBox("Date filter  (submission time)")
        date_form = QFormLayout(date_box)
        self._chk_date = QCheckBox("Enable date filter")
        self._chk_date.toggled.connect(self._on_date_filter_toggled)
        date_form.addRow(self._chk_date)
        self._date_start = QDateEdit()
        self._date_start.setCalendarPopup(True)
        self._date_start.setDate(QDate.currentDate().addMonths(-1))
        self._date_start.setEnabled(False)
        date_form.addRow("From:", self._date_start)
        self._date_end = QDateEdit()
        self._date_end.setCalendarPopup(True)
        self._date_end.setDate(QDate.currentDate())
        self._date_end.setEnabled(False)
        date_form.addRow("To:", self._date_end)
        root.addWidget(date_box)

        # Sync options
        sync_box = QGroupBox("Sync options")
        sync_lay = QVBoxLayout(sync_box)
        self._chk_incremental = QCheckBox(
            "Incremental — only fetch submissions since last import"
        )
        self._chk_incremental.setToolTip(
            "FieldBridge tracks the last sync timestamp per form.\n"
            "Only new submissions are fetched and appended to the layer."
        )
        sync_lay.addWidget(self._chk_incremental)
        self._lbl_last_sync = QLabel("")
        self._lbl_last_sync.setStyleSheet("color: #616161; font-size: 11px;")
        sync_lay.addWidget(self._lbl_last_sync)
        root.addWidget(sync_box)


        # Output options
        out_box = QGroupBox("Output")
        out_lay = QFormLayout(out_box)

        self._chk_gpkg = QCheckBox("Save to GeoPackage (persistent)")
        self._chk_gpkg.setToolTip(
            "Save the imported layer to a GeoPackage file.\n"
            "The layer persists after QGIS is closed."
        )
        self._chk_gpkg.toggled.connect(self._on_gpkg_toggled)
        out_lay.addRow(self._chk_gpkg)

        gpkg_row = QHBoxLayout()
        self._gpkg_path = QLineEdit()
        self._gpkg_path.setPlaceholderText("Select output .gpkg file…")
        self._gpkg_path.setEnabled(False)
        self._gpkg_path.setReadOnly(True)
        gpkg_row.addWidget(self._gpkg_path)
        self._btn_gpkg_browse = QPushButton("Browse")
        self._btn_gpkg_browse.setFixedWidth(70)
        self._btn_gpkg_browse.setEnabled(False)
        self._btn_gpkg_browse.clicked.connect(self._on_gpkg_browse)
        gpkg_row.addWidget(self._btn_gpkg_browse)
        out_lay.addRow("File:", gpkg_row)
        root.addWidget(out_box)

        # Progress row
        prog_row = QHBoxLayout()
        self._progress = QProgressBar()
        self._progress.setRange(0, 0)
        self._progress.setVisible(False)
        prog_row.addWidget(self._progress)
        self._lbl_progress = QLabel("")
        self._lbl_progress.setFixedWidth(60)
        self._lbl_progress.setVisible(False)
        prog_row.addWidget(self._lbl_progress)
        root.addLayout(prog_row)

        # Action buttons
        btn_row = QHBoxLayout()
        self._btn_import = QPushButton("⬇  Import to QGIS")
        self._btn_import.setFixedHeight(36)
        self._btn_import.setEnabled(False)
        self._btn_import.clicked.connect(self._on_import)
        btn_row.addWidget(self._btn_import)
        self._btn_cancel = QPushButton("Cancel")
        self._btn_cancel.setFixedHeight(36)
        self._btn_cancel.setFixedWidth(80)
        self._btn_cancel.setVisible(False)
        self._btn_cancel.clicked.connect(self._on_cancel)
        btn_row.addWidget(self._btn_cancel)
        root.addLayout(btn_row)

        # Success banner (hidden until import done)
        self._success_frame = QFrame()
        self._success_frame.setFrameShape(QFrame.StyledPanel)
        self._success_frame.setStyleSheet(
            "QFrame { background: #E8F5E9; border: 1px solid #A5D6A7; border-radius: 4px; }"
        )
        self._success_frame.setVisible(False)
        suc_lay = QHBoxLayout(self._success_frame)
        suc_lay.setContentsMargins(10, 6, 10, 6)
        self._lbl_success = QLabel("")
        self._lbl_success.setStyleSheet("color: #2E7D32; font-weight: bold;")
        suc_lay.addWidget(self._lbl_success)
        root.addWidget(self._success_frame)

        # Log console
        log_hdr = QHBoxLayout()
        log_hdr.addWidget(QLabel("<b>Log</b>"))
        log_hdr.addStretch()
        self._btn_clear_log = QPushButton("Clear")
        self._btn_clear_log.setFixedWidth(55)
        self._btn_clear_log.setFixedHeight(22)
        self._btn_clear_log.clicked.connect(self._log_box_clear)
        log_hdr.addWidget(self._btn_clear_log)
        root.addLayout(log_hdr)

        self._log_box = QTextEdit()
        self._log_box.setReadOnly(True)
        self._log_box.setFixedHeight(110)
        self._log_box.setStyleSheet(
            "background:#1E1E1E; color:#A8FF60;"
            "font-family:'Courier New',monospace; font-size:11px;"
        )
        root.addWidget(self._log_box)

    # ── Public ────────────────────────────────────────────────────────────────

    def set_client(self, source: str, client):
        self._source = source
        self._client = client

    def set_form(self, source: str, form_meta: Dict, geo_field: str, geo_type: str):
        self._source    = source
        self._form_meta = form_meta
        self._geo_field = geo_field
        self._geo_type  = geo_type

        name  = form_meta.get("name") or form_meta.get("xmlFormId", "")
        count = (
            form_meta.get("deployment__submission_count")
            or form_meta.get("submissions", "?")
        )
        self._lbl_form.setText(
            f"<b>{name}</b>"
            f"&nbsp;&nbsp;|&nbsp;&nbsp;{count} submissions"
            f"&nbsp;&nbsp;|&nbsp;&nbsp;GPS: <code>{geo_field}</code> [{geo_type}]"
        )
        self._btn_import.setEnabled(True)
        self._success_frame.setVisible(False)

        form_id  = str(form_meta.get("uid") or form_meta.get("xmlFormId", ""))
        last     = self._sync.get_last_sync(source, form_id)
        if last:
            self._lbl_last_sync.setText(f"Last sync: {last}")
            self._chk_incremental.setEnabled(True)
        else:
            self._lbl_last_sync.setText("No previous sync — first import will fetch all.")
            self._chk_incremental.setEnabled(False)

    # ── Slots ─────────────────────────────────────────────────────────────────

    def _on_date_filter_toggled(self, checked: bool):
        self._date_start.setEnabled(checked)
        self._date_end.setEnabled(checked)

    def _on_import(self):
        if not self._form_meta or not self._client:
            return

        self._success_frame.setVisible(False)
        date_start = date_end = None

        if self._chk_incremental.isChecked():
            form_id    = str(self._form_meta.get("uid") or self._form_meta.get("xmlFormId",""))
            date_start = self._sync.get_last_sync(self._source, form_id)
            self._log(f"Incremental mode — from {date_start}")
        elif self._chk_date.isChecked():
            date_start = self._date_start.date().toString("yyyy-MM-dd")
            date_end   = self._date_end.date().toString("yyyy-MM-dd")

        self._btn_import.setEnabled(False)
        self._btn_cancel.setVisible(True)
        self._progress.setVisible(True)
        self._lbl_progress.setVisible(True)

        gpkg = self._gpkg_path.text().strip() if self._chk_gpkg.isChecked() else None
        self._worker = ImportWorker(
            self._source, self._client, self._form_meta,
            self._geo_field, self._geo_type, date_start, date_end,
            schema_fields=self._form_meta.get('_schema_fields', []),
            output_gpkg=gpkg,
        )
        self._worker.progress.connect(self._on_progress)
        self._worker.log_msg.connect(self._log)
        self._worker.finished.connect(self._on_import_done)
        self._worker.error.connect(self._on_import_error)
        self._worker.start()

    def _on_cancel(self):
        if self._worker and self._worker.isRunning():
            self._worker.terminate()
            self._log("Import cancelled.")
        self._reset_ui()

    @pyqtSlot(int, int)
    def _on_progress(self, current: int, total: int):
        if total > 0:
            self._progress.setRange(0, total)
            self._progress.setValue(current)
            pct = int(current / total * 100)
            self._lbl_progress.setText(f"{pct}%")
        else:
            self._lbl_progress.setText(f"{current}")

    @pyqtSlot(object)
    def _on_import_done(self, layer):
        self._reset_ui()
        if layer is None:
            self._log("No features imported.")
            return

        QgsProject.instance().addMapLayer(layer)

        form_id = str(self._form_meta.get("uid") or self._form_meta.get("xmlFormId",""))
        self._sync.record_sync(self._source, form_id, layer.id())
        self._lbl_last_sync.setText(
            f"Last sync: {self._sync.get_last_sync(self._source, form_id)}"
        )
        self._chk_incremental.setEnabled(True)

        count = layer.featureCount()
        self._lbl_success.setText(
            f"✓  {count} feature{'s' if count != 1 else ''} imported as '{layer.name()}'"
        )
        self._success_frame.setVisible(True)
        self.layer_imported.emit(layer)

        if self._iface:
            self._iface.messageBar().pushSuccess(
                "FieldBridge", f"{count} features imported."
            )

    @pyqtSlot(str)
    def _on_import_error(self, msg: str):
        self._reset_ui()
        self._log(f"ERROR: {msg}")
        if self._iface:
            self._iface.messageBar().pushWarning("FieldBridge", msg)

    # ── Helpers ───────────────────────────────────────────────────────────────


    def _on_gpkg_toggled(self, checked: bool):
        self._gpkg_path.setEnabled(checked)
        self._btn_gpkg_browse.setEnabled(checked)

    def _on_gpkg_browse(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save GeoPackage", "", "GeoPackage (*.gpkg)"
        )
        if path:
            if not path.endswith(".gpkg"):
                path += ".gpkg"
            self._gpkg_path.setText(path)

    def _reset_ui(self):
        self._btn_import.setEnabled(True)
        self._btn_cancel.setVisible(False)
        self._progress.setVisible(False)
        self._lbl_progress.setVisible(False)

    def _log(self, msg: str):
        self._log_box.append(msg)
        sb = self._log_box.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _log_box_clear(self):
        self._log_box.clear()

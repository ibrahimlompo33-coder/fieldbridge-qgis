# -*- coding: utf-8 -*-
"""
FieldBridge -- Forms tab.
Lists available forms from the connected source.

UX improvements:
  - Empty state message when no forms found
  - Retry button after error
  - Responsive column widths (stretch last column)
  - Human-readable form labels for ODK (name over xmlFormId)
  - Tooltip on GPS field types

Copyright (C) 2026 LOMPO Ibrahim
License: GNU GPL v2
"""

import logging
from typing import List, Dict, Optional

try:
    from qgis.PyQt.QtWidgets import (
        QWidget, QVBoxLayout, QHBoxLayout, QLabel,
        QPushButton, QTreeWidget, QTreeWidgetItem,
        QGroupBox, QComboBox, QSizePolicy, QAbstractItemView,
        QStackedWidget, QFrame,
    )
    from qgis.PyQt.QtCore import Qt, pyqtSignal, QThread, pyqtSlot
    QT_AVAILABLE = True
except ImportError:
    QT_AVAILABLE = False

from ..api.base_client import FieldBridgeError

log = logging.getLogger("KoboToolbox FieldBridge.forms_tab")

GEO_TYPES = {"geopoint", "geotrace", "geoshape"}

GEO_TOOLTIPS = {
    "geopoint": "Single GPS coordinate → imported as Point layer",
    "geotrace": "Sequence of GPS points → imported as LineString layer (roads, transects, rivers)",
    "geoshape": "Closed GPS polygon → imported as Polygon layer (parcels, boundaries)",
}


class FormLoaderThread(QThread):
    forms_loaded = pyqtSignal(list)
    error        = pyqtSignal(str)

    def __init__(self, source, client, project_id=None):
        super().__init__()
        self._source     = source
        self._client     = client
        self._project_id = project_id

    def run(self):
        try:
            if self._source == "kobo":
                self.forms_loaded.emit(self._client.list_forms())
            else:
                if self._project_id is None:
                    self.error.emit("No ODK project selected.")
                    return
                self.forms_loaded.emit(self._client.list_forms(self._project_id))
        except FieldBridgeError as e:
            self.error.emit(str(e))
        except Exception as e:
            self.error.emit(f"Unexpected error: {e}")


class FormsTab(QWidget):
    """Tab 2 — Forms list."""

    form_selected = pyqtSignal(str, dict, str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._source  = "kobo"
        self._client  = None
        self._forms: List = []
        self._current_form: Optional[Dict] = None
        self._last_survey_fields: List[Dict] = []
        self._setup_ui()

    def _setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(8)

        # ODK project selector
        self._odk_proj_group = QGroupBox("ODK Project")
        proj_lay = QHBoxLayout(self._odk_proj_group)
        self._odk_project_combo = QComboBox()
        self._odk_project_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._odk_project_combo.currentIndexChanged.connect(self._on_project_changed)
        proj_lay.addWidget(QLabel("Project:"))
        proj_lay.addWidget(self._odk_project_combo)
        self._odk_proj_group.setVisible(False)
        root.addWidget(self._odk_proj_group)

        # Header row
        hdr = QHBoxLayout()
        hdr.addWidget(QLabel("<b>Available forms</b>"))
        hdr.addStretch()
        self._btn_refresh = QPushButton("↻  Refresh")
        self._btn_refresh.setFixedWidth(100)
        self._btn_refresh.setToolTip("Reload form list from server")
        self._btn_refresh.clicked.connect(self._load_forms)
        hdr.addWidget(self._btn_refresh)
        root.addLayout(hdr)

        # Stacked: tree vs empty state
        self._stack = QStackedWidget()

        # Page 0 — tree
        tree_page = QWidget()
        tree_lay  = QVBoxLayout(tree_page)
        tree_lay.setContentsMargins(0, 0, 0, 0)
        self._tree = QTreeWidget()
        self._tree.setHeaderLabels(["Form name", "Submissions", "Modified"])
        self._tree.header().setStretchLastSection(True)
        self._tree.header().setDefaultSectionSize(120)
        self._tree.setColumnWidth(0, 280)
        self._tree.setColumnWidth(1, 90)
        self._tree.setSelectionMode(QAbstractItemView.SingleSelection)
        self._tree.setAlternatingRowColors(True)
        self._tree.itemSelectionChanged.connect(self._on_form_selected)
        tree_lay.addWidget(self._tree)
        self._stack.addWidget(tree_page)

        # Page 1 — empty state
        empty_page = QFrame()
        empty_page.setFrameShape(QFrame.StyledPanel)
        empty_lay  = QVBoxLayout(empty_page)
        empty_lay.setAlignment(Qt.AlignCenter)
        self._lbl_empty = QLabel("No forms found.\nCheck your credentials or connection.")
        self._lbl_empty.setAlignment(Qt.AlignCenter)
        self._lbl_empty.setStyleSheet("color: #757575; font-style: italic;")
        self._btn_retry = QPushButton("Retry")
        self._btn_retry.setFixedWidth(100)
        self._btn_retry.clicked.connect(self._load_forms)
        empty_lay.addWidget(self._lbl_empty)
        empty_lay.addWidget(self._btn_retry, 0, Qt.AlignCenter)
        self._stack.addWidget(empty_page)

        root.addWidget(self._stack)

        # GPS field selector
        geo_box = QGroupBox("GPS field to import")
        geo_lay = QHBoxLayout(geo_box)
        geo_lay.addWidget(QLabel("Field:"))
        self._geo_combo = QComboBox()
        self._geo_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._geo_combo.currentIndexChanged.connect(self._on_geo_changed)
        geo_lay.addWidget(self._geo_combo)
        self._lbl_geo_hint = QLabel("")
        self._lbl_geo_hint.setStyleSheet("color: #1565C0; font-style: italic;")
        self._lbl_geo_hint.setWordWrap(True)
        root.addWidget(geo_box)
        root.addWidget(self._lbl_geo_hint)

        # Status
        self._lbl_status = QLabel("")
        self._lbl_status.setWordWrap(True)
        root.addWidget(self._lbl_status)

        # Next button
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self._btn_next = QPushButton("Configure import  ▶")
        self._btn_next.setFixedHeight(34)
        self._btn_next.setEnabled(False)
        self._btn_next.clicked.connect(self._on_next)
        btn_row.addWidget(self._btn_next)
        root.addLayout(btn_row)

    # ── Public ────────────────────────────────────────────────────────────────

    def set_client(self, source: str, client):
        self._source = source
        self._client = client
        self._odk_proj_group.setVisible(source == "odk")
        if source == "odk":
            self._load_odk_projects()
        else:
            self._load_forms()

    # ── ODK projects ──────────────────────────────────────────────────────────

    def _load_odk_projects(self):
        if not self._client:
            return
        try:
            projects = self._client.list_projects()
            self._odk_project_combo.blockSignals(True)
            self._odk_project_combo.clear()
            for p in projects:
                self._odk_project_combo.addItem(p.get("name", ""), p.get("id"))
            self._odk_project_combo.blockSignals(False)
            if projects:
                self._load_forms()
        except FieldBridgeError as e:
            self._set_status(f"Could not load projects: {e}", ok=False)

    def _on_project_changed(self, _):
        self._load_forms()

    def _current_project_id(self) -> Optional[int]:
        idx = self._odk_project_combo.currentIndex()
        return self._odk_project_combo.itemData(idx) if idx >= 0 else None

    # ── Form loading ──────────────────────────────────────────────────────────

    def _load_forms(self):
        if not self._client:
            self._set_status("Not connected. Go to Auth tab first.", ok=False)
            return
        self._btn_refresh.setEnabled(False)
        self._btn_next.setEnabled(False)
        self._set_status("Loading forms…")
        self._tree.clear()

        self._loader = FormLoaderThread(
            self._source, self._client, self._current_project_id()
        )
        self._loader.forms_loaded.connect(self._on_forms_loaded)
        self._loader.error.connect(self._on_load_error)
        self._loader.finished.connect(lambda: self._btn_refresh.setEnabled(True))
        self._loader.start()

    @pyqtSlot(list)
    def _on_forms_loaded(self, forms: List[Dict]):
        self._forms = forms
        self._tree.clear()

        if not forms:
            self._lbl_empty.setText(
                "No deployed forms found.\n"
                "Make sure your forms are deployed on the server."
            )
            self._stack.setCurrentIndex(1)
            self._set_status("")
            return

        self._stack.setCurrentIndex(0)
        for form in forms:
            if self._source == "kobo":
                name     = form.get("name", "Unnamed")
                count    = str(form.get("deployment__submission_count", "—"))
                modified = form.get("date_modified", "")[:10]
            else:
                name     = form.get("name") or form.get("xmlFormId", "Unnamed")
                count    = str(form.get("submissions", "—"))
                modified = form.get("updatedAt", "")[:10]

            item = QTreeWidgetItem([name, count, modified])
            item.setData(0, Qt.UserRole, form)
            item.setToolTip(0, f"ID: {form.get('uid') or form.get('xmlFormId','')}")
            self._tree.addTopLevelItem(item)

        self._set_status(f"{len(forms)} form(s) found.")

    @pyqtSlot(str)
    def _on_load_error(self, msg: str):
        self._lbl_empty.setText(f"Failed to load forms:\n{msg}\n\nCheck your connection and try again.")
        self._stack.setCurrentIndex(1)
        self._set_status("")

    # ── Form selection ────────────────────────────────────────────────────────

    def _on_form_selected(self):
        items = self._tree.selectedItems()
        if not items:
            return
        self._current_form = items[0].data(0, Qt.UserRole)
        self._populate_geo_fields(self._current_form)

    def _populate_geo_fields(self, form: Dict):
        self._geo_combo.clear()
        self._btn_next.setEnabled(False)
        self._lbl_geo_hint.setText("")
        try:
            if self._source == "kobo":
                schema  = self._client.get_form_schema(form["uid"])
                survey  = schema.get("content", {}).get("survey", [])
            else:
                survey = self._client.get_form_schema(
                    self._current_project_id(), form["xmlFormId"]
                )
            geo_fields = [f for f in survey if f.get("type") in GEO_TYPES]
            for f in geo_fields:
                raw_label = f.get("label", f.get("name", ""))
                label = (raw_label[0] if isinstance(raw_label, list) else raw_label) or f.get("name","")
                display = f"{label}  [{f.get('type')}]"
                self._geo_combo.addItem(display, (f.get("name"), f.get("type")))
                self._geo_combo.setItemData(
                    self._geo_combo.count() - 1,
                    GEO_TOOLTIPS.get(f.get("type",""), ""),
                    Qt.ToolTipRole,
                )
            self._last_survey_fields = survey
            if geo_fields:
                self._btn_next.setEnabled(True)
                self._on_geo_changed(0)
                self._set_status(f"{len(geo_fields)} GPS field(s) detected.")
            else:
                self._set_status("No GPS fields found in this form.", ok=False)
        except Exception as e:
            self._set_status(f"Could not load schema: {e}", ok=False)

    def _on_geo_changed(self, idx: int):
        data = self._geo_combo.itemData(idx)
        if data:
            _, geo_type = data
            self._lbl_geo_hint.setText(GEO_TOOLTIPS.get(geo_type, ""))

    # ── Next ──────────────────────────────────────────────────────────────────

    def _on_next(self):
        if not self._current_form:
            return
        idx = self._geo_combo.currentIndex()
        if idx < 0:
            return
        geo_field, geo_type = self._geo_combo.itemData(idx)
        form_meta = dict(self._current_form)
        if self._source == "odk":
            form_meta["_project_id"] = self._current_project_id()
        self.form_selected.emit(self._source, form_meta, geo_field, geo_type)

    def _set_status(self, msg: str, ok: bool = True):
        color = "#1565C0" if ok else "#C62828"
        self._lbl_status.setText(
            f'<span style="color:{color};">{msg}</span>' if msg else ""
        )

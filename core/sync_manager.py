# -*- coding: utf-8 -*-
"""
FieldBridge -- Sync manager.
Handles incremental sync, auto-refresh timer, and last-sync tracking.

Incremental sync strategy:
  - Stores last successful sync timestamp per (source, form_id)
  - On next sync, passes date_start = last_sync_date to API client
  - New features are appended to the existing layer (no full reload)

Copyright (C) 2026 LOMPO Ibrahim
License: GNU GPL v2
"""

import json
import logging
import os
from datetime import datetime, timezone
from typing import Dict, Optional, Callable

try:
    from qgis.PyQt.QtCore import QTimer, QObject, pyqtSignal
    from qgis.core import QgsProject, QgsVectorLayer, QgsApplication
    QT_AVAILABLE = True
except ImportError:
    QT_AVAILABLE = False

log = logging.getLogger("KoboToolbox FieldBridge.sync_manager")

# State file stored in QGIS user profile dir
_STATE_FILENAME = "fieldbridge_sync_state.json"


class SyncManager(QObject if QT_AVAILABLE else object):
    """
    Manages sync state and optional auto-refresh for FieldBridge layers.

    Signals (emitted in QGIS context):
      sync_started(form_id)
      sync_finished(form_id, new_feature_count)
      sync_failed(form_id, error_message)
    """

    if QT_AVAILABLE:
        sync_started  = pyqtSignal(str)
        sync_finished = pyqtSignal(str, int)
        sync_failed   = pyqtSignal(str, str)

    def __init__(self, parent=None):
        if QT_AVAILABLE:
            super().__init__(parent)
        self._state:  Dict = {}   # {form_key: {"last_sync": ISO, "layer_id": str}}
        self._timers: Dict = {}   # {form_key: QTimer}
        self._state_path = self._resolve_state_path()
        self._load_state()

    # ── State persistence ─────────────────────────────────────────────────────

    def _resolve_state_path(self) -> str:
        if QT_AVAILABLE:
            base_dir = QgsApplication.qgisSettingsDirPath()
        else:
            base_dir = os.path.expanduser("~")
        return os.path.join(base_dir, _STATE_FILENAME)

    def _load_state(self):
        if os.path.exists(self._state_path):
            try:
                with open(self._state_path, "r", encoding="utf-8") as f:
                    self._state = json.load(f)
            except (json.JSONDecodeError, IOError) as e:
                log.warning("Could not load sync state: %s", e)
                self._state = {}

    def _save_state(self):
        try:
            with open(self._state_path, "w", encoding="utf-8") as f:
                json.dump(self._state, f, indent=2)
        except IOError as e:
            log.warning("Could not save sync state: %s", e)

    # ── Sync state helpers ────────────────────────────────────────────────────

    @staticmethod
    def _form_key(source: str, form_id: str) -> str:
        return f"{source}::{form_id}"

    def get_last_sync(self, source: str, form_id: str) -> Optional[str]:
        """Return ISO timestamp of last successful sync, or None."""
        return self._state.get(self._form_key(source, form_id), {}).get("last_sync")

    def record_sync(self, source: str, form_id: str, layer_id: str):
        """Record a successful sync with current UTC timestamp."""
        key = self._form_key(source, form_id)
        self._state[key] = {
            "last_sync": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
            "layer_id":  layer_id,
        }
        self._save_state()
        log.info("Sync recorded for %s at %s", key, self._state[key]["last_sync"])

    def get_layer_id(self, source: str, form_id: str) -> Optional[str]:
        """Return the QGIS layer ID associated with a form, or None."""
        return self._state.get(self._form_key(source, form_id), {}).get("layer_id")

    def clear_sync(self, source: str, form_id: str):
        """Reset sync state for a form (forces full reload on next sync)."""
        key = self._form_key(source, form_id)
        self._state.pop(key, None)
        self._save_state()

    # ── Auto-refresh ──────────────────────────────────────────────────────────

    def start_auto_refresh(
        self,
        source:    str,
        form_id:   str,
        interval_minutes: int,
        sync_callback: Callable,
    ):
        """
        Start a QTimer that calls sync_callback every interval_minutes.
        Replaces any existing timer for the same form.
        """
        if not QT_AVAILABLE:
            log.warning("Auto-refresh requires QGIS Qt environment.")
            return

        key = self._form_key(source, form_id)
        self.stop_auto_refresh(source, form_id)

        timer = QTimer(self)
        timer.setInterval(interval_minutes * 60 * 1000)
        timer.timeout.connect(sync_callback)
        timer.start()
        self._timers[key] = timer
        log.info("Auto-refresh started for %s every %d min", key, interval_minutes)

    def stop_auto_refresh(self, source: str, form_id: str):
        """Stop auto-refresh timer for a form."""
        key = self._form_key(source, form_id)
        if key in self._timers:
            self._timers[key].stop()
            self._timers[key].deleteLater()
            del self._timers[key]
            log.info("Auto-refresh stopped for %s", key)

    def stop_all(self):
        """Stop all active timers (called on plugin unload)."""
        for key in list(self._timers.keys()):
            source, form_id = key.split("::", 1)
            self.stop_auto_refresh(source, form_id)

    # ── Layer lookup ──────────────────────────────────────────────────────────

    def find_existing_layer(self, source: str, form_id: str) -> Optional["QgsVectorLayer"]:
        """
        Look up the previously built layer in the current QGIS project.
        Returns None if not found or project has changed.
        """
        if not QT_AVAILABLE:
            return None
        layer_id = self.get_layer_id(source, form_id)
        if not layer_id:
            return None
        layer = QgsProject.instance().mapLayer(layer_id)
        if layer and isinstance(layer, QgsVectorLayer) and layer.isValid():
            return layer
        return None

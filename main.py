# -*- coding: utf-8 -*-
"""
KoboToolbox FieldBridge -- Plugin lifecycle (initGui / unload).

Copyright (C) 2026 LOMPO Ibrahim
License: GNU GPL v2
"""

import os
import logging

from qgis.PyQt.QtWidgets import QAction
from qgis.PyQt.QtGui import QIcon
from qgis.core import Qgis, QgsMessageLog

log = logging.getLogger("KoboToolbox FieldBridge")
PLUGIN_NAME = "KoboToolbox FieldBridge"


class FieldBridgePlugin:

    def __init__(self, iface):
        self.iface      = iface
        self.plugin_dir = os.path.dirname(__file__)
        self._action    = None
        self._dialog    = None

    def initGui(self):
        icon_path = os.path.join(self.plugin_dir, "icon.png")
        icon = QIcon(icon_path) if os.path.exists(icon_path) else QIcon()

        self._action = QAction(icon, PLUGIN_NAME, self.iface.mainWindow())
        self._action.setToolTip(
            "Import KoboToolbox / ODK Central field data as QGIS vector layers"
        )
        self._action.triggered.connect(self._open)
        self.iface.addPluginToMenu(PLUGIN_NAME, self._action)
        self.iface.addToolBarIcon(self._action)

    def unload(self):
        if self._action:
            self.iface.removePluginMenu(PLUGIN_NAME, self._action)
            self.iface.removeToolBarIcon(self._action)
            self._action = None
        if self._dialog:
            self._dialog.close()
            self._dialog = None

    def _open(self):
        from .ui.dialog import FieldBridgeDialog
        if self._dialog is None:
            self._dialog = FieldBridgeDialog(self.iface)
        self._dialog.show()
        self._dialog.raise_()
        self._dialog.activateWindow()

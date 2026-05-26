# -*- coding: utf-8 -*-
"""
KoboToolbox FieldBridge -- QGIS plugin entry point.
Import KoboToolbox and ODK Central field data as QGIS vector layers.

Copyright (C) 2026 LOMPO Ibrahim
Email: ibrahimlompo33@gmail.com
License: GNU GPL v2
"""


def name():
    return 'KoboToolbox FieldBridge'

def description():
    return (
        'Import KoboToolbox and ODK Central field survey data '
        'as QGIS vector layers (Point, LineString, Polygon). '
        'Supports incremental sync and auto-refresh.'
    )

def version():
    return 'Version 1.1.0'

def icon():
    return 'icon.png'

def qgisMinimumVersion():
    return '3.16'

def author():
    return 'LOMPO Ibrahim'

def email():
    return 'ibrahimlompo33@gmail.com'

def category():
    return 'Vector'

def homepage():
    return 'https://github.com/ibrahimlompo33-coder/fieldbridge-qgis'

def tracker():
    return 'https://github.com/ibrahimlompo33-coder/fieldbridge-qgis/issues'

def repository():
    return 'https://github.com/ibrahimlompo33-coder/fieldbridge-qgis'

def classFactory(iface):
    from .main import FieldBridgePlugin
    return FieldBridgePlugin(iface)

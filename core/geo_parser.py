# -*- coding: utf-8 -*-
"""
FieldBridge -- Geometry parser.
Converts Kobo/ODK GPS field strings to QgsGeometry objects.

Supported types:
  - geopoint  : "lat lon alt acc"  -> QgsGeometry Point
  - geotrace  : semicolon list     -> QgsGeometry LineString
  - geoshape  : semicolon list     -> QgsGeometry Polygon

Repeat group support:
  flatten_submission() recursively expands begin_repeat blocks into
  individual dicts, each containing the parent fields + one repeat row.

Copyright (C) 2026 LOMPO Ibrahim
License: GNU GPL v2
"""

import json
import logging
from typing import Optional, List, Tuple, Dict, Any

try:
    from qgis.core import (
        QgsGeometry,
        QgsPointXY,
    )
    QGIS_AVAILABLE = True
except ImportError:
    QGIS_AVAILABLE = False

log = logging.getLogger("KoboToolbox FieldBridge.geo_parser")

GEO_POINT   = "geopoint"
GEO_TRACE   = "geotrace"
GEO_SHAPE   = "geoshape"
GEO_UNKNOWN = "unknown"
GEO_TYPES   = {GEO_POINT, GEO_TRACE, GEO_SHAPE}


# ── Repeat group flattening ───────────────────────────────────────────────────

def flatten_submission(submission: Dict, schema_fields: List[Dict]) -> List[Dict]:
    """
    Flatten a Kobo/ODK submission that may contain repeat groups.

    Strategy:
      - Identify repeat group names from the schema (type == "begin_repeat")
      - If the submission contains a repeat group with a GPS field inside,
        expand it: one output dict per repeat row, merged with parent fields
      - If no repeat group contains a GPS field, return [submission] unchanged

    Example Kobo repeat structure in submission JSON:
      {
        "household_id": "HH001",
        "members": [
          {"name": "Alice", "gps": "12.35 -1.52 0 0"},
          {"name": "Bob",   "gps": "12.36 -1.53 0 0"}
        ]
      }
    Returns two dicts, each with household_id + one member row.

    If no repeat groups exist, returns [submission] (single-element list).
    """
    repeat_groups = _find_repeat_groups(schema_fields)

    if not repeat_groups:
        return [submission]

    results = []
    parent = {k: v for k, v in submission.items()
              if not isinstance(v, list)}

    expanded = False
    for group_name, group_fields in repeat_groups.items():
        rows = submission.get(group_name)
        if not isinstance(rows, list) or not rows:
            continue
        # Check if this repeat group contains a GPS field
        geo_in_group = any(
            f.get("type") in GEO_TYPES for f in group_fields
        )
        if not geo_in_group:
            continue
        # Expand: merge parent fields with each repeat row
        for row in rows:
            flat = dict(parent)
            for k, v in row.items():
                # Prefix to avoid collision: group/field
                flat[f"{group_name}/{k}"] = v
            results.append(flat)
        expanded = True

    # If no GPS repeat found, return original
    if not expanded:
        return [submission]

    return results if results else [submission]


def _find_repeat_groups(schema_fields: List[Dict]) -> Dict[str, List[Dict]]:
    """
    Parse XLSForm schema to identify repeat groups and their child fields.
    Returns {group_name: [child_field_dicts]}.
    """
    groups: Dict[str, List[Dict]] = {}
    current_group: Optional[str] = None
    current_children: List[Dict] = []

    for field in schema_fields:
        ftype = field.get("type", "")
        fname = field.get("name", "")

        if ftype == "begin_repeat":
            current_group    = fname
            current_children = []
        elif ftype == "end_repeat":
            if current_group:
                groups[current_group] = current_children
            current_group    = None
            current_children = []
        elif current_group is not None:
            current_children.append(field)

    return groups


def build_geo_field_path(field_name: str, group_name: Optional[str] = None) -> str:
    """
    Resolve the dict key for a GPS value in a (potentially nested) submission.
    For repeat groups, the key is "group_name/field_name" after flattening.
    """
    if group_name:
        return f"{group_name}/{field_name}"
    return field_name


# ── Geometry type detection ───────────────────────────────────────────────────

def detect_geo_type(raw_value: str) -> str:
    """
    Infer geometry type from raw GPS field string.

    Kobo/ODK encoding:
      geopoint : "lat lon alt acc"         (single group)
      geotrace : "lat lon;lat lon;..."     (open, semicolon-separated)
      geoshape : same but first == last    (closed ring)
    """
    if not raw_value or not isinstance(raw_value, str):
        return GEO_UNKNOWN

    raw = raw_value.strip()

    if raw.startswith("["):
        try:
            arr = json.loads(raw)
            if not isinstance(arr, list) or not arr:
                return GEO_UNKNOWN
            if isinstance(arr[0], list):
                return GEO_SHAPE if _is_closed(arr) else GEO_TRACE
        except json.JSONDecodeError:
            pass
        return GEO_UNKNOWN

    parts = [p.strip() for p in raw.split(";") if p.strip()]
    if len(parts) == 1:
        return GEO_POINT
    return GEO_SHAPE if _is_closed_parts(parts) else GEO_TRACE


# ── Geometry parsing ──────────────────────────────────────────────────────────

def parse_geometry(
    raw_value: str,
    geo_type:  Optional[str] = None,
) -> Optional["QgsGeometry"]:
    """
    Parse a raw GPS field string into a QgsGeometry.
    Returns None on failure (logged at WARNING).
    """
    if not QGIS_AVAILABLE:
        raise RuntimeError("QGIS not available.")
    if not raw_value or not isinstance(raw_value, str):
        return None
    if geo_type is None:
        geo_type = detect_geo_type(raw_value)
    try:
        if geo_type == GEO_POINT:
            return _parse_point(raw_value.strip())
        if geo_type == GEO_TRACE:
            return _parse_linestring(raw_value.strip())
        if geo_type == GEO_SHAPE:
            return _parse_polygon(raw_value.strip())
    except Exception as e:
        log.warning(
            "Geometry parse failed [%s]: %s — raw: %r",
            geo_type, e, raw_value[:80]
        )
    return None


def extract_geo_fields(
    submission: Dict,
    schema_fields: List[Dict],
) -> List[Tuple[str, str]]:
    """
    Scan a (flattened) submission for populated GPS fields.
    Returns [(field_key, geo_type), ...].
    """
    results = []
    for field in schema_fields:
        ftype = field.get("type", "")
        fname = field.get("name", "")
        if ftype in GEO_TYPES:
            val = submission.get(fname)
            if val:
                results.append((fname, ftype))
    return results


# ── Internal parsers ──────────────────────────────────────────────────────────

def _parse_point(raw: str) -> Optional["QgsGeometry"]:
    tokens = raw.split()
    if len(tokens) < 2:
        return None
    lat = float(tokens[0])
    lon = float(tokens[1])
    return QgsGeometry.fromPointXY(QgsPointXY(lon, lat))


def _parse_linestring(raw: str) -> Optional["QgsGeometry"]:
    points = _parse_point_list(raw)
    if len(points) < 2:
        return None
    return QgsGeometry.fromPolylineXY(points)


def _parse_polygon(raw: str) -> Optional["QgsGeometry"]:
    points = _parse_point_list(raw)
    if len(points) < 3:
        return None
    if (points[0].x() != points[-1].x()) or (points[0].y() != points[-1].y()):
        points.append(QgsPointXY(points[0].x(), points[0].y()))
    return QgsGeometry.fromPolygonXY([points])


def _parse_point_list(raw: str) -> List["QgsPointXY"]:
    """Handle both JSON array and semicolon-separated formats."""
    if raw.startswith("["):
        try:
            arr = json.loads(raw)
            pts = []
            for item in arr:
                if isinstance(item, list) and len(item) >= 2:
                    pts.append(QgsPointXY(float(item[1]), float(item[0])))
            return pts
        except (json.JSONDecodeError, ValueError):
            pass

    pts = []
    for part in raw.split(";"):
        part = part.strip()
        if not part:
            continue
        tokens = part.split()
        if len(tokens) >= 2:
            try:
                pts.append(QgsPointXY(float(tokens[1]), float(tokens[0])))
            except ValueError:
                continue
    return pts


def _is_closed(arr: List) -> bool:
    return len(arr) >= 4 and arr[0] == arr[-1]


def _is_closed_parts(parts: List[str]) -> bool:
    # Min 3 points to form a polygon (triangle), last == first
    return len(parts) >= 3 and parts[0] == parts[-1]

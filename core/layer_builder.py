# -*- coding: utf-8 -*-
"""
FieldBridge -- Layer builder.
Constructs QgsVectorLayer from Kobo/ODK submission batches.

v1.1 additions:
  - Repeat group flattening via geo_parser.flatten_submission()
  - GeoPackage save option (persistent storage)
  - Field name truncation warning
  - Token-expired mid-import error tagging

Copyright (C) 2026 LOMPO Ibrahim
License: GNU GPL v2
"""

import logging
import os
from typing import List, Dict, Optional, Generator, Tuple, Any

from .geo_parser import (
    parse_geometry, detect_geo_type, flatten_submission,
    GEO_POINT, GEO_TRACE, GEO_SHAPE,
)

try:
    from qgis.core import (
        QgsVectorLayer,
        QgsVectorFileWriter,
        QgsField,
        QgsFeature,
        QgsGeometry,
        QgsCoordinateReferenceSystem,
        QgsCoordinateTransformContext,
    )
    from qgis.PyQt.QtCore import QVariant
    QGIS_AVAILABLE = True
except ImportError:
    QGIS_AVAILABLE = False

log = logging.getLogger("KoboToolbox FieldBridge.layer_builder")

_SKIP_FIELDS = {
    "_geolocation", "_attachments", "_notes",
    "_submitted_by", "_xform_id_string",
    "meta", "formhub", "__version__",
}

_GEO_TYPE_MAP = {
    GEO_POINT: "Point",
    GEO_TRACE: "LineString",
    GEO_SHAPE: "Polygon",
}

# Max field name length — 63 chars (PostgreSQL/GPKG safe)
MAX_FIELD_NAME = 63


class LayerBuilder:
    """
    Builds a QGIS vector layer from submission data.

    Parameters
    ----------
    form_name : str
        Layer name in QGIS.
    schema_fields : list[dict]
        XLSForm field schema — used for repeat group detection.
        Pass [] if schema is unavailable (repeat expansion disabled).
    output_gpkg : str | None
        If set, save the layer to this GeoPackage path after building.
        The layer is reloaded from the GPKG so it persists after QGIS closes.
    """

    def __init__(
        self,
        form_name:     str,
        schema_fields: Optional[List[Dict]] = None,
        output_gpkg:   Optional[str] = None,
    ):
        self._name          = form_name
        self._schema_fields = schema_fields or []
        self._output_gpkg   = output_gpkg
        self._truncated:    List[str] = []   # field names that were truncated

    # ── Public ────────────────────────────────────────────────────────────────

    def build(
        self,
        batches:           Generator[List[Dict], None, None],
        geo_field:         str,
        geo_type:          str,
        progress_callback: Optional[callable] = None,
    ) -> Optional["QgsVectorLayer"]:
        """
        Stream all submission batches into a QgsVectorLayer.

        Returns
        -------
        QgsVectorLayer (in-memory or GPKG-backed) or None if empty.
        """
        if not QGIS_AVAILABLE:
            raise RuntimeError("QGIS not available.")

        wkb_type = _GEO_TYPE_MAP.get(geo_type, "Point")
        uri      = f"{wkb_type}?crs=epsg:4326&index=yes"
        layer    = QgsVectorLayer(uri, self._name, "memory")

        if not layer.isValid():
            raise RuntimeError(f"Failed to create in-memory layer: {uri}")

        provider   = layer.dataProvider()
        fields_def: Optional[List] = None
        attr_names: Optional[List[str]] = None
        total_ok   = 0
        total_fail = 0

        for batch in batches:
            if not batch:
                continue

            # Expand repeat groups
            expanded = self._expand_batch(batch, geo_field)

            if fields_def is None:
                attr_names, fields_def = self._infer_fields(expanded, geo_field)
                if self._truncated:
                    log.warning(
                        "Field names truncated to %d chars: %s",
                        MAX_FIELD_NAME, ", ".join(self._truncated)
                    )
                provider.addAttributes(fields_def)
                layer.updateFields()

            features = []
            for sub in expanded:
                feat = self._build_feature(
                    sub, geo_field, geo_type, attr_names, layer
                )
                if feat is not None:
                    features.append(feat)
                    total_ok += 1
                else:
                    total_fail += 1

            if features:
                provider.addFeatures(features)

            if progress_callback:
                progress_callback(total_ok, total_ok + total_fail)

        layer.updateExtents()

        if total_ok == 0:
            log.warning(
                "No valid features from field '%s'. "
                "Form may use repeat groups — check schema.", geo_field
            )
            return None

        log.info("Layer '%s': %d features, %d skipped.", self._name, total_ok, total_fail)

        # Save to GeoPackage if requested
        if self._output_gpkg:
            layer = self._save_to_gpkg(layer)

        return layer

    # ── Repeat group expansion ────────────────────────────────────────────────

    def _expand_batch(self, batch: List[Dict], geo_field: str) -> List[Dict]:
        """
        Flatten repeat groups in each submission.
        If schema has no repeat groups, returns batch unchanged (zero overhead).
        """
        if not self._schema_fields:
            return batch

        result = []
        for sub in batch:
            flat_list = flatten_submission(sub, self._schema_fields)
            # After flattening, geo_field may be at "group/field" path
            # Check both the original key and any group-prefixed variant
            for flat in flat_list:
                if flat.get(geo_field) or self._find_geo_in_flat(flat, geo_field):
                    result.append(flat)
        return result if result else batch

    @staticmethod
    def _find_geo_in_flat(flat: Dict, geo_field: str) -> Optional[str]:
        """
        Look for geo_field in flattened dict where key may be 'group/geo_field'.
        Returns the actual key if found, None otherwise.
        """
        for k in flat:
            if k == geo_field or k.endswith(f"/{geo_field}"):
                return k
        return None

    # ── Field schema inference ────────────────────────────────────────────────

    def _infer_fields(
        self, sample: List[Dict], geo_field: str
    ) -> Tuple[List[str], List]:
        """
        Derive QgsField list from first batch.
        Tracks truncated field names for warning.
        """
        key_set: List[str] = []
        for sub in sample:
            for k in sub.keys():
                if k not in key_set and k != geo_field and k not in _SKIP_FIELDS:
                    key_set.append(k)

        fields = []
        attr_names = []
        for key in key_set:
            safe = key[:MAX_FIELD_NAME]
            if len(key) > MAX_FIELD_NAME and key not in self._truncated:
                self._truncated.append(key)
            qtype  = self._infer_qvariant(key, sample)
            fields.append(QgsField(safe, qtype))
            attr_names.append(key)

        return attr_names, fields

    @staticmethod
    def _infer_qvariant(key: str, sample: List[Dict]) -> int:
        for sub in sample:
            val = sub.get(key)
            if val is None:
                continue
            if isinstance(val, bool):
                return QVariant.String
            if isinstance(val, int):
                return QVariant.Int
            if isinstance(val, float):
                return QVariant.Double
            return QVariant.String
        return QVariant.String

    # ── Feature building ──────────────────────────────────────────────────────

    def _build_feature(
        self,
        sub:        Dict,
        geo_field:  str,
        geo_type:   str,
        attr_names: List[str],
        layer:      "QgsVectorLayer",
    ) -> Optional["QgsFeature"]:
        # Resolve geo key (may be "group/field" after flattening)
        actual_key = self._find_geo_in_flat(sub, geo_field) or geo_field
        raw_geo    = sub.get(actual_key)
        if not raw_geo:
            return None

        geom = parse_geometry(str(raw_geo), geo_type)
        if geom is None or geom.isEmpty():
            return None

        feat = QgsFeature(layer.fields())
        feat.setGeometry(geom)
        feat.setAttributes([sub.get(n) for n in attr_names])
        return feat

    # ── GeoPackage export ─────────────────────────────────────────────────────

    def _save_to_gpkg(
        self, mem_layer: "QgsVectorLayer"
    ) -> "QgsVectorLayer":
        """
        Write the in-memory layer to a GeoPackage file.
        Returns the GPKG-backed layer (persistent).
        Falls back to the in-memory layer on error.
        """
        gpkg_path = self._output_gpkg
        layer_name = self._name

        # If GPKG exists, append as new layer name to avoid overwrite
        options = QgsVectorFileWriter.SaveVectorOptions()
        options.driverName    = "GPKG"
        options.layerName     = layer_name
        options.fileEncoding  = "UTF-8"
        options.actionOnExistingFile = (
            QgsVectorFileWriter.CreateOrOverwriteLayer
            if os.path.exists(gpkg_path)
            else QgsVectorFileWriter.CreateOrOverwriteFile
        )

        error, msg, _, _ = QgsVectorFileWriter.writeAsVectorFormatV3(
            mem_layer,
            gpkg_path,
            QgsCoordinateTransformContext(),
            options,
        )

        if error != QgsVectorFileWriter.NoError:
            log.error("GeoPackage write failed: %s — falling back to memory layer.", msg)
            return mem_layer

        log.info("Layer saved to GeoPackage: %s (layer: %s)", gpkg_path, layer_name)

        # Reload from GPKG
        gpkg_layer = QgsVectorLayer(
            f"{gpkg_path}|layername={layer_name}",
            layer_name,
            "ogr",
        )
        if gpkg_layer.isValid():
            return gpkg_layer

        log.warning("Could not reload from GPKG — returning memory layer.")
        return mem_layer

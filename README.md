# KoboToolbox FieldBridge — QGIS Plugin

**KoboToolbox FieldBridge** by LOMPO Ibrahim imports KoboToolbox and ODK Central field survey
data directly into QGIS as vector layers — no manual export, no CSV conversion.

## Supported platforms

| Platform | Auth method |
|---|---|
| KoboToolbox Global / EU / Humanitarian | API Token |
| ODK Central v1.x+ | Email + Password |

## GPS field types

| XLSForm type | QGIS geometry | Example use |
|---|---|---|
| `geopoint` | Point | Site location, household |
| `geotrace` | LineString | Road, transect, river |
| `geoshape` | Polygon | Field boundary, land parcel |

## Requirements

- QGIS 3.16 or above (including QGIS 4.x)
- No external Python packages required

## Installation

**Via QGIS Plugin Manager:**
Plugins → Manage and Install Plugins → Search "KoboToolbox FieldBridge"

**Manual:**
Download ZIP → Plugins → Install from ZIP

## Workflow

1. **Auth tab** — select source (Kobo or ODK), enter credentials, test connection
2. **Forms tab** — browse deployed forms, select GPS field
3. **Import tab** — set date range, click Import
4. **Settings tab** — configure auto-refresh interval and output CRS

## Incremental sync

KoboToolbox FieldBridge tracks the last sync timestamp per form. On subsequent imports,
enable "Incremental sync" to fetch only new submissions since the last import.
New features are appended to the existing layer without full reload.

## Auto-refresh

Enable in Settings tab. A background timer queries for new submissions at the
configured interval and appends them to the layer automatically.

## License

GNU General Public License v2 — see LICENSE file.

## Contact

LOMPO Ibrahim — ibrahimlompo33@gmail.com
Repository: https://github.com/ibrahimlompo33-coder/fieldbridge-qgis
Tracker: https://github.com/ibrahimlompo33-coder/fieldbridge-qgis/issues

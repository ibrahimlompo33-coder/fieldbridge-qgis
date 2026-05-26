# -*- coding: utf-8 -*-
"""
FieldBridge -- KoboToolbox API v2 client.
Handles authentication, form listing and submission fetching.

Copyright (C) 2026 LOMPO Ibrahim
License: GNU GPL v2
"""

import json
import urllib.request
import urllib.parse
import urllib.error
from typing import List, Dict, Optional, Generator

from .base_client import BaseClient, FieldBridgeAuthError, FieldBridgeAPIError

KOBO_GLOBAL_URL  = "https://kf.kobotoolbox.org"
KOBO_EU_URL      = "https://eu.kobotoolbox.org"
KOBO_HUMANITARIAN= "https://kobo.humanitarianresponse.info"

KNOWN_SERVERS = {
    "KoboToolbox Global":       KOBO_GLOBAL_URL,
    "KoboToolbox EU":           KOBO_EU_URL,
    "Humanitarian (UNHCR/OCHA)":KOBO_HUMANITARIAN,
}


class KoboClient(BaseClient):
    """
    REST client for KoboToolbox API v2.
    Authentication: Bearer token (Settings → Account → API Key).
    """

    def __init__(self, server_url: str, api_token: str, timeout: int = 30):
        super().__init__(server_url.rstrip("/"), timeout)
        self._token = api_token.strip()

    # ── Auth helpers ──────────────────────────────────────────────────────────

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Token {self._token}",
            "Content-Type":  "application/json",
            "Accept":        "application/json",
        }

    def test_connection(self) -> Dict:
        """
        Verify credentials against /api/v2/me/.
        Returns user profile dict on success, raises on failure.
        """
        data = self._get("/api/v2/me/")
        if "username" not in data:
            raise FieldBridgeAuthError("Invalid response from /api/v2/me/")
        return data

    # ── Forms (Assets) ────────────────────────────────────────────────────────

    def list_forms(self) -> List[Dict]:
        """
        Return all deployed survey forms for the authenticated user.
        Filters asset_type=survey and deployment_status=deployed.
        """
        params = {
            "asset_type": "survey",
            "q":          "deployment_status:deployed",
            "limit":      200,
            "offset":     0,
        }
        forms = []
        while True:
            url = "/api/v2/assets/?" + urllib.parse.urlencode(params)
            page = self._get(url)
            results = page.get("results", [])
            forms.extend(results)
            if not page.get("next"):
                break
            params["offset"] += params["limit"]
        return forms

    def get_form_schema(self, asset_uid: str) -> Dict:
        """Return the XLSForm content dict for a given asset UID."""
        return self._get(f"/api/v2/assets/{asset_uid}/")

    # ── Submissions ───────────────────────────────────────────────────────────

    def get_submissions(
        self,
        asset_uid:  str,
        date_start: Optional[str] = None,
        date_end:   Optional[str] = None,
        batch_size: int = 1000,
    ) -> Generator[List[Dict], None, None]:
        """
        Yield batches of submission dicts.

        Kobo stores GPS in one of three field types:
          - geopoint  → "lat lon alt acc" space-separated string
          - geotrace  → JSON array of [lat, lon, alt, acc] arrays
          - geoshape  → same as geotrace but closed ring

        date_start / date_end: ISO 8601 strings (e.g. "2024-01-01")
        Applies to _submission_time field.
        """
        params: Dict = {"limit": batch_size, "start": 0}
        query: Dict = {}
        if date_start:
            query["_submission_time"] = {"$gte": date_start}
        if date_end:
            query.setdefault("_submission_time", {})["$lte"] = f"{date_end}T23:59:59"
        if query:
            params["query"] = json.dumps(query)

        while True:
            qs = urllib.parse.urlencode(params)
            page = self._get(f"/api/v2/assets/{asset_uid}/data/?{qs}")
            results = page.get("results", [])
            if not results:
                break
            yield results
            if not page.get("next"):
                break
            params["start"] += batch_size



    # ── Attachment helpers ────────────────────────────────────────────────────

    def get_attachment_url(self, submission: Dict, field_name: str) -> Optional[str]:
        """
        Return the download URL for a photo/attachment field.
        Returns None if the field is empty.
        """
        attachments = submission.get("_attachments", [])
        filename = submission.get(field_name, "")
        if not filename or not attachments:
            return None
        for att in attachments:
            if att.get("filename", "").endswith(filename):
                return att.get("download_url")
        return None

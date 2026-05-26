# -*- coding: utf-8 -*-
"""
FieldBridge -- ODK Central REST API client.
Supports ODK Central v1.x and above.

Authentication: email + password → session token.
Ref: https://odkcentral.docs.apiary.io/

Copyright (C) 2026 LOMPO Ibrahim
License: GNU GPL v2
"""

import json
import urllib.parse
from typing import List, Dict, Optional, Generator

from .base_client import BaseClient, FieldBridgeAuthError, FieldBridgeAPIError


class ODKClient(BaseClient):
    """
    REST client for ODK Central.
    Session-based authentication: POST /v1/sessions with email + password.
    """

    def __init__(self, server_url: str, email: str, password: str, timeout: int = 30):
        super().__init__(server_url.rstrip("/"), timeout)
        self._email    = email
        self._password = password
        self._token: Optional[str] = None

    # ── Auth ──────────────────────────────────────────────────────────────────

    def _headers(self) -> Dict[str, str]:
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    def authenticate(self) -> str:
        """
        Exchange email/password for a session token.
        Stores token internally. Returns username on success.
        """
        resp = self._post("/v1/sessions", {
            "email":    self._email,
            "password": self._password,
        })
        token = resp.get("token")
        if not token:
            raise FieldBridgeAuthError(
                "ODK Central: no token in session response. "
                "Check email and password."
            )
        self._token = token
        return resp.get("displayName", self._email)

    def test_connection(self) -> Dict:
        """Authenticate and return session info."""
        display_name = self.authenticate()
        return {"displayName": display_name, "server": self._base_url}

    # ── Projects ──────────────────────────────────────────────────────────────

    def list_projects(self) -> List[Dict]:
        """Return all projects the authenticated user has access to."""
        return self._get("/v1/projects")

    # ── Forms ─────────────────────────────────────────────────────────────────

    def list_forms(self, project_id: int) -> List[Dict]:
        """Return all forms in a project."""
        return self._get(f"/v1/projects/{project_id}/forms")

    def get_form_schema(self, project_id: int, form_id: str) -> List[Dict]:
        """Return the field schema (flattened) for a form."""
        return self._get(
            f"/v1/projects/{project_id}/forms/{urllib.parse.quote(form_id, safe='')}"
            f"/fields?odata=false"
        )

    # ── Submissions ───────────────────────────────────────────────────────────

    def get_submissions(
        self,
        project_id:  int,
        form_id:     str,
        date_start:  Optional[str] = None,
        date_end:    Optional[str] = None,
        batch_size:  int = 1000,
    ) -> Generator[List[Dict], None, None]:
        """
        Yield batches of submission dicts via OData feed.

        ODK Central stores GPS in geopoint fields as:
            "lat lon alt acc"  (space-separated string)
        or as structured objects in JSON export.

        date_start / date_end: ISO 8601 date strings (e.g. "2024-01-01")
        """
        fid_enc = urllib.parse.quote(form_id, safe="")
        base    = f"/v1/projects/{project_id}/forms/{fid_enc}.svc/Submissions"

        filters: List[str] = []
        if date_start:
            filters.append(f"__system/submissionDate ge {date_start}T00:00:00.000Z")
        if date_end:
            filters.append(f"__system/submissionDate le {date_end}T23:59:59.999Z")

        params: Dict = {"$top": batch_size, "$skip": 0, "$count": "true"}
        if filters:
            params["$filter"] = " and ".join(filters)

        while True:
            qs   = urllib.parse.urlencode(params)
            page = self._get(f"{base}?{qs}")
            rows = page.get("value", [])
            if not rows:
                break
            yield rows
            total     = page.get("@odata.count", 0)
            params["$skip"] += batch_size
            if params["$skip"] >= total:
                break

    def get_submission_attachments(
        self, project_id: int, form_id: str, instance_id: str
    ) -> List[Dict]:
        """Return attachment metadata for a single submission."""
        fid_enc = urllib.parse.quote(form_id, safe="")
        iid_enc = urllib.parse.quote(instance_id, safe="")
        return self._get(
            f"/v1/projects/{project_id}/forms/{fid_enc}"
            f"/submissions/{iid_enc}/attachments"
        )

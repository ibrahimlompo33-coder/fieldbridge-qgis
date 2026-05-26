# -*- coding: utf-8 -*-
"""
FieldBridge -- Base HTTP client.
Shared auth, retry, pagination, error handling logic.

Copyright (C) 2026 LOMPO Ibrahim
License: GNU GPL v2
"""

import json
import urllib.request
import urllib.error
import urllib.parse
import time
from typing import Dict, Any


# ── Custom exceptions ─────────────────────────────────────────────────────────

class FieldBridgeError(Exception):
    """Base exception for all FieldBridge errors."""

class FieldBridgeAuthError(FieldBridgeError):
    """Invalid credentials or expired token."""

class FieldBridgeAPIError(FieldBridgeError):
    """Unexpected HTTP response from server."""

class FieldBridgeNetworkError(FieldBridgeError):
    """Connection or timeout failure."""


# ── Base client ───────────────────────────────────────────────────────────────

class BaseClient:
    """
    Minimal HTTP client built on urllib (no external deps).
    Provides GET with automatic retry and standardised error mapping.
    """

    MAX_RETRIES = 3
    RETRY_DELAY = 2  # seconds between retries

    def __init__(self, base_url: str, timeout: int = 30):
        self._base_url = base_url.rstrip("/")
        self._timeout  = timeout

    def _headers(self) -> Dict[str, str]:
        """Override in subclasses to inject auth headers."""
        return {"Accept": "application/json"}

    def _get(self, path: str) -> Any:
        """
        Perform a GET request to base_url + path.
        Retries up to MAX_RETRIES on network errors.
        Returns parsed JSON.
        """
        url = self._base_url + path
        last_error = None

        for attempt in range(self.MAX_RETRIES):
            try:
                req = urllib.request.Request(url, headers=self._headers())
                with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                    raw = resp.read().decode("utf-8")
                    return json.loads(raw)

            except urllib.error.HTTPError as e:
                body = ""
                try:
                    body = e.read().decode("utf-8")
                except Exception:
                    pass
                if e.code == 401:
                    raise FieldBridgeAuthError(
                        f"Authentication failed (401). Check your API token.\n{body}"
                    )
                if e.code == 403:
                    raise FieldBridgeAuthError(
                        f"Access denied (403). Insufficient permissions.\n{body}"
                    )
                if e.code == 404:
                    raise FieldBridgeAPIError(
                        f"Resource not found (404): {url}"
                    )
                if e.code >= 500:
                    last_error = FieldBridgeAPIError(
                        f"Server error ({e.code}) on {url}. Retrying..."
                    )
                    time.sleep(self.RETRY_DELAY)
                    continue
                raise FieldBridgeAPIError(f"HTTP {e.code} on {url}:\n{body}")

            except urllib.error.URLError as e:
                last_error = FieldBridgeNetworkError(
                    f"Network error on {url}: {e.reason}"
                )
                if attempt < self.MAX_RETRIES - 1:
                    time.sleep(self.RETRY_DELAY)
                continue

            except json.JSONDecodeError as e:
                raise FieldBridgeAPIError(f"Invalid JSON response from {url}: {e}")

        raise last_error or FieldBridgeNetworkError(
            f"Failed after {self.MAX_RETRIES} attempts: {url}"
        )

    def _post(self, path: str, payload: Dict) -> Any:
        """POST JSON payload, returns parsed JSON response."""
        url  = self._base_url + path
        data = json.dumps(payload).encode("utf-8")
        headers = {**self._headers(), "Content-Type": "application/json"}
        try:
            req = urllib.request.Request(url, data=data, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8")
            except Exception:
                pass
            if e.code in (401, 403):
                raise FieldBridgeAuthError(f"Auth error ({e.code}):\n{body}")
            raise FieldBridgeAPIError(f"HTTP {e.code} on POST {url}:\n{body}")
        except urllib.error.URLError as e:
            raise FieldBridgeNetworkError(f"Network error on POST {url}: {e.reason}")

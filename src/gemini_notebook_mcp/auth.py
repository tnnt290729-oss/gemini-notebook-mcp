"""OAuth 2.0 token provider with automatic refresh for Gemini Notebook API."""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from typing import Optional

SCOPES = (
    "https://www.googleapis.com/auth/cloud-platform",
    "https://www.googleapis.com/auth/notebook",
)

# Refresh cached gcloud ADC token after 50 minutes (tokens expire after 60 minutes).
DEFAULT_TOKEN_TTL_SEC = 50 * 60


class AuthError(RuntimeError):
    """Raised when OAuth credentials or project ID cannot be resolved."""


class TokenProvider:
    """Provides fresh OAuth 2.0 Bearer tokens and quota project ID.

    Resolution order for access tokens:
      1. ``GEMINI_NOTEBOOK_ACCESS_TOKEN`` environment variable (static override).
      2. ``google-auth`` Application Default Credentials (if installed), with auto-refresh.
      3. ``gcloud auth application-default print-access-token`` with in-memory TTL cache.
    """

    def __init__(
        self,
        project_id: Optional[str] = None,
        token_ttl_sec: int = DEFAULT_TOKEN_TTL_SEC,
    ) -> None:
        self._explicit_project_id = project_id
        self._resolved_project_id: Optional[str] = None
        self._token_ttl_sec = token_ttl_sec
        self._cached_token: Optional[str] = None
        self._cached_at: float = 0.0
        self._adc_creds = None
        self._lock = threading.Lock()

    def get_project_id(self) -> str:
        """Resolve Google Cloud project ID for the x-goog-user-project header."""
        with self._lock:
            if self._explicit_project_id:
                return self._explicit_project_id
            if self._resolved_project_id:
                return self._resolved_project_id

            for env_key in (
                "GEMINI_NOTEBOOK_PROJECT_ID",
                "GOOGLE_CLOUD_PROJECT",
                "CLOUDSDK_CORE_PROJECT",
                "GCLOUD_PROJECT",
            ):
                val = os.environ.get(env_key, "").strip()
                if val:
                    self._resolved_project_id = val
                    return val

            # Try gcloud config fallback.
            gcloud_bin = shutil.which("gcloud") or "gcloud"
            try:
                proc = subprocess.run(
                    [gcloud_bin, "config", "get-value", "project", "--quiet"],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )
                val = proc.stdout.strip()
                if proc.returncode == 0 and val and val != "(unset)":
                    self._resolved_project_id = val
                    return val
            except FileNotFoundError:
                pass

            raise AuthError(
                "Missing Google Cloud project ID. Set GEMINI_NOTEBOOK_PROJECT_ID "
                "(or GOOGLE_CLOUD_PROJECT), or configure `gcloud config set project <PROJECT_ID>`."
            )

    def get_access_token(self, force_refresh: bool = False) -> str:
        """Return a valid OAuth 2.0 Bearer token, refreshing automatically when needed."""
        env_token = os.environ.get("GEMINI_NOTEBOOK_ACCESS_TOKEN", "").strip()
        if env_token:
            return env_token

        with self._lock:
            now = time.monotonic()
            if (
                not force_refresh
                and self._cached_token
                and (now - self._cached_at) < self._token_ttl_sec
            ):
                return self._cached_token

            token = self._try_google_auth(force_refresh=force_refresh)
            if token is None:
                token = self._fetch_via_gcloud()

            self._cached_token = token
            self._cached_at = time.monotonic()
            return token

    def _try_google_auth(self, force_refresh: bool) -> Optional[str]:
        try:
            import google.auth  # type: ignore[import-not-found]
            from google.auth.transport.requests import Request  # type: ignore[import-not-found]
        except ImportError:
            return None

        try:
            if self._adc_creds is None:
                creds, adc_project = google.auth.default(scopes=list(SCOPES))
                self._adc_creds = creds
                if not self._resolved_project_id and adc_project:
                    self._resolved_project_id = adc_project

            if force_refresh or not self._adc_creds.valid or not self._adc_creds.token:
                self._adc_creds.refresh(Request())

            if self._adc_creds.token:
                return str(self._adc_creds.token)
        except Exception:
            # Fall back to gcloud CLI if google-auth fails (e.g. ADC stored in custom gcloud config).
            return None
        return None

    @staticmethod
    def _fetch_via_gcloud() -> str:
        gcloud_bin = shutil.which("gcloud") or "gcloud"
        try:
            proc = subprocess.run(
                [gcloud_bin, "auth", "application-default", "print-access-token"],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        except FileNotFoundError as exc:
            raise AuthError(
                "Neither `google-auth` nor `gcloud` CLI is available. "
                "Install `gcloud` CLI and run:\n"
                "  gcloud auth application-default login "
                '--scopes="https://www.googleapis.com/auth/cloud-platform,'
                'https://www.googleapis.com/auth/notebook"'
            ) from exc

        token = proc.stdout.strip()
        if proc.returncode != 0 or not token:
            stderr = proc.stderr.strip()
            raise AuthError(
                "Failed to mint Application Default Credentials token via gcloud.\n"
                "Run:\n"
                "  gcloud auth application-default login "
                '--scopes="https://www.googleapis.com/auth/cloud-platform,'
                'https://www.googleapis.com/auth/notebook"\n'
                f"Details: {stderr}"
            )
        return token

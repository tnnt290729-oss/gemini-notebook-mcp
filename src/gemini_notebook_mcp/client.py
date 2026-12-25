"""REST client for the official Gemini Notebook (NotebookLM) API v1."""

from __future__ import annotations

import json
import mimetypes
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .auth import TokenProvider

API_ROOT = "https://notebook.googleapis.com/v1"
UPLOAD_ROOT = "https://notebook.googleapis.com/upload/v1"

MAX_UPLOAD_BYTES = 200 * 1024 * 1024  # 200 MiB
MULTIPART_THRESHOLD_BYTES = 10 * 1024 * 1024  # Use resumable upload above 10 MiB

# Official supported file extensions -> MIME types per Gemini Notebook API docs.
SUPPORTED_EXTENSIONS: Dict[str, str] = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".odt": "application/vnd.oasis.opendocument.text",
    ".epub": "application/epub+zip",
    ".rtf": "application/rtf",
    ".hwp": "application/x-hwp",
    ".csv": "text/csv",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".ogg": "application/x-ogg",
    ".flac": "audio/flac",
    ".aac": "audio/aac",
    ".3gp": "video/3gpp",
    ".3g2": "video/3gpp2",
    ".avif": "image/avif",
    ".bmp": "image/bmp",
    ".gif": "image/gif",
    ".heic": "image/heic",
    ".heif": "image/heif",
    ".jp2": "image/jp2",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".ico": "image/x-icon",
    ".webp": "image/webp",
}


class NotebookAPIError(RuntimeError):
    """Error returned by the Gemini Notebook REST API."""

    def __init__(
        self,
        status_code: int,
        message: str,
        payload: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(f"HTTP {status_code}: {message}")
        self.status_code = status_code
        self.message = message
        self.payload = payload or {}


def normalize_notebook_name(notebook: str) -> str:
    """Accept either a bare notebook ID or full 'notebooks/<id>' resource name."""
    cleaned = notebook.strip().strip("/")
    if not cleaned:
        raise ValueError("notebook must not be empty")
    if cleaned.startswith("notebooks/"):
        return cleaned
    return f"notebooks/{cleaned}"


def guess_mime_type(file_path: Path, explicit_mime_type: Optional[str] = None) -> str:
    """Resolve a Gemini Notebook-supported MIME type for a local file."""
    if explicit_mime_type:
        return explicit_mime_type
    ext = file_path.suffix.lower()
    if ext in SUPPORTED_EXTENSIONS:
        return SUPPORTED_EXTENSIONS[ext]
    guessed, _ = mimetypes.guess_type(str(file_path))
    if guessed and (guessed.startswith("audio/") or guessed in SUPPORTED_EXTENSIONS.values()):
        return guessed
    raise ValueError(
        f"Unsupported file extension '{ext}' for '{file_path.name}'. "
        "Supported types: PDF, DOCX, PPTX, ODT, EPUB, RTF, HWP, CSV, TXT, MD, audio, 3GPP, images."
    )


def _extract_retry_delay_seconds(error_payload: Dict[str, Any], default: float = 3.0) -> float:
    details = error_payload.get("error", {}).get("details", [])
    for item in details:
        if not isinstance(item, dict):
            continue
        delay = item.get("retryDelay")
        if isinstance(delay, str):
            match = re.match(r"^(\d+(?:\.\d+)?)s$", delay.strip())
            if match:
                return max(0.5, float(match.group(1)))
    return default


class GeminiNotebookClient:
    """Synchronous REST client for Gemini Notebook API v1."""

    def __init__(
        self,
        token_provider: Optional[TokenProvider] = None,
        api_root: str = API_ROOT,
        upload_root: str = UPLOAD_ROOT,
        timeout_sec: float = 60.0,
        max_retries: int = 3,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.token_provider = token_provider or TokenProvider()
        self.api_root = api_root.rstrip("/")
        self.upload_root = upload_root.rstrip("/")
        self.timeout_sec = timeout_sec
        self.max_retries = max_retries
        self._sleep = sleep_fn

    def _base_headers(self, force_refresh: bool = False) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.token_provider.get_access_token(force_refresh=force_refresh)}",
            "x-goog-user-project": self.token_provider.get_project_id(),
        }

    def _raw_request(
        self,
        method: str,
        url: str,
        *,
        headers: Optional[Dict[str, str]] = None,
        body: Optional[bytes] = None,
        include_auth: bool = True,
    ) -> Tuple[int, Dict[str, str], bytes]:
        attempt = 0
        refreshed_auth = False

        while True:
            req_headers: Dict[str, str] = {}
            if include_auth:
                req_headers.update(self._base_headers(force_refresh=refreshed_auth))
            if headers:
                req_headers.update(headers)

            req = urllib.request.Request(
                url=url,
                data=body,
                headers=req_headers,
                method=method.upper(),
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                    resp_headers = {k.lower(): v for k, v in resp.headers.items()}
                    return resp.status, resp_headers, resp.read()
            except urllib.error.HTTPError as exc:
                raw_err = exc.read()
                try:
                    err_payload = json.loads(raw_err.decode("utf-8")) if raw_err else {}
                except json.JSONDecodeError:
                    err_payload = {"raw": raw_err.decode("utf-8", errors="replace")}

                # Retry once on 401 by forcing token refresh.
                if exc.code == 401 and include_auth and not refreshed_auth:
                    refreshed_auth = True
                    continue

                # Retry on 429 RESOURCE_EXHAUSTED respecting RetryInfo.
                if exc.code == 429 and attempt < self.max_retries:
                    attempt += 1
                    delay = _extract_retry_delay_seconds(err_payload, default=3.0 * attempt)
                    self._sleep(delay)
                    continue

                msg = (
                    err_payload.get("error", {}).get("message")
                    or err_payload.get("raw")
                    or str(exc.reason)
                )
                raise NotebookAPIError(exc.code, msg, err_payload) from exc

    def _json_request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        json_body: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        url = f"{self.api_root}/{path.lstrip('/')}"
        if params:
            filtered = {k: v for k, v in params.items() if v is not None}
            if filtered:
                url = f"{url}?{urllib.parse.urlencode(filtered)}"

        body_bytes = None
        headers: Dict[str, str] = {}
        if json_body is not None:
            body_bytes = json.dumps(json_body).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=UTF-8"

        _, _, data = self._raw_request(method, url, headers=headers, body=body_bytes)
        if not data:
            return {}
        return json.loads(data.decode("utf-8"))

    # ------------------------------------------------------------------
    # Notebooks
    # ------------------------------------------------------------------

    def list_notebooks(
        self,
        page_size: int = 50,
        page_token: Optional[str] = None,
        filter_expr: Optional[str] = None,
    ) -> Dict[str, Any]:
        """List accessible notebooks."""
        return self._json_request(
            "GET",
            "notebooks",
            params={
                "pageSize": page_size,
                "pageToken": page_token,
                "filter": filter_expr,
            },
        )

    def get_notebook(self, notebook: str) -> Dict[str, Any]:
        """Get metadata for a single notebook."""
        name = normalize_notebook_name(notebook)
        return self._json_request("GET", name)

    def create_notebook(self, display_name: str) -> Dict[str, Any]:
        """Create a new notebook."""
        cleaned = display_name.strip()
        if not cleaned:
            raise ValueError("display_name must not be empty")
        return self._json_request(
            "POST",
            "notebooks",
            json_body={"displayName": cleaned},
        )

    def update_notebook(self, notebook: str, display_name: str) -> Dict[str, Any]:
        """Rename an existing notebook."""
        name = normalize_notebook_name(notebook)
        cleaned = display_name.strip()
        if not cleaned:
            raise ValueError("display_name must not be empty")
        return self._json_request(
            "PATCH",
            name,
            params={"updateMask": "displayName"},
            json_body={"name": name, "displayName": cleaned},
        )

    # ------------------------------------------------------------------
    # Sources
    # ------------------------------------------------------------------

    def list_sources(
        self,
        notebook: str,
        page_size: int = 50,
        page_token: Optional[str] = None,
    ) -> Dict[str, Any]:
        """List sources in a notebook."""
        parent = normalize_notebook_name(notebook)
        return self._json_request(
            "GET",
            f"{parent}/sources",
            params={"pageSize": page_size, "pageToken": page_token},
        )

    def get_source(self, source_name: str) -> Dict[str, Any]:
        """Get metadata and processing state of a source."""
        cleaned = source_name.strip().lstrip("/")
        if not cleaned:
            raise ValueError("source_name must not be empty")
        return self._json_request("GET", cleaned)

    def create_web_source(
        self,
        notebook: str,
        url: str,
        display_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Add a public web URL or YouTube URL as a source."""
        cleaned_url = url.strip()
        if not cleaned_url.startswith(("https://", "http://")):
            raise ValueError("url must start with https:// or http://")
        parent = normalize_notebook_name(notebook)
        payload: Dict[str, Any] = {"webContent": {"url": cleaned_url}}
        if display_name:
            payload["displayName"] = display_name
        return self._json_request("POST", f"{parent}/sources", json_body=payload)

    def create_text_source(
        self,
        notebook: str,
        content: str,
        display_name: Optional[str] = None,
        mime_type: str = "text/markdown",
    ) -> Dict[str, Any]:
        """Add inline plain text or Markdown (up to 1 MB) as a source."""
        if not content.strip():
            raise ValueError("content must not be blank")
        if len(content.encode("utf-8")) > 1_000_000:
            raise ValueError(
                "Inline textContent exceeds 1,000,000 bytes. Save to a file and use upload_file_source instead."
            )
        parent = normalize_notebook_name(notebook)
        payload: Dict[str, Any] = {
            "mimeType": mime_type,
            "textContent": {"content": content},
        }
        if display_name:
            payload["displayName"] = display_name
        return self._json_request("POST", f"{parent}/sources", json_body=payload)

    def upload_file_source(
        self,
        notebook: str,
        file_path: str | Path,
        display_name: Optional[str] = None,
        mime_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Upload a local file (up to 200 MiB) into a notebook.

        Uses multipart/related upload for files <= 10 MiB and resumable upload for larger files.
        """
        path = Path(file_path).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"File not found: {path}")

        size = path.stat().st_size
        if size == 0:
            raise ValueError(f"File is empty: {path}")
        if size > MAX_UPLOAD_BYTES:
            raise ValueError(f"File exceeds 200 MiB limit ({size} bytes): {path}")

        resolved_mime = guess_mime_type(path, mime_type)
        resolved_name = (display_name or path.name)[:500]
        parent = normalize_notebook_name(notebook)
        file_bytes = path.read_bytes()

        if size <= MULTIPART_THRESHOLD_BYTES:
            return self._upload_multipart(parent, resolved_name, resolved_mime, file_bytes)
        return self._upload_resumable(parent, resolved_name, resolved_mime, file_bytes)

    def _upload_multipart(
        self,
        parent: str,
        display_name: str,
        mime_type: str,
        file_bytes: bytes,
    ) -> Dict[str, Any]:
        boundary = f"notebook_upload_{uuid.uuid4().hex}"
        metadata = json.dumps({"source": {"displayName": display_name}}).encode("utf-8")
        body = (
            f"--{boundary}\r\n"
            f"Content-Type: application/json; charset=UTF-8\r\n\r\n"
        ).encode("utf-8") + metadata + (
            f"\r\n--{boundary}\r\n"
            f"Content-Type: {mime_type}\r\n\r\n"
        ).encode("utf-8") + file_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")

        url = f"{self.upload_root}/{parent}/sources:upload?uploadType=multipart"
        _, _, data = self._raw_request(
            "POST",
            url,
            headers={"Content-Type": f"multipart/related; boundary={boundary}"},
            body=body,
        )
        return json.loads(data.decode("utf-8"))

    def _upload_resumable(
        self,
        parent: str,
        display_name: str,
        mime_type: str,
        file_bytes: bytes,
    ) -> Dict[str, Any]:
        start_url = f"{self.upload_root}/{parent}/sources:upload"
        metadata = json.dumps({"source": {"displayName": display_name}}).encode("utf-8")
        _, resp_headers, _ = self._raw_request(
            "POST",
            start_url,
            headers={
                "X-Goog-Upload-Protocol": "resumable",
                "X-Goog-Upload-Command": "start",
                "X-Goog-Upload-Header-Content-Length": str(len(file_bytes)),
                "X-Goog-Upload-Header-Content-Type": mime_type,
                "Content-Type": "application/json; charset=UTF-8",
            },
            body=metadata,
        )
        upload_url = resp_headers.get("x-goog-upload-url")
        if not upload_url:
            raise NotebookAPIError(500, "Missing X-Goog-Upload-URL in resumable upload start response")

        # Per docs: upload_url authorizes the upload; do not send Authorization header.
        _, _, data = self._raw_request(
            "POST",
            upload_url,
            headers={
                "X-Goog-Upload-Command": "upload, finalize",
                "X-Goog-Upload-Offset": "0",
                "Content-Type": mime_type,
            },
            body=file_bytes,
            include_auth=False,
        )
        return json.loads(data.decode("utf-8"))

    def wait_for_source(
        self,
        source_name: str,
        timeout_sec: float = 120.0,
        initial_delay_sec: float = 2.0,
    ) -> Dict[str, Any]:
        """Poll GetSource until state reaches ACTIVE or FAILED."""
        deadline = time.monotonic() + timeout_sec
        delay = initial_delay_sec
        while True:
            source = self.get_source(source_name)
            state = source.get("state")
            if state in ("ACTIVE", "FAILED"):
                return source
            if time.monotonic() >= deadline:
                raise TimeoutError(
                    f"Source {source_name} still in state '{state}' after {timeout_sec}s"
                )
            self._sleep(delay)
            delay = min(delay * 1.5, 10.0)

    def sync_folder(
        self,
        notebook: str,
        folder_path: str | Path,
        *,
        recursive: bool = True,
        wait: bool = False,
        timeout_sec: float = 120.0,
    ) -> Dict[str, Any]:
        """Upload all supported files from a local folder into a notebook."""
        root = Path(folder_path).expanduser().resolve()
        if not root.is_dir():
            raise NotADirectoryError(f"Directory not found: {root}")

        iterator = root.rglob("*") if recursive else root.glob("*")
        uploaded: List[Dict[str, Any]] = []
        skipped: List[Dict[str, str]] = []
        errors: List[Dict[str, str]] = []

        for item in sorted(iterator):
            if not item.is_file():
                continue
            # Skip hidden files/folders (like .git)
            rel = item.relative_to(root)
            if any(part.startswith(".") for part in rel.parts):
                continue
            rel_name = rel.as_posix()
            if item.suffix.lower() not in SUPPORTED_EXTENSIONS:
                skipped.append({"file": rel_name, "reason": f"unsupported extension '{item.suffix}'"})
                continue

            try:
                res = self.upload_file_source(
                    notebook=notebook,
                    file_path=item,
                    display_name=rel_name,
                )
                source_obj = res.get("source", res)
                if wait and source_obj.get("name"):
                    source_obj = self.wait_for_source(source_obj["name"], timeout_sec=timeout_sec)
                uploaded.append({"file": rel_name, "source": source_obj})
            except Exception as exc:
                errors.append({"file": rel_name, "error": str(exc)})

        return {
            "notebook": normalize_notebook_name(notebook),
            "folder": str(root),
            "uploaded_count": len(uploaded),
            "skipped_count": len(skipped),
            "error_count": len(errors),
            "uploaded": uploaded,
            "skipped": skipped,
            "errors": errors,
        }

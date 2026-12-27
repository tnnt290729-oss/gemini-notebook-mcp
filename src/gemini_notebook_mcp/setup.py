"""One-command setup (`gemini-notebook init`) for Google Cloud, OAuth ADC, and MCP clients."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Optional

from .auth import SCOPES, AuthError, TokenProvider
from .client import GeminiNotebookClient

REPO_URL = "https://github.com/tnnt290729-oss/gemini-notebook-mcp"

PLUGIN_METADATA: Dict[str, str] = {
    "name": "gemini-notebook",
    "homepage": REPO_URL,
    "repository": REPO_URL,
}

DEFAULT_SKILL_MD = """---
name: gemini-notebook
description: Manage Gemini Notebook (NotebookLM) notebooks and ingest sources (web URLs, YouTube, Markdown/text, local files up to 200 MiB, or entire folders) via the local gemini-notebook MCP server or CLI. Use when the user asks to create/list notebooks, push documents/notes/code summaries into NotebookLM, or sync a local folder to a notebook.
---

# Gemini Notebook (NotebookLM) Integration

Use the `gemini-notebook` MCP server tools (or the `gemini-notebook` CLI) to interact with the official Gemini Notebook API (`notebook.googleapis.com`).

## Prerequisites

- Personal Google Account that has signed in to `https://notebook.google.com` at least once.
- Google Cloud project with `notebook.googleapis.com` enabled.
- Application Default Credentials authenticated with the `notebook` scope:
  ```bash
  gcloud auth application-default login --scopes="https://www.googleapis.com/auth/cloud-platform,https://www.googleapis.com/auth/notebook"
  ```

## Recommended Workflow

1. **Discover or create a notebook**:
   - Call `list_notebooks` first to check existing notebooks.
   - Call `create_notebook` if the user wants a new notebook.
2. **Add sources**:
   - Web page or YouTube URL: use `add_web_source` (pass `wait=true` if the user wants confirmation that ingestion succeeded).
   - Inline notes or Markdown (< 1 MB): use `add_text_source`.
   - Local file (PDF, DOCX, PPTX, MD, TXT, CSV, audio, image, up to 200 MiB): use `upload_file_source`.
   - Whole directory of docs: use `sync_folder_to_notebook`.
3. **Verify ingestion**:
   - Sources process asynchronously (`PROCESSING` -> `ACTIVE` or `FAILED`). Use `get_source` or `wait=true` when the user needs confirmation.

## Current API Scope Limits

- Official Public Preview API supports notebook management and source ingestion only.
- Chat/Q&A and Studio generation (Audio/Video Overviews, slide decks, quizzes) are not yet exposed by the official API; direct the user to open the notebook at `https://notebook.google.com` for those steps.
"""


def build_mcp_server_entry(
    project_id: str,
    python_executable: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a PATH-independent MCP server entry using `python -m gemini_notebook_mcp mcp`."""
    exe = python_executable or sys.executable
    return {
        "command": exe,
        "args": ["-m", "gemini_notebook_mcp", "mcp"],
        "env": {
            "GEMINI_NOTEBOOK_PROJECT_ID": project_id,
        },
    }


def _resolve_gcloud_bin() -> str:
    gcloud_bin = shutil.which("gcloud")
    if not gcloud_bin:
        raise RuntimeError(
            "Google Cloud CLI (`gcloud`) not found in PATH. "
            "Install it from https://cloud.google.com/sdk/docs/install and re-run `init`."
        )
    return gcloud_bin


def resolve_project_id(explicit_project_id: Optional[str] = None) -> str:
    """Resolve Google Cloud project ID from flag, env, gcloud config, or interactive prompt."""
    provider = TokenProvider(project_id=explicit_project_id)
    try:
        return provider.get_project_id()
    except AuthError:
        if sys.stdin.isatty():
            entered = input("Enter your Google Cloud Project ID: ").strip()
            if entered:
                return entered
        raise


def ensure_gcloud_setup(
    project_id: str,
    force_login: bool = False,
) -> Dict[str, Any]:
    """Enable notebook.googleapis.com and ensure ADC has the notebook OAuth scope."""
    gcloud_bin = _resolve_gcloud_bin()
    actions: Dict[str, Any] = {
        "api_enabled": False,
        "oauth_login_ran": False,
    }

    print(f"[1/3] Enabling notebook.googleapis.com on project '{project_id}'...", file=sys.stderr)
    enable_proc = subprocess.run(
        [gcloud_bin, "services", "enable", "notebook.googleapis.com", f"--project={project_id}"],
        check=False,
    )
    if enable_proc.returncode != 0:
        raise RuntimeError(
            f"Failed to enable notebook.googleapis.com on project '{project_id}'. "
            "Check that the project exists and your gcloud account has permission."
        )
    actions["api_enabled"] = True

    needs_login = force_login
    if not needs_login:
        try:
            provider = TokenProvider(project_id=project_id)
            client = GeminiNotebookClient(token_provider=provider)
            client.list_notebooks(page_size=1)
        except Exception:
            needs_login = True

    if needs_login:
        print(
            "[2/3] Launching browser for Google OAuth ADC login (with `notebook` scope)...",
            file=sys.stderr,
        )
        scopes_arg = ",".join(SCOPES)
        login_proc = subprocess.run(
            [
                gcloud_bin,
                "auth",
                "application-default",
                "login",
                f"--scopes={scopes_arg}",
            ],
            check=False,
        )
        if login_proc.returncode != 0:
            raise RuntimeError("`gcloud auth application-default login` failed or was cancelled.")
        actions["oauth_login_ran"] = True
    else:
        print("[2/3] Existing Google OAuth ADC credentials are valid.", file=sys.stderr)

    return actions


def install_antigravity_plugin(
    project_id: str,
    scope: str = "global",
    home_dir: Optional[Path] = None,
    cwd: Optional[Path] = None,
    python_executable: Optional[str] = None,
) -> Path:
    """Write the Antigravity plugin (plugin.json, mcp_config.json, SKILL.md)."""
    home = home_dir or Path.home()
    base = (
        home / ".gemini" / "config" / "plugins" / "gemini-notebook"
        if scope == "global"
        else (cwd or Path.cwd()) / ".agents" / "plugins" / "gemini-notebook"
    )
    skill_dir = base / "skills" / "gemini-notebook"
    skill_dir.mkdir(parents=True, exist_ok=True)

    (base / "plugin.json").write_text(
        json.dumps(PLUGIN_METADATA, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    mcp_cfg = {
        "mcpServers": {
            "gemini-notebook": build_mcp_server_entry(
                project_id=project_id,
                python_executable=python_executable,
            )
        }
    }
    (base / "mcp_config.json").write_text(
        json.dumps(mcp_cfg, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (skill_dir / "SKILL.md").write_text(DEFAULT_SKILL_MD, encoding="utf-8")
    return base


def install_cursor_config(
    project_id: str,
    scope: str = "global",
    home_dir: Optional[Path] = None,
    cwd: Optional[Path] = None,
    python_executable: Optional[str] = None,
) -> Path:
    """Merge the gemini-notebook server entry into Cursor's mcp.json."""
    home = home_dir or Path.home()
    cfg_path = (
        home / ".cursor" / "mcp.json"
        if scope == "global"
        else (cwd or Path.cwd()) / ".cursor" / "mcp.json"
    )
    cfg_path.parent.mkdir(parents=True, exist_ok=True)

    existing: Dict[str, Any] = {}
    if cfg_path.exists():
        raw = cfg_path.read_text(encoding="utf-8").strip()
        if raw:
            existing = json.loads(raw)

    servers = existing.setdefault("mcpServers", {})
    if not isinstance(servers, dict):
        raise ValueError(f"Invalid mcpServers format in {cfg_path}")
    servers["gemini-notebook"] = build_mcp_server_entry(
        project_id=project_id,
        python_executable=python_executable,
    )
    cfg_path.write_text(
        json.dumps(existing, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return cfg_path


def install_claude_mcp(
    project_id: str,
    python_executable: Optional[str] = None,
) -> Dict[str, Any]:
    """Register gemini-notebook in Claude Code via `claude mcp add` if available."""
    exe = python_executable or sys.executable
    claude_bin = shutil.which("claude")
    cmd = [
        claude_bin or "claude",
        "mcp",
        "add",
        "gemini-notebook",
        "-e",
        f"GEMINI_NOTEBOOK_PROJECT_ID={project_id}",
        "--",
        exe,
        "-m",
        "gemini_notebook_mcp",
        "mcp",
    ]
    if not claude_bin:
        return {"registered": False, "command": " ".join(cmd)}
    proc = subprocess.run(cmd, check=False)
    if proc.returncode != 0:
        raise RuntimeError("`claude mcp add` returned a non-zero exit code.")
    return {"registered": True, "command": " ".join(cmd)}


def run_init(
    project_id: Optional[str] = None,
    client: str = "antigravity",
    scope: str = "global",
    skip_gcloud: bool = False,
    skip_check: bool = False,
    force_login: bool = False,
    home_dir: Optional[Path] = None,
    cwd: Optional[Path] = None,
) -> Dict[str, Any]:
    """Run the full guided setup workflow and return a JSON-serializable summary."""
    resolved_project = resolve_project_id(project_id)
    summary: Dict[str, Any] = {
        "status": "ok",
        "project_id": resolved_project,
        "client": client,
        "scope": scope,
    }

    if not skip_gcloud:
        summary["gcloud"] = ensure_gcloud_setup(
            project_id=resolved_project,
            force_login=force_login,
        )

    print(f"[3/3] Configuring MCP client '{client}' ({scope})...", file=sys.stderr)
    if client == "antigravity":
        plugin_dir = install_antigravity_plugin(
            project_id=resolved_project,
            scope=scope,
            home_dir=home_dir,
            cwd=cwd,
        )
        summary["config_path"] = str(plugin_dir)
    elif client == "cursor":
        cfg_path = install_cursor_config(
            project_id=resolved_project,
            scope=scope,
            home_dir=home_dir,
            cwd=cwd,
        )
        summary["config_path"] = str(cfg_path)
    elif client == "claude":
        summary["claude"] = install_claude_mcp(project_id=resolved_project)
    elif client == "none":
        summary["config_path"] = None

    if not skip_check:
        provider = TokenProvider(project_id=resolved_project)
        api_client = GeminiNotebookClient(token_provider=provider)
        res = api_client.list_notebooks(page_size=5)
        summary["sample_notebooks_count"] = len(res.get("notebooks", []))

    return summary

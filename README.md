<div align="center">

# gemini-notebook-mcp

**Local MCP Server (stdio), CLI, and Antigravity Plugin for Google's official Gemini Notebook (NotebookLM) API.**

[![Version](https://img.shields.io/badge/version-v0.2.0-blue?style=flat-square)](https://github.com/tnnt290729-oss/gemini-notebook-mcp/releases)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green?style=flat-square)](LICENSE)

**English** | [Tiếng Việt](README.vi.md)

</div>

---

> **Why use this over Google's default Remote MCP server?**
> 1. **Automatic OAuth 2.0 token refresh** — no more re-running `print-access-token` and pasting tokens every hour.
> 2. **Local file uploads up to 200 MiB & full-folder sync** — bypasses the 4 MiB base64 remote MCP limit using REST multipart & resumable uploads.
> 3. **Zero required dependencies** — pure Python 3.10+ standard library with a 2-command cross-platform setup.

```mermaid
flowchart LR
    A[AI Client<br/>Antigravity / Cursor / Claude] <-->|MCP stdio| B[gemini-notebook-mcp]
    B -->|Auto-refresh OAuth ADC| C[Google Cloud Auth]
    B -->|REST / Multipart / Resumable| D[notebook.googleapis.com]
```

---

## 1. Quick Start (2 Commands — Recommended)

Works identically on **Windows PowerShell, macOS, and Linux** — no `git clone`, no `PATH` tweaks, and no manual JSON editing:

```bash
pip install "git+https://github.com/tnnt290729-oss/gemini-notebook-mcp.git"
python -m gemini_notebook_mcp init --project YOUR_PROJECT_ID
```

The `init` command automatically:
1. Enables `notebook.googleapis.com` on your Google Cloud project.
2. Verifies OAuth ADC and launches `gcloud auth application-default login` with the `notebook` scope if needed.
3. Installs the **Antigravity Plugin** (`plugin.json`, `SKILL.md`, and `mcp_config.json`) into `~/.gemini/config/plugins/gemini-notebook/` using the absolute Python executable path (eliminating `NOT IN PATH` errors on Windows & virtualenvs).
4. Runs a live API connectivity check and outputs `"status": "ok"`.

### Additional `init` Options

```bash
# Configure Cursor (merges into ~/.cursor/mcp.json)
python -m gemini_notebook_mcp init --project YOUR_PROJECT_ID --client cursor

# Configure Claude Code (runs `claude mcp add`)
python -m gemini_notebook_mcp init --project YOUR_PROJECT_ID --client claude

# Install into the current project instead of globally
python -m gemini_notebook_mcp init --project YOUR_PROJECT_ID --scope project

# Skip gcloud steps if already authenticated
python -m gemini_notebook_mcp init --project YOUR_PROJECT_ID --skip-gcloud
```

---

## 2. Prerequisites

- **Personal Google Account** (Free, Google AI Plus, Pro, or Ultra).
  - *Note:* During Public Preview, Gemini Notebook API does **not** support Google Workspace accounts.
- Signed in to [notebook.google.com](https://notebook.google.com) **at least once** with that account.
- **Python 3.10+**.
- **Google Cloud CLI (`gcloud`)** installed with a Google Cloud Project.

---

## 3. Manual Setup (Optional)

```bash
# 1. Enable Gemini Notebook API
gcloud services enable notebook.googleapis.com --project=YOUR_PROJECT_ID

# 2. Authenticate ADC with the `notebook` scope
gcloud auth application-default login --scopes="https://www.googleapis.com/auth/cloud-platform,https://www.googleapis.com/auth/notebook"

# 3. Clone & install in editable mode (optional: .[google-auth] for native Python token refresh)
git clone https://github.com/tnnt290729-oss/gemini-notebook-mcp.git
cd gemini-notebook-mcp
pip install -e .

# 4. Verify connectivity
python -m gemini_notebook_mcp --project YOUR_PROJECT_ID check
```

---

## 4. Available MCP Tools (10 Tools)

| Tool | Description | Key Parameters |
| :--- | :--- | :--- |
| `list_notebooks` | List notebooks you own or have access to | `page_size`, `page_token`, `filter` |
| `get_notebook` | Get metadata for a specific notebook | `notebook` |
| `create_notebook` | Create a new notebook | `display_name` |
| `update_notebook` | Rename an existing notebook | `notebook`, `display_name` |
| `list_sources` | List all sources in a notebook | `notebook`, `page_size`, `page_token` |
| `get_source` | Check ingestion state (`PROCESSING`, `ACTIVE`, `FAILED`) | `source_name` |
| `add_web_source` | Add a public web URL or YouTube URL | `notebook`, `url`, `display_name`, `wait` |
| `add_text_source` | Add inline Markdown or plain text (≤ 1 MB) | `notebook`, `content`, `display_name`, `mime_type`, `wait` |
| `upload_file_source` | Upload a local file up to 200 MiB | `notebook`, `file_path`, `display_name`, `mime_type`, `wait` |
| `sync_folder_to_notebook` | Recursively upload all supported files from a folder | `notebook`, `folder_path`, `recursive`, `wait` |

### Example Prompts
- *"List all my NotebookLM notebooks."*
- *"Create a notebook named `Q4 Research`, upload everything in `./docs`, and wait until ingestion completes."*
- *"Summarize this repository's architecture in Markdown and push it to `notebooks/<ID>`."*

---

## 5. CLI Usage

All CLI commands output JSON and accept `--project <PROJECT_ID>` (or `GEMINI_NOTEBOOK_PROJECT_ID`):

```bash
python -m gemini_notebook_mcp --version
python -m gemini_notebook_mcp check
python -m gemini_notebook_mcp notebooks list
python -m gemini_notebook_mcp notebooks create "AI Research 2026"
python -m gemini_notebook_mcp sources add-url notebooks/<ID> "https://ai.google.dev/gemini-api/docs" --wait
python -m gemini_notebook_mcp sources upload notebooks/<ID> ./report.pdf --wait
python -m gemini_notebook_mcp sources sync-folder notebooks/<ID> ./docs --wait
```

---

## 6. Supported File Formats

Per the official Gemini Notebook API spec (up to **200 MiB** and **500,000 words** per file):

- **Documents:** `.pdf`, `.docx`, `.pptx`, `.odt`, `.epub`, `.rtf`, `.hwp`
- **Text / Data:** `.md`, `.markdown`, `.txt`, `.csv`
- **Audio:** `.mp3`, `.wav`, `.m4a`, `.ogg`, `.flac`, `.aac`
- **Video:** `.3gp`, `.3g2`
- **Images:** `.png`, `.jpg`, `.jpeg`, `.webp`, `.gif`, `.bmp`, `.tif`, `.tiff`, `.avif`, `.heic`, `.heif`, `.jp2`, `.ico`

---

## 7. Troubleshooting

| Error | Cause & Fix |
| :--- | :--- |
| `403 PERMISSION_DENIED` (`WORKSPACE_ACCOUNT_NOT_SUPPORTED`) | Logged in with a Google Workspace account. Re-authenticate with a personal `@gmail.com` account. |
| `404 NOT_FOUND` (`Account not found for user.`) | Sign in to [notebook.google.com](https://notebook.google.com) at least once, then retry. |
| `401 UNAUTHENTICATED` / missing scope | Re-run `python -m gemini_notebook_mcp init --project YOUR_PROJECT_ID --force-login`. |
| `429 RESOURCE_EXHAUSTED` | Rate limit reached (20 creates/uploads per minute). The client automatically waits per `RetryInfo` and retries up to 3 times. |

---

## 8. Development & License

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Released under the [MIT License](LICENSE).

---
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
  gcloud auth application-default login \
    --scopes="https://www.googleapis.com/auth/cloud-platform,https://www.googleapis.com/auth/notebook"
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

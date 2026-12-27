"""Command-line interface for Gemini Notebook (NotebookLM) API & MCP server."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, List, Optional

from . import __version__
from .auth import TokenProvider
from .client import GeminiNotebookClient
from .mcp_server import MCPServer
from .setup import run_init


def _print_json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gemini-notebook",
        description="CLI and local MCP server for the official Gemini Notebook (NotebookLM) API.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "--project",
        dest="project_id",
        default=None,
        help="Google Cloud project ID (defaults to GEMINI_NOTEBOOK_PROJECT_ID / GOOGLE_CLOUD_PROJECT / gcloud config).",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    # init
    init_cmd = sub.add_parser(
        "init",
        help="One-command setup: enable API, OAuth login, install MCP/plugin config, and verify connection.",
    )
    init_cmd.add_argument(
        "--project",
        dest="init_project_id",
        default=None,
        help="Google Cloud project ID.",
    )
    init_cmd.add_argument(
        "--client",
        choices=["antigravity", "cursor", "claude", "none"],
        default="antigravity",
        help="AI client to configure (default: antigravity).",
    )
    init_cmd.add_argument(
        "--scope",
        choices=["global", "project"],
        default="global",
        help="Install config globally or into the current project (default: global).",
    )
    init_cmd.add_argument(
        "--skip-gcloud",
        action="store_true",
        help="Skip `gcloud services enable` and OAuth login.",
    )
    init_cmd.add_argument(
        "--skip-check",
        action="store_true",
        help="Skip final live API connectivity check.",
    )
    init_cmd.add_argument(
        "--force-login",
        action="store_true",
        help="Force running `gcloud auth application-default login` even if ADC already works.",
    )

    # mcp
    sub.add_parser("mcp", help="Run the local MCP stdio server.")

    # check
    sub.add_parser("check", help="Verify Google Cloud project ID, OAuth token, and API connectivity.")

    # notebooks
    nb = sub.add_parser("notebooks", help="Manage notebooks.")
    nb_sub = nb.add_subparsers(dest="nb_command", required=True)

    nb_list = nb_sub.add_parser("list", help="List notebooks.")
    nb_list.add_argument("--page-size", type=int, default=50)
    nb_list.add_argument("--page-token", default=None)
    nb_list.add_argument("--filter", dest="filter_expr", default=None)

    nb_get = nb_sub.add_parser("get", help="Get notebook metadata.")
    nb_get.add_argument("notebook", help="Notebook ID or 'notebooks/<id>'.")

    nb_create = nb_sub.add_parser("create", help="Create a new notebook.")
    nb_create.add_argument("display_name", help="Display title of the notebook.")

    nb_rename = nb_sub.add_parser("rename", help="Rename a notebook.")
    nb_rename.add_argument("notebook", help="Notebook ID or 'notebooks/<id>'.")
    nb_rename.add_argument("display_name", help="New display title.")

    # sources
    src = sub.add_parser("sources", help="Manage notebook sources.")
    src_sub = src.add_subparsers(dest="src_command", required=True)

    src_list = src_sub.add_parser("list", help="List sources in a notebook.")
    src_list.add_argument("notebook", help="Notebook ID or 'notebooks/<id>'.")
    src_list.add_argument("--page-size", type=int, default=50)
    src_list.add_argument("--page-token", default=None)

    src_get = src_sub.add_parser("get", help="Get source status and metadata.")
    src_get.add_argument("source_name", help="Full resource name 'notebooks/<id>/sources/<id>'.")

    src_url = src_sub.add_parser("add-url", help="Add a public web URL or YouTube URL.")
    src_url.add_argument("notebook", help="Notebook ID or 'notebooks/<id>'.")
    src_url.add_argument("url", help="Public https:// URL or YouTube URL.")
    src_url.add_argument("--name", dest="display_name", default=None)
    src_url.add_argument("--wait", action="store_true", help="Wait until ACTIVE or FAILED.")

    src_text = src_sub.add_parser("add-text", help="Add inline plain text or Markdown.")
    src_text.add_argument("notebook", help="Notebook ID or 'notebooks/<id>'.")
    src_text.add_argument("--name", dest="display_name", required=True)
    src_text.add_argument("--text", default=None, help="Inline text (if omitted, reads from stdin).")
    src_text.add_argument(
        "--mime-type",
        choices=["text/markdown", "text/plain"],
        default="text/markdown",
    )
    src_text.add_argument("--wait", action="store_true", help="Wait until ACTIVE or FAILED.")

    src_upload = src_sub.add_parser("upload", help="Upload a local file (up to 200 MiB).")
    src_upload.add_argument("notebook", help="Notebook ID or 'notebooks/<id>'.")
    src_upload.add_argument("file_path", help="Path to local file.")
    src_upload.add_argument("--name", dest="display_name", default=None)
    src_upload.add_argument("--mime-type", default=None)
    src_upload.add_argument("--wait", action="store_true", help="Wait until ACTIVE or FAILED.")

    src_sync = src_sub.add_parser("sync-folder", help="Upload all supported files from a folder.")
    src_sync.add_argument("notebook", help="Notebook ID or 'notebooks/<id>'.")
    src_sync.add_argument("folder_path", help="Path to local folder.")
    src_sync.add_argument("--no-recursive", action="store_true", help="Only scan top-level files.")
    src_sync.add_argument("--wait", action="store_true", help="Wait for each file to finish processing.")

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "init":
        try:
            summary = run_init(
                project_id=args.init_project_id or args.project_id,
                client=args.client,
                scope=args.scope,
                skip_gcloud=args.skip_gcloud,
                skip_check=args.skip_check,
                force_login=args.force_login,
            )
            _print_json(summary)
            return 0
        except Exception as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    token_provider = TokenProvider(project_id=args.project_id)
    client = GeminiNotebookClient(token_provider=token_provider)

    if args.command == "mcp":
        MCPServer(client=client).run_stdio()
        return 0

    try:
        if args.command == "check":
            project_id = token_provider.get_project_id()
            token_provider.get_access_token()
            result = client.list_notebooks(page_size=5)
            _print_json(
                {
                    "status": "ok",
                    "project_id": project_id,
                    "sample_notebooks_count": len(result.get("notebooks", [])),
                }
            )
            return 0

        if args.command == "notebooks":
            if args.nb_command == "list":
                _print_json(
                    client.list_notebooks(
                        page_size=args.page_size,
                        page_token=args.page_token,
                        filter_expr=args.filter_expr,
                    )
                )
            elif args.nb_command == "get":
                _print_json(client.get_notebook(args.notebook))
            elif args.nb_command == "create":
                _print_json(client.create_notebook(args.display_name))
            elif args.nb_command == "rename":
                _print_json(client.update_notebook(args.notebook, args.display_name))
            return 0

        if args.command == "sources":
            if args.src_command == "list":
                _print_json(
                    client.list_sources(
                        notebook=args.notebook,
                        page_size=args.page_size,
                        page_token=args.page_token,
                    )
                )
            elif args.src_command == "get":
                _print_json(client.get_source(args.source_name))
            elif args.src_command == "add-url":
                res = client.create_web_source(
                    notebook=args.notebook,
                    url=args.url,
                    display_name=args.display_name,
                )
                if args.wait and res.get("name"):
                    res = client.wait_for_source(res["name"])
                _print_json(res)
            elif args.src_command == "add-text":
                content = args.text if args.text is not None else sys.stdin.read()
                res = client.create_text_source(
                    notebook=args.notebook,
                    content=content,
                    display_name=args.display_name,
                    mime_type=args.mime_type,
                )
                if args.wait and res.get("name"):
                    res = client.wait_for_source(res["name"])
                _print_json(res)
            elif args.src_command == "upload":
                res = client.upload_file_source(
                    notebook=args.notebook,
                    file_path=Path(args.file_path),
                    display_name=args.display_name,
                    mime_type=args.mime_type,
                )
                source_obj = res.get("source", res)
                if args.wait and source_obj.get("name"):
                    res = client.wait_for_source(source_obj["name"])
                _print_json(res)
            elif args.src_command == "sync-folder":
                _print_json(
                    client.sync_folder(
                        notebook=args.notebook,
                        folder_path=Path(args.folder_path),
                        recursive=not args.no_recursive,
                        wait=args.wait,
                    )
                )
            return 0
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

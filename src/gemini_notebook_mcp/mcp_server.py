"""Local MCP Stdio Server for the official Gemini Notebook (NotebookLM) API.

Implements JSON-RPC 2.0 over newline-delimited stdio (standard MCP transport)
with automatic OAuth 2.0 token refresh and local file/folder ingestion up to 200 MiB.
"""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, List, Optional, TextIO

from . import __version__
from .client import GeminiNotebookClient

PROTOCOL_VERSION = "2024-11-05"

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "list_notebooks",
        "description": "List Gemini Notebook (NotebookLM) notebooks accessible to the authenticated personal Google Account.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "page_size": {
                    "type": "integer",
                    "description": "Maximum number of notebooks to return (1-100, default 50).",
                    "default": 50,
                },
                "page_token": {
                    "type": "string",
                    "description": "Pagination token returned from a previous list_notebooks call.",
                },
                "filter": {
                    "type": "string",
                    "description": "Optional filter: 'notebook.is_owner = true' or 'notebook.is_owner = false'.",
                },
            },
        },
    },
    {
        "name": "get_notebook",
        "description": "Get metadata for a specific notebook.",
        "inputSchema": {
            "type": "object",
            "required": ["notebook"],
            "properties": {
                "notebook": {
                    "type": "string",
                    "description": "Notebook resource name ('notebooks/<id>') or bare notebook ID.",
                },
            },
        },
    },
    {
        "name": "create_notebook",
        "description": "Create a new Gemini Notebook (NotebookLM) notebook.",
        "inputSchema": {
            "type": "object",
            "required": ["display_name"],
            "properties": {
                "display_name": {
                    "type": "string",
                    "description": "Display title of the new notebook.",
                },
            },
        },
    },
    {
        "name": "update_notebook",
        "description": "Rename an existing notebook.",
        "inputSchema": {
            "type": "object",
            "required": ["notebook", "display_name"],
            "properties": {
                "notebook": {
                    "type": "string",
                    "description": "Notebook resource name ('notebooks/<id>') or bare notebook ID.",
                },
                "display_name": {
                    "type": "string",
                    "description": "New display name for the notebook.",
                },
            },
        },
    },
    {
        "name": "list_sources",
        "description": "List all sources inside a notebook.",
        "inputSchema": {
            "type": "object",
            "required": ["notebook"],
            "properties": {
                "notebook": {
                    "type": "string",
                    "description": "Notebook resource name ('notebooks/<id>') or bare notebook ID.",
                },
                "page_size": {
                    "type": "integer",
                    "description": "Maximum number of sources to return (1-100, default 50).",
                    "default": 50,
                },
                "page_token": {
                    "type": "string",
                    "description": "Pagination token from a previous list_sources call.",
                },
            },
        },
    },
    {
        "name": "get_source",
        "description": "Get metadata and processing state (PROCESSING, ACTIVE, FAILED) for a source.",
        "inputSchema": {
            "type": "object",
            "required": ["source_name"],
            "properties": {
                "source_name": {
                    "type": "string",
                    "description": "Full resource name: 'notebooks/<notebook_id>/sources/<source_id>'.",
                },
            },
        },
    },
    {
        "name": "add_web_source",
        "description": "Add a public web page URL or YouTube video URL to a notebook.",
        "inputSchema": {
            "type": "object",
            "required": ["notebook", "url"],
            "properties": {
                "notebook": {
                    "type": "string",
                    "description": "Notebook resource name ('notebooks/<id>') or bare notebook ID.",
                },
                "url": {
                    "type": "string",
                    "description": "Public https:// web URL or YouTube watch URL.",
                },
                "display_name": {
                    "type": "string",
                    "description": "Optional display title (up to 500 characters).",
                },
                "wait": {
                    "type": "boolean",
                    "description": "If true, poll until the source reaches ACTIVE or FAILED.",
                    "default": False,
                },
            },
        },
    },
    {
        "name": "add_text_source",
        "description": "Add inline plain text or Markdown content (up to 1 MB) to a notebook.",
        "inputSchema": {
            "type": "object",
            "required": ["notebook", "content"],
            "properties": {
                "notebook": {
                    "type": "string",
                    "description": "Notebook resource name ('notebooks/<id>') or bare notebook ID.",
                },
                "content": {
                    "type": "string",
                    "description": "UTF-8 plain text or Markdown content (max 1,000,000 bytes).",
                },
                "display_name": {
                    "type": "string",
                    "description": "Optional display title for the source.",
                },
                "mime_type": {
                    "type": "string",
                    "enum": ["text/markdown", "text/plain"],
                    "default": "text/markdown",
                },
                "wait": {
                    "type": "boolean",
                    "description": "If true, poll until the source reaches ACTIVE or FAILED.",
                    "default": False,
                },
            },
        },
    },
    {
        "name": "upload_file_source",
        "description": "Upload a local file (PDF, DOCX, PPTX, MD, TXT, CSV, audio, image, etc., up to 200 MiB) into a notebook.",
        "inputSchema": {
            "type": "object",
            "required": ["notebook", "file_path"],
            "properties": {
                "notebook": {
                    "type": "string",
                    "description": "Notebook resource name ('notebooks/<id>') or bare notebook ID.",
                },
                "file_path": {
                    "type": "string",
                    "description": "Absolute or relative path to the local file to upload.",
                },
                "display_name": {
                    "type": "string",
                    "description": "Optional display title (defaults to filename).",
                },
                "mime_type": {
                    "type": "string",
                    "description": "Optional explicit MIME type (auto-detected from extension if omitted).",
                },
                "wait": {
                    "type": "boolean",
                    "description": "If true, poll until the source reaches ACTIVE or FAILED.",
                    "default": False,
                },
            },
        },
    },
    {
        "name": "sync_folder_to_notebook",
        "description": "Batch-upload all supported files in a local folder into a notebook.",
        "inputSchema": {
            "type": "object",
            "required": ["notebook", "folder_path"],
            "properties": {
                "notebook": {
                    "type": "string",
                    "description": "Notebook resource name ('notebooks/<id>') or bare notebook ID.",
                },
                "folder_path": {
                    "type": "string",
                    "description": "Path to the local directory to scan and upload.",
                },
                "recursive": {
                    "type": "boolean",
                    "description": "Scan subdirectories recursively (default true).",
                    "default": True,
                },
                "wait": {
                    "type": "boolean",
                    "description": "Wait for each uploaded source to reach ACTIVE/FAILED.",
                    "default": False,
                },
            },
        },
    },
]


class UnknownToolError(Exception):
    """Raised when an MCP client calls an unknown tool name."""


class InvalidParamsError(Exception):
    """Raised when required MCP tool parameters are missing or invalid."""


def _require_str(args: Dict[str, Any], key: str) -> str:
    val = args.get(key)
    if not isinstance(val, str) or not val.strip():
        raise InvalidParamsError(f"Missing or invalid required string argument: '{key}'")
    return val


class MCPServer:
    """Minimal, spec-compliant MCP stdio server wrapping GeminiNotebookClient."""

    def __init__(self, client: Optional[GeminiNotebookClient] = None) -> None:
        self.client = client or GeminiNotebookClient()

    def dispatch_tool(self, name: str, args: Dict[str, Any]) -> Any:
        if name == "list_notebooks":
            return self.client.list_notebooks(
                page_size=int(args.get("page_size", 50)),
                page_token=args.get("page_token"),
                filter_expr=args.get("filter"),
            )
        if name == "get_notebook":
            return self.client.get_notebook(_require_str(args, "notebook"))
        if name == "create_notebook":
            return self.client.create_notebook(_require_str(args, "display_name"))
        if name == "update_notebook":
            return self.client.update_notebook(
                _require_str(args, "notebook"),
                _require_str(args, "display_name"),
            )
        if name == "list_sources":
            return self.client.list_sources(
                notebook=_require_str(args, "notebook"),
                page_size=int(args.get("page_size", 50)),
                page_token=args.get("page_token"),
            )
        if name == "get_source":
            return self.client.get_source(_require_str(args, "source_name"))
        if name == "add_web_source":
            res = self.client.create_web_source(
                notebook=_require_str(args, "notebook"),
                url=_require_str(args, "url"),
                display_name=args.get("display_name"),
            )
            if args.get("wait") and res.get("name"):
                return self.client.wait_for_source(res["name"])
            return res
        if name == "add_text_source":
            res = self.client.create_text_source(
                notebook=_require_str(args, "notebook"),
                content=_require_str(args, "content"),
                display_name=args.get("display_name"),
                mime_type=args.get("mime_type", "text/markdown"),
            )
            if args.get("wait") and res.get("name"):
                return self.client.wait_for_source(res["name"])
            return res
        if name == "upload_file_source":
            res = self.client.upload_file_source(
                notebook=_require_str(args, "notebook"),
                file_path=_require_str(args, "file_path"),
                display_name=args.get("display_name"),
                mime_type=args.get("mime_type"),
            )
            source_obj = res.get("source", res)
            if args.get("wait") and source_obj.get("name"):
                return self.client.wait_for_source(source_obj["name"])
            return res
        if name == "sync_folder_to_notebook":
            return self.client.sync_folder(
                notebook=_require_str(args, "notebook"),
                folder_path=_require_str(args, "folder_path"),
                recursive=bool(args.get("recursive", True)),
                wait=bool(args.get("wait", False)),
            )
        raise UnknownToolError(f"Unknown tool: {name}")

    def handle_request(self, request: Any) -> Optional[Dict[str, Any]]:
        if not isinstance(request, dict):
            return {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Invalid Request: expected JSON object"},
            }

        # Per JSON-RPC 2.0, notifications have no "id" member and expect no response.
        if "id" not in request:
            return None

        req_id = request.get("id")
        method = request.get("method")
        params = request.get("params")
        if params is None:
            params = {}
        elif not isinstance(params, dict):
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": "Invalid params: expected JSON object"},
            }

        if method == "initialize":
            client_version = params.get("protocolVersion") or PROTOCOL_VERSION
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": client_version,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {
                        "name": "gemini-notebook-mcp",
                        "version": __version__,
                    },
                },
            }

        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}

        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": TOOLS},
            }

        if method == "tools/call":
            tool_name = params.get("name")
            tool_args = params.get("arguments")
            if tool_args is None:
                tool_args = {}
            if not isinstance(tool_name, str) or not isinstance(tool_args, dict):
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32602, "message": "Missing or invalid tool name/arguments"},
                }
            try:
                output = self.dispatch_tool(tool_name, tool_args)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(output, ensure_ascii=False, indent=2),
                            }
                        ],
                        "structuredContent": output if isinstance(output, dict) else {"result": output},
                        "isError": False,
                    },
                }
            except UnknownToolError as exc:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": str(exc)},
                }
            except InvalidParamsError as exc:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32602, "message": str(exc)},
                }
            except Exception as exc:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": f"Error: {exc}"}],
                        "isError": True,
                    },
                }

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }

    def run_stdio(
        self,
        stdin: TextIO = sys.stdin,
        stdout: TextIO = sys.stdout,
    ) -> None:
        for raw_line in stdin:
            line = raw_line.strip()
            if not line:
                continue
            try:
                request = json.loads(line)
            except json.JSONDecodeError as exc:
                response: Optional[Dict[str, Any]] = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"Parse error: {exc}"},
                }
            else:
                response = self.handle_request(request)

            if response is not None:
                stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
                stdout.flush()


def main() -> None:
    server = MCPServer()
    server.run_stdio()


if __name__ == "__main__":
    main()

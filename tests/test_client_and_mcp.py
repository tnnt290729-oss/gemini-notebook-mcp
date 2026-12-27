"""Unit tests for TokenProvider, GeminiNotebookClient, MCPServer, and CLI."""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from gemini_notebook_mcp import cli, setup as setup_mod
from gemini_notebook_mcp.auth import TokenProvider
from gemini_notebook_mcp.client import (
    GeminiNotebookClient,
    NotebookAPIError,
    guess_mime_type,
    normalize_notebook_name,
)
from gemini_notebook_mcp.mcp_server import MCPServer


class FakeTokenProvider(TokenProvider):
    def __init__(self, project_id: str = "demo-project", token: str = "tok-1") -> None:
        super().__init__(project_id=project_id)
        self.token = token
        self.refresh_calls = 0

    def get_access_token(self, force_refresh: bool = False) -> str:
        if force_refresh:
            self.refresh_calls += 1
            self.token = f"tok-refreshed-{self.refresh_calls}"
        return self.token


class FakeHTTPResponse:
    def __init__(self, body: bytes, status: int = 200, headers: dict | None = None) -> None:
        self._body = body
        self.status = status
        self.headers = headers or {}

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "FakeHTTPResponse":
        return self

    def __exit__(self, *args) -> None:
        return None


class TestAuth(unittest.TestCase):
    def test_project_and_token_from_env(self) -> None:
        with mock.patch.dict(
            os.environ,
            {
                "GEMINI_NOTEBOOK_PROJECT_ID": "env-proj",
                "GEMINI_NOTEBOOK_ACCESS_TOKEN": "env-token",
            },
            clear=False,
        ):
            provider = TokenProvider()
            self.assertEqual(provider.get_project_id(), "env-proj")
            self.assertEqual(provider.get_access_token(), "env-token")


class TestClient(unittest.TestCase):
    def test_normalize_notebook_name(self) -> None:
        self.assertEqual(normalize_notebook_name("abc-123"), "notebooks/abc-123")
        self.assertEqual(normalize_notebook_name("notebooks/abc-123"), "notebooks/abc-123")
        with self.assertRaises(ValueError):
            normalize_notebook_name("   ")

    def test_guess_mime_type(self) -> None:
        self.assertEqual(guess_mime_type(Path("doc.pdf")), "application/pdf")
        self.assertEqual(guess_mime_type(Path("notes.md")), "text/markdown")
        with self.assertRaises(ValueError):
            guess_mime_type(Path("archive.zip"))

    def test_input_validation(self) -> None:
        client = GeminiNotebookClient(token_provider=FakeTokenProvider())
        with self.assertRaises(ValueError):
            client.create_notebook("   ")
        with self.assertRaises(ValueError):
            client.update_notebook("n1", "")
        with self.assertRaises(ValueError):
            client.get_source("   ")
        with self.assertRaises(ValueError):
            client.create_web_source("n1", "ftp://example.com/file")
        with self.assertRaises(ValueError):
            client.create_text_source("n1", "   ")

    def test_create_notebook_and_headers(self) -> None:
        provider = FakeTokenProvider(project_id="my-gcp-proj", token="secret-tok")
        client = GeminiNotebookClient(token_provider=provider)
        captured = {}

        def fake_urlopen(req, timeout=None):
            captured["url"] = req.full_url
            captured["method"] = req.get_method()
            captured["headers"] = {k.lower(): v for k, v in req.header_items()}
            captured["body"] = json.loads(req.data.decode("utf-8"))
            return FakeHTTPResponse(
                json.dumps({"name": "notebooks/n1", "displayName": "Research"}).encode("utf-8")
            )

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            res = client.create_notebook("Research")

        self.assertEqual(res["name"], "notebooks/n1")
        self.assertEqual(captured["method"], "POST")
        self.assertEqual(captured["url"], "https://notebook.googleapis.com/v1/notebooks")
        self.assertEqual(captured["headers"]["authorization"], "Bearer secret-tok")
        self.assertEqual(captured["headers"]["x-goog-user-project"], "my-gcp-proj")
        self.assertEqual(captured["body"], {"displayName": "Research"})

    def test_401_triggers_token_refresh_and_retry(self) -> None:
        provider = FakeTokenProvider()
        client = GeminiNotebookClient(token_provider=provider)
        calls = {"count": 0}

        def fake_urlopen(req, timeout=None):
            calls["count"] += 1
            if calls["count"] == 1:
                raise urllib.error.HTTPError(
                    req.full_url,
                    401,
                    "Unauthorized",
                    hdrs={},
                    fp=io.BytesIO(b'{"error":{"message":"Token expired"}}'),
                )
            return FakeHTTPResponse(b'{"notebooks":[]}')

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            res = client.list_notebooks()

        self.assertEqual(res, {"notebooks": []})
        self.assertEqual(calls["count"], 2)
        self.assertEqual(provider.refresh_calls, 1)

    def test_429_respects_retry_info(self) -> None:
        provider = FakeTokenProvider()
        slept = []
        client = GeminiNotebookClient(token_provider=provider, sleep_fn=slept.append)
        calls = {"count": 0}

        err_body = json.dumps(
            {
                "error": {
                    "code": 429,
                    "message": "Resource has been exhausted",
                    "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "2s"}],
                }
            }
        ).encode("utf-8")

        def fake_urlopen(req, timeout=None):
            calls["count"] += 1
            if calls["count"] == 1:
                raise urllib.error.HTTPError(
                    req.full_url, 429, "Too Many Requests", hdrs={}, fp=io.BytesIO(err_body)
                )
            return FakeHTTPResponse(b'{"sources":[]}')

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            res = client.list_sources("n1")

        self.assertEqual(res, {"sources": []})
        self.assertEqual(slept, [2.0])

    def test_multipart_upload_and_sync_folder(self) -> None:
        provider = FakeTokenProvider()
        client = GeminiNotebookClient(token_provider=provider)
        uploaded_urls = []

        def fake_urlopen(req, timeout=None):
            uploaded_urls.append(req.full_url)
            return FakeHTTPResponse(
                json.dumps(
                    {
                        "source": {
                            "name": f"notebooks/n1/sources/s{len(uploaded_urls)}",
                            "state": "PROCESSING",
                        }
                    }
                ).encode("utf-8")
            )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sub = root / "sub"
            sub.mkdir()
            (sub / "notes.md").write_text("# Hello", encoding="utf-8")
            (root / "ignore.zip").write_bytes(b"PK\x03\x04")
            (root / ".hidden.md").write_text("hidden", encoding="utf-8")

            with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
                report = client.sync_folder("n1", root)

        self.assertEqual(report["uploaded_count"], 1)
        self.assertEqual(report["uploaded"][0]["file"], "sub/notes.md")
        self.assertEqual(report["skipped_count"], 1)
        self.assertEqual(report["error_count"], 0)
        self.assertIn("uploadType=multipart", uploaded_urls[0])

    def test_resumable_upload_two_step(self) -> None:
        provider = FakeTokenProvider()
        client = GeminiNotebookClient(token_provider=provider)
        seen_requests = []

        def fake_urlopen(req, timeout=None):
            hdrs = {k.lower(): v for k, v in req.header_items()}
            seen_requests.append((req.full_url, hdrs, req.data))
            if len(seen_requests) == 1:
                return FakeHTTPResponse(
                    b"",
                    status=200,
                    headers={"X-Goog-Upload-URL": "https://notebook.googleapis.com/upload-session/xyz"},
                )
            return FakeHTTPResponse(
                json.dumps({"source": {"name": "notebooks/n1/sources/s99", "state": "PROCESSING"}}).encode("utf-8")
            )

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            res = client._upload_resumable("notebooks/n1", "big.pdf", "application/pdf", b"%PDF-1.4 data")

        self.assertEqual(res["source"]["name"], "notebooks/n1/sources/s99")
        self.assertEqual(len(seen_requests), 2)
        # Step 1 sends auth and start protocol
        self.assertEqual(seen_requests[0][1]["x-goog-upload-protocol"], "resumable")
        self.assertIn("authorization", seen_requests[0][1])
        # Step 2 uploads to session URL without Authorization header
        self.assertEqual(seen_requests[1][0], "https://notebook.googleapis.com/upload-session/xyz")
        self.assertNotIn("authorization", seen_requests[1][1])
        self.assertEqual(seen_requests[1][2], b"%PDF-1.4 data")

    def test_wait_for_source_polling(self) -> None:
        provider = FakeTokenProvider()
        slept = []
        client = GeminiNotebookClient(token_provider=provider, sleep_fn=slept.append)
        states = iter(["PROCESSING", "ACTIVE"])

        def fake_urlopen(req, timeout=None):
            st = next(states)
            return FakeHTTPResponse(json.dumps({"name": "notebooks/n1/sources/s1", "state": st}).encode("utf-8"))

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            res = client.wait_for_source("notebooks/n1/sources/s1", timeout_sec=30, initial_delay_sec=1.0)

        self.assertEqual(res["state"], "ACTIVE")
        self.assertEqual(slept, [1.0])


class TestMCPServer(unittest.TestCase):
    def test_initialize_list_call_and_error_codes(self) -> None:
        mock_client = mock.MagicMock(spec=GeminiNotebookClient)
        mock_client.create_notebook.return_value = {
            "name": "notebooks/nb-42",
            "displayName": "Test NB",
        }
        mock_client.get_notebook.side_effect = NotebookAPIError(404, "Not found")
        server = MCPServer(client=mock_client)

        stdin = io.StringIO(
            "\n".join(
                [
                    json.dumps(
                        {
                            "jsonrpc": "2.0",
                            "id": 1,
                            "method": "initialize",
                            "params": {"protocolVersion": "2024-11-05"},
                        }
                    ),
                    json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
                    json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
                    json.dumps(
                        {
                            "jsonrpc": "2.0",
                            "id": 3,
                            "method": "tools/call",
                            "params": {
                                "name": "create_notebook",
                                "arguments": {"display_name": "Test NB"},
                            },
                        }
                    ),
                    # Missing required argument -> must be -32602 Invalid params (NOT -32601)
                    json.dumps(
                        {
                            "jsonrpc": "2.0",
                            "id": 4,
                            "method": "tools/call",
                            "params": {"name": "create_notebook", "arguments": {}},
                        }
                    ),
                    # Unknown tool -> -32601 Method not found
                    json.dumps(
                        {
                            "jsonrpc": "2.0",
                            "id": 5,
                            "method": "tools/call",
                            "params": {"name": "nonexistent_tool", "arguments": {}},
                        }
                    ),
                    # Runtime API error -> isError: True
                    json.dumps(
                        {
                            "jsonrpc": "2.0",
                            "id": 6,
                            "method": "tools/call",
                            "params": {"name": "get_notebook", "arguments": {"notebook": "missing"}},
                        }
                    ),
                    # Non-object JSON -> -32600 Invalid Request
                    "[]",
                ]
            )
            + "\n"
        )
        stdout = io.StringIO()
        server.run_stdio(stdin=stdin, stdout=stdout)

        lines = [json.loads(line) for line in stdout.getvalue().strip().splitlines()]
        self.assertEqual(len(lines), 7)  # notification produces no output
        self.assertEqual(lines[0]["id"], 1)
        self.assertEqual(lines[0]["result"]["serverInfo"]["name"], "gemini-notebook-mcp")
        self.assertEqual(lines[1]["id"], 2)
        self.assertEqual(len(lines[1]["result"]["tools"]), 10)
        self.assertEqual(lines[2]["id"], 3)
        self.assertFalse(lines[2]["result"]["isError"])
        self.assertEqual(lines[2]["result"]["structuredContent"]["name"], "notebooks/nb-42")
        self.assertEqual(lines[3]["id"], 4)
        self.assertEqual(lines[3]["error"]["code"], -32602)
        self.assertEqual(lines[4]["id"], 5)
        self.assertEqual(lines[4]["error"]["code"], -32601)
        self.assertEqual(lines[5]["id"], 6)
        self.assertTrue(lines[5]["result"]["isError"])
        self.assertEqual(lines[6]["error"]["code"], -32600)


class TestCLI(unittest.TestCase):
    def test_cli_notebooks_list(self) -> None:
        buf = io.StringIO()
        with (
            mock.patch.object(
                GeminiNotebookClient,
                "list_notebooks",
                return_value={"notebooks": [{"name": "notebooks/n1", "displayName": "Demo"}]},
            ),
            mock.patch("sys.stdout", buf),
        ):
            rc = cli.main(["--project", "demo-proj", "notebooks", "list"])
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertEqual(data["notebooks"][0]["name"], "notebooks/n1")

    def test_init_installs_antigravity_plugin(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp)
            plugin_dir = setup_mod.install_antigravity_plugin(
                project_id="my-proj-123",
                scope="global",
                home_dir=fake_home,
                python_executable="/usr/bin/python3",
            )
            self.assertEqual(
                plugin_dir,
                fake_home / ".gemini" / "config" / "plugins" / "gemini-notebook",
            )
            mcp_cfg = json.loads((plugin_dir / "mcp_config.json").read_text(encoding="utf-8"))
            entry = mcp_cfg["mcpServers"]["gemini-notebook"]
            self.assertEqual(entry["command"], "/usr/bin/python3")
            self.assertEqual(entry["args"], ["-m", "gemini_notebook_mcp", "mcp"])
            self.assertEqual(entry["env"]["GEMINI_NOTEBOOK_PROJECT_ID"], "my-proj-123")
            self.assertTrue((plugin_dir / "plugin.json").exists())
            self.assertIn("gemini-notebook", (plugin_dir / "skills" / "gemini-notebook" / "SKILL.md").read_text(encoding="utf-8"))

    def test_init_merges_cursor_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp)
            cursor_cfg = fake_home / ".cursor" / "mcp.json"
            cursor_cfg.parent.mkdir(parents=True, exist_ok=True)
            cursor_cfg.write_text(
                json.dumps({"mcpServers": {"other": {"command": "other-mcp"}}}),
                encoding="utf-8",
            )
            written = setup_mod.install_cursor_config(
                project_id="my-proj-123",
                scope="global",
                home_dir=fake_home,
                python_executable="/usr/bin/python3",
            )
            data = json.loads(written.read_text(encoding="utf-8"))
            self.assertIn("other", data["mcpServers"])
            self.assertEqual(
                data["mcpServers"]["gemini-notebook"]["env"]["GEMINI_NOTEBOOK_PROJECT_ID"],
                "my-proj-123",
            )

    def test_cli_init_skip_gcloud_and_check(self) -> None:
        buf = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            fake_cwd = Path(tmp)
            with (
                mock.patch("gemini_notebook_mcp.setup.Path.cwd", return_value=fake_cwd),
                mock.patch("sys.stdout", buf),
            ):
                rc = cli.main(
                    [
                        "init",
                        "--project",
                        "demo-proj",
                        "--client",
                        "antigravity",
                        "--scope",
                        "project",
                        "--skip-gcloud",
                        "--skip-check",
                    ]
                )
            self.assertEqual(rc, 0)
            out = json.loads(buf.getvalue())
            self.assertEqual(out["status"], "ok")
            self.assertEqual(out["project_id"], "demo-proj")
            self.assertTrue(
                (fake_cwd / ".agents" / "plugins" / "gemini-notebook" / "mcp_config.json").exists()
            )


if __name__ == "__main__":
    unittest.main()

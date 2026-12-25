"""Allow running via `python -m gemini_notebook_mcp`."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())

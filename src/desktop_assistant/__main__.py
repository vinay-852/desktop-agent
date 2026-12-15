"""Support ``python -m desktop_assistant`` as an alias for the ``desktop-assistant`` command."""

from __future__ import annotations

from desktop_assistant.cli import main

if __name__ == "__main__":
    raise SystemExit(main())

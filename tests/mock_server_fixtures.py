"""Locate the sibling mock-server checkout in regular checkouts and worktrees."""

import os
from pathlib import Path


def _default_mock_server_root() -> Path:
    project_root = Path(__file__).resolve().parents[1]
    for parent in project_root.parents:
        candidate = parent / "fnos-mock-server"
        if (candidate / "requests").is_dir() and (candidate / "responses").is_dir():
            return candidate
    return project_root.parent / "fnos-mock-server"


MOCK_SERVER_ROOT = Path(
    os.environ.get("FNOS_MOCK_SERVER_ROOT") or _default_mock_server_root()
).expanduser().resolve()

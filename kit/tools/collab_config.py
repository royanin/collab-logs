#!/usr/bin/env python3
"""Project settings for the collaboration kit, read from `collab.toml` at the project root.

    python3 tools/collab_config.py get records.usage     # print one setting (lists: one item per line)

The project root is the parent of this `tools/` directory, or $COLLAB_ROOT if set. A missing file or key falls back to
DEFAULTS, so a project that has not been configured still works. Needs Python 3.11+ (tomllib)."""
from __future__ import annotations

import os
import sys
import tomllib
from pathlib import Path

DEFAULTS: dict = {
    "project": "",
    "records": {"log": "plan/LOG.md", "queue": "plan/open_work_next.md", "reviews": "plan/review", "usage": "plan/usage"},
    "log": {"row_max_chars": 150, "enforce": False},
    # A "production write" is anything that makes a LOG row mandatory for today. Patterns are relative to the project
    # root, may contain {today} (YYYY-MM-DD), and may point outside it. `command` (exit 0 = a write happened) is an alternative.
    "production_write": {"globs": [], "command": ""},
    "tasks": {"template": "docs/collab/task_doc.template.md"},
    "agents": {"enabled": ["claude", "codex"]},
}


def find_root() -> Path:
    env = os.environ.get("COLLAB_ROOT")
    return Path(env).resolve() if env else Path(__file__).resolve().parent.parent


def load(root: Path | None = None) -> dict:
    root = root or find_root()
    cfg = {k: (dict(v) if isinstance(v, dict) else v) for k, v in DEFAULTS.items()}
    path = root / "collab.toml"
    if path.exists():
        with path.open("rb") as f:
            user = tomllib.load(f)
        for k, v in user.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    return cfg


def get(cfg: dict, dotted: str):
    cur = cfg
    for part in dotted.split("."):
        cur = cur[part]
    return cur


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) != 2 or a[0] != "get":
        print(__doc__, file=sys.stderr)
        return 2
    try:
        v = get(load(), a[1])
    except (KeyError, TypeError):
        print(f"no such setting: {a[1]}", file=sys.stderr)
        return 1
    print("\n".join(map(str, v)) if isinstance(v, list) else str(v).lower() if isinstance(v, bool) else v)
    return 0


if __name__ == "__main__":
    sys.exit(main())

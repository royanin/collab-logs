#!/usr/bin/env python3
"""Project settings for the collaboration kit, read from `collab.toml` at the project root.

    python3 tools/collab_config.py get records.usage     # print one setting (lists: one item per line)

The project root is the parent of this `tools/` directory, or $COLLAB_ROOT if set. A missing file or key falls back to
DEFAULTS, so a project that has not been configured still works. Works on Python 3.9+: with 3.11+ it uses `tomllib`; on older
Pythons it falls back to a small reader for the subset of TOML that collab.toml uses (tables, strings, booleans, numbers and arrays
of those). An unsupported construct raises ConfigError with a clear message instead of failing silently."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

try:
    import tomllib as _tomllib
except ModuleNotFoundError:        # Python < 3.11
    _tomllib = None


class ConfigError(ValueError):
    pass

DEFAULTS: dict = {
    "project": "",
    "records": {"log": "plan/LOG.md", "queue": "plan/open_work_next.md", "tasks": "plan/tasks", "usage": "plan/usage"},
    "log": {"row_max_chars": 150, "enforce": False},
    # A "production write" is anything that makes a LOG row mandatory for today. Patterns are relative to the project
    # root, may contain {today} (YYYY-MM-DD), and may point outside it. `command` (exit 0 = a write happened) is an alternative.
    "production_write": {"globs": [], "command": ""},
    "tasks": {"template": "docs/collab/task_doc.template.md", "nudge": True},
    # Paths that are samples, not this project's records: never read them to classify docs or rebuild history.
    "inventory": {"ignore": ["**/templates/**", "**/examples/**", "demos/**"]},
    "agents": {"enabled": ["claude", "codex"]},
    "secrets": {"precommit": False},        # warn in pre-commit when a commit adds something that looks like a secret (noisy; opt in)
    "areas": {},                            # path prefix -> LOG area for the backfill, e.g. "docs/" = "docs" (else the top-level folder)
    "status": {"stale_task_days": 14, "uncommitted_hours": 24},     # `status.py` drift thresholds
    "usage": {"expiry_warn_days": 20},      # doctor warns when an unrecorded transcript is this old (agents may delete theirs after about 30 days)
}


# ---------------------------------------------------------------- minimal TOML reader (Python < 3.11)
def _strip_comment(line: str) -> str:
    out, q, i = [], None, 0
    while i < len(line):
        c = line[i]
        if q:
            out.append(c)
            if c == "\\" and q == '"' and i + 1 < len(line):
                out.append(line[i + 1])
                i += 1
            elif c == q:
                q = None
        elif c in "\"'":
            q = c
            out.append(c)
        elif c == "#":
            break
        else:
            out.append(c)
        i += 1
    return "".join(out).strip()


def _depth(s: str) -> int:
    d, q, i = 0, None, 0
    while i < len(s):
        c = s[i]
        if q:
            if c == "\\" and q == '"':
                i += 1
            elif c == q:
                q = None
        elif c in "\"'":
            q = c
        elif c == "[":
            d += 1
        elif c == "]":
            d -= 1
        i += 1
    return d


def _split_items(inner: str) -> list:
    items, cur, d, q, i = [], [], 0, None, 0
    while i < len(inner):
        c = inner[i]
        if q:
            cur.append(c)
            if c == "\\" and q == '"' and i + 1 < len(inner):
                cur.append(inner[i + 1])
                i += 1
            elif c == q:
                q = None
        elif c in "\"'":
            q = c
            cur.append(c)
        elif c == "[":
            d += 1
            cur.append(c)
        elif c == "]":
            d -= 1
            cur.append(c)
        elif c == "," and d == 0:
            items.append("".join(cur).strip())
            cur = []
        else:
            cur.append(c)
        i += 1
    tail = "".join(cur).strip()
    if tail:
        items.append(tail)
    return [x for x in items if x]


def _value(s: str):
    s = s.strip()
    if not s:
        raise ConfigError("empty value")
    if s[0] == "[" and s[-1] == "]":
        return [_value(x) for x in _split_items(s[1:-1])]
    if s[:3] in ('"""', "'''"):
        raise ConfigError("multi-line strings need Python 3.11+ (tomllib)")
    if s[0] == '"' and s[-1] == '"' and len(s) >= 2:
        try:
            return json.loads(s)
        except ValueError as e:
            raise ConfigError(f"unsupported string escape in {s}") from e
    if s[0] == "'" and s[-1] == "'" and len(s) >= 2:
        return s[1:-1]
    if s in ("true", "false"):
        return s == "true"
    for conv in (int, float):
        try:
            return conv(s.replace("_", ""))
        except ValueError:
            pass
    raise ConfigError(f"unsupported value: {s} (inline tables and dates need Python 3.11+)")


def _loads_minimal(text: str) -> dict:
    root: dict = {}
    cur = root
    lines = text.splitlines()
    n = 0
    while n < len(lines):
        line = _strip_comment(lines[n])
        n += 1
        if not line:
            continue
        if line.startswith("[") and line.endswith("]") and "=" not in line:
            cur = root
            for part in line.strip("[] ").split("."):
                cur = cur.setdefault(part.strip().strip('"'), {})
            continue
        if "=" not in line:
            raise ConfigError(f"line {n}: not a key = value pair: {line}")
        key, _, val = line.partition("=")
        key, val = key.strip().strip('"'), val.strip()
        while val.startswith("[") and _depth(val) > 0 and n < len(lines):   # array continues on the next lines
            val += " " + _strip_comment(lines[n])
            n += 1
        cur[key] = _value(val)
    return root


def loads(text: str) -> dict:
    return _tomllib.loads(text) if _tomllib else _loads_minimal(text)


def now():
    """The current time (UTC, aware). `COLLAB_NOW=2026-01-15T10:00:00Z` fixes it, so a scripted history (the demos) can be reproduced exactly."""
    from datetime import datetime, timezone
    fixed = os.environ.get("COLLAB_NOW")
    if fixed:
        return datetime.fromisoformat(fixed.replace("Z", "+00:00")).astimezone(timezone.utc)
    return datetime.now(timezone.utc)


def find_root() -> Path:
    env = os.environ.get("COLLAB_ROOT")
    return Path(env).resolve() if env else Path(__file__).resolve().parent.parent


def load(root: Path | None = None) -> dict:
    root = root or find_root()
    cfg = {k: (dict(v) if isinstance(v, dict) else v) for k, v in DEFAULTS.items()}
    path = root / "collab.toml"
    if path.exists():
        try:
            user = loads(path.read_text())
        except ConfigError:
            raise
        except Exception as e:     # tomllib.TOMLDecodeError and friends
            raise ConfigError(f"{path.name}: {e}") from e
        for k, v in user.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    return _legacy_task_folder(root, cfg, user_records=(user.get("records", {}) if path.exists() else {}))


def _legacy_task_folder(root: Path, cfg: dict, user_records: dict) -> dict:
    """The task-doc folder was `plan/review` before 2026-12-03 (config key `reviews`). A project that still uses it keeps working:
    an explicit `reviews` key is honoured, and with no explicit setting an existing `plan/review` is used while `plan/tasks` is absent."""
    rec = cfg["records"]
    legacy = rec.pop("reviews", None)
    if "tasks" in user_records:
        return cfg
    if legacy:
        rec["tasks"] = legacy
    elif not (root / rec["tasks"]).is_dir() and (root / "plan/review").is_dir():
        rec["tasks"] = "plan/review"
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

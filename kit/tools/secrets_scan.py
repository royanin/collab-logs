#!/usr/bin/env python3
"""A small, conservative secrets scan (DESIGN 11.11): used before backfilled drafts are committed, and to keep credential-like files from being read.

    python3 tools/secrets_scan.py FILE...        # print `file:line: kind` for each finding (never the secret itself); exit 1 if any
    python3 tools/secrets_scan.py --staged       # scan the lines the current commit adds (opt-in for the pre-commit hook: [secrets] precommit = true)

It looks for private-key blocks, well-known token shapes (AWS, GitHub, Slack, Google, `sk-` keys, JWTs), `Authorization: Bearer`, passwords in URLs, and
`api_key = <long value>` assignments. It is a safety net with false positives and false negatives, not a guarantee. Python 3.9+, standard library only."""
from __future__ import annotations

import fnmatch
import re
import subprocess
import sys
from pathlib import Path

PATTERNS = [
    ("private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("AWS access key id", re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{20,})\b")),
    ("Slack token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("API key (sk- prefix)", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("JSON web token", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    ("bearer token", re.compile(r"(?i)\bauthorization:\s*bearer\s+[A-Za-z0-9._~+/=-]{16,}")),
    ("password in a URL", re.compile(r"://[^/\s:@]+:[^/\s@]{3,}@")),
    ("secret assignment", re.compile(r"(?i)\b(api[_-]?key|secret[_-]?key|secret|access[_-]?token|auth[_-]?token|password|passwd)\b\s*[:=]\s*['\"]?[A-Za-z0-9/+_=.~-]{16,}")),
]
CREDENTIAL_FILES = [".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa", "id_rsa.*", "id_ed25519", "id_ed25519.*", "credentials", "credentials.*",
                    ".netrc", ".npmrc", ".pypirc", "*.keystore", "secrets.*", "*.tfvars", "auth.json", "token.json", "tokens.json", "client_secret*.json",
                    "service-account*.json", "application_default_credentials.json", "*.kdbx", "*.ovpn"]
CREDENTIAL_DIRS = {".ssh", ".aws", ".gnupg", ".kube", ".docker", ".azure"}      # a path inside one of these is never read


def scan_text(text: str) -> list:
    """(line number, kind) for every finding; the matched text is never returned."""
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        for kind, rx in PATTERNS:
            if rx.search(line):
                out.append((n, kind))
                break
    return out


def credential_path(path: str) -> bool:
    """Files whose names say they hold credentials: never read them, even inside an approved folder."""
    parts = Path(path).parts
    return any(fnmatch.fnmatch(parts[-1] if parts else "", pat) for pat in CREDENTIAL_FILES) or any(d in CREDENTIAL_DIRS for d in parts)


def staged_added_lines(root: Path) -> dict:
    r = subprocess.run(["git", "-C", str(root), "diff", "--cached", "-U0", "--no-color"], capture_output=True, text=True)
    files: dict = {}
    cur = None
    for line in r.stdout.splitlines():
        if line.startswith("+++ b/"):
            cur = line[6:]
            files[cur] = []
        elif line.startswith("+") and not line.startswith("+++") and cur:
            files[cur].append(line[1:])
    return files


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    found = 0
    if a == ["--staged"]:
        root = Path(subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True).stdout.strip() or ".")
        for f, lines in staged_added_lines(root).items():
            if credential_path(f):
                print(f"{f}: file name looks like a credentials file")
                found += 1
            for n, kind in scan_text("\n".join(lines)):
                print(f"{f}: added line {n}: {kind}")
                found += 1
        return 1 if found else 0
    if not a:
        print(__doc__, file=sys.stderr)
        return 2
    for f in a:
        p = Path(f)
        if credential_path(f):
            print(f"{f}: file name looks like a credentials file (not read)")
            found += 1
            continue
        try:
            text = p.read_text(errors="replace")
        except OSError as e:
            print(f"{f}: cannot read ({e})", file=sys.stderr)
            return 2
        for n, kind in scan_text(text):
            print(f"{f}:{n}: {kind}")
            found += 1
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())

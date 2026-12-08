#!/usr/bin/env python3
"""Draft LOG rows from git history, for a person to review (DESIGN 10.2 tier 1, adoption steps 5 and 6). No model, no tokens.

    python3 tools/backfill.py draft  [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--out FILE] [--skip-logged-days]   # write a review file; the LOG is not touched
    python3 tools/backfill.py accept FILE                                                      # append the rows marked [x] to the LOG

Commits are clustered by day and area (one row per cluster, so small commits do not each get a row). A commit that touches only the
records themselves (LOG, queue, usage ledger, draft files, collab.toml) is skipped, and so is a commit that only installs the kit or applies its approved touch points. The area comes from `[areas]` in collab.toml (longest matching path prefix),
else the commit's top-level folder. Every row is labelled `inferred:<hash>`; long first lines are cut at a word boundary and flagged
`[trimmed]` in the review file so the reviewer can rewrite them. Rows already in the LOG (by hash) are not drafted again.
`--skip-logged-days` leaves out days that already have a LOG row (for a project whose hand-written log already covers its work). When the repo's first commit looks like an
import (many files, or "import", "initial", "extract" in the subject) the draft starts with one `origin` row saying that earlier history is not in git.
`accept` puts each row in date order among the existing rows (existing rows are never changed or moved) and refuses if a row fails the LOG lint or looks like a secret."""
from __future__ import annotations

import re
import subprocess
import sys
from collections import Counter, OrderedDict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collab_config as K  # noqa: E402
import lint_log  # noqa: E402
import secrets_scan  # noqa: E402

SEP = "\x1e"


def git(root: Path, *args) -> str:
    r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:2])} failed: {r.stderr.strip()[:200]}")
    return r.stdout


def commits(root: Path, since: str = "", until: str = "") -> list:
    args = ["log", "--reverse", "--no-merges", "--date=short", f"--format={SEP}%h\t%ad\t%an\t%s", "--name-only"]
    if since:
        args.append(f"--since={since}")
    if until:
        args.append(f"--until={until} 23:59:59")
    out = []
    for block in git(root, *args).split(SEP)[1:]:
        head, _, files = block.partition("\n")
        h, d, author, subject = (head.split("\t", 3) + [""] * 4)[:4]
        out.append({"hash": h, "date": d, "author": author, "subject": subject.strip(), "files": [f for f in files.splitlines() if f.strip()]})
    return out


def area_of(path: str, areas: dict) -> str:
    best = max((p for p in areas if path.startswith(p)), key=len, default=None)
    if best:
        return areas[best]
    return path.split("/")[0] if "/" in path else "root"


def cut(text: str, limit: int) -> tuple:
    """Shorten at a word boundary; returns (text, was_trimmed). No ellipsis: the review file flags trimmed rows."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text, False
    cut_at = text.rfind(" ", 0, limit + 1)
    cut_at = cut_at if cut_at > limit // 2 else limit
    return text[:cut_at].rstrip(" ,;:-(") , True


TOUCH_POINTS = {"AGENTS.md", "CLAUDE.md", ".claude/settings.json", ".githooks/pre-commit", ".gitignore", ".gitattributes"}


def kit_files(root: Path) -> set:
    """Files the kit installed (from its manifest). A commit made of these, perhaps with the touch points the person approved, is the adoption itself, not project work."""
    man = root / "docs" / "collab" / "MANIFEST"
    return {l.partition("  ")[2] for l in man.read_text().splitlines() if "#" not in l.partition("  ")[2]} if man.is_file() else set()


def is_adoption(files: list, kit: set) -> bool:
    anchored = any(f in kit or f.startswith("docs/collab/") for f in files)
    return bool(files) and anchored and all(f in kit or f in TOUCH_POINTS or f.startswith("docs/collab/") for f in files)


DRAFT_RE = re.compile(r"_(backfill|harvest)_drafts\.md$")


def clusters(cs: list, cfg: dict, records: set, kit: set = frozenset()) -> list:
    groups: "OrderedDict[tuple, list]" = OrderedDict()
    for c in cs:
        if is_adoption(c["files"], kit):
            continue                                              # installing or approving the kit is not project work
        files = [f for f in c["files"] if not any(f == r or f.startswith(r.rstrip("/") + "/") for r in records) and not DRAFT_RE.search(f) and f != "collab.toml"]
        if c["files"] and not files:
            continue                                              # bookkeeping only (LOG, queue, ledger)
        areas = Counter(area_of(f, cfg["areas"]) for f in files) or Counter(["root"])
        best = max(areas, key=lambda a: (areas[a], a != "root", a))          # most files; on a tie prefer a real area over `root`
        c = dict(c, area=best)
        groups.setdefault((c["date"], c["area"]), []).append(c)
    return [{"date": d, "area": a, "commits": v} for (d, a), v in groups.items()]


REDACTED = "[redacted: a possible secret was in the commit subject; read the commit]"


def safe(text: str) -> str:
    """Text copied from git into a draft, row or comment: a possible secret is never copied (the whole text is scanned, before any cut)."""
    return REDACTED if secrets_scan.scan_text(text) else text


def row_for(cl: dict, max_chars: int) -> tuple:
    hashes = [c["hash"] for c in cl["commits"]]
    pointer = "inferred:" + hashes[0] + (f"..{hashes[-1]}" if len(hashes) > 1 else "")
    more = f" (+{len(hashes) - 1} more commits)" if len(hashes) > 1 else ""
    fixed = f"| {cl['date']} | `{cl['area']}` |  | {pointer} |"
    budget = max(20, max_chars - len(fixed) - len(more) - 2)
    subject = safe(cl["commits"][0]["subject"])                  # a draft must never copy a secret into the LOG
    text, trimmed = cut(subject, budget)
    return f"| {cl['date']} | `{cl['area']}` | {text}{more} | {pointer} |", trimmed


def logged_days(text: str) -> set:
    """Days that have a LOG row; a range such as `2026-09-08/09` counts for both days."""
    days = set()
    for m in re.finditer(r"^\|\s*(\d{4}-\d{2}-)(\d{2})(?:/(\d{2}))?", text, re.M):
        days.add(m.group(1) + m.group(2))
        if m.group(3):
            days.add(m.group(1) + m.group(3))
    return days


ORIGIN_SUBJECT = re.compile(r"(?i)\b(import|imported|initial|extract|extracted|migrat\w*|seed)\b")
ORIGIN_FILES = 20


def origin_row(root: Path, cfg: dict, since: str) -> tuple:
    """(row, hash, subject) when the first commit looks like an import, so the history before it is not in git (rehearsal F15); else None."""
    if since:
        return None
    first = git(root, "rev-list", "--max-parents=0", "--reverse", "HEAD").split()
    if not first:
        return None
    h = first[0]
    out = git(root, "log", "-1", "--date=short", "--format=%h\t%ad\t%s", "--name-only", h)
    head, _, files = out.partition("\n")
    short, day, subject = (head.split("\t", 2) + ["", ""])[:3]
    if len(files.split()) < ORIGIN_FILES and not ORIGIN_SUBJECT.search(subject):
        return None
    text = "History before this repo is not in git; add it from outside sources or by hand"
    return f"| {day} | `meta` | {text} | inferred:{short}#origin |", short, subject


def draft(root: Path, since: str = "", until: str = "", skip_logged_days: bool = False) -> tuple:
    text, n, trimmed, _ = draft_plus(root, since, until, skip_logged_days)
    return text, n, trimmed


def draft_plus(root: Path, since: str = "", until: str = "", skip_logged_days: bool = False) -> tuple:
    """(text, rows, trimmed rows, rows that fall on days the LOG already covers). With `skip_logged_days` those are left out of the text."""
    cfg = K.load(root)
    records = {cfg["records"]["log"], cfg["records"]["queue"], cfg["records"]["usage"]}
    log = root / cfg["records"]["log"]
    have = log.read_text() if log.is_file() else ""
    seen = set(re.findall(r"inferred:([0-9a-f]{7,40})(?![0-9a-f#])", have))        # `#origin` rows do not hide the commit's own row
    covered = logged_days(have)
    origin = None if "#origin" in have else origin_row(root, cfg, since)
    lines = ["# Backfill drafts (inferred from git history; nothing here is in the LOG yet)", "",
             "Review each row: change `[ ]` to `[x]` to accept it, edit the text freely (one line, within the row limit), or leave it unmarked to drop it.",
             "Then run `python3 tools/backfill.py accept <this file>`. Rows marked `[trimmed]` were cut at a word boundary: rewrite them.", ""]
    n = trimmed_n = on_logged = 0
    if origin:
        n += 1
        lines += [f"- [ ] {origin[0]}", f"  <!-- origin of this repo: the first commit is {origin[1]} ({safe(origin[2])[:80].replace('--', '- -')}) -->"]
    for cl in clusters(commits(root, since, until), cfg, records, kit_files(root)):
        if any(c["hash"] in seen for c in cl["commits"]):
            continue
        if cl["date"] in covered:
            on_logged += 1
            if skip_logged_days:
                continue
        row, trimmed = row_for(cl, int(cfg["log"]["row_max_chars"]))
        n += 1
        trimmed_n += trimmed
        lines.append(f"- [ ] {row}" + ("  [trimmed]" if trimmed else ""))
        for c in cl["commits"]:
            lines.append(f"  <!-- {c['hash']} {safe(c['author'])}: {safe(c['subject'])[:200].replace('--', '- -')} -->")
    lines.append("")
    for ln, _kind in secrets_scan.scan_text("\n".join(lines)):          # last guard: nothing the scan flags is saved, wherever it came from
        lines[ln - 1] = "  <!-- [line removed: a possible secret] -->"
    return "\n".join(lines), n, trimmed_n, on_logged


def accepted_rows(text: str) -> list:
    rows = []
    for line in text.splitlines():
        m = re.match(r"^- \[[xX]\] (\|.*\|)\s*(?:\[trimmed\])?\s*$", line)
        if m:
            rows.append(m.group(1))
    return rows


def accept(root: Path, review_file: Path) -> tuple:
    rows = accepted_rows(review_file.read_text())
    if not rows:
        return 1, "no rows are marked [x]"
    return accept_rows(root, rows)


def accept_rows(root: Path, rows: list, dry: bool = False) -> tuple:
    """Check the rows (secrets, lint, order against the LOG) and insert them before the existing ones. `dry` checks and reports without writing."""
    cfg = K.load(root)
    log = root / cfg["records"]["log"]
    if not log.is_file():
        return 1, f"no LOG at {cfg['records']['log']}"
    if not rows:
        return 1, "no rows chosen"
    rows = sorted(rows, key=lambda r: r.split("|")[1].strip()[:10])
    leaks = [(i + 1, kind) for i, r in enumerate(rows) for _, kind in secrets_scan.scan_text(r)]
    if leaks:
        return 1, "not accepted: row(s) look like they contain a secret (" + ", ".join(f"row {i}: {k}" for i, k in leaks) + "); edit them out first"
    probs = lint_log.lint(["| Date | Area | What | Pointer |", "|---|---|---|---|"] + rows, int(cfg["log"]["row_max_chars"]))
    if probs:
        return 1, "not accepted:\n" + "\n".join(f"  row {n - 2}: {m}" for n, m in probs)
    lines = log.read_text().splitlines()
    head = next((l for l in lines if re.match(r"^\|\s*Date\s*\|", l.strip(), re.I)), "")
    if re.search(r"\|\s*By\s*\|?\s*$", head.strip(), re.I):                  # the LOG has a `By` column: these rows were drafted later from history or an old log, so say that and who accepted them
        person = subprocess.run(["git", "-C", str(root), "config", "user.name"], capture_output=True, text=True).stdout.strip() or "unknown"
        rows = [r if len(lint_log.cells(r)) >= 5 else r.rstrip().rstrip("|").rstrip() + f" | {'harvest' if 'harvested:' in r else 'backfill'} · {person} |" for r in rows]
    sep = next((i for i, l in enumerate(lines) if re.match(r"^\|[\s:|-]+\|?$", l) and i > 0 and lines[i - 1].lstrip().lower().startswith("| date")), None)
    if sep is None:
        return 1, "the LOG has no table header to insert after"
    existing = [(i, re.match(r"^\|\s*(\d{4}-\d{2}-\d{2})", l).group(1)) for i, l in enumerate(lines) if i > sep and re.match(r"^\|\s*\d{4}-\d{2}-\d{2}", l)]
    after = (existing[-1][0] + 1) if existing else sep + 1
    at: dict = {}
    for r in rows:                                          # each new row goes before the first existing row with a later date, else after the last row
        day = r.split("|")[1].strip()[:10]
        at.setdefault(next((i for i, d in existing if d > day), after), []).append(r)
    if dry:
        return 0, f"{len(rows)} row(s) pass the checks and would be added in date order among the existing rows of {cfg['records']['log']}"
    out = []
    for i, l in enumerate(lines + [None]):
        out += at.get(i, [])
        if l is not None:
            out.append(l)
    log.write_text("\n".join(out) + "\n")
    return 0, f"added {len(rows)} row(s) in date order among the existing rows of {cfg['records']['log']}"


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    root = K.find_root()
    try:
        if a[:1] == ["draft"]:
            skip = "--skip-logged-days" in a
            a = [x for x in a if x != "--skip-logged-days"]
            opt = {a[i]: a[i + 1] for i in range(1, len(a) - 1, 2) if a[i].startswith("--")}
            text, n, trimmed, on_logged = draft_plus(root, opt.get("--since", ""), opt.get("--until", ""), skip)
            cfg = K.load(root)
            out = Path(opt["--out"]) if "--out" in opt else root / cfg["records"]["tasks"] / f"{date.today().isoformat()}_backfill_drafts.md"
            if out.exists():
                print(f"{out} exists; not overwriting (use --out)", file=sys.stderr)
                return 1
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text)
            print(f"wrote {n} draft row(s) to {out} ({trimmed} trimmed); review it, then run: accept {out}")
            if on_logged and not skip:
                print(f"note: {on_logged} draft row(s) fall on days the LOG already has rows for; `--skip-logged-days` leaves them out")
            elif on_logged:
                print(f"{on_logged} draft row(s) left out because their day already has a LOG row")
            return 0
        if a[:1] == ["accept"] and len(a) == 2:
            rc, msg = accept(root, Path(a[1]))
            print(msg, file=sys.stderr if rc else sys.stdout)
            return rc
    except RuntimeError as e:
        print(f"backfill: {e}", file=sys.stderr)
        return 2
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())

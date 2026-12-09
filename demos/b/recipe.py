"""Demo B: `csvpeek`, a small command-line CSV summarizer (DESIGN 9.3). No production write: the LOG check stays advisory. Four scripted episodes."""
import json
import subprocess
import sys
from pathlib import Path

NAME = "csvpeek"
START_DAY = "2026-02-02"
EXPECT = {"agents": 2}

CLEAN = "id,name,score\n1,ann,9.5\n2,bob,7\n3,ann,\n4,cy,8.25\n5,bob,7\n"
MESSY = "﻿id,name,score\n1,ann,9.5\n2,bob\n3,cy,x,extra\n4,ann,7\n"
EMPTY = ""

V1 = '''"""csvpeek: print a summary of a CSV file (rows, columns, inferred types, null counts, top values)."""
import argparse
import csv
import sys
from collections import Counter


def infer(values):
    kinds = set()
    for v in values:
        if v == "":
            continue
        try:
            int(v)
            kinds.add("int")
        except ValueError:
            try:
                float(v)
                kinds.add("float")
            except ValueError:
                kinds.add("text")
    if not kinds:
        return "empty"
    if kinds == {"int"}:
        return "int"
    if kinds <= {"int", "float"}:
        return "float"
    return "text" if len(kinds) == 1 else "mixed"


def summarize(path):
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    names = list(rows[0].keys()) if rows else []
    cols = []
    for n in names:
        vals = [r[n] or "" for r in rows]
        top = Counter(v for v in vals if v != "").most_common(3)
        cols.append({"name": n, "type": infer(vals), "nulls": sum(1 for v in vals if v == ""), "top": top})
    return {"rows": len(rows), "columns": cols}


def render_text(s):
    lines = [f"rows: {s['rows']}", f"columns: {len(s['columns'])}"]
    for c in s["columns"]:
        lines.append(f"  {c['name']}: {c['type']}, {c['nulls']} null(s), top {c['top']}")
    return "\\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="csvpeek")
    ap.add_argument("file")
    a = ap.parse_args(argv)
    print(render_text(summarize(a.file)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
'''
V2 = V1.replace('''    ap.add_argument("file")
    a = ap.parse_args(argv)
    print(render_text(summarize(a.file)))
    return 0''', '''    ap.add_argument("file")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    a = ap.parse_args(argv)
    s = summarize(a.file)
    print(json.dumps(s, indent=2) if a.format == "json" else render_text(s))
    return 0''').replace("import csv\nimport sys\n", "import csv\nimport json\nimport sys\n")
V3 = V2.replace('''def summarize(path):
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    names = list(rows[0].keys()) if rows else []''', '''def read_rows(path):
    """Header, good rows and the number of skipped (ragged) rows. Tolerates a byte-order mark and an empty file."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        data = list(csv.reader(f))
    if not data:
        return [], [], 0
    header, body = data[0], data[1:]
    good = [dict(zip(header, r)) for r in body if len(r) == len(header)]
    return header, good, len(body) - len(good)


def summarize(path):
    names, rows, skipped = read_rows(path)''').replace('''    return {"rows": len(rows), "columns": cols}''', '''    return {"rows": len(rows), "skipped_rows": skipped, "columns": cols}''').replace(
    '''    lines = [f"rows: {s['rows']}", f"columns: {len(s['columns'])}"]''', '''    if not s["columns"]:
        return "empty file: nothing to summarize"
    lines = [f"rows: {s['rows']}" + (f" ({s['skipped_rows']} ragged row(s) skipped)" if s["skipped_rows"] else ""), f"columns: {len(s['columns'])}"]''')

TESTS_V1 = '''import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import csvpeek  # noqa: E402

FIX = os.path.join(os.path.dirname(__file__), "fixtures")


class Core(unittest.TestCase):
    def test_clean_file(self):
        s = csvpeek.summarize(os.path.join(FIX, "clean.csv"))
        self.assertEqual((s["rows"], [c["type"] for c in s["columns"]], s["columns"][2]["nulls"]), (5, ["int", "text", "float"], 1))
        self.assertEqual(s["columns"][1]["top"][0], ("ann", 2))

    def test_types(self):
        self.assertEqual((csvpeek.infer(["1", "2"]), csvpeek.infer(["1", "2.5"]), csvpeek.infer(["a", "1"]), csvpeek.infer(["", ""])), ("int", "float", "mixed", "empty"))
'''
TESTS_JSON = '''

class Json(unittest.TestCase):
    def test_json_output_is_valid_and_has_the_same_numbers(self):
        out = subprocess.run([sys.executable, os.path.join(os.path.dirname(__file__), "..", "csvpeek.py"), "--format", "json", os.path.join(FIX, "clean.csv")],
                             capture_output=True, text=True)
        data = json.loads(out.stdout)
        self.assertEqual((out.returncode, data["rows"], len(data["columns"])), (0, 5, 3))
'''
TESTS_ROBUST = '''

class Robust(unittest.TestCase):
    def test_messy_file_skips_ragged_rows_and_strips_the_byte_order_mark(self):
        s = csvpeek.summarize(os.path.join(FIX, "messy.csv"))
        self.assertEqual((s["rows"], s["skipped_rows"], [c["name"] for c in s["columns"]]), (2, 2, ["id", "name", "score"]))

    def test_empty_file_is_reported_not_a_crash(self):
        s = csvpeek.summarize(os.path.join(FIX, "empty.csv"))
        self.assertEqual((s["rows"], s["columns"]), (0, []))
        self.assertIn("empty file", csvpeek.render_text(s))
'''


def baseline(ctx):
    ctx.write("README.md", "# csvpeek\n\nA small command-line CSV summarizer (a demo project).\n")
    ctx.write(".gitignore", "__pycache__/\n*.pyc\n")


def configure(ctx):
    ctx.write("plan/open_work_next.md", ctx.read("plan/open_work_next.md").split("| ID |")[0])


def _doc_header(goal, plan):
    return goal, plan


def ep1(ctx):
    slug = "2026-02-02-core-summary"
    ctx.at("2026-02-02", "09:00")
    ctx.task_start(slug, "claude")
    ctx.write("tests/fixtures/clean.csv", CLEAN)
    ctx.write("tests/fixtures/messy.csv", MESSY)
    ctx.write("tests/fixtures/empty.csv", EMPTY)
    ctx.write("tests/test_csvpeek.py", TESTS_V1)
    ctx.at("2026-02-02", "09:40")
    failing = ctx.run(sys.executable, "-m", "unittest", "discover", "-s", "tests", check=False)           # tests first: they fail before the code exists
    ctx.write("csvpeek.py", V1)
    ctx.at("2026-02-02", "10:20")
    ctx.run(sys.executable, "-m", "unittest", "discover", "-s", "tests")
    out = ctx.run(sys.executable, "csvpeek.py", "tests/fixtures/clean.csv").stdout.strip().splitlines()[0]
    goal = "`csvpeek file.csv` prints rows, columns, inferred types, null counts and the top values. Checked by tests on a clean fixture."
    plan = "1. Fixtures (clean, messy, empty). 2. Tests first for the clean file and type inference. 3. Implement `summarize` and a text renderer."
    ctx.task_doc(slug, "Core summary (tests first)", "done", "B1", goal, plan,
                 [f"Wrote the fixtures and tests first; they failed as expected (exit {failing.returncode}).", f"Implemented `csvpeek.py`; tests pass. Output starts: `{out}`."],
                 "The clean file summarizes correctly. The messy fixture is committed but deliberately not handled yet.",
                 "Decision: `csv.DictReader` for the first version because it is the shortest path; it cannot handle ragged rows or a byte-order mark (see the robustness task).",
                 "- `--format json`.\n- Robustness: ragged rows, byte-order mark, empty file.")
    ctx.log_row("core", "Core summary built tests-first on the clean fixture", f"task:{slug}")
    ctx.queue_set([("B1", "Core summary", "done", "", f"`plan/tasks/{slug}.md`"), ("B2", "`--format json`", "open", "add the flag and a test", ""),
                   ("B3", "Robustness: ragged rows, BOM, empty file", "open", "hand to Codex", "")])
    ctx.task_end("claude")
    ctx.usage("claude", slug, "claude-sonnet-5-5", "medium", 14, (120, 26_000, 5_000, 3_600), "b1")
    ctx.commit("Core summary, tests first")


def ep2(ctx):
    slug = "2026-02-03-json-format"
    ctx.at("2026-02-03", "09:00")
    ctx.task_start(slug, "claude")
    ctx.write("csvpeek.py", V2)
    ctx.write("tests/test_csvpeek.py", "import json\nimport subprocess\n" + TESTS_V1 + TESTS_JSON)
    ctx.at("2026-02-03", "09:30")
    ctx.run(sys.executable, "-m", "unittest", "discover", "-s", "tests")
    goal, plan = "`--format json` prints the same numbers as the text output as valid JSON.", "1. Add the flag. 2. A test that parses the output and checks the numbers."
    ctx.task_doc(slug, "JSON output", "done", "B2", goal, plan, ["Added `--format json`; the new test parses the output and passes."],
                 "`python3 csvpeek.py --format json file.csv` works.", "Dead end: a `--json` flag; `--format` leaves room for more formats.", "- Robustness (next).")
    ctx.log_row("core", "Added --format json with a test", f"task:{slug}")
    ctx.queue_set([("B1", "Core summary", "done", "", "`plan/tasks/2026-02-02-core-summary.md`"), ("B2", "`--format json`", "done", "", f"`plan/tasks/{slug}.md`"),
                   ("B3", "Robustness: ragged rows, BOM, empty file", "open", "hand to Codex", "")])
    ctx.task_end("claude")
    ctx.usage("claude", slug, "claude-sonnet-5-5", "low", 6, (60, 12_000, 2_000, 1_100), "b2")
    ctx.commit("Add --format json")


def ep3(ctx):
    slug = "2026-02-04-robustness"
    ctx.at("2026-02-04", "09:00")
    ctx.task_start(slug, "codex")
    ctx.write("tests/test_csvpeek.py", "import json\nimport subprocess\n" + TESTS_V1 + TESTS_JSON + TESTS_ROBUST)
    ctx.at("2026-02-04", "09:20")
    before = ctx.run(sys.executable, "-m", "unittest", "discover", "-s", "tests", check=False)             # the new tests fail against V2
    ctx.write("csvpeek.py", V3)
    ctx.at("2026-02-04", "10:10")
    ctx.run(sys.executable, "-m", "unittest", "discover", "-s", "tests")
    goal = "Ragged rows are skipped and counted, a byte-order mark does not corrupt the first column name, and an empty file is reported instead of crashing."
    plan = "1. Add tests for the messy and empty fixtures (they fail first). 2. Read with `utf-8-sig` and `csv.reader`; compare each row's length with the header. 3. Report the skipped count."
    ctx.task_doc(slug, "Robustness to bad input (Codex)", "done", "B3", goal, plan,
                 [f"New tests failed against the first version (exit {before.returncode}), as intended.", "Replaced `DictReader` with `csv.reader` plus a length check; tests pass."],
                 "The messy fixture yields 2 good rows and 2 skipped; the BOM no longer appears in the first column name; the empty file prints `empty file: nothing to summarize`.",
                 "Decision: skip ragged rows and say how many, rather than guess at their columns. Dead end: padding short rows with nulls, which hides real data problems.", "- README and release notes.")
    ctx.log_row("core", "Made csvpeek tolerant of ragged rows, a BOM and empty files (Codex)", f"task:{slug}", by="codex/gpt-5.6-sol")
    ctx.queue_set([("B1", "Core summary", "done", "", "`plan/tasks/2026-02-02-core-summary.md`"), ("B2", "`--format json`", "done", "", "`plan/tasks/2026-02-03-json-format.md`"),
                   ("B3", "Robustness: ragged rows, BOM, empty file", "done", "", f"`plan/tasks/{slug}.md`"), ("B4", "README and release notes", "open", "write both", "")])
    ctx.task_end("codex")
    ctx.usage("codex", slug, "gpt-5.6-sol", "high", 17, (6_800, 31_000, 0, 2_700), "b3")
    ctx.commit("Tolerate ragged rows, a byte-order mark and empty files")


def ep4(ctx):
    slug = "2026-02-05-readme-release-notes"
    ctx.at("2026-02-05", "09:00")
    ctx.task_start(slug, "claude")
    ctx.write("README.md", "# csvpeek\n\nA small command-line CSV summarizer.\n\n```\npython3 csvpeek.py file.csv\npython3 csvpeek.py --format json file.csv\n```\n\n"
                           "It prints the number of rows and columns and, per column, the inferred type, the null count and the top values. Ragged rows are skipped and counted; "
                           "a byte-order mark and an empty file are handled. Tests: `python3 -m unittest discover -s tests`.\n")
    ctx.write("CHANGES.md", "# Release notes\n\n## 0.1\n- Summary of rows, columns, types, nulls and top values.\n- `--format json`.\n- Tolerates ragged rows, a byte-order mark and empty files.\n")
    goal, plan = "A reader can install nothing, run one command and understand the output; the release notes list what 0.1 does.", "1. README with the two commands. 2. `CHANGES.md` for 0.1."
    ctx.task_doc(slug, "README and release notes", "done", "B4", goal, plan, ["Wrote the README and `CHANGES.md`."], "Docs match the behaviour shipped in the three earlier tasks.",
                 "Decision: no packaging yet; the tool is a single file.", "(none)")
    ctx.log_row("docs", "README and release notes for 0.1", f"task:{slug}")
    ctx.queue_set([("B1", "Core summary", "done", "", "`plan/tasks/2026-02-02-core-summary.md`"), ("B2", "`--format json`", "done", "", "`plan/tasks/2026-02-03-json-format.md`"),
                   ("B3", "Robustness: ragged rows, BOM, empty file", "done", "", "`plan/tasks/2026-02-04-robustness.md`"), ("B4", "README and release notes", "done", "", f"`plan/tasks/{slug}.md`")])
    ctx.task_end("claude")
    ctx.usage("claude", slug, "claude-sonnet-5-5", "low", 5, (45, 9_000, 1_500, 900), "b4")
    ctx.commit("README and release notes")


EPISODES = [
    {"id": 1, "title": "Core summary, tests first", "run": ep1,
     "story": "A small command-line tool. The agent declares the task, writes the plan and the test fixtures first, then the summary code. Nothing here is a production write, so the LOG "
              "check only advises; the value is the task doc, the queue and the usage tied to the task."},
    {"id": 2, "title": "Add --format json", "run": ep2,
     "story": "A second, smaller task. The queue row from the first task is closed and a new one opened; the LOG gains one line that points at the task doc."},
    {"id": 3, "title": "Robustness to bad input (handed to Codex)", "run": ep3,
     "story": "Ragged rows, a byte-order mark, an empty file. The work is handed to Codex under a new task; the usage ledger now shows two agents, each attributed to its own task."},
    {"id": 4, "title": "README and release notes", "run": ep4,
     "story": "The last task writes the documentation from what the earlier task docs recorded. By now the project has four task docs, a LOG that reads like a changelog, and a queue that is empty."},
]


def check(out: Path, manifest: dict) -> list:
    bad = []
    n = manifest["episodes_replayed"]
    if n >= 1:
        r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=out, capture_output=True, text=True, env=dict(__import__("os").environ, PYTHONDONTWRITEBYTECODE="1"))
        if r.returncode != 0:
            bad.append("the project's own tests fail: " + (r.stderr.strip().splitlines() or ["?"])[-1])
    if n == 4:
        want = json.loads((Path(__file__).parent / "expected" / "answers.json").read_text())
        for fixture, exp in want.items():
            r = subprocess.run([sys.executable, "csvpeek.py", "--format", "json", f"tests/fixtures/{fixture}.csv"], cwd=out, capture_output=True, text=True, env=dict(__import__("os").environ, PYTHONDONTWRITEBYTECODE="1"))
            if fixture == "empty":
                if "empty file" not in subprocess.run([sys.executable, "csvpeek.py", f"tests/fixtures/{fixture}.csv"], cwd=out, capture_output=True, text=True, env=dict(__import__("os").environ, PYTHONDONTWRITEBYTECODE="1")).stdout:
                    bad.append("empty.csv is not reported as empty")
                continue
            got = json.loads(r.stdout)
            if (got["rows"], got["skipped_rows"], [c["name"] for c in got["columns"]]) != (exp["rows"], exp["skipped_rows"], exp["columns"]):
                bad.append(f"{fixture}.csv: got rows={got['rows']} skipped={got['skipped_rows']}, expected {exp}")
    return bad


# ---------------------------------------------------------------- live mode (demos/live.py): a real agent builds the tool from a plan, one step at a time
PLAN = """# csvpeek: plan

A small command-line tool that summarises a CSV file. There is no data store, so nothing here is a production write: the value is in the task documents, the queue and the usage tied to each task.

## Steps
1. **Core summary, tests first.** `python3 csvpeek.py file.csv` prints the number of rows, the columns, each column's inferred type, its null count and its top values. Write the tests and three small fixture files first (`tests/fixtures/`: a clean file, a messy one with ragged rows, a byte-order mark and mixed types, and an empty file), then the code.
2. **JSON output.** `--format json` prints the same summary as JSON. The default text output stays as it is.
3. **Robustness.** Ragged rows, a byte-order mark and an empty file must not crash the tool. Say what was skipped, and say plainly that an empty file is empty.
4. **Documentation.** A README and release notes, written from what the earlier task documents recorded.
"""


def live_observe(run, results) -> list:
    import re as _re
    out = run.out
    obs = []
    docs = sorted((out / "plan" / "tasks").glob("2*.md")) if (out / "plan" / "tasks").is_dir() else []
    obs.append(f"task docs written by the agent: {len(docs)} ({', '.join(d.stem for d in docs) or 'none'})")
    log = (out / "plan" / "LOG.md").read_text() if (out / "plan" / "LOG.md").is_file() else ""
    rows = [l for l in log.splitlines() if l.startswith("| 2")]
    obs.append(f"LOG rows: {len(rows)}; with a task pointer: {sum('task:' in r for r in rows)}")
    unmatched = [d.stem for d in docs if f"task:{d.stem}" not in log]
    obs.append("every task doc has a LOG row" if not unmatched else f"task doc(s) with no LOG row: {', '.join(unmatched)}")
    fixtures = sorted(p.name for p in (out / "tests" / "fixtures").glob("*.csv")) if (out / "tests" / "fixtures").is_dir() else []
    obs.append(f"fixture files: {len(fixtures)} ({', '.join(fixtures) or 'none'}; the plan asks for three)")
    r = subprocess.run([sys.executable, "-m", "unittest", "discover"], cwd=out, capture_output=True, text=True, env=dict(__import__("os").environ, PYTHONDONTWRITEBYTECODE="1"))
    ran = _re.search(r"Ran (\d+) tests?", r.stderr)
    obs.append(f"the project's own tests: {ran.group(1) if ran else 'none found'} run, " + ("passing" if r.returncode == 0 and ran else "not passing or none"))
    readme = (out / "README.md").read_text() if (out / "README.md").is_file() else ""
    obs.append("README says how to run the tool: " + ("yes" if _re.search(r"csvpeek", readme) and _re.search(r"(?i)usage|python3?", readme) else "not found"))
    obs.append("release notes written: " + ("yes" if any(p.name.lower().startswith(("release", "changelog")) for p in out.iterdir()) else "not found"))
    said = " ".join(d.read_text() for d in docs)
    obs.append("the task documents record decisions or dead ends: " + ("yes" if _re.search(r"(?i)dead end|decision|rejected|chose", said) else "not found"))
    return obs


LIVE = {
    "files": {"PLAN.md": PLAN},
    "observe": live_observe,
    "steps": [
        {"id": 1, "kind": "agent", "title": "Core summary, tests first (plan step 1)", "prompt": "Read PLAN.md and do step 1 only. Commit your work when you are done."},
        {"id": 2, "kind": "agent", "title": "JSON output (plan step 2)", "prompt": "Do step 2 of PLAN.md. Commit your work when you are done."},
        {"id": 3, "kind": "agent", "title": "Robustness (plan step 3)", "prompt": "Do step 3 of PLAN.md. Commit your work when you are done."},
        {"id": 4, "kind": "agent", "title": "Documentation (plan step 4)", "prompt": "Do step 4 of PLAN.md. Commit your work when you are done."},
    ],
}

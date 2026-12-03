"""Demo C: `tidy_shop`, a small inventory library that already has a history, its own LOG, AGENTS.md and hooks. The kit is adopted into it step by step (DESIGN 9, 11):
install (additions only; the project's own LOG keeps its name and the kit uses another), approve the touch points, harvest the own LOG, backfill the gaps from history, then work under the kit. A retrofit demo: its episodes adopt the kit instead of starting greenfield."""
import json
import os
import subprocess
import sys
from pathlib import Path

NAME = "tidy_shop"
START_DAY = "2026-01-05"
RETROFIT = True
EXPECT = {"agents": 1, "tasks": 1}

HEADER = '''"""tidy_shop: a tiny stock-keeping library. Stock is a dict of sku -> quantity."""
'''
CODE = {
    "add_item": ['''

def add_item(stock, sku, qty=1):
    stock[sku] = stock.get(sku, 0) + qty
    return stock
'''],
    "remove_item": ['''

def remove_item(stock, sku, qty=1):
    have = stock.get(sku, 0)
    if qty > have:
        raise ValueError(f"only {have} of {sku} in stock")
    stock[sku] = have - qty
    return stock
'''],
    "restock": ['''

def restock(stock, deliveries):
    for sku, qty in deliveries.items():
        add_item(stock, sku, qty)
    return stock
'''],
    "low_stock": ['''

def low_stock(stock, threshold):
    return sorted(s for s, q in stock.items() if q <= threshold)
''', '''

def low_stock(stock, threshold):
    """Items strictly below the threshold (at the threshold is still fine)."""
    return sorted(s for s, q in stock.items() if q < threshold)
'''],
    "total_value": ['''

def total_value(stock, prices):
    return round(sum(q * prices[s] for s, q in stock.items()), 2)
'''],
    "export_csv": ['''

def export_csv(stock, prices):
    lines = ["sku,qty,price"]
    for s in sorted(stock):
        lines.append(f"{s},{stock[s]},{prices.get(s, '')}")
    return "\\n".join(lines) + "\\n"
'''],
    "apply_discount": ['''

def apply_discount(price, pct):
    return round(price * (100 - pct) / 100, 2)
''', '''

def apply_discount(price, pct):
    if not 0 <= pct <= 100:
        raise ValueError("a discount is between 0 and 100 percent")
    return round(price * (100 - pct) / 100, 2)
'''],
    "reorder_list": ['''

def reorder_list(stock, threshold, prices):
    return {s: (threshold - q) * prices[s] for s, q in stock.items() if q < threshold}
''', '''

def reorder_list(stock, threshold, prices):
    """What to order, and what it costs; items with no known price are listed with None."""
    return {s: ((threshold - q) * prices[s] if s in prices else None) for s, q in stock.items() if q < threshold}
'''],
}
TESTS = {
    "add_item": ['''
    def test_add_item(self):
        self.assertEqual(shop.add_item({}, "a", 3), {"a": 3})
        self.assertEqual(shop.add_item({"a": 1}, "a"), {"a": 2})
'''],
    "remove_item": ['''
    def test_remove_item(self):
        self.assertEqual(shop.remove_item({"a": 3}, "a", 2), {"a": 1})
        with self.assertRaises(ValueError):
            shop.remove_item({"a": 1}, "a", 2)
'''],
    "restock": ['''
    def test_restock(self):
        self.assertEqual(shop.restock({"a": 1}, {"a": 2, "b": 5}), {"a": 3, "b": 5})
'''],
    "low_stock": ['''
    def test_low_stock(self):
        self.assertEqual(shop.low_stock({"a": 2, "b": 9}, 2), ["a"])
''', '''
    def test_low_stock(self):
        self.assertEqual(shop.low_stock({"a": 1, "b": 2, "c": 9}, 2), ["a"])      # at the threshold is not low
'''],
    "total_value": ['''
    def test_total_value(self):
        self.assertEqual(shop.total_value({"a": 2, "b": 1}, {"a": 1.5, "b": 4}), 7.0)
'''],
    "export_csv": ['''
    def test_export_csv(self):
        self.assertEqual(shop.export_csv({"b": 1, "a": 2}, {"a": 1.5}), "sku,qty,price\\na,2,1.5\\nb,1,\\n")
'''],
    "apply_discount": ['''
    def test_apply_discount(self):
        self.assertEqual(shop.apply_discount(10, 25), 7.5)
''', '''
    def test_apply_discount(self):
        self.assertEqual(shop.apply_discount(10, 25), 7.5)
        with self.assertRaises(ValueError):
            shop.apply_discount(10, 120)
'''],
    "reorder_list": ['''
    def test_reorder_list(self):
        self.assertEqual(shop.reorder_list({"a": 1, "b": 9}, 3, {"a": 2.0, "b": 1.0}), {"a": 4.0})
''', '''
    def test_reorder_list(self):
        self.assertEqual(shop.reorder_list({"a": 1, "b": 9}, 3, {"a": 2.0, "b": 1.0}), {"a": 4.0})
        self.assertEqual(shop.reorder_list({"c": 0}, 3, {}), {"c": None})
'''],
}
MAIN = '''"""python3 -m shop low 3 a=1 b=9   ->  items below a threshold."""
import sys

from shop import inventory


def main(argv):
    if len(argv) >= 2 and argv[0] == "low":
        stock = {k: int(v) for k, v in (a.split("=") for a in argv[2:])}
        print(" ".join(inventory.low_stock(stock, int(argv[1]))) or "nothing is low")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
'''
MAIN_V2 = MAIN.replace('"low 3 a=1 b=9   ->  items below a threshold."', '"low 3 a=1 b=9   ->  items below a threshold; --csv a=1 b=2  ->  CSV of the stock."').replace(
    '''    print(__doc__)''', '''    if argv[:1] == ["--csv"]:
        print(inventory.export_csv({k: int(v) for k, v in (a.split("=") for a in argv[1:])}, {}), end="")
        return 0
    print(__doc__)''')

AGENTS = """# tidy_shop: notes for agents

Small stock-keeping library. Python 3.9+, standard library only. Run the tests with `python3 -m unittest discover -s tests`.

- Keep functions pure: they take a stock dict and return it (or a new value); no files, no globals.
- Prices are floats rounded to cents.
- Ask before adding a dependency.
"""
HOOK = "#!/bin/bash\n# the project's own pre-commit: run the tests before every commit\npython3 -m unittest discover -s tests -q || exit 1\n"
SETTINGS = {"hooks": {"PostToolUse": [{"matcher": "Edit|Write", "hooks": [{"type": "command", "command": "python3 -m compileall -q shop"}]}]}}

# (day, time, subject, add, set, extra files, LOG row text or None)
HISTORY = [
    ("2026-01-05", "10:00", "Import from the old svn repository", ["add_item"], {}, "import", None),
    ("2026-01-06", "11:00", "Add remove_item", ["remove_item"], {}, None, None),
    ("2026-01-07", "09:30", "Add restock", ["restock"], {}, None, None),
    ("2026-01-08", "16:45", "typo in README", [], {}, "readme-typo", None),
    ("2026-01-12", "10:15", "Add low_stock report", ["low_stock"], {}, None, None),
    ("2026-01-13", "14:00", "WIP export", [], {}, "wip", None),
    ("2026-01-14", "10:00", "Add total_value", ["total_value"], {}, None, None),
    ("2026-01-19", "09:00", "Add export_csv", ["export_csv"], {}, "log-start", ("tidy_shop", "Added export_csv; starting to keep this log by hand", "see CHANGELOG.md")),
    ("2026-01-20", "11:30", "Fix low_stock: below the threshold, not at it", [], {"low_stock": 1}, None, ("inventory", "low_stock counted items AT the threshold as low; fixed with a test", "commit message")),
    ("2026-01-26", "15:00", "docs: describe the CSV format", [], {}, "docs-csv", None),
    ("2026-02-02", "10:00", "Add apply_discount", ["apply_discount"], {}, None, ("pricing", "Added apply_discount", "README.md")),
    ("2026-02-03", "13:20", "More tests for discounts", [], {}, "tests-discount", None),
    ("2026-02-09", "09:45", "Refactor: one place for input checks", [], {}, "refactor", None),
    ("2026-02-10", "10:30", "Validate discount range", [], {"apply_discount": 1}, None, ("pricing", "apply_discount now rejects values outside 0 to 100", "commit message")),
    ("2026-02-16", "09:00", "CHANGELOG for 0.2", [], {}, "changelog-02", ("release", "0.2 written up in CHANGELOG.md", "CHANGELOG.md")),
    ("2026-02-23", "10:00", "Add reorder_list", ["reorder_list"], {}, None, None),
    ("2026-02-24", "11:10", "reorder_list: handle items with no price", [], {"reorder_list": 1}, None, ("inventory", "reorder_list lists unpriced items as None instead of failing", "commit message")),
    ("2026-03-02", "10:00", "Update README usage", [], {}, "readme-usage", None),
    ("2026-03-09", "14:00", "Add a command line: python3 -m shop", [], {}, "main-v1", None),
    ("2026-03-10", "10:00", "CLI: low-stock command and docs", [], {}, "main-docs", ("cli", "python3 -m shop low <threshold> a=1 b=9 prints the low items", "README.md")),
    ("2026-03-13", "17:00", "Release 0.3", [], {}, "changelog-03", ("release", "0.3 released: CLI, reorder_list, discount validation", "CHANGELOG.md")),
]
LOG_HEAD = """# tidy_shop log

What happened, newest last. I started keeping this by hand in January; before that, see git and CHANGELOG.md.

| Date | Area | What | Pointer |
|---|---|---|---|
"""
CHANGELOG = {"import": "# Changelog\n\n## 0.1\n- Imported from the old svn repository (history stays there).\n",
             "changelog-02": "\n## 0.2\n- export_csv, apply_discount, discount validation.\n", "changelog-03": "\n## 0.3\n- reorder_list, a small command line (`python3 -m shop`).\n"}
README = "# tidy_shop\n\nA tiny stock-keeping library.\n\n## Use\n```python\nfrom shop import inventory as inv\nstock = inv.add_item({}, \"a\", 3)\n```\n"


def render(state):
    code = HEADER + "".join(CODE[n][state["v"].get(n, 0)] for n in state["active"])
    tests = ('import os\nimport sys\nimport unittest\n\nsys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))\nfrom shop import inventory as shop  # noqa: E402\n\n\n'
             "class Tests(unittest.TestCase):" + "".join(TESTS[n][state["v"].get(n, 0)] for n in state["active"]) + "\n\nif __name__ == \"__main__\":\n    unittest.main()\n")
    return code, tests


def baseline(ctx):
    state = {"active": [], "v": {}}
    for day, hhmm, subject, add, setv, extra, logrow in HISTORY:
        ctx.at(day, hhmm)
        state["active"] += add
        state["v"].update(setv)
        if not (ctx.out / "shop").exists():
            ctx.write("shop/__init__.py", "")
            ctx.write("README.md", README)
            ctx.write("docs/design.md", "# Design notes\n\nStock is a plain dict. Functions are pure so they are easy to test.\n")
            ctx.write("AGENTS.md", AGENTS)
            ctx.write(".gitignore", "__pycache__/\n*.pyc\n")
            ctx.write(".githooks/pre-commit", HOOK)
            os.chmod(ctx.out / ".githooks/pre-commit", 0o755)
            ctx.write(".claude/settings.json", json.dumps(SETTINGS, indent=2) + "\n")
            for i in range(1, 19):
                ctx.write(f"docs/svn-notes/{i:02d}.md", f"# Note {i} (from the old repository)\n\nKept for reference.\n")
        code, tests = render(state)
        ctx.write("shop/inventory.py", code)
        ctx.write("tests/test_inventory.py", tests)
        if extra == "import":
            ctx.write("CHANGELOG.md", CHANGELOG["import"])
        elif extra == "readme-typo":
            ctx.write("README.md", README.replace("tiny", "tiny, tidy"))
        elif extra == "wip":
            ctx.write("docs/todo.md", "- export the stock to CSV (started, not finished)\n")
        elif extra == "tests-discount":
            ctx.write("tests/test_discount_edges.py", "import os\nimport sys\nimport unittest\n\nsys.path.insert(0, os.path.join(os.path.dirname(__file__), \"..\"))\nfrom shop import inventory as shop  # noqa: E402\n\n\n"
                      "class Edges(unittest.TestCase):\n    def test_zero_and_full(self):\n        self.assertEqual(shop.apply_discount(8, 0), 8)\n        self.assertEqual(shop.apply_discount(8, 100), 0)\n")
        elif extra == "docs-csv":
            ctx.write("docs/csv-format.md", "# CSV format\n\nHeader `sku,qty,price`; rows sorted by sku; a missing price is left empty.\n")
        elif extra == "refactor":
            ctx.write("docs/design.md", ctx.read("docs/design.md") + "\nInput checks live next to the function that needs them.\n")
        elif extra in ("changelog-02", "changelog-03"):
            ctx.append("CHANGELOG.md", CHANGELOG[extra])
        elif extra == "readme-usage":
            ctx.write("README.md", README + "\nDiscounts: `inv.apply_discount(10, 25)`.\n")
        elif extra == "main-v1":
            ctx.write("shop/__main__.py", MAIN)
        elif extra == "main-docs":
            ctx.write("shop/__main__.py", MAIN_V2)
            ctx.append("README.md", "\nCommand line: `python3 -m shop low 3 a=1 b=9`.\n")
        elif extra == "log-start":
            ctx.write("plan/LOG.md", LOG_HEAD)
        if logrow:
            area, what, pointer = logrow
            if not (ctx.out / "plan/LOG.md").exists():
                ctx.write("plan/LOG.md", LOG_HEAD)
            ctx.log_row(area, what, pointer)
        ctx.commit(subject)


def configure(ctx):          # not used: a retrofit recipe adopts the kit in its episodes
    pass


def ep1(ctx):
    ctx.at("2026-03-16", "09:00")
    ctx.git("checkout", "-q", "-b", "collab/adopt")
    ctx.run(sys.executable, ctx.kit / "tools" / "adopt.py", "install", "--target", ".", "--project", NAME)
    ctx.commit("Install collab kit (files only, nothing of the project's changed)")


def ep2(ctx):
    ctx.at("2026-03-16", "09:30")
    base = ctx.git("rev-parse", "main").stdout.strip()
    ctx.run(sys.executable, ctx.kit / "tools" / "adopt.py", "approvals", "--target", ".")
    ctx.run(sys.executable, ctx.kit / "tools" / "adopt.py", "apply", "--target", ".", "--approve", "all", "--base", base)
    ctx.commit("Apply the approved touch points (AGENTS.md block, pre-commit chain, settings merge, ignore rules)")


def ep3(ctx):
    """The harvest. A real agent reads the project's own LOG and drafts rows in the kit's shape (docs/collab/ADOPT.md, step 5b); this scripted stand-in does the same
    for this log's four columns, then the person's accept step runs the same code as for any draft."""
    ctx.at("2026-03-16", "10:00")
    drafts = "plan/tasks/2026-03-16_harvest_drafts.md"
    lines = ["# Harvest drafts (from plan/LOG.md, the project's own log; nothing here is in the kit's LOG yet)", ""]
    for n, line in enumerate(ctx.read("plan/LOG.md").splitlines(), 1):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("| 2026") and len(cells) == 4:
            lines.append(f"- [x] | {cells[0]} | {cells[1]} | {cells[2]} | harvested:plan/LOG.md#L{n} |")
    ctx.write(drafts, "\n".join(lines) + "\n")
    ctx.run(sys.executable, "collab/backfill.py", "accept", drafts)
    ctx.append("collab.toml", 'harvested = ["log"]\n')           # the last section of collab.toml is [legacy]
    ctx.commit("Harvest the project's own LOG into the kit's (8 rows, each pointing at its line in plan/LOG.md)")


def _mark(review: str, drop: tuple) -> str:
    out = []
    for line in review.splitlines():
        if line.startswith("- [ ] |") and not any(w in line for w in drop):
            line = line.replace("- [ ]", "- [x]", 1)
        out.append(line)
    return "\n".join(out) + "\n"


def ep4(ctx):
    ctx.at("2026-03-16", "10:30")
    draft = "docs/collab/backfill_drafts.md"
    ctx.run(sys.executable, "collab/backfill.py", "draft", "--skip-logged-days", "--out", draft)
    ctx.write(draft, _mark(ctx.read(draft), drop=("WIP export", "typo in README")))        # the person's review: noise stays out
    ctx.run(sys.executable, "collab/backfill.py", "accept", draft)
    ctx.commit("Backfill the LOG from git history (reviewed: WIP and typo commits left out)")


def ep5(ctx):
    slug = "2026-03-17-csv-in-the-cli"
    ctx.at("2026-03-17", "09:00")
    ctx.task_start(slug, "claude")
    ctx.write("shop/__main__.py", MAIN_V2)
    ctx.write("tests/test_cli.py", '''import os
import subprocess
import sys
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")


class Cli(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-m", "shop", *args], cwd=ROOT, capture_output=True, text=True)

    def test_low(self):
        self.assertEqual(self.run_cli("low", "3", "a=1", "b=9").stdout.strip(), "a")

    def test_csv(self):
        self.assertEqual(self.run_cli("--csv", "b=1", "a=2").stdout, "sku,qty,price\\na,2,\\nb,1,\\n")
''')
    ctx.at("2026-03-17", "10:30")
    ctx.run(sys.executable, "-m", "unittest", "discover", "-s", "tests")
    ctx.task_doc(slug, "CSV from the command line", "done", "A1",
                 "`python3 -m shop --csv a=1 b=2` prints the CSV that `export_csv` makes; a test pins it.",
                 "1. Reuse `export_csv` (no second implementation). 2. Add the flag and two CLI tests. 3. Run the whole suite.",
                 ["Added `--csv` to `shop/__main__.py` and `tests/test_cli.py`; all tests pass."],
                 "The command line can print the stock as CSV. Prices are not on the command line yet, so the price column is empty.",
                 "Decision: no price arguments for now; they would need a format. Dead end: reading stock from a file (the library is dict-in, dict-out).",
                 "- Decide how prices reach the command line.")
    ctx.log_row("cli", "Added --csv to the command line, with tests; first task written up under the kit", f"task:{slug}")
    ctx.queue_set([("A1", "CSV from the command line", "done", "", f"`plan/tasks/{slug}.md`"), ("A2", "Prices on the command line", "open", "decide a format", "")])
    ctx.task_end("claude")
    ctx.usage("claude", slug, "claude-sonnet-5-5", "medium", 14, (120, 24_000, 5_000, 3_100), "c1")
    ctx.commit("CSV from the command line (first task under the kit)")


EPISODES = [
    {"id": 1, "title": "Install the kit on a branch (additions only)", "run": ep1,
     "story": "The project already has 21 commits, its own AGENTS.md, a pre-commit hook, Claude settings and a hand-written LOG at plan/LOG.md. The install adds the kit's files on a branch and changes "
              "nothing that exists. The standard LOG name is taken, so the kit says so, leaves your file alone and uses plan/LOG_kit_1.md (recorded in collab.toml, with your file's name under [legacy])."},
    {"id": 2, "title": "Approve the touch points", "run": ep2,
     "story": "Four files the project owns need small additions, so the kit asks first: a marked block in AGENTS.md, one extra line in the pre-commit hook, a hooks entry in the Claude settings, and ignore "
              "rules. You see each as a diff and approve; nothing is applied before that. Your own lines stay exactly as they were."},
    {"id": 3, "title": "Harvest your own LOG into the kit's", "run": ep3,
     "story": "The kit never reads your hand-kept LOG itself, because it cannot know what your columns mean. An agent reads it and drafts the same events in the kit's shape, each pointing at its line "
              "in your file (harvested:plan/LOG.md#L9). You review the draft, then accept it. Your file stays exactly as it was. (Here a script plays the agent.)"},
    {"id": 4, "title": "Backfill the gaps from git history", "run": ep4,
     "story": "Git history becomes draft LOG rows (no model, no tokens): one row per day and area, each labelled as inferred. Days the harvest already covers are skipped, an origin row notes that "
              "the repo began as an import, and you drop the noise (a WIP commit, a typo fix) before accepting. Accepted rows are merged by date."},
    {"id": 5, "title": "The first task under the kit", "run": ep5,
     "story": "From here the project works like the greenfield demos: a declared task, a task doc with the plan first, a LOG row, a queue row and usage tied to the task."},
]


def check(out: Path, manifest: dict) -> list:
    bad = []
    n = manifest["episodes_replayed"]
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=out, capture_output=True, text=True, env=env)
    if r.returncode != 0:
        bad.append("the project's own tests fail: " + (r.stderr.strip().splitlines() or ["?"])[-1])
    first_log = subprocess.run(["git", "-C", str(out), "show", "main:plan/LOG.md"], capture_output=True, text=True).stdout
    if n >= 1:
        if not (out / "plan" / "LOG_kit_1.md").exists():
            bad.append("the kit's own LOG is not at the name it should have picked (plan/LOG_kit_1.md)")
        if (out / "plan" / "LOG.md").read_text() != first_log:
            bad.append("the project's own LOG (plan/LOG.md) was changed")
        pre = (out / ".githooks" / "pre-commit").read_text()
        if "python3 -m unittest discover" not in pre:
            bad.append("the project's own pre-commit lines are gone")
        adoption_end = manifest["episodes"][min(n, 4) - 1]["commits"][-1]          # the last commit of the adoption episodes; later work may change code
        base = subprocess.run(["git", "-C", str(out), "diff", "--name-status", "main", adoption_end], capture_output=True, text=True).stdout
        if "\nD\t" in "\n" + base or "\nM\tshop/" in "\n" + base or "\nM\ttests/" in "\n" + base:
            bad.append("the adoption deleted or changed project source files")
    if n >= 2 and "collab:begin" not in (out / "AGENTS.md").read_text():
        bad.append("the kit block is missing from AGENTS.md")
    if n >= 2 and "# tidy_shop: notes for agents" not in (out / "AGENTS.md").read_text():
        bad.append("the project's own AGENTS.md text is gone")
    if n >= 3:
        kit_log = (out / "plan" / "LOG_kit_1.md").read_text()
        harvested = [l for l in kit_log.splitlines() if "harvested:plan/LOG.md#L" in l]
        if len(harvested) != json.loads((Path(__file__).parent / "expected" / "answers.json").read_text())["harvested_rows"]:
            bad.append(f"expected the harvest to bring in every row of the project's own LOG, found {len(harvested)}")
    if n >= 4:
        text = (out / "plan" / "LOG_kit_1.md").read_text()
        want = json.loads((Path(__file__).parent / "expected" / "answers.json").read_text())
        inferred = [l for l in text.splitlines() if "inferred:" in l]
        if len(inferred) != want["inferred_rows"]:
            bad.append(f"expected {want['inferred_rows']} inferred rows, found {len(inferred)}")
        if not any("#origin" in l for l in inferred):
            bad.append("the origin row is missing")
        if any(w in text for w in ("WIP export", "typo in README")):
            bad.append("a commit the reviewer dropped came back")
        rows = [l.split("|")[1].strip() for l in text.splitlines() if l.startswith("| 2026")]
        if rows != sorted(rows):
            bad.append("LOG rows are not in date order")
    return bad

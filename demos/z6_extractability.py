#!/usr/bin/env python3
"""Guardrail Z6 (DESIGN 4.1a): prove the one-repo choice is reversible. In a throwaway clone of the COMMITTED history:
split `kit/` out with `git subtree split`, run the kit's own tests on the extracted copy, generate both demos from it with `--kit`, and check they
pass `check_demo` and match the demos made from this repo's own kit. Uncommitted work is not included (commit first).

    python3 demos/z6_extractability.py          # exit 0 = extractable; prints each step. Runs the whole kit test suite (about a minute)."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(HERE))
import make_demo as M  # noqa: E402


def sh(cwd, *cmd, check=True):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise SystemExit(f"FAIL: {' '.join(cmd)}\n{r.stdout}\n{r.stderr}")
    return r


def main() -> int:
    if subprocess.run(["git", "subtree", "-h"], capture_output=True, text=True).returncode not in (0, 129):
        print("SKIP: `git subtree` is not available in this git")
        return 0
    work = Path(tempfile.mkdtemp())
    try:
        clone = work / "clone"
        sh(work, "git", "clone", "-q", "--no-hardlinks", str(REPO), str(clone))
        print(f"1. cloned committed history ({sh(clone, 'git', 'rev-parse', '--short', 'HEAD').stdout.strip()})")
        sh(clone, "git", "subtree", "split", "--prefix=kit", "-b", "kit-only")
        n = len(sh(clone, "git", "rev-list", "kit-only").stdout.split())
        print(f"2. git subtree split --prefix=kit: {n} commit(s) of kit-only history")
        kit = work / "kit-extracted"
        kit.mkdir()
        tar = work / "kit.tar"
        sh(clone, "git", "archive", "--format=tar", "-o", str(tar), "kit-only")
        with tarfile.open(tar) as t:
            try:
                t.extractall(kit, filter="data")
            except TypeError:                                    # Python before 3.12 has no extraction filters
                t.extractall(kit)
        if (kit / "demos").exists() or (kit / "plan").exists() or (kit / "docs").exists():
            raise SystemExit("FAIL: the extracted kit contains demos/, plan/ or docs/")
        print("3. the extracted kit has no demos/, plan/ or docs/")
        r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=kit, capture_output=True, text=True)
        last = (r.stderr.strip().splitlines() or ["?"])[-1]
        if r.returncode != 0:
            raise SystemExit(f"FAIL: the kit's own tests fail on the extracted copy:\n{r.stderr[-1500:]}")
        print(f"4. kit tests on the extracted copy: {last}")
        for demo in ("a", "b", "c"):
            ext = M.make(demo, work / f"{demo}-ext", kit=kit)
            bad = M.check(ext)
            if bad:
                raise SystemExit(f"FAIL: demo {demo} from the extracted kit fails check_demo: {bad}")
            own = M.make(demo, work / f"{demo}-own")
            def files(d):
                names = sh(d, "git", "ls-files").stdout.splitlines()
                return {n: (d / n).read_bytes() for n in names if n != M.MANIFEST}            # tracked files only: what the demo repo actually contains
            a, b = files(ext), files(own)
            if a != b:
                diff = sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))[:5]
                raise SystemExit(f"FAIL: demo {demo} differs between the extracted kit and this repo's kit: {diff}")
            print(f"5. demo {demo}: generated with --kit <extracted>, passes check_demo, same files as with this repo's kit")
        print("Z6 PASS: kit/ can be extracted and the demos still build from it")
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())

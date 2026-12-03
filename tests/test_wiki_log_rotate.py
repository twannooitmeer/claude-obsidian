#!/usr/bin/env python3
"""scripts/wiki-log-rotate.py: closed, folded years leave wiki/log.md.

  - dry run by default: nothing is written
  - a closed year whose entries are all folded moves to wiki/log/log-<year>.md,
    newest first, every entry once, with one log entry saying so
  - the current year never moves, folded or not
  - a closed year with one unfolded entry stays whole
  - a second run changes nothing (idempotent); an entry already in the year
    file is not written twice
  - bin/vault-search still finds a moved entry

    python3 tests/test_wiki_log_rotate.py

Stdlib only, Python 3.8 or later.
"""
import io
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
import importlib.util

REPO = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("rotate", str(REPO / "scripts" / "wiki-log-rotate.py"))
rotate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rotate)

FM = "---\ntype: meta\ntitle: Wiki Log\nupdated: 2026-02-01\n---\n\n# Wiki Log\n\nNewest first.\n\n"


def entry(d, title, body="- did a thing"):
    return "## [{}] build | {}\n{}\n".format(d, title, body)


ENTRIES = [  # newest first, as in the log
    entry("2026-01-20", "current year, folded"),
    entry("2025-12-30", "late in 2025", "- the quokka keyword lives here"),
    "## [2025-12-01] fold | k1 rollup of 2 entries\n- Location: x\n",
    entry("2025-06-01", "mid 2025"),
    entry("2024-11-11", "folded 2024"),
    entry("2024-03-03", "unfolded 2024"),
]


def fold_page(children):
    ch = "".join('  - date: "{}"\n    op: "build"\n    title: "{}"\n    page: ""\n'.format(d, t)
                 for d, t in children)
    return "---\ntype: fold\nchildren:\n{}---\n\nbody\n".format(ch)


class TestRotate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, "wiki", "folds"))
        self.write("wiki/log.md", FM + "\n".join(ENTRIES))
        self.write("wiki/folds/fold-a.md", fold_page([
            ("2025-12-30", "late in 2025"), ("2025-06-01", "mid 2025"),
            ("2024-11-11", "folded 2024"), ("2026-01-20", "current year, folded")]))

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        with open(os.path.join(self.root, rel), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)

    def read(self, rel):
        with open(os.path.join(self.root, rel), encoding="utf-8") as fh:
            return fh.read()

    def run_rotate(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            code = rotate.main(["--root", self.root, "--today", "2026-02-01"] + list(args))
        return code, out.getvalue()

    def test_dry_run_writes_nothing(self):
        before = self.read("wiki/log.md")
        code, out = self.run_rotate()
        self.assertEqual(code, 0)
        self.assertIn("2025: 3 entries -> wiki/log/log-2025.md (dry run)", out)
        self.assertIn("2024: 1 unfolded entry", out)
        self.assertEqual(self.read("wiki/log.md"), before)
        self.assertFalse(os.path.exists(os.path.join(self.root, "wiki", "log")))

    def test_apply_moves_only_closed_covered_years(self):
        code, out = self.run_rotate("--apply")
        self.assertEqual(code, 0, out)
        log = self.read("wiki/log.md")
        year = self.read("wiki/log/log-2025.md")
        self.assertTrue(log.startswith(FM), "the log's head must stay")
        self.assertIn("current year, folded", log)
        self.assertIn("folded 2024", log, "2024 has an unfolded entry, so it stays whole")
        self.assertIn("unfolded 2024", log)
        for t in ("late in 2025", "mid 2025", "k1 rollup"):
            self.assertNotIn(t, log)
            self.assertEqual(year.count(t), 1)
        self.assertLess(year.index("late in 2025"), year.index("mid 2025"), "newest first")
        self.assertIn("type: meta", year)
        top = log[len(FM):].split("\n", 1)[0]
        self.assertEqual(top, "## [2026-02-01] log | Moved closed years out of the log")
        self.assertFalse(os.path.exists(os.path.join(self.root, "wiki", "log", "2024.md")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "wiki", "log", "2026.md")))

    def test_second_run_changes_nothing(self):
        self.run_rotate("--apply")
        log, year = self.read("wiki/log.md"), self.read("wiki/log/log-2025.md")
        code, out = self.run_rotate("--apply")
        self.assertEqual(code, 0)
        self.assertIn("nothing to move", out)
        self.assertEqual((self.read("wiki/log.md"), self.read("wiki/log/log-2025.md")), (log, year))

    def test_existing_year_file_gets_no_duplicates(self):
        os.makedirs(os.path.join(self.root, "wiki", "log"))
        self.write("wiki/log/log-2025.md", "---\ntype: meta\nupdated: 2025-01-01\n---\n\n# Log 2025\n\n"
                   + entry("2025-12-30", "late in 2025", "- the quokka keyword lives here")
                   + "\n" + entry("2025-01-05", "moved earlier"))
        self.run_rotate("--apply")
        year = self.read("wiki/log/log-2025.md")
        self.assertEqual(year.count("late in 2025"), 1)
        self.assertEqual(year.count("mid 2025"), 1)
        self.assertLess(year.index("mid 2025"), year.index("moved earlier"))
        self.assertIn("updated: 2026-02-01", year)

    def test_current_year_never_moves(self):
        with redirect_stdout(io.StringIO()):
            code = rotate.main(["--root", self.root, "--today", "2025-12-31", "--apply"])
        self.assertEqual(code, 0)
        self.assertIn("late in 2025", self.read("wiki/log.md"))

    def test_vault_search_finds_a_moved_entry(self):
        self.run_rotate("--apply")
        out = subprocess.run([sys.executable, str(REPO / "bin" / "vault-search"), "quokka",
                              "--root", self.root, "--local", "--paths"],
                             capture_output=True, text=True, cwd=self.root,
                             env={**os.environ, "VAULT_SEARCH_URL": ""})
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("wiki/log/log-2025.md", out.stdout.replace("\\", "/"))


if __name__ == "__main__":
    unittest.main(verbosity=2)

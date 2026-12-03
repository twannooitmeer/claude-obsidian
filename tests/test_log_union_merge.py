#!/usr/bin/env python3
"""`wiki/log.md merge=union` in .gitattributes: two branches that each add a
log entry merge without a conflict and keep both entries.

Every session adds its entry at the top of wiki/log.md, so two branches always
touch the same spot, and git's default merge reports a conflict each time,
although the answer is always "keep both".

The test builds a throwaway repository with the .gitattributes a new vault gets
(skills/wiki/references/gitattributes-template) and a
log shaped like the real one (frontmatter, then entries newest first), makes
two branches that each add an entry, merges them, and checks:

  - the merge succeeds with no conflict markers
  - both new entries and every old entry are there, once
  - the frontmatter is untouched
  - hot.md, which is NOT union-merged, still conflicts (the rule is scoped)

    python3 tests/test_log_union_merge.py

Stdlib plus git, Python 3.8 or later.
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "skills" / "wiki" / "references" / "gitattributes-template"

ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
       "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

FRONTMATTER = "---\ntype: meta\ntitle: Wiki Log\nupdated: 2026-09-29\n---\n\n"
OLD = ("## [2026-09-28] infra | old entry two\n- body two\n\n"
       "## [2026-09-27] infra | old entry one\n- body one\n")
ENTRY_A = "## [2026-09-29] tooling | entry from branch A\n- body A\n\n"
ENTRY_B = "## [2026-09-29] infra | entry from branch B\n- body B\n\n"


def git(cwd, *args, check=True):
    return subprocess.run(["git", *args], cwd=cwd, env=ENV, check=check,
                          capture_output=True, text=True)


class TestLogUnionMerge(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.r = pathlib.Path(self.tmp.name)
        git(self.r, "init", "-q", "-b", "main")
        shutil.copy(str(TEMPLATE), str(self.r / ".gitattributes"))
        (self.r / "wiki").mkdir()
        self.log = self.r / "wiki/log.md"
        self.hot = self.r / "wiki/hot.md"
        self.log.write_text(FRONTMATTER + OLD)
        self.hot.write_text(FRONTMATTER + "Recent context, version 0.\n")
        git(self.r, "add", "-A")
        git(self.r, "commit", "-qm", "base")

    def tearDown(self):
        self.tmp.cleanup()

    def branch(self, name, entry, hot=None):
        git(self.r, "checkout", "-q", "-b", name, "main")
        self.log.write_text(FRONTMATTER + entry + OLD)
        if hot:
            self.hot.write_text(FRONTMATTER + hot)
        git(self.r, "commit", "-qam", name)

    def test_attributes_in_the_template_and_in_this_repo(self):
        for where in (self.r, REPO):
            out = git(where, "check-attr", "merge", "eol", "--", "wiki/log.md").stdout
            self.assertIn("merge: union", out, f"{where}: lost `wiki/log.md merge=union`")
            self.assertIn("eol: lf", out, f"{where}: lost `* text=auto eol=lf`")
            for other in ("wiki/hot.md", "wiki/index.md"):
                out = git(where, "check-attr", "merge", "--", other).stdout
                self.assertNotIn("union", out, f"{where}: {other} must not be union-merged")

    def test_two_new_entries_merge_cleanly_and_both_survive(self):
        self.branch("a", ENTRY_A)
        self.branch("b", ENTRY_B)
        git(self.r, "checkout", "-q", "a")
        merged = git(self.r, "merge", "--no-edit", "b", check=False)
        self.assertEqual(merged.returncode, 0, f"merge failed:\n{merged.stdout}{merged.stderr}")
        text = self.log.read_text()
        for marker in ("<<<<<<<", "=======", ">>>>>>>"):
            self.assertNotIn(marker, text)
        for piece in (ENTRY_A, ENTRY_B, OLD):
            self.assertEqual(text.count(piece.strip()), 1, f"missing or duplicated:\n{piece}\n---\n{text}")
        self.assertTrue(text.startswith(FRONTMATTER), f"frontmatter changed:\n{text[:200]}")
        self.assertLess(text.index("entry from branch"), text.index("old entry two"),
                        "new entries must stay above the old ones")

    def test_hot_md_still_conflicts(self):
        """The rule is scoped: hot.md is rewritten whole, so union would
        splice two versions together. It must keep git's normal conflict."""
        self.branch("a", ENTRY_A, hot="Recent context, version A.\n")
        self.branch("b", ENTRY_B, hot="Recent context, version B.\n")
        git(self.r, "checkout", "-q", "a")
        merged = git(self.r, "merge", "--no-edit", "b", check=False)
        self.assertNotEqual(merged.returncode, 0, "hot.md merged silently")
        self.assertIn("wiki/hot.md", merged.stdout + merged.stderr)
        self.assertNotIn("CONFLICT (content): Merge conflict in wiki/log.md", merged.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)

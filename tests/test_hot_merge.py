#!/usr/bin/env python3
"""scripts/hot-merge.py: wiki/hot.md merges by thread.

Every case is a real merge in a throwaway repository with the attribute line
from skills/wiki/references/hot-merge.md and the driver configured as that
page says:

  - two branches changing different threads merge cleanly, both changes kept
  - a thread added on each side keeps both; a thread removed on one side goes
  - the same thread changed differently on both sides keeps both lines
    between markers and the merge stops (the only non-zero exit)
  - Last Updated and the frontmatter `updated:` take the newer date
  - without `git config merge.hot.driver` git falls back to its line merge
  - log.md stays union-merged next to it

    python3 tests/test_hot_merge.py

Stdlib plus git, Python 3.8 or later.
"""
import importlib.util
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "hot-merge.py"
REFERENCE = REPO / "skills" / "wiki" / "references" / "hot-merge.md"
LOG_TEMPLATE = REPO / "skills" / "wiki" / "references" / "gitattributes-template"

ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
       "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

spec = importlib.util.spec_from_file_location("hot_merge", str(SCRIPT))
hm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hm)


def hot(date, summary, threads):
    return ("---\ntype: meta\ntitle: Hot Cache\nupdated: {d}\n---\n\n# Recent Context\n\n"
            "## Last Updated\n\n- **{d}**: {s}\n\n## Open Threads\n\n{t}\n").format(
                d=date, s=summary, t="\n".join(threads))


BASE = hot("2026-03-01", "base", ["- **Garden shed**: waiting for wood",
                                  "- **Recipe site**: draft ready",
                                  "- **Bike repair**: parts ordered"])


def git(cwd, *args, check=True):
    return subprocess.run(["git", *args], cwd=str(cwd), env=ENV, check=check,
                          capture_output=True, text=True)


def attribute_line():
    for line in REFERENCE.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("wiki/hot.md") and "merge=hot" in line:
            return line.strip()
    raise AssertionError("no `wiki/hot.md merge=hot` line in " + str(REFERENCE))


class TestHotMergeInGit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.r = pathlib.Path(self.tmp.name)
        git(self.r, "init", "-q", "-b", "main")
        attrs = LOG_TEMPLATE.read_text(encoding="utf-8") + "\n" + attribute_line() + "\n"
        (self.r / ".gitattributes").write_text(attrs, encoding="utf-8")
        (self.r / "wiki").mkdir()
        self.hot = self.r / "wiki" / "hot.md"
        self.write(BASE)
        git(self.r, "add", "-A")
        git(self.r, "commit", "-qm", "base")

    def tearDown(self):
        self.tmp.cleanup()

    def configure(self):
        py = pathlib.Path(sys.executable).as_posix()
        git(self.r, "config", "merge.hot.name", "hot.md merge by thread")
        git(self.r, "config", "merge.hot.driver",
            '"{}" "{}" %O %A %B %L'.format(py, SCRIPT.as_posix()))

    def write(self, text):
        with open(str(self.hot), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)

    def branch(self, name, text):
        git(self.r, "checkout", "-q", "-b", name, "main")
        self.write(text)
        git(self.r, "commit", "-qam", name)

    def merge(self, a_text, b_text):
        self.branch("a", a_text)
        self.branch("b", b_text)
        git(self.r, "checkout", "-q", "a")
        out = git(self.r, "merge", "--no-edit", "b", check=False)
        return out, self.hot.read_text(encoding="utf-8")

    def test_attribute_is_set(self):
        out = git(self.r, "check-attr", "merge", "--", "wiki/hot.md").stdout
        self.assertIn("merge: hot", out)
        out = git(self.r, "check-attr", "merge", "--", "wiki/log.md").stdout
        self.assertIn("merge: union", out, "log.md must stay union-merged")

    def test_different_threads_merge_cleanly(self):
        self.configure()
        a = BASE.replace("waiting for wood", "wood delivered")
        b = BASE.replace("draft ready", "published")
        out, text = self.merge(a, b)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("- **Garden shed**: wood delivered", text)
        self.assertIn("- **Recipe site**: published", text)
        self.assertIn("- **Bike repair**: parts ordered", text)
        self.assertNotIn("<<<<<<<", text)

    def test_added_and_removed_threads(self):
        self.configure()
        a = BASE.replace("- **Bike repair**: parts ordered", "- **Bike repair**: parts ordered\n- **Tax return**: start")
        b = BASE.replace("- **Recipe site**: draft ready\n", "") .replace(
            "- **Bike repair**: parts ordered", "- **Bike repair**: parts ordered\n- **Piano**: tune it")
        out, text = self.merge(a, b)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("- **Tax return**: start", text)
        self.assertIn("- **Piano**: tune it", text)
        self.assertNotIn("Recipe site", text, "a thread removed on one side must go")
        self.assertEqual(text.count("Bike repair"), 1)

    def test_same_thread_changed_differently_conflicts(self):
        self.configure()
        a = BASE.replace("waiting for wood", "wood delivered")
        b = BASE.replace("waiting for wood", "plan changed")
        out, text = self.merge(a, b)
        self.assertNotEqual(out.returncode, 0, "a real conflict must stop the merge")
        self.assertIn("- **Garden shed**: wood delivered", text)
        self.assertIn("- **Garden shed**: plan changed", text)
        self.assertIn("<<<<<<< ours", text)
        self.assertIn(">>>>>>> theirs", text)
        self.assertEqual(text.count("Recipe site"), 1, "untouched threads stay outside the markers")

    def test_same_change_on_both_sides_is_kept_once(self):
        self.configure()
        a = BASE.replace("waiting for wood", "wood delivered")
        out, text = self.merge(a, a.replace("type: meta", "type:  meta"))
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(text.count("wood delivered"), 1)

    def test_newer_date_wins_in_header(self):
        self.configure()
        a = hot("2026-03-05", "from a", ["- **Garden shed**: wood delivered",
                                         "- **Recipe site**: draft ready",
                                         "- **Bike repair**: parts ordered"])
        b = hot("2026-03-04", "from b", ["- **Garden shed**: waiting for wood",
                                         "- **Recipe site**: published",
                                         "- **Bike repair**: parts ordered"])
        out, text = self.merge(a, b)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("updated: 2026-03-05", text)
        self.assertIn("- **2026-03-05**: from a", text)
        self.assertNotIn("from b", text)
        self.assertNotIn("2026-03-04", text)
        self.assertIn("wood delivered", text)
        self.assertIn("published", text)

    def test_without_driver_config_git_falls_back(self):
        a = BASE.replace("waiting for wood", "wood delivered")
        b = BASE.replace("parts ordered", "fixed")
        b = b.replace("waiting for wood", "plan changed")
        out, text = self.merge(a, b)
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("wiki/hot.md", out.stdout + out.stderr)


class TestHotMergeUnit(unittest.TestCase):
    def test_unchanged_round_trip(self):
        text, n = hm.merge(BASE, BASE, BASE)
        self.assertEqual((text, n), (BASE, 0))

    def test_same_date_different_summary_keeps_both(self):
        a = BASE.replace("- **2026-03-01**: base", "- **2026-03-02**: one")
        b = BASE.replace("- **2026-03-01**: base", "- **2026-03-02**: two")
        text, n = hm.merge(BASE, a, b)
        self.assertEqual(n, 0)
        self.assertIn("- **2026-03-02**: one\n- **2026-03-02**: two", text)

    def test_deleted_on_one_side_changed_on_other_is_a_conflict(self):
        a = BASE.replace("- **Recipe site**: draft ready\n", "")
        b = BASE.replace("draft ready", "published")
        text, n = hm.merge(BASE, a, b)
        self.assertEqual(n, 1)
        self.assertIn("- **Recipe site**: published", text)

    def test_marker_size_is_honoured(self):
        a = BASE.replace("waiting for wood", "x")
        b = BASE.replace("waiting for wood", "y")
        text, n = hm.merge(BASE, a, b, marker=9)
        self.assertIn("<" * 9 + " ours", text)

    def test_continuation_lines_travel_with_their_thread(self):
        a = BASE.replace("- **Recipe site**: draft ready", "- **Recipe site**: draft ready\n  - next: photos")
        b = BASE.replace("parts ordered", "fixed")
        text, n = hm.merge(BASE, a, b)
        self.assertEqual(n, 0)
        self.assertIn("- **Recipe site**: draft ready\n  - next: photos\n- **Bike repair**: fixed", text)

    def test_cli_writes_over_ours_and_exits_by_conflict(self):
        with tempfile.TemporaryDirectory() as d:
            p = [os.path.join(d, n) for n in ("o", "a", "b")]
            for path, text in zip(p, (BASE, BASE.replace("draft ready", "x"), BASE.replace("draft ready", "y"))):
                with open(path, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(text)
            self.assertEqual(hm.main(p + ["7"]), 1)
            with open(p[1], encoding="utf-8") as fh:
                self.assertIn("=======", fh.read())
            self.assertEqual(hm.main(["only-one"]), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)

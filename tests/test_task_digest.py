#!/usr/bin/env python3
"""scripts/task-digest.py and the task skill's files.

  - overdue, due soon, stale and "looks done" are found from the notes and
    the log; a task closed in the log before it was created is not flagged
  - "look at first" puts overdue and due soon first and leaves out a task
    that looks done
  - only `type: task` notes count; --write writes the digest note
  - the folder follows `wiki-mode.py route task` (.vault-meta/mode.json)
  - the skill's frontmatter follows the house style and the template it
    names exists

    python3 tests/test_task_digest.py

Stdlib only, Python 3.8 or later.
"""
import importlib.util
import io
import json
import os
import pathlib
import re
import tempfile
import unittest
from contextlib import redirect_stdout

REPO = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("task_digest", str(REPO / "scripts" / "task-digest.py"))
td = importlib.util.module_from_spec(spec)
spec.loader.exec_module(td)

TODAY = "2026-05-10"


def task(status="pending", created="2026-05-01", updated=None, due="", project="", outcome=""):
    return ("---\ntype: task\ntitle: x\ncreated: {c}\nupdated: {u}\ntags: []\nstatus: {s}\n"
            "project: {p}\ndue: {d}\nsession: test\n---\n\n# x\n\n## Why it is yours\n\n"
            "## Done when\n\n## Outcome\n{o}\n").format(
                c=created, u=updated or created, s=status, p=project, d=due, o=outcome)


class TestDigest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, "wiki", "tasks"))
        notes = {
            "Pay the plumber": task(due="2026-05-08", project='"[[House]]"'),
            "Book the venue": task(due="2026-05-12"),
            "Read the contract": task(created="2026-03-01"),
            "Merge PR 7": task(),
            "Water the plants": task(outcome="Watered on Tuesday."),
            "Old thing": task(created="2026-01-01"),
            "Finished thing": task(status="done"),
        }
        for name, text in notes.items():
            self.write("wiki/tasks/{}.md".format(name), text)
        self.write("wiki/tasks/Not a task.md", "---\ntype: concept\nstatus: pending\n---\n")
        self.write("wiki/log.md", "---\ntype: meta\n---\n\n"
                   "## [2026-05-09] build | release\n- Closed: [[Merge PR 7]]\n\n"
                   "## [2025-12-01] build | earlier\n- [[Old thing]] is done\n")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)

    def dg(self):
        return td.digest(self.root, td.parse_date(TODAY))

    def names(self, rows):
        return [r["name"] for r in rows]

    def test_counts_and_sections(self):
        d = self.dg()
        self.assertEqual(d["counts"], {"pending": 6, "overdue": 1, "due_soon": 1,
                                       "stale": 2, "looks_done": 2})
        self.assertEqual(self.names(d["overdue"]), ["Pay the plumber"])
        self.assertEqual(sorted(self.names(d["stale"])), ["Old thing", "Read the contract"])
        self.assertEqual(sorted(self.names(d["looks_done"])), ["Merge PR 7", "Water the plants"])
        self.assertEqual(d["overdue"][0]["project"], "House")

    def test_closed_before_created_is_not_flagged(self):
        self.assertNotIn("Old thing", self.names(self.dg()["looks_done"]))

    def test_look_at_first_order(self):
        first = self.names(self.dg()["today"])
        self.assertEqual(first[:2], ["Pay the plumber", "Book the venue"])
        self.assertEqual(first[2], "Old thing", "then the oldest pending")
        self.assertNotIn("Merge PR 7", first)
        self.assertNotIn("Finished thing", first)
        self.assertLessEqual(len(first), 5)

    def test_cli_markdown_json_and_write(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(td.main(["--root", self.root, "--today", TODAY, "--write"]), 0)
        self.assertIn("6 pending: 1 overdue", out.getvalue())
        self.assertIn("- [[Pay the plumber]] ([[House]], due 2026-05-08, overdue)", out.getvalue())
        with open(os.path.join(self.root, td.NOTE), encoding="utf-8") as fh:
            self.assertTrue(fh.read().startswith("---\ntype: meta\n"))
        out = io.StringIO()
        with redirect_stdout(out):
            td.main(["--root", self.root, "--today", TODAY, "--json"])
        self.assertEqual(json.loads(out.getvalue())["for_date"], TODAY)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(td.main(["--root", self.root, "--today", "soon"]), 2)

    def test_folder_follows_mode_json(self):
        self.write(".vault-meta/mode.json", json.dumps(
            {"mode": "para", "config": {"para": {"folders": {"tasks": "wiki/todo"}}}}))
        self.write("wiki/todo/Call the bank.md", task())
        d = self.dg()
        self.assertEqual(d["folder"], "wiki/todo")
        self.assertEqual(d["counts"]["pending"], 1)


class TestSkillFiles(unittest.TestCase):
    def test_frontmatter_style(self):
        text = (REPO / "skills" / "task" / "SKILL.md").read_text(encoding="utf-8")
        fm = re.match(r"\A---\n(.*?)\n---\n", text, re.S).group(1)
        self.assertIn("name: task\n", fm + "\n")
        self.assertRegex(fm, r'description: ".*Triggers on: .+"')
        tools = re.search(r"^allowed-tools: (.+)$", fm, re.M).group(1)
        self.assertEqual([t.strip() for t in tools.split(",")][0], "Bash")
        self.assertNotIn("\u2014", text)

    def test_named_files_exist(self):
        self.assertTrue((REPO / "_templates" / "task.md").is_file())
        base = (REPO / "skills" / "task" / "references" / "Open Tasks.base").read_text(encoding="utf-8")
        self.assertIn('file.inFolder("wiki/tasks")', base)
        self.assertNotIn("\t", base)
        self.assertEqual(len(re.findall(r"^  - type: table$", base, re.M)), 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)

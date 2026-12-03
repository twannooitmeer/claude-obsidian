#!/usr/bin/env python3
"""The session-mechanics docs and templates stay consistent with the code.

  - every scripts/*.py a routine prompt runs exists (vault-doctor.py excepted
    while it is built separately)
  - every routine that writes says it opens a pull request and does not merge
  - the brief template carries its three required parts and the line that a
    sub-session follows the vault's instruction file in full
  - the .base templates are plain YAML in the shape Obsidian reads: spaces
    only, a `views:` list, each view with a type and a unique name
  - no em-dashes in any of these files

    python3 tests/test_session_docs.py

Stdlib only, Python 3.8 or later.
"""
import pathlib
import re
import unittest

REPO = pathlib.Path(__file__).resolve().parents[1]
ROUTINES = REPO / "docs" / "routines.md"
BRIEF = REPO / "_templates" / "brief.md"
BASES = [REPO / "skills" / "wiki" / "references" / "dashboard.base",
         REPO / "skills" / "task" / "references" / "Open Tasks.base"]
FILES = [ROUTINES, BRIEF, REPO / "docs" / "sub-sessions.md",
         REPO / "skills" / "wiki" / "references" / "bases-dashboards.md",
         REPO / "skills" / "wiki" / "references" / "hot-merge.md",
         REPO / "skills" / "task" / "SKILL.md"] + BASES
BUILT_ELSEWHERE = {"vault-doctor.py"}


def read(p):
    return p.read_text(encoding="utf-8")


class TestSessionDocs(unittest.TestCase):
    def test_routine_scripts_exist(self):
        names = set(re.findall(r"scripts/([\w-]+\.py)", read(ROUTINES)))
        self.assertIn("task-digest.py", names)
        for n in sorted(names - BUILT_ELSEWHERE):
            self.assertTrue((REPO / "scripts" / n).is_file(), "docs/routines.md runs missing scripts/" + n)

    def test_every_routine_opens_a_pull_request_and_does_not_merge(self):
        blocks = re.findall(r"```text\n(.*?)```", read(ROUTINES), re.S)
        prompts = [b for b in blocks if "Work in the vault root" in b]
        self.assertGreaterEqual(len(prompts), 4)
        for b in prompts:
            self.assertIn("open a pull request", b)
            self.assertIn("Do not merge it.", b)
            self.assertIn("Without git", b)

    def test_brief_template(self):
        text = read(BRIEF)
        for h in ("## Goal and why", "## Done when", "## Ask before", "## Vault rules"):
            self.assertIn(h, text)
        self.assertIn("follows the vault's instruction file", text)
        for word in ("wiki/log.md", "status tracker", "wiki/hot.md"):
            self.assertIn(word, text)

    def test_base_files_are_plain_yaml_views(self):
        for p in BASES:
            text = read(p)
            self.assertNotIn("\t", text, p.name)
            for line in text.splitlines():
                indent = len(line) - len(line.lstrip(" "))
                self.assertEqual(indent % 2, 0, "{}: odd indent: {!r}".format(p.name, line))
            self.assertRegex(text, r"(?m)^views:$")
            names = re.findall(r"(?m)^    name: (.+)$", text)
            types = re.findall(r"(?m)^  - type: (\w+)$", text)
            self.assertEqual(len(names), len(types), p.name)
            self.assertEqual(len(names), len(set(names)), p.name + ": view names must be unique")
            self.assertTrue(set(types) <= {"table", "cards", "list"}, types)

    def test_no_em_dashes(self):
        for p in FILES:
            self.assertNotIn("\u2014", read(p), str(p.relative_to(REPO)))


if __name__ == "__main__":
    unittest.main(verbosity=2)

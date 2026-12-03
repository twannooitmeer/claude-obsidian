#!/usr/bin/env python3
"""The plugin as an installer sees it: manifests, hooks, commands.

This is the check that runs everywhere with only Python. CI also runs
`claude plugin validate .` on Ubuntu, which is the real validator; this catches
the same class of mistake (a manifest that does not parse, a hook that points at
a script that is not there, a command for a skill that does not exist) on every
operating system and on a machine with no Claude Code installed.

Python 3.8+, standard library only.

  python3 tests/test_plugin_structure.py
"""
import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return json.load(f)


def frontmatter(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if not text.startswith("---"):
        return None
    end = text.find("\n---", 3)
    return text[3:end] if end > 0 else None


class TestManifests(unittest.TestCase):
    def test_plugin_json(self):
        p = load(".claude-plugin", "plugin.json")
        for k in ("name", "version", "description", "license"):
            self.assertTrue(p.get(k), "plugin.json needs " + k)
        self.assertRegex(p["name"], r"^[a-z0-9]+(-[a-z0-9]+)*$")
        self.assertFalse(p["name"].startswith("claude-"), "validate refuses a third-party name starting with claude-")

    def test_marketplace_lists_this_plugin_with_the_same_name_and_version(self):
        p = load(".claude-plugin", "plugin.json")
        m = load(".claude-plugin", "marketplace.json")
        self.assertTrue(m.get("name") and m.get("owner"))
        names = [x["name"] for x in m["plugins"]]
        self.assertIn(p["name"], names)
        entry = m["plugins"][names.index(p["name"])]
        self.assertEqual(entry["version"], p["version"])
        self.assertTrue(os.path.isdir(os.path.join(ROOT, entry["source"])), "marketplace source does not exist")

    def test_license_file_exists(self):
        self.assertTrue(os.path.isfile(os.path.join(ROOT, "LICENSE")))


class TestHooks(unittest.TestCase):
    def test_hooks_json_shape(self):
        h = load("hooks", "hooks.json")["hooks"]
        for event, groups in h.items():
            self.assertIsInstance(groups, list, event)
            for g in groups:
                self.assertIn("hooks", g, event)
                for hook in g["hooks"]:
                    self.assertEqual(hook.get("type"), "command", event)
                    self.assertTrue(hook.get("command"), event)

    def test_every_script_a_hook_names_exists(self):
        h = load("hooks", "hooks.json")["hooks"]
        text = json.dumps(h)
        for rel in set(re.findall(r"CLAUDE_PLUGIN_ROOT\}?/((?:scripts|bin|hooks)/[A-Za-z0-9_.\-/]+)", text)):
            self.assertTrue(os.path.exists(os.path.join(ROOT, rel)), "hook names a missing file: " + rel)


class TestCommands(unittest.TestCase):
    def test_every_command_has_a_description_and_a_real_skill(self):
        d = os.path.join(ROOT, "commands")
        for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if not f.endswith(".md"):
                continue
            path = os.path.join(d, f)
            fm = frontmatter(path)
            self.assertIsNotNone(fm, f + ": no frontmatter")
            self.assertIn("description:", fm, f)
            with open(path, encoding="utf-8") as fh:
                body = fh.read()
            for skill in re.findall(r"`([a-z][a-z0-9\-]+)` skill", body):
                self.assertTrue(os.path.isfile(os.path.join(ROOT, "skills", skill, "SKILL.md")),
                                "{} names a skill that does not exist: {}".format(f, skill))


class TestLayout(unittest.TestCase):
    def test_every_skill_folder_has_a_skill_md(self):
        d = os.path.join(ROOT, "skills")
        for s in sorted(os.listdir(d)):
            if os.path.isdir(os.path.join(d, s)):
                self.assertTrue(os.path.isfile(os.path.join(d, s, "SKILL.md")), s)

    def test_helper_scripts_are_stdlib_only(self):
        banned = re.compile(r"^\s*(import|from)\s+(yaml|requests|numpy|pandas|click|rich|pydantic|jinja2)\b", re.M)
        d = os.path.join(ROOT, "scripts")
        for f in sorted(os.listdir(d)):
            if f.endswith(".py"):
                with open(os.path.join(d, f), encoding="utf-8") as fh:
                    self.assertIsNone(banned.search(fh.read()), f + " imports a third-party module")


if __name__ == "__main__":
    unittest.main(verbosity=1)

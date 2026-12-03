#!/usr/bin/env python3
"""Tests for scripts/device-profile.py.

    python3 tests/test_device_profile.py

Stdlib only, Python 3.8 or later. Everything runs in a temp vault with invented names.
"""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(REPO, "scripts", "device-profile.py")
TOOL = os.path.join(REPO, "bin", "vault-search")

spec = importlib.util.spec_from_file_location("device_profile", SCRIPT)
dp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dp)

HOT = ("---\ntype: meta\n---\n# Hot\n\n## Work Threads\n\nDock order open.\n\n"
       "### Detail\n\nUnder work.\n\n## Personal Threads\n\nPension question.\n\n"
       "### Sub\n\nAlso hidden.\n\n## Last Updated\n\n2026-01-01\n")
CONFIG = {
    "machines": {"work-laptop": "work"},
    "profiles": {"work": {
        "description": "Work device.",
        "hide_tags": ["domain/personal"],
        "hide_folders": ["wiki/people/"],
        "hide_hot_sections": ["Personal Threads"],
    }},
}


class Vault(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="device-profile-")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        os.makedirs(os.path.join(self.root, "wiki"))
        os.makedirs(os.path.join(self.root, ".vault-meta"))
        with open(os.path.join(self.root, "wiki", "hot.md"), "w", newline="\n") as fh:
            fh.write(HOT)
        self.write_config(CONFIG)

    def write_config(self, data):
        with open(os.path.join(self.root, ".vault-meta", "device-profiles.json"), "w") as fh:
            fh.write(data if isinstance(data, str) else json.dumps(data))

    def run_script(self, *argv, **env):
        e = dict(os.environ)
        e.update(env)
        return subprocess.run([sys.executable, SCRIPT, "--root", self.root] + list(argv),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              encoding="utf-8", errors="replace", env=e)


class TestRules(Vault):
    def profile(self):
        return dp.load(self.root, "work-laptop")

    def test_tag_prefix(self):
        p = self.profile()
        self.assertTrue(p.hides("wiki/a.md", ["domain/personal"]))
        self.assertTrue(p.hides("wiki/a.md", ["domain/personal/health"]))
        self.assertTrue(p.hides("wiki/a.md", ["#Domain/Personal"]))
        self.assertFalse(p.hides("wiki/a.md", ["domain/personally"]))
        self.assertFalse(p.hides("wiki/a.md", ["domain/work"]))

    def test_folder_prefix(self):
        p = self.profile()
        self.assertTrue(p.hides("wiki/people/Aunt Marie.md", []))
        self.assertTrue(p.hides("wiki\\people\\Aunt Marie.md", []))
        self.assertFalse(p.hides("wiki/peoples/x.md", []))
        self.assertFalse(p.hides("raw/wiki/people/x.md", []))

    def test_hide_paths_is_an_exact_prefix(self):
        p = dp.Profile("work", "m", {"hide_paths": ["Journal/"]})
        self.assertTrue(p.hides("Journal/2026/a.md", []))
        self.assertTrue(p.hides("Journal\\2026\\a.md", []))
        self.assertFalse(p.hides("journal/2026/a.md", []))
        self.assertFalse(p.hides("wiki/Journal/a.md", []))
        self.assertFalse(p.hides("Journals/a.md", []))

    def test_hide_paths_and_hide_folders_together(self):
        p = dp.Profile("work", "m", {"hide_paths": ["Journal/"], "hide_folders": ["Wiki/People/"]})
        self.assertTrue(p.hides("Journal/a.md", []))
        self.assertTrue(p.hides("wiki/people/a.md", []))
        self.assertFalse(p.hides("wiki/a.md", []))

    def test_a_note_follows_its_hidden_project_one_step(self):
        p = self.profile()
        hidden = p.hidden_set([
            ("wiki/Budget.md", ["domain/personal"], None),
            ("wiki/people/Aunt.md", [], None),
            ("wiki/tasks/Pay.md", [], "[[Budget]]"),
            ("wiki/tasks/Visit.md", [], ["[[Aunt|auntie]]"]),
            ("wiki/tasks/Order.md", [], "[[Dock]]"),
            ("wiki/tasks/Follow.md", [], "[[Pay]]"),
            ("wiki/Dock.md", ["domain/work"], ""),
        ])
        self.assertEqual(hidden, {"wiki/Budget.md", "wiki/people/Aunt.md",
                                  "wiki/tasks/Pay.md", "wiki/tasks/Visit.md"})

    def test_hostname_lookup_ignores_case_and_unknown_devices_have_none(self):
        self.assertIsNotNone(dp.load(self.root, "WORK-Laptop"))
        self.assertIsNone(dp.load(self.root, "home-desktop"))

    def test_no_file_means_no_profile(self):
        os.remove(os.path.join(self.root, ".vault-meta", "device-profiles.json"))
        self.assertIsNone(dp.load(self.root, "work-laptop"))

    def test_undefined_profile_and_bad_json_raise(self):
        self.write_config({"machines": {"work-laptop": "nope"}, "profiles": {}})
        with self.assertRaises(dp.ProfileError):
            dp.load(self.root, "work-laptop")
        self.write_config("{oops")
        with self.assertRaises(dp.ProfileError):
            dp.load(self.root, "work-laptop")

    def test_strip_hot_removes_the_section_and_its_subsections_only(self):
        out = self.profile().strip_hot(HOT)
        self.assertIn("Dock order open.", out)
        self.assertIn("Under work.", out)
        self.assertIn("2026-01-01", out)
        self.assertNotIn("Pension", out)
        self.assertNotIn("Also hidden", out)


class TestCommands(Vault):
    def test_session_start_filters_for_a_listed_device(self):
        r = self.run_script("session-start", VAULT_DEVICE_NAME="work-laptop")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Device profile: work (work-laptop)", r.stdout)
        self.assertNotIn("Pension", r.stdout)
        self.assertIn("Dock order open.", r.stdout)

    def test_session_start_prints_the_file_unchanged_for_an_unlisted_device(self):
        r = self.run_script("session-start", VAULT_DEVICE_NAME="home-desktop")
        self.assertEqual(r.stdout, HOT)

    def test_session_start_fails_closed_on_a_broken_file(self):
        self.write_config("{oops")
        r = self.run_script("session-start", VAULT_DEVICE_NAME="work-laptop")
        self.assertEqual(r.returncode, 0)
        self.assertIn("hot cache not loaded", r.stdout)
        self.assertNotIn("Dock order", r.stdout)

    def test_show(self):
        r = self.run_script(VAULT_DEVICE_NAME="work-laptop")
        self.assertIn("profile work", r.stdout)
        self.assertIn("domain/personal", r.stdout)
        self.assertIn("hides paths: -", r.stdout)
        r = self.run_script(VAULT_DEVICE_NAME="home-desktop")
        self.assertIn("no device profile", r.stdout)

    def test_assign_and_unassign_round_trip(self):
        r = self.run_script("assign", "work", "--host", "second-laptop")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIsNotNone(dp.load(self.root, "second-laptop"))
        self.assertEqual(self.run_script("unassign", "--host", "second-laptop").returncode, 0)
        self.assertIsNone(dp.load(self.root, "second-laptop"))
        self.assertIsNotNone(dp.load(self.root, "work-laptop"))

    def test_assign_refuses_an_undefined_profile(self):
        self.assertEqual(self.run_script("assign", "nope", "--host", "x").returncode, 2)


class TestHotBudget(Vault):
    def test_hot_words_skips_frontmatter(self):
        self.assertEqual(dp.hot_words("---\na: b c d\n---\none two\n"), 2)
        self.assertEqual(dp.hot_words("one two three"), 3)

    def test_no_warning_without_the_key(self):
        self.assertNotIn("WARNING", dp.session_start(self.root, "home-desktop"))

    def test_warns_over_the_ceiling_on_any_device(self):
        config = json.loads(json.dumps(CONFIG))
        config["hot_budget"] = {"budget": 5, "ceiling": 8}
        self.write_config(config)
        for host in ("home-desktop", "work-laptop"):
            out = dp.session_start(self.root, host)
            n = dp.hot_words(HOT)
            self.assertTrue(out.endswith(
                "\nWARNING: hot.md is %d words, over its ~5-word budget (ceiling 8). %s"
                % (n, dp.DEFAULT_ADVICE)), out)

    def test_quiet_at_the_ceiling_and_advice_is_configurable(self):
        n = dp.hot_words(HOT)
        config = json.loads(json.dumps(CONFIG))
        config["hot_budget"] = {"budget": n, "advice": "Fold it."}
        self.write_config(config)
        self.assertNotIn("WARNING", dp.session_start(self.root, "home-desktop"))
        config["hot_budget"]["ceiling"] = n - 1
        self.write_config(config)
        self.assertTrue(dp.session_start(self.root, "home-desktop").endswith("Fold it."))

    def test_an_unusable_budget_is_ignored(self):
        for bad in ("500", {"ceiling": 1}, {"budget": "many"}, None):
            config = json.loads(json.dumps(CONFIG))
            config["hot_budget"] = bad
            self.write_config(config)
            self.assertEqual(dp.session_start(self.root, "home-desktop"), HOT)


class TestNotice(Vault):
    def test_default_label(self):
        out = dp.session_start(self.root, "work-laptop")
        self.assertTrue(out.startswith(
            "Device profile: work (work-laptop). Work device. Notes it hides are left out"))

    def test_hidden_label_names_the_notes(self):
        config = json.loads(json.dumps(CONFIG))
        config["profiles"]["work"]["hidden_label"] = "Private notes"
        self.write_config(config)
        out = dp.session_start(self.root, "work-laptop")
        self.assertIn("Work device. Private notes are left out of this hot cache", out)


class TestUnderAnyName(Vault):
    """A vault may vendor the file as scripts/device_profile.py and import it."""

    def setUp(self):
        Vault.setUp(self)
        os.makedirs(os.path.join(self.root, "scripts"))
        self.copy = os.path.join(self.root, "scripts", "device_profile.py")
        shutil.copyfile(SCRIPT, self.copy)

    def test_imported_as_a_module(self):
        sys.path.insert(0, os.path.dirname(self.copy))
        self.addCleanup(sys.path.remove, os.path.dirname(self.copy))
        sys.modules.pop("device_profile", None)
        self.addCleanup(sys.modules.pop, "device_profile", None)
        import device_profile
        self.assertEqual(device_profile.load(self.root, "work-laptop").name, "work")

    def test_finds_its_vault_from_outside_it(self):
        outside = tempfile.mkdtemp(prefix="device-profile-cwd-")
        self.addCleanup(shutil.rmtree, outside, ignore_errors=True)
        e = dict(os.environ, VAULT_DEVICE_NAME="work-laptop")
        r = subprocess.run([sys.executable, self.copy, "session-start"], cwd=outside,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           encoding="utf-8", errors="replace", env=e)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Dock order open.", r.stdout)
        self.assertNotIn("Pension", r.stdout)

    def test_the_working_directory_wins(self):
        other = tempfile.mkdtemp(prefix="device-profile-other-")
        self.addCleanup(shutil.rmtree, other, ignore_errors=True)
        os.makedirs(os.path.join(other, "wiki"))
        with open(os.path.join(other, "wiki", "hot.md"), "w") as fh:
            fh.write("# Other vault\n")
        r = subprocess.run([sys.executable, self.copy, "session-start"], cwd=other,
                           stdout=subprocess.PIPE, encoding="utf-8", errors="replace")
        self.assertEqual(r.stdout, "# Other vault\n")


class TestArguments(Vault):
    def test_stdlib_without_argparse(self):
        allowed = {"json", "os", "re", "socket", "sys"}
        with open(SCRIPT, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line.startswith("import ") or (line.startswith("from ") and " import " in line):
                    self.assertIn(line.split()[1].split(".")[0], allowed, line)

    def test_option_forms(self):
        self.assertEqual(dp.parse_args(["assign", "work", "--host=x", "--root", "r"]),
                         ("assign", "work", "r", "x"))
        self.assertEqual(dp.parse_args([]), ("show", None, None, None))

    def test_bad_arguments_exit_2(self):
        for argv in (["bogus"], ["--nope"], ["--host"], ["show", "extra"]):
            r = self.run_script(*argv)
            self.assertEqual(r.returncode, 2, argv)
            self.assertIn("device-profile:", r.stderr)

    def test_help(self):
        r = self.run_script("--help")
        self.assertEqual(r.returncode, 0)
        self.assertIn("session-start", r.stdout)


class TestAgreementWithSearch(Vault):
    """bin/vault-search repeats the hiding rules; both must agree."""

    def test_same_notes_hidden(self):
        loader = importlib.machinery.SourceFileLoader("vault_search_x", TOOL)
        vs_spec = importlib.util.spec_from_loader("vault_search_x", loader)
        vs = importlib.util.module_from_spec(vs_spec)
        loader.exec_module(vs)
        notes = {
            "wiki/a.md": "---\ntags:\n  - domain/personal/health\n---\n# A\n\ntext\n",
            "wiki/b.md": "---\ntags:\n  - domain/work\n---\n# B\n\ntext\n",
            "wiki/people/c.md": "# C\n\ntext\n",
            "wiki/peoples/d.md": "# D\n\ntext\n",
            "wiki/e.md": "---\ntags: [domain/personally]\n---\n# E\n\ntext\n",
            "Journal/f.md": "# F\n\ntext\n",
            "wiki/tasks/g.md": "---\nproject: \"[[a]]\"\n---\n# G\n\ntext\n",
            "wiki/tasks/h.md": "---\nproject: \"[[b]]\"\n---\n# H\n\ntext\n",
        }
        config = json.loads(json.dumps(CONFIG))
        config["profiles"]["work"]["hide_paths"] = ["Journal/"]
        self.write_config(config)
        for rel, body in notes.items():
            path = os.path.join(self.root, *rel.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(body)
        os.environ["VAULT_DEVICE_NAME"] = "work-laptop"
        self.addCleanup(os.environ.pop, "VAULT_DEVICE_NAME", None)
        index = vs.Index(self.root)
        kept = set(n.rel for n in index.notes)
        mine = dp.load(self.root, "work-laptop")
        gone = mine.hidden_set([(r, vs_tags(notes[r]), vs_project(notes[r])) for r in notes])
        self.assertEqual(gone, {"wiki/a.md", "wiki/people/c.md", "Journal/f.md",
                                "wiki/tasks/g.md"})
        expect = set(r for r in notes if r not in gone)
        expect.add("wiki/hot.md")
        self.assertEqual(kept & set(notes), expect & set(notes))


def vs_project(body):
    import re
    m = re.search(r"^project: (.*)$", body, re.M)
    return m.group(1) if m else None


def vs_tags(body):
    import re
    out = []
    for m in re.finditer(r"domain/[\w/]+", body.split("---")[1] if body.startswith("---") else ""):
        out.append(m.group(0))
    return out


if __name__ == "__main__":
    unittest.main(verbosity=2)

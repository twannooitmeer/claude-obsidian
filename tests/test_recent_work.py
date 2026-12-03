#!/usr/bin/env python3
"""Tests for scripts/recent-work.py, with throwaway git repositories and a fake `gh`.

    python3 tests/test_recent_work.py

Stdlib only, Python 3.8 or later. Invented repository and note names.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(REPO, "scripts", "recent-work.py")

FAKE_GH = '''import json, sys
args = sys.argv[1:]
if "FAIL" in args or args[:2] != ["pr", "list"]:
    sys.exit(1)
state = args[args.index("--state") + 1]
repo = args[args.index("--repo") + 1]
if repo == "you/broken":
    sys.exit(1)
rows = {
    "merged": [{"number": 7, "title": "Fix the winch", "url": "https://example.com/pr/7",
                "createdAt": "2026-01-04T10:00:00Z", "mergedAt": "2026-01-06T10:00:00Z"},
               {"number": 3, "title": "Old merge", "url": "https://example.com/pr/3",
                "createdAt": "2025-12-01T10:00:00Z", "mergedAt": "2026-01-05T08:00:00Z"}],
    "open": [{"number": 9, "title": "Proposal: new pier", "url": "https://example.com/pr/9",
              "createdAt": "2025-11-01T10:00:00Z", "mergedAt": None}],
}
print(json.dumps(rows[state]))
'''


def git(cwd, *args, **env):
    e = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
             GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
    e.update(env)
    subprocess.run(["git"] + list(args), cwd=cwd, check=True, env=e,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def commit(cwd, name, subject, date):
    with open(os.path.join(cwd, name), "w") as fh:
        fh.write(subject)
    git(cwd, "add", "-A")
    git(cwd, "commit", "-q", "-m", subject, GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="recent-work-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.vault = os.path.join(self.tmp, "vault")
        os.makedirs(os.path.join(self.vault, "wiki", "projects"))
        os.makedirs(os.path.join(self.vault, ".vault-meta"))
        self.app = os.path.join(self.tmp, "harbour-app")
        os.makedirs(self.app)
        git(self.app, "init", "-q")
        commit(self.app, "a.txt", "old change", "2025-12-01T10:00:00+00:00")
        commit(self.app, "b.txt", "add berth map", "2026-01-06T10:00:00+00:00")
        commit(self.app, "c.txt", "fix dock gate", "2026-01-07T10:00:00+00:00")
        self.note("wiki/projects/Harbour App.md",
                  "---\ntype: project\n---\n# Harbour App\n\nCode lives in harbour-app.\n")
        self.note("wiki/concepts/Berths.md", "# Berths\n\nSee harbour-app for the map.\n")
        self.note("wiki/log.md", "# Log\n\nharbour-app touched.\n")
        self.note("wiki/projects/Other.md", "# Other\n\nharbour-application is unrelated.\n")
        self.config({"repos": [{"name": "harbour-app", "path": self.app}]})

    def note(self, rel, text):
        path = os.path.join(self.vault, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def config(self, data):
        with open(os.path.join(self.vault, ".vault-meta", "work-repos.json"), "w") as fh:
            json.dump(data, fh)

    def fake_gh(self):
        """A `gh` on PATH that answers from FAKE_GH. Returns an env for the script."""
        bindir = os.path.join(self.tmp, "bin")
        os.makedirs(bindir)
        fake = os.path.join(bindir, "fake_gh.py")
        with open(fake, "w") as fh:
            fh.write(FAKE_GH)
        if os.name == "nt":
            with open(os.path.join(bindir, "gh.bat"), "w") as fh:
                fh.write('@"%s" "%s" %%*\r\n' % (sys.executable, fake))
        else:
            path = os.path.join(bindir, "gh")
            with open(path, "w") as fh:
                fh.write('#!/bin/sh\nexec "%s" "%s" "$@"\n' % (sys.executable, fake))
            os.chmod(path, 0o755)
        return dict(os.environ, PATH=bindir + os.pathsep + os.environ["PATH"])

    def run_cli(self, *argv, **kw):
        env = kw.get("env")
        return subprocess.run([sys.executable, SCRIPT, "--root", self.vault] + list(argv),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, env=env, cwd=self.tmp)

    def report(self, *argv, **kw):
        r = self.run_cli("--json", *argv, **kw)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)


@unittest.skipUnless(shutil.which("git"), "git not installed")
class TestCommits(Base):
    def test_lists_only_commits_after_since(self):
        rep = self.report("--since", "2026-01-01")
        self.assertEqual(len(rep["repos"]), 1)
        subjects = [c["subject"] for c in rep["repos"][0]["commits"]]
        self.assertEqual(sorted(subjects), ["add berth map", "fix dock gate"])

    def test_since_accepts_a_timestamp_and_excludes_earlier_the_same_day(self):
        rep = self.report("--since", "2026-01-06T12:00:00Z")
        self.assertEqual([c["subject"] for c in rep["repos"][0]["commits"]], ["fix dock gate"])

    def test_a_repo_with_nothing_new_is_left_out(self):
        rep = self.report("--since", "2026-02-01")
        self.assertEqual(rep["repos"], [])

    def test_maps_to_notes_that_mention_the_repo_projects_first(self):
        notes = self.report("--since", "2026-01-01")["repos"][0]["project_notes"]
        self.assertEqual(notes, ["wiki/projects/Harbour App.md", "wiki/concepts/Berths.md"])

    def test_log_and_longer_names_do_not_count_as_mentions(self):
        notes = self.report("--since", "2026-01-01")["repos"][0]["project_notes"]
        self.assertNotIn("wiki/log.md", notes)
        self.assertNotIn("wiki/projects/Other.md", notes)

    def test_commits_on_other_branches_are_included(self):
        git(self.app, "checkout", "-q", "-b", "side")
        commit(self.app, "d.txt", "side branch work", "2026-01-08T10:00:00+00:00")
        subjects = [c["subject"] for c in self.report("--since", "2026-01-01")["repos"][0]["commits"]]
        self.assertIn("side branch work", subjects)

    def test_default_window_is_seven_days_without_a_watermark(self):
        rep = self.report()
        self.assertEqual(rep["repos"], [])  # the fixture commits are from January 2026 or older
        self.assertIn("T", rep["since"])

    def test_text_output(self):
        out = self.run_cli("--since", "2026-01-01").stdout
        self.assertIn("harbour-app", out)
        self.assertIn("fix dock gate", out)
        self.assertIn("wiki/projects/Harbour App.md", out)

    def test_a_missing_config_is_exit_2(self):
        os.remove(os.path.join(self.vault, ".vault-meta", "work-repos.json"))
        self.assertEqual(self.run_cli("--since", "2026-01-01").returncode, 2)

    def test_a_bad_since_is_exit_2(self):
        self.assertEqual(self.run_cli("--since", "last tuesday").returncode, 2)

    def test_a_path_that_is_not_a_checkout_warns(self):
        self.config({"repos": [{"name": "ghost", "path": os.path.join(self.tmp, "nowhere")}]})
        rep = self.report("--since", "2026-01-01")
        self.assertTrue(any("not a git checkout" in w for w in rep["warnings"]))

    def test_a_repo_under_a_file_root(self):
        os.makedirs(os.path.join(self.tmp, "code"))
        shutil.move(self.app, os.path.join(self.tmp, "code", "harbour-app"))
        with open(os.path.join(self.vault, ".vault-meta", "file-roots.json"), "w") as fh:
            json.dump({"machines": {"test-box": "T"},
                       "roots": {"code": {"paths": {"test-box": os.path.join(self.tmp, "code")}}}}, fh)
        self.config({"repos": [{"name": "harbour-app", "root": "code", "path": "harbour-app"}]})
        env = dict(os.environ, VAULT_DEVICE_NAME="test-box")
        rep = self.report("--since", "2026-01-01", env=env)
        self.assertEqual(len(rep["repos"][0]["commits"]), 2)
        env["VAULT_DEVICE_NAME"] = "stranger"
        rep = self.report("--since", "2026-01-01", env=env)
        self.assertEqual(rep["repos"], [])
        self.assertTrue(any("not available here" in w for w in rep["warnings"]))


@unittest.skipUnless(shutil.which("git"), "git not installed")
class TestPullRequests(Base):
    def test_gh_adds_merged_and_open_pull_requests(self):
        self.config({"repos": [{"name": "harbour-app", "path": self.app, "github": "you/harbour-app"}]})
        rep = self.report("--since", "2026-01-06", env=self.fake_gh())
        prs = {p["number"]: p for p in rep["repos"][0]["pull_requests"]}
        self.assertEqual(sorted(prs), [7, 9])  # #3 merged before the watermark
        self.assertEqual(prs[7]["state"], "merged")
        self.assertEqual(prs[9]["state"], "open")

    def test_without_gh_there_is_a_warning_and_commits_still_list(self):
        self.config({"repos": [{"name": "harbour-app", "path": self.app, "github": "you/harbour-app"}]})
        spec = importlib.util.spec_from_file_location("recent_work", SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.shutil = types.SimpleNamespace(which=lambda name: None)  # no gh on this machine
        with open(os.path.join(self.vault, ".vault-meta", "work-repos.json")) as fh:
            rep = mod.build(self.vault, json.load(fh), "2026-01-01T00:00:00+00:00")
        self.assertTrue(any("gh is not installed" in w for w in rep["warnings"]))
        self.assertEqual(len(rep["repos"][0]["commits"]), 2)

    def test_no_gh_flag_skips_pull_requests_silently(self):
        self.config({"repos": [{"name": "harbour-app", "path": self.app, "github": "you/harbour-app"}]})
        rep = self.report("--since", "2026-01-01", "--no-gh", env=self.fake_gh())
        self.assertEqual(rep["repos"][0]["pull_requests"], [])
        self.assertEqual(rep["warnings"], [])

    def test_a_remote_only_repo_works_through_gh_alone(self):
        self.config({"repos": [{"name": "remote-only", "github": "you/remote-only"}]})
        rep = self.report("--since", "2026-01-01", env=self.fake_gh())
        self.assertEqual(rep["repos"][0]["commits"], [])
        self.assertEqual(len(rep["repos"][0]["pull_requests"]), 3)

    def test_a_failing_gh_warns_instead_of_failing(self):
        self.config({"repos": [{"name": "broken", "path": self.app, "github": "you/broken"}]})
        rep = self.report("--since", "2026-01-01", env=self.fake_gh())
        self.assertTrue(any("gh could not list" in w for w in rep["warnings"]))


@unittest.skipUnless(shutil.which("git"), "git not installed")
class TestWatermark(Base):
    def mark(self):
        return os.path.join(self.vault, ".vault-meta", "last-work-ingest.json")

    def test_set_watermark_writes_a_timestamp_and_nothing_else(self):
        before = sorted(os.listdir(os.path.join(self.vault, ".vault-meta")))
        r = self.run_cli("--set-watermark")
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(self.mark()) as fh:
            self.assertIn("T", json.load(fh)["last_ingest"])
        after = sorted(os.listdir(os.path.join(self.vault, ".vault-meta")))
        self.assertEqual(set(after) - set(before), {"last-work-ingest.json"})

    def test_listing_never_writes_the_watermark(self):
        self.run_cli("--since", "2026-01-01")
        self.assertFalse(os.path.exists(self.mark()))

    def test_the_watermark_is_the_default_since(self):
        with open(self.mark(), "w") as fh:
            json.dump({"last_ingest": "2026-01-07T00:00:00+00:00"}, fh)
        self.assertEqual(self.report()["since"], "2026-01-07T00:00:00+00:00")
        self.assertEqual([c["subject"] for c in self.report()["repos"][0]["commits"]],
                         ["fix dock gate"])

    def test_a_bare_date_watermark_means_the_start_of_that_day(self):
        with open(self.mark(), "w") as fh:
            json.dump({"last_ingest": "2026-01-07"}, fh)
        self.assertEqual(self.report()["since"], "2026-01-07T00:00:00+00:00")

    def test_an_unreadable_watermark_is_exit_2(self):
        with open(self.mark(), "w") as fh:
            fh.write("{oops")
        self.assertEqual(self.run_cli().returncode, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)

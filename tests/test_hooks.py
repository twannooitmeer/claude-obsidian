#!/usr/bin/env python3
"""Every command in hooks/hooks.json, run the way Claude Code runs it: with
bash (Git Bash on Windows), in the session's working directory, with
CLAUDE_PLUGIN_ROOT set.

Pins that each hook exits 0 and prints nothing outside a vault, works in a
vault without git, and that the Stop hook warns about the fold backlog only
once wiki/log.md nears a fold batch.

    python3 tests/test_hooks.py

Stdlib only, Python 3.8 or later.
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _bash():
    git = shutil.which("git")
    if os.name == "nt" and git:
        root = os.path.dirname(os.path.dirname(os.path.realpath(git)))
        cand = os.path.join(root, "bin", "bash.exe")
        if os.path.isfile(cand):
            return cand
    return shutil.which("bash")


BASH = _bash()
with open(os.path.join(REPO, "hooks", "hooks.json"), encoding="utf-8") as fh:
    HOOKS = json.load(fh)["hooks"]


def commands(event):
    return [h["command"] for group in HOOKS[event] for h in group["hooks"] if h["type"] == "command"]


def entry(d, title):
    return "## [%s] note | %s\n- body\n\n" % (d, title)


class HookCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="hooks-test-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def run_hook(self, cmd, **env):
        e = dict(os.environ, CLAUDE_PLUGIN_ROOT=REPO, **env)
        e.pop("WIKI_LOCK_VAULT", None)
        return subprocess.run([BASH, "-c", cmd], cwd=self.dir, env=e, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, encoding="utf-8", errors="replace", timeout=60)

    def vault(self, entries=0, folded=0, hot="Hot cache.\n"):
        os.makedirs(os.path.join(self.dir, "wiki", "folds"))
        with open(os.path.join(self.dir, "wiki", "hot.md"), "w", newline="\n") as fh:
            fh.write(hot)
        log = "---\ntype: meta\n---\n\n"
        log += entry("2026-02-01", "fold | batch-exponent-k4 rollup of 16 entries").replace("note | ", "")
        log += "".join(entry("2026-01-%02d" % (1 + i % 28), "step %d" % i) for i in range(entries))
        with open(os.path.join(self.dir, "wiki", "log.md"), "w", newline="\n") as fh:
            fh.write(log)
        if folded:
            kids = "".join('  - date: "2026-01-01"\n    title: "x"\n' for _ in range(folded))
            with open(os.path.join(self.dir, "wiki", "folds", "f.md"), "w", newline="\n") as fh:
                fh.write("---\ntype: fold\nchildren:\n" + kids + "---\n")


class TestOutsideAVault(HookCase):
    def test_every_hook_is_silent_and_exits_0(self):
        for event in HOOKS:
            for cmd in commands(event):
                r = self.run_hook(cmd)
                self.assertEqual(r.returncode, 0, (event, r.stderr))
                self.assertEqual(r.stdout, "", event)
                self.assertEqual(r.stderr, "", event)
        self.assertEqual(os.listdir(self.dir), [], "a hook wrote into a folder that is not a vault")


class TestVaultWithoutGit(HookCase):
    def test_every_hook_exits_0(self):
        self.vault(entries=3)
        for event in HOOKS:
            for cmd in commands(event):
                r = self.run_hook(cmd)
                self.assertEqual(r.returncode, 0, (event, r.stderr))
                self.assertEqual(r.stderr, "", event)
        self.assertFalse(os.path.exists(os.path.join(self.dir, ".git")))

    def test_session_start_prints_hot(self):
        self.vault(hot="Open thread: one line.\n")
        out = "".join(self.run_hook(c).stdout for c in commands("SessionStart"))
        self.assertEqual(out, "Open thread: one line.\n")

    def test_session_start_reaps_old_locks(self):
        self.vault()
        locks = os.path.join(self.dir, ".vault-meta", "locks")
        os.makedirs(locks)
        with open(os.path.join(locks, "x.lock"), "w") as fh:
            fh.write("999999 1000000000 wiki/x.md\n")
        for c in commands("SessionStart"):
            self.run_hook(c)
        self.assertEqual(os.listdir(locks), [])


class TestDeviceProfileHook(HookCase):
    HOT = "# Hot\n\n## Work Threads\n\nDock order open.\n\n## Personal Threads\n\nPension question.\n"

    def profile(self, machines):
        os.makedirs(os.path.join(self.dir, ".vault-meta"), exist_ok=True)
        with open(os.path.join(self.dir, ".vault-meta", "device-profiles.json"), "w") as fh:
            json.dump({"machines": machines,
                       "profiles": {"work": {"description": "Work device.",
                                             "hide_hot_sections": ["Personal Threads"]}}}, fh)

    def session_start(self, **env):
        r = [self.run_hook(c, **env) for c in commands("SessionStart")]
        for x in r:
            self.assertEqual(x.returncode, 0, x.stderr)
        return "".join(x.stdout for x in r)

    def test_a_listed_device_prints_hot_without_the_hidden_section(self):
        self.vault(hot=self.HOT)
        self.profile({"work-laptop": "work"})
        out = self.session_start(VAULT_DEVICE_NAME="work-laptop")
        self.assertIn("Dock order open.", out)
        self.assertNotIn("Pension", out)
        self.assertIn("Device profile: work", out)

    def test_an_unlisted_device_prints_the_whole_file(self):
        self.vault(hot=self.HOT)
        self.profile({"work-laptop": "work"})
        self.assertEqual(self.session_start(VAULT_DEVICE_NAME="home-desktop"), self.HOT)

    def test_a_broken_profile_file_prints_no_hot_cache(self):
        self.vault(hot=self.HOT)
        os.makedirs(os.path.join(self.dir, ".vault-meta"), exist_ok=True)
        with open(os.path.join(self.dir, ".vault-meta", "device-profiles.json"), "w") as fh:
            fh.write("{broken")
        out = self.session_start(VAULT_DEVICE_NAME="work-laptop")
        self.assertNotIn("Pension", out)
        self.assertNotIn("Dock order", out)
        self.assertIn("hot cache not loaded", out)


class TestFoldBacklogWarning(HookCase):
    def stop_output(self, **env):
        return "".join(self.run_hook(c, **env).stdout for c in commands("Stop"))

    def test_quiet_below_the_threshold(self):
        self.vault(entries=13)  # 13 < 85% of 16
        self.assertEqual(self.stop_output(), "")

    def test_warns_near_a_full_batch(self):
        self.vault(entries=14)
        out = self.stop_output()
        msg = json.loads(out)["systemMessage"]
        self.assertIn("14 unfolded entries", msg)
        self.assertIn("takes 16", msg)

    def test_folded_children_and_fold_entries_do_not_count(self):
        self.vault(entries=29, folded=16)  # 13 left
        self.assertEqual(self.stop_output(), "")

    def test_batch_exponent_override(self):
        self.vault(entries=7)
        self.assertEqual(self.stop_output(), "")
        self.assertIn("takes 8", self.stop_output(WIKI_FOLD_BATCH_EXPONENT="3"))
        self.assertEqual(self.stop_output(WIKI_FOLD_BATCH_EXPONENT="nonsense"), "")


class TestGitVault(HookCase):
    def git(self, *a):
        subprocess.run(["git"] + list(a), cwd=self.dir, check=True, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE)

    def test_hot_reminder_after_a_wiki_change_and_no_auto_commit_by_default(self):
        self.vault(entries=1)
        self.git("init", "-q")
        self.git("-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
        self.git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "start")
        with open(os.path.join(self.dir, "wiki", "page.md"), "w") as fh:
            fh.write("x\n")
        self.git("add", "wiki/page.md")
        for c in commands("PostToolUse"):
            self.assertEqual(self.run_hook(c).returncode, 0)
        r = subprocess.run(["git", "rev-list", "--count", "HEAD"], cwd=self.dir,
                           stdout=subprocess.PIPE, encoding="utf-8", errors="replace")
        self.assertEqual(r.stdout.strip(), "1", "auto-commit must be opt-in")
        out = "".join(self.run_hook(c).stdout for c in commands("Stop"))
        self.assertIn("WIKI_CHANGED", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)

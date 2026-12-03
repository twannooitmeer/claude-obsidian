#!/usr/bin/env python3
"""Tests for scripts/device-setup.py and its bin/setup-device.* wrappers.

    python3 tests/test_device_setup.py

Stdlib only, Python 3.8 or later. Throwaway vaults, invented names.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(REPO, "scripts", "device-setup.py")


def _bash():
    git = shutil.which("git")
    if os.name == "nt" and git:
        cand = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(git))), "bin", "bash.exe")
        if os.path.isfile(cand):
            return cand
    return shutil.which("bash")


class Base(unittest.TestCase):
    def setUp(self):
        self.vault = tempfile.mkdtemp(prefix="device-setup-")
        self.addCleanup(shutil.rmtree, self.vault, ignore_errors=True)
        os.makedirs(os.path.join(self.vault, "wiki"))
        os.makedirs(os.path.join(self.vault, ".vault-meta"))

    def put(self, rel, data):
        path = os.path.join(self.vault, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(data if isinstance(data, str) else json.dumps(data))

    def setup_cli(self, *argv, host="work-laptop"):
        return subprocess.run([sys.executable, SCRIPT, "--root", self.vault, "--host", host]
                              + list(argv), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True)

    def report(self, host="work-laptop"):
        r = self.setup_cli("check", "--json", host=host)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)


class TestCheck(Base):
    def test_unregistered_device_is_told_to_register(self):
        self.put(".vault-meta/file-roots.json",
                 {"machines": {"home-mac": "Home"},
                  "roots": {"docs": {"paths": {"home-mac": "/data/docs"}}}})
        rep = self.report()
        self.assertFalse(rep["file_roots"]["registered"])
        self.assertTrue(any("Register this device" in t for t in rep["todo"]))
        self.assertIn("not registered", rep["file_roots"]["roots"]["docs"]["problem"])

    def test_registered_device_with_a_missing_folder(self):
        self.put(".vault-meta/file-roots.json",
                 {"machines": {"work-laptop": "W"},
                  "roots": {"docs": {"paths": {"work-laptop": os.path.join(self.vault, "nope")}}}})
        rep = self.report()
        self.assertTrue(rep["file_roots"]["registered"])
        self.assertFalse(rep["file_roots"]["roots"]["docs"]["exists"])
        self.assertTrue(any("does not exist here yet" in t for t in rep["todo"]))

    def test_obsidian_plugins_listed_but_not_installed(self):
        self.put(".obsidian/community-plugins.json", ["dataview", "templater"])
        os.makedirs(os.path.join(self.vault, ".obsidian", "plugins", "dataview"))
        rep = self.report()
        self.assertEqual(rep["obsidian"]["missing_plugins"], ["templater"])
        self.assertTrue(any("templater" in t for t in rep["todo"]))

    def test_vault_not_opened_in_obsidian(self):
        rep = self.report()
        self.assertFalse(rep["obsidian"]["present"])
        self.assertTrue(any("Open this folder as a vault" in t for t in rep["todo"]))

    def test_device_profile_is_reported(self):
        self.put(".vault-meta/device-profiles.json",
                 {"machines": {"work-laptop": "work"}, "profiles": {"work": {}}})
        self.assertEqual(self.report()["device_profile"]["profile"], "work")

    def test_text_report_is_readable(self):
        out = self.setup_cli().stdout
        self.assertIn("prerequisites", out)
        self.assertIn("to do on this device", out)


@unittest.skipUnless(shutil.which("git"), "git not installed")
class TestGit(Base):
    def git(self, *a):
        subprocess.run(["git", "-C", self.vault] + list(a), check=True, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE)

    def test_remote_credentials_are_masked_and_no_remote_is_added(self):
        self.git("init", "-q")
        self.git("remote", "add", "origin", "https://someone:s3cret-token@example.com/you/vault.git")
        before = subprocess.run(["git", "-C", self.vault, "config", "--local", "--list"],
                                stdout=subprocess.PIPE, universal_newlines=True).stdout
        out = self.setup_cli().stdout
        rep = self.report()
        self.assertNotIn("s3cret-token", out)
        self.assertNotIn("someone", out)
        self.assertEqual(rep["git"]["remotes"]["origin"], "https://example.com/you/vault.git")
        after = subprocess.run(["git", "-C", self.vault, "config", "--local", "--list"],
                               stdout=subprocess.PIPE, universal_newlines=True).stdout
        self.assertEqual(before, after)

    def test_a_vault_without_git_is_fine(self):
        self.assertFalse(self.report()["git"]["repository"])


class TestRegister(Base):
    def test_register_writes_both_ledgers_and_nothing_else(self):
        self.put(".vault-meta/file-roots.json", {"machines": {}, "roots": {}})
        self.put(".vault-meta/device-profiles.json",
                 {"machines": {}, "profiles": {"work": {"hide_tags": ["domain/personal"]}}})
        r = self.setup_cli("register", "--label", "Work laptop", "--path",
                           "docs=C:/Users/you/Docs", "--profile", "work")
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(os.path.join(self.vault, ".vault-meta", "file-roots.json")) as fh:
            ledger = json.load(fh)
        self.assertEqual(ledger["machines"], {"work-laptop": "Work laptop"})
        self.assertEqual(ledger["roots"]["docs"]["paths"], {"work-laptop": "C:/Users/you/Docs"})
        self.assertEqual(self.report()["device_profile"]["profile"], "work")
        self.assertFalse(os.path.exists(os.path.join(self.vault, ".git")))

    def test_register_with_an_undefined_profile_fails(self):
        self.put(".vault-meta/file-roots.json", {"machines": {}, "roots": {}})
        r = self.setup_cli("register", "--label", "W", "--profile", "ghost")
        self.assertEqual(r.returncode, 2)


@unittest.skipUnless(_bash(), "bash not found")
class TestWrappers(Base):
    def test_shell_wrapper_runs_the_report(self):
        r = subprocess.run([_bash(), os.path.join(REPO, "bin", "setup-device.sh"),
                            "--root", self.vault, "--host", "work-laptop", "check"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("prerequisites", r.stdout)

    @unittest.skipUnless(shutil.which("pwsh") or shutil.which("powershell"), "PowerShell not found")
    def test_powershell_wrapper_runs_the_report(self):
        ps = shutil.which("pwsh") or shutil.which("powershell")
        r = subprocess.run([ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                            os.path.join(REPO, "bin", "setup-device.ps1"),
                            "--root", self.vault, "--host", "work-laptop", "check"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("prerequisites", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)

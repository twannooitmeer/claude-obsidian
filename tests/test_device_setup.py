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
                              encoding="utf-8", errors="replace")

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
                                stdout=subprocess.PIPE, encoding="utf-8", errors="replace").stdout
        out = self.setup_cli().stdout
        rep = self.report()
        self.assertNotIn("s3cret-token", out)
        self.assertNotIn("someone", out)
        self.assertEqual(rep["git"]["remotes"]["origin"], "https://example.com/you/vault.git")
        after = subprocess.run(["git", "-C", self.vault, "config", "--local", "--list"],
                               stdout=subprocess.PIPE, encoding="utf-8", errors="replace").stdout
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


class TestStatus(Base):
    def ledger(self, machines=("work-laptop",), roots=None):
        self.put(".vault-meta/file-roots.json", {
            "machines": {m: "L" for m in machines},
            "roots": roots or {"docs": {"description": "Documents", "paths": {}},
                               "code": {"description": "Code", "paths": {
                                   "work-laptop": os.path.join(self.vault, "nope")}}}})

    def test_status_json_is_exact_by_host(self):
        self.ledger()
        r = self.setup_cli("status", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        rep = json.loads(r.stdout)
        self.assertEqual(rep["host"], "work-laptop")
        self.assertTrue(rep["machine_registered"])
        self.assertEqual(rep["roots"]["docs"], {"description": "Documents", "registered": False,
                                                "path": None, "path_exists": None})
        self.assertFalse(rep["roots"]["code"]["path_exists"])

    def test_status_text_and_no_ledger(self):
        self.ledger()
        out = self.setup_cli("status").stdout
        self.assertIn("Registered in machines map: yes (L)", out)
        self.assertIn("[NOT REGISTERED        ] docs: Documents", out)
        self.assertIn("[PATH MISSING ON DISK  ] code:", out)
        os.remove(os.path.join(self.vault, ".vault-meta", "file-roots.json"))
        out = self.setup_cli("status").stdout
        self.assertIn("Registered in machines map: NO", out)

    def test_register_machine_then_one_root(self):
        self.ledger(machines=())
        r = self.setup_cli("register", "--root", "docs", "--path", "/data/docs")
        self.assertEqual(r.returncode, 2)
        self.assertIn("not in the machines map yet", r.stderr)
        self.assertEqual(self.setup_cli("register-machine", "--label", "Work laptop").returncode, 0)
        r = self.setup_cli("register", "--root", "nope", "--path", "/x")
        self.assertEqual(r.returncode, 2)
        self.assertIn("unknown root 'nope'. Known roots: code, docs", r.stderr)
        r = self.setup_cli("register", "--root", "docs", "--path", "/data/docs")
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(os.path.join(self.vault, ".vault-meta", "file-roots.json"), encoding="utf-8") as fh:
            ledger = json.load(fh)
        self.assertEqual(ledger["machines"]["work-laptop"], "Work laptop")
        self.assertEqual(ledger["roots"]["docs"]["paths"], {"work-laptop": "/data/docs"})

    def test_a_ledger_with_non_ascii_text_is_not_rewritten_with_escapes(self):
        self.put(".vault-meta/file-roots.json", {"machines": {}, "roots": {
            "docs": {"description": "caf\u00e9 files", "paths": {}}}})
        self.setup_cli("register-machine", "--label", "W")
        with open(os.path.join(self.vault, ".vault-meta", "file-roots.json"), encoding="utf-8") as fh:
            self.assertIn("caf\u00e9 files", fh.read())


class TestHelperNames(Base):
    def test_finds_the_profile_helper_under_an_importable_name(self):
        # A vault that vendors the helpers may keep device_profile.py (underscore).
        here = os.path.dirname(SCRIPT)
        copy = tempfile.mkdtemp(prefix="device-setup-scripts-")
        self.addCleanup(shutil.rmtree, copy, ignore_errors=True)
        shutil.copy(SCRIPT, os.path.join(copy, "device-setup.py"))
        shutil.copy(os.path.join(here, "file-roots.py"), os.path.join(copy, "file-roots.py"))
        shutil.copy(os.path.join(here, "device-profile.py"),
                    os.path.join(copy, "device_profile.py"))
        r = subprocess.run([sys.executable, os.path.join(copy, "device-setup.py"), "--root",
                            self.vault, "--host", "work-laptop", "status", "--json"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           encoding="utf-8", errors="replace")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["host"], "work-laptop")


class TestRestoreProfile(Base):
    def setUp(self):
        super().setUp()
        self.put(".vault-meta/obsidian-profile/community-plugins.json", ["dataview"])
        self.put(".vault-meta/obsidian-profile/appearance.json", {"cssTheme": "Plain"})
        self.put(".vault-meta/obsidian-profile/snippets/colours.css", "a{}")
        self.put(".vault-meta/obsidian-profile/README.md", "about")
        self.put(".vault-meta/obsidian-profile/plugins/some-plugin.json", {"apiKey": "x"})

    def obs(self, *parts):
        return os.path.join(self.vault, ".obsidian", *parts)

    def test_restores_json_and_snippets_but_not_readme_or_plugin_data(self):
        r = self.setup_cli("restore-profile")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.isfile(self.obs("appearance.json")))
        self.assertTrue(os.path.isfile(self.obs("community-plugins.json")))
        self.assertTrue(os.path.isfile(self.obs("snippets", "colours.css")))
        self.assertFalse(os.path.exists(self.obs("README.md")))
        self.assertFalse(os.path.exists(self.obs("plugins")))
        self.assertIn("Still needed by hand", r.stdout)

    def test_an_existing_file_is_backed_up_first(self):
        self.put(".obsidian/appearance.json", {"cssTheme": "Mine"})
        r = self.setup_cli("restore-profile")
        self.assertIn("backed up existing", r.stdout)
        backups = [f for f in os.listdir(self.obs()) if f.startswith("appearance.json.bak-")]
        self.assertEqual(len(backups), 1)
        with open(self.obs(backups[0]), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh), {"cssTheme": "Mine"})

    def test_dry_run_writes_nothing(self):
        r = self.setup_cli("restore-profile", "--dry-run")
        self.assertEqual(r.returncode, 0)
        self.assertIn("[dry-run] would create", r.stdout)
        self.assertFalse(os.path.exists(self.obs()))

    def test_no_profile_folder_is_exit_2(self):
        shutil.rmtree(os.path.join(self.vault, ".vault-meta", "obsidian-profile"))
        r = self.setup_cli("restore-profile")
        self.assertEqual(r.returncode, 2)
        self.assertIn("no tracked profile", r.stderr)

    def test_an_explicit_file_list_is_followed_and_a_missing_one_is_exit_1(self):
        self.put(".vault-meta/device-setup.json", {
            "profile_files": ["appearance.json", "core-plugins.json"],
            "profile_restored_message": "Done, mine.", "profile_manual_steps": ["  - step one"]})
        r = self.setup_cli("restore-profile")
        self.assertEqual(r.returncode, 1)
        self.assertIn("skip (not tracked)", r.stderr)
        self.assertTrue(os.path.isfile(self.obs("appearance.json")))
        self.assertFalse(os.path.exists(self.obs("community-plugins.json")))
        self.assertIn("Done, mine.\nStill needed by hand, inside Obsidian, on this device:\n  - step one",
                      r.stdout.replace("\r\n", "\n"))


class TestWizard(Base):
    def wizard(self, *argv, stdin=""):
        return subprocess.run([sys.executable, SCRIPT, "--root", self.vault, "--host", "work-laptop"]
                              + list(argv), input=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              encoding="utf-8", errors="replace")

    def ledger(self):
        self.put(".vault-meta/file-roots.json", {"machines": {}, "roots": {
            "docs": {"description": "Documents", "paths": {}},
            "code": {"description": "Code", "paths": {}}}})

    def test_walks_through_roots_and_registers_the_answers(self):
        self.ledger()
        r = self.wizard("wizard", "--no-profile", stdin="Work laptop\ny\n/data/docs\nn\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("device-setup: onboard this machine", r.stdout)
        self.assertIn("Skipping 'code'", r.stdout)
        with open(os.path.join(self.vault, ".vault-meta", "file-roots.json"), encoding="utf-8") as fh:
            ledger = json.load(fh)
        self.assertEqual(ledger["machines"], {"work-laptop": "Work laptop"})
        self.assertEqual(ledger["roots"]["docs"]["paths"], {"work-laptop": "/data/docs"})
        self.assertEqual(ledger["roots"]["code"]["paths"], {})
        self.assertIn("git commit -m", r.stdout)

    def test_check_flag_stops_after_the_status(self):
        self.ledger()
        r = self.wizard("--check")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("External file roots", r.stdout)
        self.assertNotIn("Still needed by hand", r.stdout)
        with open(os.path.join(self.vault, ".vault-meta", "file-roots.json"), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["machines"], {})

    def test_every_step_is_a_no_op_without_its_input(self):
        r = self.wizard("wizard")  # no ledger, no profile folder
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("nothing to register", r.stdout)
        self.assertNotIn("Obsidian profile", r.stdout)
        self.assertIn("Still needed by hand", r.stdout)
        self.assertNotIn("git commit -m", r.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.vault, ".vault-meta", "file-roots.json")))

    def test_profile_step_restores_on_yes_when_obsidian_was_opened(self):
        self.put(".vault-meta/obsidian-profile/appearance.json", {"cssTheme": "Plain"})
        os.makedirs(os.path.join(self.vault, ".obsidian"))
        r = self.wizard("wizard", stdin="y\n")
        self.assertIn("Obsidian profile (tracked config)", r.stdout)
        self.assertTrue(os.path.isfile(os.path.join(self.vault, ".obsidian", "appearance.json")))

    def test_profile_step_without_an_obsidian_folder_says_to_open_it_first(self):
        self.put(".vault-meta/obsidian-profile/appearance.json", {})
        r = self.wizard("wizard")
        self.assertIn("No .obsidian/ folder here yet", r.stdout)

    def test_config_text_replaces_the_checklist_and_default_command_is_wizard(self):
        self.put(".vault-meta/device-setup.json", {"default_command": "wizard",
                                                     "manual_steps": ["  * my own step"]})
        r = self.wizard()
        self.assertIn("my own step", r.stdout)
        self.assertNotIn("Open folder as vault", r.stdout)
        self.assertNotIn("to do on this device", r.stdout)

    def test_a_bare_call_is_still_the_read_only_report(self):
        r = self.wizard()
        self.assertIn("to do on this device", r.stdout)

    def test_a_broken_config_is_exit_2(self):
        self.put(".vault-meta/device-setup.json", "{nope")
        self.assertEqual(self.wizard().returncode, 2)

    def test_root_prints_the_vault(self):
        self.assertEqual(self.wizard("root").stdout.strip(), os.path.abspath(self.vault))


@unittest.skipUnless(_bash(), "bash not found")
class TestTransportRoot(Base):
    def test_root_option_writes_for_that_vault(self):
        r = subprocess.run([_bash(), os.path.join(REPO, "scripts", "detect-transport.sh"),
                            "--peek", "--quiet", "--root", self.vault], stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, encoding="utf-8", errors="replace")
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        # Git Bash reports a POSIX-style path on Windows; compare by what the folder holds.
        marker = os.path.join(self.vault, "marker.txt")
        with open(marker, "w") as fh:
            fh.write("x")
        self.assertTrue(os.path.exists(os.path.join(data["vault_root"], "marker.txt"))
                        or data["vault_root"].lower().rstrip("/").endswith(
                            os.path.basename(self.vault).lower()))

    def test_root_without_a_folder_is_an_error(self):
        r = subprocess.run([_bash(), os.path.join(REPO, "scripts", "detect-transport.sh"), "--root"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", errors="replace")
        self.assertEqual(r.returncode, 3)


@unittest.skipUnless(_bash(), "bash not found")
class TestWrappers(Base):
    def test_shell_wrapper_runs_the_report(self):
        r = subprocess.run([_bash(), os.path.join(REPO, "bin", "setup-device.sh"),
                            "--root", self.vault, "--host", "work-laptop", "check"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", errors="replace")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("prerequisites", r.stdout)

    @unittest.skipUnless(shutil.which("pwsh") or shutil.which("powershell"), "PowerShell not found")
    def test_powershell_wrapper_runs_the_report(self):
        ps = shutil.which("pwsh") or shutil.which("powershell")
        r = subprocess.run([ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                            os.path.join(REPO, "bin", "setup-device.ps1"),
                            "--root", self.vault, "--host", "work-laptop", "check"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", errors="replace")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("prerequisites", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)

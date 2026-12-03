#!/usr/bin/env python3
"""Tests for scripts/file-roots.py.

    python3 tests/test_file_roots.py

Stdlib only, Python 3.8 or later. Invented hostnames and paths throughout.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(REPO, "scripts", "file-roots.py")

LEDGER = {
    "machines": {"work-laptop": "Work laptop", "home-mac": "Home Mac"},
    "roots": {
        "client-files": {"description": "Client files", "paths": {
            "work-laptop": "C:/Users/you/CloudDrive/Client Files",
            "home-mac": "~/CloudDrive/Client Files"}},
        "code": {"description": "Checkouts", "paths": {"default": "/srv/code"}},
        "scans": {"description": "Scans", "paths": {"work-laptop": "D:/Scans"}},
    },
}


class Base(unittest.TestCase):
    def setUp(self):
        self.vault = tempfile.mkdtemp(prefix="file-roots-")
        self.addCleanup(shutil.rmtree, self.vault, ignore_errors=True)
        os.makedirs(os.path.join(self.vault, ".vault-meta"))
        self.write(LEDGER)

    def write(self, data):
        with open(os.path.join(self.vault, ".vault-meta", "file-roots.json"), "w") as fh:
            json.dump(data, fh)

    def read(self):
        with open(os.path.join(self.vault, ".vault-meta", "file-roots.json")) as fh:
            return json.load(fh)

    def run_cli(self, host, *argv):
        env = dict(os.environ)
        env.pop("VAULT_DEVICE_NAME", None)
        return subprocess.run([sys.executable, SCRIPT, "--root", self.vault, "--host", host]
                              + list(argv), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              encoding="utf-8", errors="replace", env=env)


class TestResolve(Base):
    def test_resolves_the_path_of_this_device(self):
        r = self.run_cli("work-laptop", "resolve", "client-files")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "C:/Users/you/CloudDrive/Client Files"))

    def test_hostname_case_is_ignored(self):
        r = self.run_cli("WORK-Laptop", "resolve", "client-files")
        self.assertEqual(r.returncode, 0)

    def test_tilde_is_expanded(self):
        r = self.run_cli("home-mac", "resolve", "client-files")
        self.assertEqual(r.stdout.strip(), os.path.expanduser("~/CloudDrive/Client Files"))

    def test_subpath_is_joined(self):
        r = self.run_cli("work-laptop", "resolve", "scans", "2026/may")
        self.assertEqual(r.stdout.strip(), os.path.join("D:/Scans", "2026", "may"))

    def test_subpath_cannot_leave_the_root(self):
        for bad in ("../x", "a/../../x", "/etc", "C:/x"):
            r = self.run_cli("work-laptop", "resolve", "scans", bad)
            self.assertEqual(r.returncode, 2, bad)
            self.assertEqual(r.stdout, "")

    def test_an_unregistered_device_gets_no_path_not_even_the_default(self):
        r = self.run_cli("stranger", "resolve", "code")
        self.assertEqual(r.returncode, 3)
        self.assertEqual(r.stdout, "")
        self.assertIn("not registered", r.stderr)
        self.assertIn("register", r.stderr)

    def test_a_registered_device_may_use_the_default(self):
        self.assertEqual(self.run_cli("home-mac", "resolve", "code").stdout.strip(), "/srv/code")

    def test_a_registered_device_without_a_path_gets_exit_4(self):
        r = self.run_cli("home-mac", "resolve", "scans")
        self.assertEqual((r.returncode, r.stdout), (4, ""))

    def test_unknown_root_is_exit_2_and_lists_roots(self):
        r = self.run_cli("home-mac", "resolve", "nope")
        self.assertEqual(r.returncode, 2)
        self.assertIn("client-files", r.stderr)

    def test_an_unreadable_ledger_is_an_error(self):
        with open(os.path.join(self.vault, ".vault-meta", "file-roots.json"), "w") as fh:
            fh.write("{oops")
        self.assertEqual(self.run_cli("home-mac", "resolve", "code").returncode, 2)


class TestRegister(Base):
    def test_register_a_new_device_and_a_path(self):
        r = self.run_cli("new-desktop", "register", "--label", "Desk", "--path",
                         "scans=E:\\Scans")
        self.assertEqual(r.returncode, 0, r.stderr)
        data = self.read()
        self.assertEqual(data["machines"]["new-desktop"], "Desk")
        self.assertEqual(data["roots"]["scans"]["paths"]["new-desktop"], "E:/Scans")
        self.assertEqual(data["roots"]["scans"]["paths"]["work-laptop"], "D:/Scans")
        self.assertEqual(self.run_cli("new-desktop", "resolve", "scans").stdout.strip(), "E:/Scans")

    def test_a_new_device_needs_a_label(self):
        self.assertEqual(self.run_cli("new-desktop", "register").returncode, 2)
        self.assertNotIn("new-desktop", self.read()["machines"])

    def test_register_replaces_an_existing_path_of_the_same_device(self):
        self.run_cli("WORK-LAPTOP", "register", "--path", "scans=F:/Scans")
        paths = self.read()["roots"]["scans"]["paths"]
        self.assertEqual(paths, {"WORK-LAPTOP": "F:/Scans"})

    def test_register_creates_the_ledger_in_a_vault_without_one(self):
        os.remove(os.path.join(self.vault, ".vault-meta", "file-roots.json"))
        r = self.run_cli("laptop", "register", "--label", "L", "--path", "docs=/data/docs")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.read()["roots"]["docs"]["paths"], {"laptop": "/data/docs"})

    def test_a_bad_path_spec_is_refused(self):
        self.assertEqual(self.run_cli("home-mac", "register", "--path", "novalue").returncode, 2)


class TestListAndNote(Base):
    def test_list_marks_defaults_missing_folders_and_unavailable_roots(self):
        real = os.path.join(self.vault, "real")
        os.makedirs(real)
        data = LEDGER.copy()
        data["roots"] = dict(LEDGER["roots"])
        data["roots"]["here"] = {"paths": {"home-mac": real}}
        self.write(data)
        out = self.run_cli("home-mac", "list").stdout
        self.assertIn("registered", out)
        self.assertIn("(ok)", out)
        self.assertIn("FOLDER MISSING", out)
        self.assertIn("[default path]", out)
        self.assertIn("unavailable", out)
        self.assertIn("NOT REGISTERED", self.run_cli("stranger", "list").stdout)

    def test_note_resolves_external_root_and_path(self):
        note = os.path.join(self.vault, "Harbour.md")
        with open(note, "w") as fh:
            fh.write('---\ntype: project\nexternal_root: client-files\n'
                     'external_path: "Harbour Project"\n---\n# Harbour\n')
        r = self.run_cli("work-laptop", "note", note)
        self.assertEqual(r.stdout.strip(),
                         os.path.join("C:/Users/you/CloudDrive/Client Files", "Harbour Project"))

    def test_note_without_external_root_is_an_error(self):
        note = os.path.join(self.vault, "Plain.md")
        with open(note, "w") as fh:
            fh.write("---\ntype: project\n---\n# Plain\n")
        self.assertEqual(self.run_cli("work-laptop", "note", note).returncode, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)

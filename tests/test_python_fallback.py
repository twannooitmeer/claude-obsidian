#!/usr/bin/env python3
"""Shell scripts that need Python find one when `python3` is missing or is a stub.

On Windows under Git Bash `python3` is often absent or the Microsoft Store stub, while
`python` works. Each test puts a fake `python3` that fails ahead of everything else on
PATH, with a `python` that runs the real interpreter, and runs the script.

    python3 tests/test_python_fallback.py

Stdlib only, Python 3.8 or later. Needs bash.
"""
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASH = shutil.which("bash")


def script(path, body):
    with open(path, "w", newline="\n") as fh:
        fh.write("#!/bin/sh\n" + body + "\n")
    os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)


@unittest.skipUnless(BASH, "bash not found")
class TestPythonFallback(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pyfallback-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.stubs = os.path.join(self.tmp, "stubs")
        os.makedirs(self.stubs)
        script(os.path.join(self.stubs, "python3"), "echo 'Python was not found' >&2; exit 9")
        self.env = dict(os.environ, PATH=self.stubs + os.pathsep + os.environ["PATH"])

    def real_python_as(self, name):
        script(os.path.join(self.stubs, name), 'exec "%s" "$@"' % sys.executable.replace("\\", "/"))

    def run_script(self, rel, *args):
        return subprocess.run([BASH, os.path.join(REPO, rel)] + list(args), env=self.env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", errors="replace",
                              cwd=self.tmp)

    def test_detect_transport_uses_python_when_python3_is_a_stub(self):
        self.real_python_as("python")
        r = self.run_script("scripts/detect-transport.sh", "--peek", "--quiet")
        self.assertEqual(r.returncode, 0, r.stderr)
        import json
        data = json.loads(r.stdout)  # json_escape needs Python to produce valid JSON
        self.assertIn("preferred", json.dumps(data))
        self.assertNotIn("Python was not found", r.stderr)

    def test_detect_transport_says_so_when_there_is_no_python(self):
        for name in ("python", "py"):
            script(os.path.join(self.stubs, name), "exit 9")
        r = self.run_script("scripts/detect-transport.sh", "--peek", "--quiet")
        self.assertEqual(r.returncode, 2)
        self.assertIn("no Python interpreter", r.stderr)

    def test_setup_mode_uses_python_when_python3_is_a_stub(self):
        self.real_python_as("python")
        r = self.run_script("bin/setup-mode.sh", "--check")
        self.assertNotIn("Python was not found", r.stderr)
        self.assertNotIn("no Python interpreter", r.stderr)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_wiki_lock_uses_python_when_python3_is_a_stub(self):
        self.real_python_as("python")
        vault = os.path.join(self.tmp, "vault")
        os.makedirs(vault)
        self.env["WIKI_LOCK_VAULT"] = vault
        r = self.run_script("scripts/wiki-lock.sh", "acquire", "wiki/a.md")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Tests for scripts/wiki-lock.sh.

Stdlib unittest only, Python 3.8 or later, runs on Linux, macOS and Git Bash:
    python3 tests/test_wiki_lock.py

The meta-lock used to call flock(1) unconditionally. macOS ships no flock
binary, so every command died with "could not acquire meta-lock within 5s".
These tests run the script with a PATH built from links to just the tools it
needs, flock left out, so the python3 fallback is exercised on every OS, Linux
included. Each test gets its own temp vault via WIKI_LOCK_VAULT.

Also covers what the old shell tests did: path validation, clear-stale, the
--stale-after-sec flag, the vault found from the working directory, and many
writers racing for one page (the multi-writer correctness gate).
"""

try:
    import fcntl
except ImportError:  # Windows: only the scripts' lockfile fallback exists there
    fcntl = None
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

needs_fcntl = unittest.skipIf(fcntl is None, "holds a flock from Python; fcntl does not exist on Windows")

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(REPO, "scripts", "wiki-lock.sh")
def _git_root():
    """Git for Windows' install dir: its bash and usr/bin, not WSL's bash or System32's find.exe."""
    git = shutil.which("git")
    return os.path.dirname(os.path.dirname(os.path.realpath(git))) if git else None


if os.name == "nt" and _git_root() and os.path.isfile(os.path.join(_git_root(), "bin", "bash.exe")):
    BASH = os.path.join(_git_root(), "bin", "bash.exe")
    TOOLS_PATH = os.path.join(_git_root(), "usr", "bin")
else:
    BASH = shutil.which("bash")
    TOOLS_PATH = None


def sh_path(p):
    return p.replace("\\", "/")

# Every external command wiki-lock.sh runs, minus flock and python3 (python3 is
# added as a wrapper around the interpreter running these tests).
TOOLS = ("awk", "cut", "date", "dirname", "head", "mkdir", "rm", "sed",
         "sha1sum", "shasum")
PAGE = "wiki/concepts/Foo.md"


def lockfile_for(vault, path):
    digest = hashlib.sha1(path.encode()).hexdigest()
    return os.path.join(vault, ".vault-meta", "locks", digest + ".lock")


class WikiLockTestCase(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wiki-lock-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.vault = os.path.join(self.tmp, "vault")
        os.makedirs(self.vault)
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        for tool in TOOLS:
            found = shutil.which(tool, path=TOOLS_PATH)
            if found:
                if os.name == "nt":  # a symlinked msys tool cannot find its DLLs; a wrapper can
                    self.write_exe(tool, '#!/bin/sh\nexec "%s" "$@"\n' % sh_path(found))
                else:
                    os.symlink(found, os.path.join(self.bin, tool))
        self.write_exe("python3", '#!/bin/sh\nexec "%s" "$@"\n' % sh_path(sys.executable))

    def write_exe(self, name, body):
        path = os.path.join(self.bin, name)
        with open(path, "w", newline="\n") as f:  # a CRLF shebang line is not a shebang
            f.write(body)
        os.chmod(path, 0o755)
        return path

    def lock(self, *args):
        env = dict(os.environ, PATH=self.bin, WIKI_LOCK_VAULT=self.vault)
        return subprocess.run([BASH, SCRIPT] + list(args), env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              encoding="utf-8", errors="replace", timeout=30)

    def lock_via_bash(self, snippet, *args):
        env = dict(os.environ, PATH=self.bin, WIKI_LOCK_VAULT=self.vault)
        return subprocess.run([BASH, "-c", snippet, SCRIPT] + list(args), env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              encoding="utf-8", errors="replace", timeout=30)

    def hold_meta_lock(self):
        """Take the meta-lock from this process, as a concurrent command would."""
        meta = os.path.join(self.vault, ".vault-meta")
        os.makedirs(meta, exist_ok=True)
        f = open(os.path.join(meta, ".wiki-lock.meta"), "a")
        self.addCleanup(f.close)
        fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f

    def assert_meta_lock_free(self):
        if fcntl is None:
            return  # no flock to probe; the lockfile fallback is checked by its own tests
        with open(os.path.join(self.vault, ".vault-meta", ".wiki-lock.meta"), "a") as f:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    def assert_cycle(self):
        r = self.lock("acquire", PAGE)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stderr, "")
        self.assertTrue(os.path.isfile(lockfile_for(self.vault, PAGE)))

        r = self.lock("acquire", PAGE)
        self.assertEqual(r.returncode, 75, "second acquire must report held")

        r = self.lock("peek", PAGE)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.strip().endswith(" " + PAGE), r.stdout)

        r = self.lock("list")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("path=" + PAGE, r.stdout)

        r = self.lock("release", PAGE)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(lockfile_for(self.vault, PAGE)))
        self.assertEqual(self.lock("peek", PAGE).stdout.strip(), "unheld")

        r = self.lock("acquire", PAGE)
        self.assertEqual(r.returncode, 0, "re-acquire after release: " + r.stderr)
        # No command may leave the meta-lock behind once it has exited.
        self.assert_meta_lock_free()


class TestWithoutFlock(WikiLockTestCase):
    """The macOS situation: no flock binary anywhere on PATH."""

    def test_flock_really_absent(self):
        self.assertIsNone(shutil.which("flock", path=self.bin))

    def test_acquire_held_release_reacquire(self):
        self.assert_cycle()

    def test_other_paths_are_independent(self):
        self.assertEqual(self.lock("acquire", PAGE).returncode, 0)
        self.assertEqual(self.lock("acquire", "wiki/concepts/Bar.md").returncode, 0)

    def test_fresh_lock_held_even_if_holder_pid_is_dead(self):
        # Staleness is age-based, not PID-based: acquire and release are
        # separate processes, so a dead PID says nothing.
        lf = lockfile_for(self.vault, PAGE)
        os.makedirs(os.path.dirname(lf))
        with open(lf, "w") as f:
            f.write("999999 %d %s\n" % (int(time.time()), PAGE))
        self.assertEqual(self.lock("acquire", PAGE).returncode, 75)

    def test_aged_lock_is_reaped(self):
        lf = lockfile_for(self.vault, PAGE)
        os.makedirs(os.path.dirname(lf))
        with open(lf, "w") as f:
            f.write("999999 1000000000 %s\n" % PAGE)
        r = self.lock("acquire", PAGE)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(lf) as f:
            epoch = int(f.read().split()[1])
        self.assertGreater(epoch, time.time() - 60)

    @needs_fcntl
    def test_waits_for_a_busy_meta_lock(self):
        # Proves the fallback really locks rather than silently passing.
        held = self.hold_meta_lock()
        threading.Timer(1.0, fcntl.flock, (held.fileno(), fcntl.LOCK_UN)).start()
        start = time.monotonic()
        r = self.lock("acquire", PAGE)
        elapsed = time.monotonic() - start
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertGreaterEqual(elapsed, 0.9, "acquire did not wait for the meta-lock")

    @needs_fcntl
    def test_times_out_on_a_stuck_meta_lock(self):
        self.hold_meta_lock()
        start = time.monotonic()
        r = self.lock("acquire", PAGE)
        elapsed = time.monotonic() - start
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stderr, "ERR: could not acquire meta-lock within 5s\n")
        self.assertGreaterEqual(elapsed, 4.5)
        self.assertFalse(os.path.exists(lockfile_for(self.vault, PAGE)))

    def test_neither_flock_nor_python3(self):
        os.remove(os.path.join(self.bin, "python3"))
        r = self.lock("list")
        self.assertEqual(r.returncode, 1)
        self.assertIn("needs flock or python3", r.stderr)


class TestWithFlock(WikiLockTestCase):
    """Where flock exists it must still be the path taken."""

    def test_prefers_flock_binary(self):
        marker = os.path.join(self.tmp, "flock-args")
        self.write_exe("flock", '#!/bin/sh\necho "$@" > "%s"\n' % marker)
        r = self.lock("acquire", PAGE)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(marker) as f:
            self.assertEqual(f.read().split(), ["-x", "-w", "5", "9"])

    @unittest.skipUnless(shutil.which("flock"), "no flock(1) on this machine")
    def test_cycle_with_real_flock(self):
        os.symlink(shutil.which("flock"), os.path.join(self.bin, "flock"))
        self.assert_cycle()


class TestCommands(WikiLockTestCase):
    """Validation, admin commands and flags."""

    def test_bad_paths_rejected(self):
        for bad in ("/etc/passwd", "wiki/../../x.md", ""):
            r = self.lock("acquire", bad)
            self.assertEqual(r.returncode, 4, (bad, r.stderr))
        # A newline or CR cannot travel in argv from a native Windows process:
        # Python does not quote it and MSYS splits the argument there. So bash
        # builds the path itself with printf, on every OS.
        for fmt in ("wiki/a\\nb.md", "wiki/a\\rb.md"):
            r = self.lock_via_bash('exec "$BASH" "$0" acquire "$(printf "$1")"', fmt)
            self.assertEqual(r.returncode, 4, (fmt, r.stderr))
            self.assertIn("may not contain", r.stderr)
        locks = os.path.join(self.vault, ".vault-meta", "locks")
        self.assertEqual(os.listdir(locks) if os.path.isdir(locks) else [], [])

    @unittest.skipIf(os.name == "nt", "symlinks need privileges on Windows")
    def test_symlink_escape_rejected(self):
        outside = os.path.join(self.tmp, "outside")
        os.makedirs(outside)
        os.symlink(outside, os.path.join(self.vault, "escape"))
        r = self.lock("acquire", "escape/x.md")
        self.assertEqual(r.returncode, 4)
        self.assertIn("outside vault", r.stderr)

    def test_unknown_command_and_flag(self):
        self.assertEqual(self.lock("frobnicate").returncode, 2)
        self.assertEqual(self.lock("--bogus", "list").returncode, 2)
        self.assertEqual(self.lock().returncode, 2)

    def test_stale_after_sec_flag_in_any_position(self):
        lf = lockfile_for(self.vault, PAGE)
        os.makedirs(os.path.dirname(lf))
        with open(lf, "w") as f:
            f.write("999999 %d %s\n" % (int(time.time()) - 5, PAGE))
        self.assertEqual(self.lock("acquire", PAGE).returncode, 75)
        self.assertEqual(self.lock("acquire", PAGE, "--stale-after-sec", "2").returncode, 0)

    def test_clear_stale(self):
        # acquire records its own short-lived pid, so clear-stale treats it as dead
        self.assertEqual(self.lock("acquire", PAGE).returncode, 0)
        self.assertEqual(self.lock("clear-stale").stdout.strip(), "1")
        lf = lockfile_for(self.vault, PAGE)
        with open(lf, "w") as f:
            f.write("%d %d %s\n" % (os.getpid(), int(time.time()) - 10, PAGE))
        r = self.lock("clear-stale", "--max-age", "3600")
        self.assertEqual(r.stdout.strip(), "0", "live pid, young lock: kept")
        r = self.lock("clear-stale", "--max-age", "0")
        self.assertEqual(r.stdout.strip(), "1", r.stderr)
        self.assertFalse(os.path.exists(lf))
        self.assertEqual(self.lock("list").stdout, "")

    def test_vault_found_from_working_directory(self):
        os.makedirs(os.path.join(self.vault, "wiki"))
        env = dict(os.environ, PATH=self.bin)
        env.pop("WIKI_LOCK_VAULT", None)
        r = subprocess.run([BASH, SCRIPT, "acquire", PAGE], env=env, cwd=self.vault,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           encoding="utf-8", errors="replace", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.isfile(lockfile_for(self.vault, PAGE)))


class TestManyWriters(WikiLockTestCase):
    """Writers racing for one page never hold it at the same time, and every
    write lands (the old test_concurrent_write.sh)."""

    WORKERS = 6
    ROUNDS = 3

    def test_mutual_exclusion(self):
        page = os.path.join(self.vault, "page.md")
        with open(page, "w") as f:
            f.write("seed\n")
        state = {"inside": 0, "overlap": 0}
        guard = threading.Lock()
        errors = []

        def worker(n):
            for i in range(self.ROUNDS):
                deadline = time.monotonic() + 60
                while True:
                    r = self.lock("acquire", "page.md")
                    if r.returncode == 0:
                        break
                    if r.returncode != 75 or time.monotonic() > deadline:
                        errors.append((n, r.returncode, r.stderr))
                        return
                    time.sleep(0.02)
                with guard:
                    state["inside"] += 1
                    if state["inside"] > 1:
                        state["overlap"] += 1
                with open(page) as f:
                    text = f.read()
                time.sleep(0.01)
                with open(page, "w") as f:  # read-modify-write: loses lines without the lock
                    f.write(text + "worker-%d-%d\n" % (n, i))
                with guard:
                    state["inside"] -= 1
                r = self.lock("release", "page.md")
                if r.returncode != 0:
                    errors.append((n, "release", r.stderr))

        threads = [threading.Thread(target=worker, args=(n,)) for n in range(self.WORKERS)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(state["overlap"], 0)
        with open(page) as f:
            lines = f.read().splitlines()
        self.assertEqual(len(lines), 1 + self.WORKERS * self.ROUNDS)
        for n in range(self.WORKERS):
            for i in range(self.ROUNDS):
                self.assertEqual(lines.count("worker-%d-%d" % (n, i)), 1)
        self.assertEqual(self.lock("list").stdout, "")
        self.assertEqual(self.lock("clear-stale").stdout.strip(), "0")
        self.assert_meta_lock_free()


if __name__ == "__main__":
    unittest.main(verbosity=2)

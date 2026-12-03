#!/usr/bin/env python3
"""Leak test: no private name may appear in any tracked file.

The repository is public. The names of clients, hosts and internal tools of the
people who maintain it must never land in it, and writing the list of those
names into the repository would be a leak of its own. So the list is kept as
SHA-256 hashes of lowercase forms, and this test hashes every word it finds.

How a file is read
------------------
Each file's path and text are cut into words. CamelCase and punctuation are
split (`AcmeCorp`, `acme-corp` and `Acme Corp` all give `acme`, `corp`), every word is
lowercased, and each run of one, two or three adjacent words is also joined
without separators (`acmecorp`). Each of those forms is hashed and looked up
below. That catches a name however it is written; it also means a hash can fire
on an innocent run of words, which is a reason to pick a longer, rarer form.

Adding a name
-------------
Hash the lowercase form with no separators, without ever writing the name into
a file, and paste the hash into HASHES:

    python3 tests/test_no_private_names.py --hash "Some Client"

The command prints the hash; the name stays in your shell history, not the
repository. Add a comment of your own with a number, never the name. To remove
a hash, delete the line.

A hit prints the file, the line and the form that matched, not the hash. Fix the
file (use a placeholder such as `example-client`); do not remove the hash.

Python 3.8+, standard library only.

  python3 tests/test_no_private_names.py
"""
import hashlib
import os
import re
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# SHA-256 of a lowercase form with no separators. Numbered, never named.
HASHES = frozenset((
    "486166c494ff8fac76b8c57408e127d193a996c77fd8d429cbb394298f9f4ca4",
    "9af2a1cbad380540c7547cf04b838f6710e922d57a81486d90b0a3646874c10a",
    "e6f9917bbab2455a3a068a9984a8e54392d95a4b05d6cea382f11db53ace0dc6",
    "b641d8b8b954be87a14c3566f50c569138460ecd6369cf6422ffde9660fd5703",
    "1dd4040f06112ae6a9db766f25d65452aa3eb3aaf318e29729ceac7f8c48cd45",
    "e7231225a2ceb55002d2376c5777af455db58dba2d813a833ba2825f8a1d3217",
    "8ec0bfadaccf670e37cb70a773f3822cdaaf2f2d62621808a29595a913966f96",
    "1385100053b0a23ec7c1e35cc7a1ef77b45d0d9a1accbfd04c2436c92ecb8d4b",
    "a522822e2aad5e7e870dd7ab898b2d218ae0eda0724a5dd0efc2f03c599a3967",
    "8a9937ead06ccf815cc59205ff1cc69bfe87a421bef20e446b93f494418048b4",
    "cec265dc95e9cf70d0b402b2bf470feceb5e30db9cde770a1cd83e6fc3f495d7",
    "269c74e93f1f2094976fa4db117d3b51e7798048f828e45e3cd76df009fe79aa",
    "9d945457d815e2e79e32c34b4b05e8bfa468223cf867d1dc7da42cc7bcd71cac",
    "6bc98611d38bfbb14a1e10cb28a0cdef817ae38442a8848aac89dd484c0e9fcb",
))

MAX_RUN = 3
SKIP_SUFFIX = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz",
               ".woff", ".woff2", ".ttf", ".mp4", ".mov")


def sha(word):
    return hashlib.sha256(word.encode("utf-8")).hexdigest()


def words(text):
    """Lowercase words, CamelCase and punctuation split."""
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    text = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", text)
    return re.findall(r"[a-z0-9]+", text.lower())


def forms(ws):
    """Every run of 1..MAX_RUN adjacent words, joined without separators."""
    for i in range(len(ws)):
        joined = ""
        for j in range(i, min(i + MAX_RUN, len(ws))):
            joined += ws[j]
            yield joined


def leaks(text, hashes=HASHES):
    """Forms in `text` whose hash is listed, as (line_no, form)."""
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        for f in forms(words(line)):
            if sha(f) in hashes:
                out.append((n, f))
    return out


def tracked_files():
    try:
        p = subprocess.run(["git", "-C", ROOT, "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if p.returncode == 0 and p.stdout:
            return [f for f in p.stdout.decode("utf-8", "replace").split("\0") if f]
    except OSError:
        pass
    out = []
    for dirpath, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d != ".git"]
        for f in files:
            out.append(os.path.relpath(os.path.join(dirpath, f), ROOT).replace(os.sep, "/"))
    return out


class TestNoPrivateNames(unittest.TestCase):
    def test_no_tracked_file_or_path_carries_a_private_name(self):
        found = []
        count = 0
        for rel in tracked_files():
            full = os.path.join(ROOT, rel)
            if not os.path.isfile(full):
                continue
            count += 1
            for n, f in leaks(rel):
                found.append("{}: the file name holds a listed name ({!r})".format(rel, f))
            if rel.lower().endswith(SKIP_SUFFIX):
                continue
            with open(full, "rb") as fh:
                data = fh.read()
            if b"\0" in data[:4096]:
                continue
            for n, f in leaks(data.decode("utf-8", "replace")):
                found.append("{}:{}: holds a listed name ({!r})".format(rel, n, f))
        self.assertGreater(count, 20, "found only {} files; is this a checkout?".format(count))
        self.assertEqual(found, [], "\n" + "\n".join(found[:40]))

    def test_hashes_are_well_formed(self):
        for h in HASHES:
            self.assertRegex(h, r"^[0-9a-f]{64}$")
        self.assertGreaterEqual(len(HASHES), 14)

    def test_a_listed_name_is_caught_in_every_spelling(self):
        h = frozenset([sha("zorblaxdel")])  # an invented name, only used here
        for text in ("Zorblax Del", "zorblax-del", "ZorblaxDel", "zorblaxdel", "path/zorblax_del/x.md",
                     "see [[Zorblax Del]]", "ZORBLAX DEL"):
            self.assertTrue(leaks(text, h), text)

    def test_unrelated_text_is_not_caught(self):
        h = frozenset([sha("zorblaxdel")])
        self.assertFalse(leaks("zorblax and del are separate lines\ndel zorblax", h))

    def test_a_name_inside_a_longer_word_is_not_caught(self):
        h = frozenset([sha("zorblaxdel")])
        self.assertFalse(leaks("xzorblaxdelx", h))

    def test_camel_case_with_an_acronym(self):
        self.assertEqual(words("HTTPServerName"), ["http", "server", "name"])
        self.assertEqual(words("AcmeCorp"), ["acme", "corp"])

    def test_the_test_file_holds_no_plain_name(self):
        with open(os.path.abspath(__file__), encoding="utf-8") as f:
            self.assertEqual(leaks(f.read()), [])


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--hash":
        print(sha("".join(words(sys.argv[2]))))
        sys.exit(0)
    unittest.main(verbosity=1)

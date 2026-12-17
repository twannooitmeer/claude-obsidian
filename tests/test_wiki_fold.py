#!/usr/bin/env python3
"""Checks on `scripts/wiki-fold.py`, the unattended log fold.

Offline: a small vault in a temp folder, a fake model command, a bare git
repository as origin and a fake `gh`. Python 3.8 or later, stdlib plus git.

  python3 tests/test_wiki_fold.py
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SCRIPT = os.path.join(REPO, "scripts", "wiki-fold.py")

spec = importlib.util.spec_from_file_location("wiki_fold", SCRIPT)
wf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wf)


def entry(d, op, title, body):
    return f"## [{d}] {op} | {title}\n\n{body}\n"


def make_vault(root, n_new=18, folded_titles=()):
    """A log with `n_new` dated entries (2026-01-01 .. ), newest at the top,
    a fold entry among them, and optionally a fold page claiming some."""
    os.makedirs(os.path.join(root, "wiki", "folds"))
    os.makedirs(os.path.join(root, "wiki", "1. Projects"))
    for name in ("Alpha", "Beta"):
        with open(os.path.join(root, "wiki", "1. Projects", name + ".md"), "w") as fh:
            fh.write("---\ntype: project\n---\n")
    ents = []
    for i in range(n_new):
        d = f"2026-01-{1 + i // 4:02d}"
        page = "Alpha" if i % 2 == 0 else "Beta"
        ents.append((d, entry(d, "build", f"[[{page}]]: step {i}",
                              f"- Built part {i}, {100 + i} tests pass; see [[{page}]].")))
    text = "---\ntype: meta\ntitle: Wiki Log\n---\n\n"
    fold_e = "## [2026-01-02] fold | batch-exponent-k4 rollup of 16 entries\n- Location: x\n\n"
    body = [e for _, e in reversed(ents)]
    body.insert(len(body) // 2, fold_e)
    text += "\n".join(body)
    with open(os.path.join(root, "wiki", "log.md"), "w") as fh:
        fh.write(text)
    with open(os.path.join(root, "wiki", "index.md"), "w") as fh:
        fh.write("---\ntype: meta\n---\n\n# Index\n\n## Folds\n\n- [[old-fold]]: k4\n")
    if folded_titles:
        ch = "".join(f'  - date: "{d}"\n    op: "build"\n    title: "{t}"\n    page: ""\n'
                     for d, t in folded_titles)
        with open(os.path.join(root, "wiki", "folds", "old-fold.md"), "w") as fh:
            fh.write(f"---\ntype: fold\nchildren:\n{ch}---\n\nbody\n")
    return ents


def good_answer(batch):
    n = len(batch)
    return {
        "themes_in_scope": ["building Alpha and Beta"],
        "summaries": [{"entry": i, "text": f"Part {int(e['title'].split()[-1])} built, "
                                           f"{100 + int(e['title'].split()[-1])} tests pass."}
                      for i, e in enumerate(batch, 1)],
        "key_outcomes": [{"text": "[[Alpha]] gained parts \u2014 tested", "entries": [1]},
                         {"text": "Beta grew", "entries": [2]},
                         {"text": "Everything passes | green", "entries": [1, 2]}],
        "cross_entry_themes": [{"text": "small steps", "entries": [1, 2, n]}],
        "contradictions": [],
    }


class TestSelection(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.root)

    def test_fold_entries_are_not_entries(self):
        make_vault(self.root)
        self.assertEqual(len(wf.unfolded(self.root)), 18)

    def test_oldest_first_by_date_then_log_order(self):
        make_vault(self.root)
        left = wf.unfolded(self.root)
        self.assertEqual([e["title"].split()[-1] for e in left[:6]], ["0", "1", "2", "3", "4", "5"])

    def test_claimed_by_title_even_when_markup_differs(self):
        # The fold wrote the title without brackets and with other spacing.
        make_vault(self.root, folded_titles=[("2026-01-01", "Beta:  step 1")])
        left = wf.unfolded(self.root)
        self.assertEqual(len(left), 17)
        self.assertNotIn("[[Beta]]: step 1", [e["title"] for e in left])

    def test_an_unmatched_claim_takes_that_dates_oldest(self):
        make_vault(self.root, folded_titles=[("2026-01-02", "something reworded")])
        left = wf.unfolded(self.root)
        self.assertEqual(len(left), 17)
        self.assertNotIn("[[Alpha]]: step 4", [e["title"] for e in left])

    def test_short_backlog_folds_nothing(self):
        make_vault(self.root, n_new=15)
        batches, left = wf.next_batches(self.root, 4, 3)
        self.assertEqual((batches, left), ([], 15))

    def test_primary_page(self):
        self.assertEqual(wf.primary_page({"title": "[[A|x]] and [[B]]", "body": ""}), "A")
        self.assertEqual(wf.primary_page({"title": "plain", "body": "- Location: wiki/x/Foo Bar.md\n[[C]]"}), "Foo Bar")
        self.assertEqual(wf.primary_page({"title": "plain", "body": "see [[C#h]]"}), "C")
        self.assertEqual(wf.primary_page({"title": "plain", "body": ""}), "")


class TestCheckAnswer(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        make_vault(self.root)
        self.batch = wf.next_batches(self.root, 4, 1)[0][0]

    def tearDown(self):
        shutil.rmtree(self.root)

    def test_good_answer_passes(self):
        self.assertEqual(wf.check_answer(good_answer(self.batch), self.batch), [])

    def test_invented_number_refused(self):
        a = good_answer(self.batch)
        a["key_outcomes"][0]["text"] = "Alpha now has 9999 parts"
        self.assertTrue(any("9999" in x for x in wf.check_answer(a, self.batch)))

    def test_entry_id_gets_its_own_reason_not_a_number_reason(self):
        a = good_answer(self.batch)
        a["summaries"][0]["text"] = "E2 said it was done, E5 corrected it."
        errs = wf.check_answer(a, self.batch)
        self.assertTrue(any("entry id E2" in x for x in errs))
        self.assertTrue(any("entry id E5" in x for x in errs))
        self.assertFalse(any("the number" in x for x in errs))

    def test_entry_id_in_theme_gets_its_own_reason(self):
        a = good_answer(self.batch)
        a["themes_in_scope"] = ["E3 reopened the work"]
        errs = wf.check_answer(a, self.batch)
        self.assertTrue(any("entry id E3" in x for x in errs))
        self.assertFalse(any("is in no entry" in x for x in errs))

    def test_invented_number_still_refused_next_to_an_entry_id(self):
        a = good_answer(self.batch)
        a["summaries"][0]["text"] = "E2 reported 9999 parts."
        errs = wf.check_answer(a, self.batch)
        self.assertTrue(any("entry id E2" in x for x in errs))
        self.assertTrue(any("the number 9999" in x for x in errs))

    def test_number_from_another_entry_refused(self):
        a = good_answer(self.batch)
        a["summaries"][0]["text"] = "101 tests pass."  # 101 is entry 2's
        self.assertTrue(any("101" in x for x in wf.check_answer(a, self.batch)))

    def test_thousands_separator_matches(self):
        b = [dict(self.batch[0], body="- 76277 tokens")] + self.batch[1:]
        a = good_answer(b)
        a["summaries"][0]["text"] = "It wrote 76,277 tokens."
        self.assertEqual(wf.check_answer(a, b), [])

    def test_invented_link_refused(self):
        a = good_answer(self.batch)
        a["summaries"][1]["text"] = "Beta joined [[Gamma]]."
        self.assertTrue(any("[[gamma]]" in x for x in wf.check_answer(a, self.batch)))

    def test_missing_summary_refused(self):
        a = good_answer(self.batch)
        a["summaries"].pop()
        self.assertTrue(any("none for E16" in x for x in wf.check_answer(a, self.batch)))

    def test_theme_needs_two_entries(self):
        a = good_answer(self.batch)
        a["cross_entry_themes"] = [{"text": "x", "entries": [3]}]
        self.assertTrue(any("at least 2" in x for x in wf.check_answer(a, self.batch)))

    def test_entry_out_of_range_refused(self):
        a = good_answer(self.batch)
        a["key_outcomes"][1]["entries"] = [17]
        self.assertTrue(any("no entry numbered" in x for x in wf.check_answer(a, self.batch)))

    def test_too_few_outcomes_refused(self):
        a = good_answer(self.batch)
        a["key_outcomes"] = a["key_outcomes"][:2]
        self.assertTrue(any("three to seven" in x for x in wf.check_answer(a, self.batch)))

    def test_parse_claude_result(self):
        ok = json.dumps({"type": "result", "is_error": False, "structured_output": {"a": 1}})
        self.assertEqual(wf.parse_answer(ok), {"a": 1})
        txt = json.dumps({"type": "result", "is_error": False, "result": '```json\n{"a": 2}\n```'})
        self.assertEqual(wf.parse_answer(txt), {"a": 2})
        bad = json.dumps({"type": "result", "is_error": True, "result": "Failed to authenticate"})
        with self.assertRaisesRegex(wf.FoldError, "Failed to authenticate"):
            wf.parse_answer(bad)


FAKE_MODEL = textwrap.dedent("""\
    import json, os, re, sys
    prompt = sys.stdin.read()
    state = os.environ["FAKE_STATE"]
    calls = int(open(state).read()) if os.path.exists(state) else 0
    open(state, "w").write(str(calls + 1))
    open(state + f".{calls}", "w").write(prompt)
    ents = re.findall(r"^=== E(\\d+) ===\\n## \\[[^\\]]+\\] \\w+ \\| .*step (\\d+)$", prompt, re.M)
    mode = os.environ.get("FAKE_MODE", "good")
    bad = mode == "always-bad" or (mode == "bad-then-good" and calls == 0) or \
        (mode == "good-then-bad" and calls > 0)
    print(json.dumps({
        "themes_in_scope": ["steps"],
        "summaries": [{"entry": int(i), "text": f"Part {s} built, {100 + int(s)} tests pass."
                       if not bad else "Invented 4242."} for i, s in ents],
        "key_outcomes": [{"text": "a", "entries": [1]}, {"text": "b", "entries": [2]},
                         {"text": "c", "entries": [3]}],
        "cross_entry_themes": [], "contradictions": [{"text": "x then y", "entries": [1, 2]}]}))
    """)


class TestRun(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        make_vault(self.root, n_new=34)
        self.fake = os.path.join(self.root, "..", os.path.basename(self.root) + "-model.py")
        with open(self.fake, "w") as fh:
            fh.write(FAKE_MODEL)
        self.state = self.root + "-state"
        os.environ["WIKI_FOLD_MODEL_CMD"] = f"{sys.executable} {self.fake}"
        os.environ["FAKE_STATE"] = self.state
        os.environ["PYTHONUTF8"] = "1"  # the fake model's pipes would otherwise use the Windows code page

    def tearDown(self):
        shutil.rmtree(self.root)
        for p in [self.fake] + [self.state + s for s in ("", ".0", ".1", ".2", ".3")]:
            if os.path.exists(p):
                os.remove(p)
        for k in ("WIKI_FOLD_MODEL_CMD", "FAKE_STATE", "FAKE_MODE", "PYTHONUTF8"):
            os.environ.pop(k, None)

    def run_fold(self, *args):
        return wf.main(["--root", self.root, "run", "--today", "2026-02-01", *args])

    def read(self, *p):
        with open(os.path.join(self.root, *p)) as fh:
            return fh.read()

    def test_a_failed_write_leaves_the_log_whole(self):
        log = os.path.join(self.root, "wiki", "log.md")
        before, mode = self.read("wiki", "log.md"), os.stat(log).st_mode
        real = os.replace
        os.replace = lambda *a: (_ for _ in ()).throw(OSError("disk full"))
        try:
            with self.assertRaises(OSError):
                wf.atomic_write(log, "cut short")
        finally:
            os.replace = real
        self.assertEqual(self.read("wiki", "log.md"), before)
        self.assertEqual([f for f in os.listdir(os.path.dirname(log)) if f.endswith(".tmp")], [])
        wf.atomic_write(log, before + "more\n")
        self.assertEqual(self.read("wiki", "log.md"), before + "more\n")
        self.assertEqual(os.stat(log).st_mode, mode)

    def test_two_folds_written_and_counted(self):
        self.assertEqual(self.run_fold(), 0)
        folds = sorted(os.listdir(os.path.join(self.root, "wiki", "folds")))
        self.assertEqual(folds, ["fold-k4-from-2026-01-01-to-2026-01-04-n16.md",
                                 "fold-k4-from-2026-01-05-to-2026-01-08-n16.md"])
        self.assertEqual(len(wf.unfolded(self.root)), 2)
        page = self.read("wiki", "folds", folds[0])
        self.assertEqual(page.count('  - date: "'), 16)
        self.assertEqual(page.count("\n| "), 17)  # header and 16 rows
        self.assertIn('page: "[[Alpha]]"', page)
        self.assertIn("page_missing: false", page)
        self.assertIn("(entries 1, 2; 2026-01-01)", page)
        log = self.read("wiki", "log.md")
        self.assertEqual(log.count("] fold | batch-exponent-k4"), 3)
        top = log.split("## [")[1]
        self.assertIn("2026-01-05-to-2026-01-08", top)
        self.assertIn("2 unfolded entries left", top)
        idx = self.read("wiki", "index.md")
        self.assertLess(idx.index("2026-01-05-to-2026-01-08"), idx.index("2026-01-01-to-2026-01-04"))
        self.assertLess(idx.index("2026-01-01-to-2026-01-04"), idx.index("[[old-fold]]"))

    def test_max_folds_and_a_run_with_nothing_left(self):
        self.assertEqual(self.run_fold("--max-folds", "1"), 0)
        self.assertEqual(len(wf.unfolded(self.root)), 18)
        self.assertEqual(self.run_fold(), 0)
        self.assertEqual(self.run_fold(), 0)  # 2 left: nothing to do
        self.assertEqual(len(os.listdir(os.path.join(self.root, "wiki", "folds"))), 2)

    def test_refused_answer_is_asked_again_with_the_reasons(self):
        os.environ["FAKE_MODE"] = "bad-then-good"
        self.assertEqual(self.run_fold("--max-folds", "1"), 0)
        with open(self.state + ".1") as fh:
            self.assertIn("the number 4242 is in none of the entries", fh.read())

    def test_refused_twice_writes_nothing(self):
        os.environ["FAKE_MODE"] = "always-bad"
        before = self.read("wiki", "log.md")
        self.assertEqual(self.run_fold(), 1)
        self.assertEqual(os.listdir(os.path.join(self.root, "wiki", "folds")), [])
        self.assertEqual(self.read("wiki", "log.md"), before)

    def test_a_later_failure_keeps_the_folds_before_it(self):
        os.environ["FAKE_MODE"] = "good-then-bad"
        self.assertEqual(self.run_fold(), 1)
        self.assertEqual(len(os.listdir(os.path.join(self.root, "wiki", "folds"))), 1)
        self.assertEqual(self.read("wiki", "log.md").count("] fold | batch-exponent-k4"), 2)

    def test_answers_folder(self):
        ans = tempfile.mkdtemp()
        try:
            batch = wf.next_batches(self.root, 4, 1)[0][0]
            fid = wf.fold_id_for(self.root, 4, batch)
            a = good_answer(batch)
            a["summaries"][0]["text"] = "Part 0 built | 100 tests pass."
            with open(os.path.join(ans, fid + ".json"), "w") as fh:
                json.dump(a, fh)
            self.assertEqual(self.run_fold("--answers", ans, "--max-folds", "1"), 0)
            page = self.read("wiki", "folds", fid + ".md")
            self.assertNotIn("\u2014", page)
            self.assertIn("| Part 0 built \\| 100 tests pass. |", page)
            self.assertIn("- Everything passes | green (entries 1, 2; 2026-01-01)", page)
            # No answer for the next batch: refused, nothing more written.
            self.assertEqual(self.run_fold("--answers", ans), 1)
        finally:
            shutil.rmtree(ans)

    def test_same_range_gets_a_pass_suffix(self):
        batch = wf.next_batches(self.root, 4, 1)[0][0]
        fid = wf.fold_id_for(self.root, 4, batch)
        open(os.path.join(self.root, "wiki", "folds", fid + ".md"), "w").close()
        self.assertEqual(wf.fold_id_for(self.root, 4, batch), fid + "-pass2")

    def test_model_failure_is_reported(self):
        os.environ["WIKI_FOLD_MODEL_CMD"] = f"{sys.executable} -c 'import sys; sys.exit(3)'"
        self.assertEqual(self.run_fold(), 1)


FAKE_GH = textwrap.dedent("""\
    import os, sys
    a = sys.argv[1:]
    log = os.environ["GH_LOG"]
    with open(log, "a") as fh:
        fh.write(" ".join(a) + "\\n")
    if a[:2] == ["pr", "create"]:
        print("https://github.com/o/r/pull/7")
    elif a[:2] == ["pr", "merge"]:
        n = sum(1 for line in open(log) if line.startswith("pr merge"))
        if os.environ.get("GH_CHECKS_PENDING") and "--auto" not in a:
            print("X Pull request o/r#7 is not mergeable: the base branch policy prohibits the merge.\\n"
                  "To have the pull request merged after all the requirements have been met, add the `--auto` flag.\\n"
                  "To use administrator privileges to immediately merge the pull request, add the `--admin` flag.",
                  file=sys.stderr)
            sys.exit(1)
        if n <= int(os.environ.get("GH_FAIL_MERGES", "0")):
            print("Head branch was modified", file=sys.stderr)
            sys.exit(1)
    """)


def rmtree(path):
    """git object files are read-only, which Windows refuses to delete."""
    shutil.rmtree(path, onerror=lambda fn, p, _e: (os.chmod(p, 0o700), fn(p)))


def git(cwd, *a):
    return subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class TestPublish(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.origin = os.path.join(self.tmp, "origin.git")
        self.root = os.path.join(self.tmp, "vault")
        git(self.tmp, "init", "-q", "--bare", self.origin)
        git(self.origin, "symbolic-ref", "HEAD", "refs/heads/main")
        os.makedirs(self.root)
        make_vault(self.root, n_new=17)
        with open(os.path.join(self.root, ".gitattributes"), "w") as fh:
            fh.write("wiki/log.md merge=union\n")
        for a in (["init", "-q"], ["checkout", "-q", "-b", "main"], ["config", "user.email", "t@e"],
                  ["config", "user.name", "t"], ["add", "-A"], ["commit", "-q", "-m", "start"],
                  ["remote", "add", "origin", self.origin], ["push", "-q", "origin", "main"]):
            git(self.root, *a)
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        gh_py = os.path.join(self.bin, "gh.py")
        with open(gh_py, "w") as fh:
            fh.write(FAKE_GH)
        if os.name == "nt":  # wiki-fold finds it through shutil.which, which honours PATHEXT
            with open(os.path.join(self.bin, "gh.cmd"), "w") as fh:
                fh.write('@"%s" "%s" %%*\r\n' % (sys.executable, gh_py))
        else:
            with open(os.path.join(self.bin, "gh"), "w") as fh:
                fh.write("#!%s\n%s" % (sys.executable, FAKE_GH))
            os.chmod(os.path.join(self.bin, "gh"), 0o755)
        self.env = dict(os.environ)
        os.environ["PATH"] = self.bin + os.pathsep + os.environ["PATH"]
        os.environ["GH_LOG"] = os.path.join(self.tmp, "gh.log")
        self.fake = os.path.join(self.tmp, "model.py")
        with open(self.fake, "w") as fh:
            fh.write(FAKE_MODEL)
        os.environ["WIKI_FOLD_MODEL_CMD"] = f"{sys.executable} {self.fake}"
        os.environ["FAKE_STATE"] = os.path.join(self.tmp, "state")
        os.environ["PYTHONUTF8"] = "1"

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.env)
        rmtree(self.tmp)

    def gh_calls(self):
        if not os.path.exists(os.environ["GH_LOG"]):
            return []
        with open(os.environ["GH_LOG"]) as fh:
            return [c for c in fh.read().splitlines() if c.startswith("pr ")]

    def publish(self, *extra):
        return wf.main(["--root", self.root, "run", "--publish", "--today", "2026-02-01"] + list(extra))

    def test_branch_and_pull_request_never_merged_by_default(self):
        self.assertEqual(self.publish(), 0)
        calls = self.gh_calls()
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0].startswith("pr create --base main --head fold/2026-02-01-"))
        branch = git(self.root, "branch", "--show-current")
        self.assertTrue(branch.startswith("fold/2026-02-01-"))
        self.assertEqual(git(self.origin, "rev-parse", branch), git(self.root, "rev-parse", "HEAD"))
        self.assertEqual(git(self.root, "status", "--porcelain"), "")

    def test_base_flag(self):
        self.assertEqual(self.publish("--base", "trunk"), 0)
        self.assertTrue(self.gh_calls()[0].startswith("pr create --base trunk "))

    def test_merge_is_pinned_to_the_head(self):
        self.assertEqual(self.publish("--merge"), 0)
        calls = self.gh_calls()
        head = git(self.root, "rev-parse", "HEAD")
        self.assertEqual(calls[1], f"pr merge 7 --merge --delete-branch --match-head-commit {head}")

    def test_base_moved_is_merged_in_with_union(self):
        other = os.path.join(self.tmp, "other")
        git(self.tmp, "clone", "-q", self.origin, other)
        with open(os.path.join(other, "wiki", "log.md")) as fh:
            text = fh.read()
        text = text.replace("## [", "## [2026-02-01] note | elsewhere\n\n- x\n\n## [", 1)
        with open(os.path.join(other, "wiki", "log.md"), "w") as fh:
            fh.write(text)
        for a in (["config", "user.email", "t@e"], ["config", "user.name", "t"],
                  ["commit", "-qam", "elsewhere"], ["push", "-q", "origin", "main"]):
            git(other, *a)
        os.environ["GH_FAIL_MERGES"] = "1"
        self.assertEqual(self.publish("--merge"), 0)
        calls = [c for c in self.gh_calls() if c.startswith("pr merge")]
        self.assertEqual(len(calls), 2)
        self.assertNotEqual(calls[0], calls[1])  # pinned to the new head
        with open(os.path.join(self.root, "wiki", "log.md")) as fh:
            log = fh.read()
        self.assertIn("elsewhere", log)
        self.assertIn("] fold | batch-exponent-k4", log)

    def test_a_later_failure_still_publishes_and_exits_1(self):
        make_more = os.path.join(self.root, "wiki", "log.md")
        os.environ["FAKE_MODE"] = "good-then-bad"
        with open(make_more) as fh:
            text = fh.read()
        extra = "".join(entry("2026-01-09", "build", f"[[Alpha]]: step {i}", f"- part {i}") + "\n"
                        for i in range(40, 56))
        text = text.replace("## [", extra + "## [", 1)
        with open(make_more, "w") as fh:
            fh.write(text)
        git(self.root, "commit", "-qam", "more entries")
        self.assertEqual(self.publish(), 1)
        self.assertEqual(len([c for c in self.gh_calls() if c.startswith("pr create")]), 1)
        self.assertEqual(git(self.root, "status", "--porcelain"), "")

    def test_required_checks_pending_asks_for_auto_merge_and_never_admin(self):
        os.environ["GH_CHECKS_PENDING"] = "1"
        self.assertEqual(self.publish("--merge"), 0)
        head = git(self.root, "rev-parse", "HEAD")
        merges = [c for c in self.gh_calls() if c.startswith("pr merge")]
        self.assertEqual(merges, [f"pr merge 7 --merge --delete-branch --match-head-commit {head}",
                                  f"pr merge 7 --merge --delete-branch --auto --match-head-commit {head}"])
        self.assertNotIn("--admin", " ".join(self.gh_calls()))

    def test_merge_refused_every_time_leaves_it_open(self):
        os.environ["GH_FAIL_MERGES"] = "9"
        self.assertEqual(self.publish("--merge"), 1)
        self.assertEqual(len([c for c in self.gh_calls() if c.startswith("pr merge")]), 3)

    def test_dirty_checkout_refused(self):
        with open(os.path.join(self.root, "stray.md"), "w") as fh:
            fh.write("x")
        self.assertEqual(self.publish(), 1)
        self.assertEqual(self.gh_calls(), [])

    def test_a_check_that_gets_worse_publishes_nothing(self):
        check = "%s -c \"import os,sys; d='wiki/folds'; sys.exit(1 if os.path.isdir(d) and os.listdir(d) else 0)\"" % sys.executable
        self.assertEqual(self.publish("--check-cmd", check), 1)
        self.assertEqual(self.gh_calls(), [])

    def _check_script(self, name, body):
        path = os.path.join(self.tmp, name)
        with open(path, "w") as fh:
            fh.write(body)
        return "%s %s" % (sys.executable, path)

    FOLDS_EXIST = ("import os\nfolds = os.path.isdir('wiki/folds') and os.listdir('wiki/folds')\n")

    def test_a_check_already_red_for_another_reason_still_publishes(self):
        check = self._check_script("red.py", self.FOLDS_EXIST +
            "print('FAIL: test_old (m.C)')\nraise SystemExit(1)\n")
        self.assertEqual(self.publish("--check-cmd", check), 0)
        self.assertEqual(len(self.gh_calls()), 1)

    def test_a_new_failure_on_top_of_a_red_check_publishes_nothing(self):
        check = self._check_script("worse.py", self.FOLDS_EXIST +
            "print('FAIL: test_old (m.C)')\n"
            "if folds: print('ERROR: test_new (m.D)')\n"
            "raise SystemExit(1)\n")
        self.assertEqual(self.publish("--check-cmd", check), 1)
        self.assertEqual(self.gh_calls(), [])

    def test_fail_pattern_reads_other_output(self):
        check = self._check_script("custom.py", self.FOLDS_EXIST +
            "print('not ok 1 - old')\n"
            "if folds: print('not ok 2 - new')\n"
            "raise SystemExit(1)\n")
        self.assertEqual(self.publish("--check-cmd", check, "--fail-pattern", r"^not ok \d+ - (\w+)$"), 1)
        self.assertEqual(self.gh_calls(), [])

    def test_env_makes_merge_the_default_and_no_merge_turns_it_off(self):
        os.environ["WIKI_FOLD_MERGE"] = "1"
        self.addCleanup(os.environ.pop, "WIKI_FOLD_MERGE", None)
        self.assertEqual(self.publish("--no-merge"), 0)
        self.assertEqual(len(self.gh_calls()), 1)

    def test_env_merge_default_merges(self):
        os.environ["WIKI_FOLD_MERGE"] = "1"
        self.addCleanup(os.environ.pop, "WIKI_FOLD_MERGE", None)
        self.assertEqual(self.publish(), 0)
        self.assertTrue(self.gh_calls()[1].startswith("pr merge 7 --merge"))

    def test_publish_without_git_refused(self):
        rmtree(os.path.join(self.root, ".git"))
        self.assertEqual(self.publish(), 1)
        self.assertEqual(self.gh_calls(), [])
        self.assertEqual(os.listdir(os.path.join(self.root, "wiki", "folds")), [])

    # --- .vault-meta/fold.json -----------------------------------------------------

    def config(self, **cfg):
        write_config(self.root, cfg)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "fold config")

    def test_config_merge_makes_the_plain_command_merge(self):
        self.config(merge=True)
        self.assertEqual(self.publish(), 0)
        calls = self.gh_calls()
        self.assertEqual(calls[1], "pr merge 7 --merge --delete-branch --match-head-commit "
                         + git(self.root, "rev-parse", "HEAD"))

    def test_no_merge_flag_beats_config_merge(self):
        self.config(merge=True)
        self.assertEqual(self.publish("--no-merge"), 0)
        self.assertEqual(len(self.gh_calls()), 1)

    def test_env_zero_beats_config_merge(self):
        self.config(merge=True)
        os.environ["WIKI_FOLD_MERGE"] = "0"
        self.assertEqual(self.publish(), 0)
        self.assertEqual(len(self.gh_calls()), 1)

    def test_config_base(self):
        self.config(base="trunk")
        self.assertEqual(self.publish(), 0)
        self.assertTrue(self.gh_calls()[0].startswith("pr create --base trunk --head fold/"))

    def test_config_check_cmd_gets_worse_publishes_nothing(self):
        check = self._check_script("worse.py", self.FOLDS_EXIST +
            "if folds: print('FAIL: test_no_folds (m.C)'); raise SystemExit(1)\n")
        self.config(check_cmd='{python} "%s"' % os.path.join(self.tmp, "worse.py"))
        self.assertEqual(self.publish(), 1)
        self.assertEqual(self.gh_calls(), [])

    def test_empty_check_cmd_flag_turns_the_configured_check_off(self):
        check = self._check_script("worse.py", self.FOLDS_EXIST +
            "if folds: print('FAIL: test_no_folds (m.C)'); raise SystemExit(1)\n")
        self.config(check_cmd=check)
        self.assertEqual(self.publish("--check-cmd", ""), 0)
        self.assertEqual(len(self.gh_calls()), 1)

    def test_config_fail_pattern(self):
        check = self._check_script("custom.py", self.FOLDS_EXIST +
            "print('not ok 1 - old')\nif folds: print('not ok 2 - new')\nraise SystemExit(1)\n")
        self.config(check_cmd=check, fail_pattern=r"^not ok \d+ - (\w+)$")
        self.assertEqual(self.publish(), 1)
        self.assertEqual(self.gh_calls(), [])

    def test_unittest_summary_count_is_not_a_new_failure(self):
        # Before: two failures, "FAILED (failures=2)". After: one fixed, "FAILED (failures=1)".
        check = self._check_script("fewer.py", self.FOLDS_EXIST +
            "print('FAIL: test_a (m.C)')\n"
            "if not folds: print('FAIL: test_b (m.C)')\n"
            "print('FAILED (failures=%d)' % (1 if folds else 2))\nraise SystemExit(1)\n")
        self.assertEqual(self.publish("--check-cmd", check), 0)
        self.assertEqual(len(self.gh_calls()), 1)

    def test_bad_config_refused_before_anything_is_written(self):
        self.config(merge="yes")
        self.assertEqual(self.publish(), 1)
        self.config(check_comand="x")
        self.assertEqual(self.publish(), 1)
        self.assertEqual(os.listdir(os.path.join(self.root, "wiki", "folds")), [])
        self.assertEqual(self.gh_calls(), [])


def write_config(root, cfg):
    os.makedirs(os.path.join(root, ".vault-meta"), exist_ok=True)
    with open(os.path.join(root, ".vault-meta", "fold.json"), "w") as fh:
        json.dump(cfg, fh)


class TestConfigWithoutPublish(unittest.TestCase):
    """fold.json on a plain `run` (no git needed): the related links and when the check runs."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        make_vault(self.root)
        self.ans = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.ans)
        batch = wf.next_batches(self.root, 4, 1)[0][0]
        self.fid = wf.fold_id_for(self.root, 4, batch)
        with open(os.path.join(self.ans, self.fid + ".json"), "w") as fh:
            json.dump(good_answer(batch), fh)
        # A check that fails once a fold exists.
        self.worse = ("{python} -c \"import os,sys; sys.exit(1 if os.listdir('wiki/folds') else 0)\"")

    def run_fold(self):
        return wf.main(["--root", self.root, "run", "--answers", self.ans, "--today", "2026-02-01"])

    def page(self):
        with open(os.path.join(self.root, "wiki", "folds", self.fid + ".md"), encoding="utf-8") as fh:
            return fh.read()

    def test_related_links_come_before_log_and_index(self):
        write_config(self.root, {"related": {"Fold Spec": "fold-operator spec", "Other": ""}})
        self.assertEqual(self.run_fold(), 0)
        page = self.page()
        self.assertIn('related:\n  - "[[Fold Spec]]"\n  - "[[Other]]"\n  - "[[log]]"\n  - "[[index]]"\n', page)
        self.assertIn("## Related\n\n- [[Fold Spec]] - fold-operator spec\n- [[Other]]\n- [[log]] - source entries\n",
                      page)

    def test_check_runs_on_a_plain_run_by_default(self):
        write_config(self.root, {"check_cmd": self.worse})
        self.assertEqual(self.run_fold(), 1)

    def test_check_only_with_publish_skips_it_on_a_plain_run(self):
        write_config(self.root, {"check_cmd": self.worse, "check_only_with_publish": True})
        self.assertEqual(self.run_fold(), 0)

    def test_comment_keys_are_allowed(self):
        write_config(self.root, {"_comment": "why these defaults"})
        self.assertEqual(self.run_fold(), 0)


class TestDefaultRoot(unittest.TestCase):
    def test_a_copy_in_the_vaults_scripts_finds_the_vault_from_elsewhere(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        make_vault(root)
        os.makedirs(os.path.join(root, "scripts"))
        shutil.copy(SCRIPT, os.path.join(root, "scripts", "wiki-fold.py"))
        elsewhere = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, elsewhere)
        r = subprocess.run([sys.executable, "-I", os.path.join(root, "scripts", "wiki-fold.py"), "status"],
                           cwd=elsewhere, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("18 unfolded log entries", r.stdout)


class TestWithoutGit(unittest.TestCase):
    """A vault with no .git and no index.md: `run` writes in place."""

    def test_writes_in_place(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        make_vault(root)
        os.remove(os.path.join(root, "wiki", "index.md"))
        shutil.rmtree(os.path.join(root, "wiki", "folds"))
        ans = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, ans)
        batch = wf.next_batches(root, 4, 1)[0][0]
        fid = wf.fold_id_for(root, 4, batch)
        with open(os.path.join(ans, fid + ".json"), "w") as fh:
            json.dump(good_answer(batch), fh)
        self.assertEqual(wf.main(["--root", root, "run", "--answers", ans, "--today", "2026-02-01"]), 0)
        self.assertTrue(os.path.isfile(os.path.join(root, "wiki", "folds", fid + ".md")))
        self.assertFalse(os.path.exists(os.path.join(root, "wiki", "index.md")))

    def test_no_log_is_a_clear_error(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        self.assertEqual(wf.main(["--root", root, "status"]), 1)

if __name__ == "__main__":
    unittest.main()

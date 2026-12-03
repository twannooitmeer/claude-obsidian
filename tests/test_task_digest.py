#!/usr/bin/env python3
"""Checks on `scripts/task-digest.py`, the daily task list.

Offline: a small vault in a temp folder, a fake GraphQL answer, and a bare git
repository as origin for --publish. Names are invented.

  python3 tests/test_task_digest.py

Stdlib only, Python 3.8 or later.
"""
import datetime
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
REPOP = pathlib.Path(REPO)
SCRIPT = os.path.join(REPO, "scripts", "task-digest.py")

spec = importlib.util.spec_from_file_location("task_digest", SCRIPT)
td = importlib.util.module_from_spec(spec)
spec.loader.exec_module(td)

TODAY = datetime.date(2026, 11, 13)


def task(root, name, status="pending", created="2026-11-01", updated=None, due="",
         project="", related=(), body="", outcome=""):
    rel = "".join(f'\n  - "{r}"' for r in related)
    text = (f'---\ntype: task\ntitle: "{name}"\naliases: []\ncreated: {created}\n'
            f"updated: {updated or created}\ntags: []\nstatus: {status}\n"
            f"project: {json.dumps('[[' + project + ']]') if project else ''}\n"
            f"due: {due}\nsession: test\nrelated:{rel if rel else ' []'}\n---\n\n"
            f"# {name}\n\n## Why it is yours\n\n{body}\n\n## Done when\n\nIt is.\n\n"
            f"## Outcome\n{outcome}\n")
    with open(os.path.join(root, "wiki", "tasks", name + ".md"), "w", encoding="utf-8") as fh:
        fh.write(text)


def vault(log=""):
    root = tempfile.mkdtemp(prefix="task-digest-")
    os.makedirs(os.path.join(root, "wiki", "tasks"))
    os.makedirs(os.path.join(root, ".vault-meta"))
    with open(os.path.join(root, ".vault-meta", "task-digest.config.json"), "w") as fh:
        json.dump({"owner": "you"}, fh)
    with open(os.path.join(root, "wiki", "log.md"), "w", encoding="utf-8") as fh:
        fh.write("---\ntype: meta\n---\n\n# Wiki Log\n\n" + log)
    return root


def digest(root, states=None, today=TODAY, history=None):
    tasks = td.load_tasks(root)
    entries = td.log_entries(root, datetime.date(2026, 1, 1))
    return td.build(tasks, entries, states, today, history or {})


def names(d):
    return [i["task"] for i in d["today"]]


class TestParsing(unittest.TestCase):
    def test_frontmatter_fields(self):
        root = vault()
        task(root, "Merge PR 5 for X", due="2026-11-20", project="Alpha",
             related=["https://github.com/you/harbour-app/pull/5"],
             body="See dock-tools#333 and Other/repo#7, not C#2 or [[Note#Head]].")
        t = td.load_tasks(root)[0]
        self.assertEqual(t["due"], datetime.date(2026, 11, 20))
        self.assertEqual(t["project"], "Alpha")
        self.assertEqual(t["refs"], {("you", "harbour-app", 5),
                                     ("you", "dock-tools", 333),
                                     ("other", "repo", 7)})

    def test_empty_and_null_due(self):
        root = vault()
        task(root, "A", due="")
        task(root, "B", due="null")
        self.assertEqual([t["due"] for t in td.load_tasks(root)], [None, None])

    def test_non_task_notes_ignored(self):
        root = vault()
        with open(os.path.join(root, "wiki", "tasks", "Readme.md"), "w") as fh:
            fh.write("---\ntype: meta\n---\n")
        self.assertEqual(td.load_tasks(root), [])

    def test_crlf_notes_parse(self):
        root = vault()
        task(root, "A", due="2026-11-20", project="Alpha")
        path = os.path.join(root, "wiki", "tasks", "A.md")
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text.replace("\n", "\r\n"))
        t = td.load_tasks(root)[0]
        self.assertEqual((t["status"], t["due"], t["project"]),
                         ("pending", datetime.date(2026, 11, 20), "Alpha"))

    def test_folder_follows_mode_json(self):
        root = vault()
        with open(os.path.join(root, ".vault-meta", "mode.json"), "w") as fh:
            json.dump({"mode": "para", "config": {"para": {"routes": {"task": {"folder": "wiki/todo"}}}}}, fh)
        os.makedirs(os.path.join(root, "wiki", "todo"))
        with open(os.path.join(root, "wiki", "todo", "Call the bank.md"), "w") as fh:
            fh.write("---\ntype: task\nstatus: pending\ncreated: 2026-11-01\n---\n")
        self.assertEqual([t["name"] for t in td.load_tasks(root)], ["Call the bank"])


class TestConfig(unittest.TestCase):
    def config(self, root, data):
        with open(os.path.join(root, ".vault-meta", "task-digest.config.json"), "w") as fh:
            json.dump(data, fh)

    def test_bare_short_ref_needs_an_owner(self):
        self.assertEqual(td.find_refs("see harbour-app#5 and a/b#6"), {("a", "b", 6)})
        self.assertEqual(td.find_refs("see harbour-app#5", "Me"), {("me", "harbour-app", 5)})

    def test_defaults_without_a_config_file(self):
        root = vault()
        os.remove(os.path.join(root, ".vault-meta", "task-digest.config.json"))
        cfg = td.load_config(root)
        self.assertEqual(cfg["owner"], "")
        self.assertEqual(cfg["limit"], 5)
        self.assertEqual(cfg["gh_command"], ["gh"])

    def test_a_broken_config_is_exit_2(self):
        import contextlib
        import io
        root = vault()
        with open(os.path.join(root, ".vault-meta", "task-digest.config.json"), "w") as fh:
            fh.write("{nope")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(td.main(["--root", root, "--no-github"]), 2)

    def test_gh_command_is_the_configured_one(self):
        seen = []
        orig = td.subprocess.run

        def fake(cmd, **kw):
            seen.append(cmd)
            return type("R", (), {"stdout": "{}"})()
        td.subprocess.run = fake
        try:
            td.github_states({("a", "b", 1)}, cfg=dict(td.DEFAULTS, gh_command=["mygh", "--flag"]))
        finally:
            td.subprocess.run = orig
        self.assertEqual(seen[0][:4], ["mygh", "--flag", "api", "graphql"])

    def test_limit_thresholds_and_flags_follow_the_config(self):
        root = vault()
        for i in range(4):
            task(root, f"T{i}")
        self.config(root, {"limit": 2, "old_days": 3})
        cfg = td.load_config(root)
        d, _ = td.build(td.load_tasks(root, cfg), [], None, TODAY, {}, cfg)
        self.assertEqual(len(d["today"]), 2)
        self.assertEqual(d["counts"]["older_30"], 4, "created 12 days ago, older than 3")
        self.assertEqual(td.load_config(root)["limit"], 2)

    def test_timezone_name_and_a_bad_one(self):
        self.assertIsInstance(td.local_today(""), datetime.date)
        self.assertIsInstance(td.local_today("Not/AZone"), datetime.date)

    def test_note_text_and_publish_message_are_config(self):
        root = vault()
        task(root, "T")
        self.config(root, {"note_intro": ["> custom intro"], "note_related": ["[[Tasks Base]]"],
                           "note_path": "wiki/meta/Digest.md",
                           "publish": {"branch": "digests", "message": "Digest {date}"}})
        cfg = td.load_config(root)
        d, h = td.build(td.load_tasks(root, cfg), [], {}, TODAY, {}, cfg)
        text = td.note(d, TODAY, "2026-11-13", cfg)
        self.assertIn('related:\n  - "[[Tasks Base]]"\n---', text)
        self.assertIn("# Task Digest\n\n> custom intro\n\n## Today", text)
        self.assertEqual(td.write(root, d, h, TODAY, cfg)[2], "wiki/meta/Digest.md")
        self.assertEqual(cfg["publish"], {"remote": "origin", "branch": "digests",
                                          "message": "Digest {date}"})

    def test_default_note_has_no_private_text_and_empty_related(self):
        root = vault()
        d, _ = digest(root, states={})
        text = td.note(d, TODAY, "2026-11-13")
        self.assertIn("related: []", text)
        self.assertIn("Rewritten by `scripts/task-digest.py`", text)

    def test_root_found_from_the_working_folder(self):
        root = vault()
        old = os.getcwd()
        os.chdir(os.path.join(root, "wiki"))
        try:
            self.assertEqual(os.path.realpath(td.default_root()), os.path.realpath(root))
        finally:
            os.chdir(old)


class TestLooksDone(unittest.TestCase):
    def flag(self, log="", states=None, **kw):
        root = vault(log)
        task(root, kw.pop("name", "Do the thing"), **kw)
        t = td.load_tasks(root)[0]
        return td.looks_done(t, states, td.log_entries(root, datetime.date(2026, 1, 1)))

    def test_log_closed_list(self):
        log = "## [2026-11-05] x | y\n- Closed: [[Other]], [[Do the thing]].\n"
        self.assertEqual(self.flag(log)[0], "strong")

    def test_log_closed_as_reason(self):
        log = "## [2026-11-05] x | y\n- Closed as not needed: [[Do the thing]].\n"
        self.assertEqual(self.flag(log)[0], "strong")

    def test_log_is_done_after_link(self):
        log = "## [2026-11-05] x | y\n- [[Do the thing]] is done.\n"
        self.assertEqual(self.flag(log)[0], "strong")

    def test_log_closing_another_task_on_the_same_line(self):
        log = "## [2026-11-05] x | y\n- Task: [[Do the thing]]. Closed: [[Other]].\n"
        self.assertIsNone(self.flag(log))

    def test_log_closed_then_what_is_left(self):
        # An entry that once fooled the rule.
        log = ("## [2026-11-09] x | y\n- [[Other]] closed; what is left for me: "
               "[[Do the thing]], and [[Third]].\n")
        self.assertIsNone(self.flag(log))

    def test_log_before_task_was_created(self):
        log = "## [2026-10-01] x | y\n- Closed: [[Do the thing]].\n"
        self.assertIsNone(self.flag(log, created="2026-11-01"))

    def test_outcome_is_a_hint(self):
        self.assertEqual(self.flag(outcome="2026-11-10: half of it.")[0], "hint")

    def test_single_merge_pr_merged(self):
        ref = ("you", "harbour-app", 5)
        f = self.flag(name="Merge harbour-app PR 5 for X",
                      related=["https://github.com/you/harbour-app/pull/5"],
                      states={ref: ("MERGED", datetime.date(2026, 11, 2))})
        self.assertEqual(f, ("strong", "merged: harbour-app#5"))

    def test_merge_and_then_something(self):
        ref = ("you", "harbour-app", 5)
        f = self.flag(name="Merge harbour-app PR 5 and apply it",
                      related=["https://github.com/you/harbour-app/pull/5"],
                      states={ref: ("MERGED", datetime.date(2026, 11, 2))})
        self.assertEqual(f[0], "hint")

    def test_apply_pr_is_a_hint(self):
        ref = ("you", "harbour-app", 5)
        f = self.flag(name="Apply PR 5 on the dock host", body="harbour-app#5",
                      states={ref: ("MERGED", datetime.date(2026, 11, 2))})
        self.assertEqual(f[0], "hint")

    def test_named_pr_open(self):
        ref = ("you", "harbour-app", 5)
        self.assertIsNone(self.flag(name="Merge harbour-app PR 5", body="harbour-app#5",
                                    states={ref: ("OPEN", None)}))

    def test_named_pr_closed_unmerged_asks_if_superseded(self):
        ref = ("you", "harbour-app", 5)
        f = self.flag(name="Merge harbour-app PR 5", body="harbour-app#5",
                      states={ref: ("CLOSED", datetime.date(2026, 11, 2))})
        self.assertEqual(f, ("hint", "closed without merging, superseded?: harbour-app#5"))

    def test_background_pr_merged_before_the_task(self):
        ref = ("you", "harbour-app", 5)
        self.assertIsNone(self.flag(body="Built in harbour-app#5.", updated="2026-11-03",
                                    states={ref: ("MERGED", datetime.date(2026, 11, 2))}))

    def test_linked_pr_merged_after_the_task(self):
        ref = ("you", "harbour-app", 5)
        f = self.flag(body="Waits on harbour-app#5.", updated="2026-11-03",
                      states={ref: ("MERGED", datetime.date(2026, 11, 8))})
        self.assertEqual(f[0], "hint")

    def test_linked_pr_merged_after_but_another_still_open(self):
        s = {("you", "harbour-app", 5): ("MERGED", datetime.date(2026, 11, 8)),
             ("you", "harbour-app", 6): ("OPEN", None)}
        self.assertIsNone(self.flag(body="harbour-app#5 then harbour-app#6.", updated="2026-11-03",
                                    states=s))


class TestTodayList(unittest.TestCase):
    def test_order_due_moving_waiting(self):
        log = "## [2026-11-12] x | y\n- Worked on [[Beta]].\n"
        root = vault(log)
        task(root, "Waiting old", created="2026-10-01")
        task(root, "Waiting new", created="2026-11-10")
        task(root, "Moving one", project="Beta")
        task(root, "Overdue", due="2026-11-10")
        task(root, "Due soon", due="2026-11-15")
        task(root, "Due far", due="2027-01-01", created="2026-09-01")
        d, _ = digest(root)
        self.assertEqual(names(d), ["Overdue", "Due soon", "Moving one", "Waiting old", "Waiting new"])
        self.assertEqual([i["reason"] for i in d["today"]],
                         ["overdue", "due", "moving", "waiting", "waiting"])

    def test_limit(self):
        root = vault()
        for i in range(9):
            task(root, f"T{i}")
        self.assertEqual(len(digest(root)[0]["today"]), td.LIMIT)

    def test_due_far_is_left_for_its_date(self):
        root = vault()
        task(root, "Due far", due="2027-01-01")
        self.assertEqual(names(digest(root)[0]), [])

    def test_done_and_rejected_never_listed(self):
        root = vault()
        task(root, "Done one", status="done")
        task(root, "Rejected one", status="rejected")
        d, _ = digest(root)
        self.assertEqual((names(d), d["counts"]["pending"]), ([], 0))

    def test_strong_flag_keeps_it_off_the_list(self):
        root = vault("## [2026-11-05] x | y\n- Closed: [[Closed in log]].\n")
        task(root, "Closed in log")
        task(root, "Half done", outcome="Some of it.")
        d, _ = digest(root)
        self.assertEqual(names(d), ["Half done"])
        self.assertEqual({x["task"]: x["strength"] for x in d["looks_done"]},
                         {"Closed in log": "strong", "Half done": "hint"})
        self.assertEqual(d["today"][0]["hint"], "an Outcome is written but the status is still pending")

    def test_rotation_through_history(self):
        root = vault()
        for i in range(td.LIMIT + 2):
            task(root, f"T{i}", created=f"2026-10-0{i + 1}")
        d1, h1 = digest(root)
        d2, h2 = digest(root, today=TODAY + datetime.timedelta(days=1), history=h1)
        # The two never shown come first the next day, then the oldest.
        self.assertEqual(names(d2), ["T5", "T6", "T0", "T1", "T2"])
        self.assertEqual(h2["shown"]["T0"], {"first": "2026-11-13", "last": "2026-11-14", "times": 2})
        # Day three starts with the two that were left out on day two.
        d3, h3 = digest(root, today=TODAY + datetime.timedelta(days=2), history=h2)
        self.assertEqual(names(d3)[:2], ["T3", "T4"])
        self.assertEqual(h3["shown"]["T3"]["times"], 2)

    def test_same_day_rerun_counts_once(self):
        root = vault()
        task(root, "T")
        _, h1 = digest(root)
        d2, h2 = digest(root, history=h1)
        self.assertEqual((h2["shown"]["T"]["times"], d2["today"][0]["times"]), (1, 1))

    def test_history_drops_closed_tasks(self):
        root = vault()
        task(root, "T")
        _, h = digest(root, history={"shown": {"Gone": {"first": "x", "last": "x", "times": 3}}})
        self.assertNotIn("Gone", h["shown"])
        self.assertEqual(h["pending"], ["T"])

    def test_counts_and_changes(self):
        root = vault()
        task(root, "Old", created="2026-09-01")
        task(root, "Overdue", due="2026-11-01")
        task(root, "New")
        d, _ = digest(root, history={"pending": ["Old", "Overdue", "Finished"]})
        c = d["counts"]
        self.assertEqual((c["pending"], c["overdue"], c["older_30"], c["new"], c["closed"]),
                         (3, 1, 1, 1, 1))
        self.assertEqual(d["oldest"], {"task": "Old", "age_days": 73})

    def test_no_previous_run_says_nothing_about_changes(self):
        root = vault()
        task(root, "T")
        c = digest(root)[0]["counts"]
        self.assertEqual((c["new"], c["closed"]), (None, None))


class TestGithub(unittest.TestCase):
    def test_one_request_and_answer_parsed(self):
        seen = []

        def runner(q):
            seen.append(q)
            return json.dumps({"data": {
                "r0": {"n5": {"state": "MERGED", "closedAt": "2026-11-02T10:00:00Z"},
                       "n6": {"state": "OPEN", "closedAt": None}},
                "r1": None}})
        refs = {("you", "harbour-app", 5), ("you", "harbour-app", 6),
                ("you", "zz-ghost", 1)}
        s = td.github_states(refs, runner)
        self.assertEqual(len(seen), 1)
        self.assertEqual(s, {("you", "harbour-app", 5): ("MERGED", datetime.date(2026, 11, 2)),
                             ("you", "harbour-app", 6): ("OPEN", None)})

    def test_failure_is_none_not_empty(self):
        self.assertIsNone(td.github_states({("a", "b", 1)}, lambda q: ""))
        self.assertIsNone(td.github_states({("a", "b", 1)}, lambda q: '{"message": "Bad credentials"}'))

    def test_no_refs_no_request(self):
        self.assertEqual(td.github_states(set(), lambda q: self.fail("called")), {})

    def test_skipped_is_said(self):
        root = vault()
        task(root, "T")
        d, _ = digest(root, states=None)
        self.assertEqual(d["github"], "skipped")
        self.assertIn("not checked", td.note(d, TODAY, "2026-11-13"))


class TestFiles(unittest.TestCase):
    def test_digest_json_is_small_and_has_the_contract(self):
        root = vault()
        for i in range(97):
            task(root, f"A fairly long task title that names a thing to do, number {i}",
                 project="Some Project Note")
        d, h = digest(root, states={})
        td.write(root, d, h, TODAY)
        path = os.path.join(root, td.OUT_JSON)
        size = os.path.getsize(path)
        data = json.load(open(path))
        self.assertEqual(set(data), {"schema", "for_date", "github", "counts", "today", "looks_done",
                                     "looks_done_total", "oldest"})
        self.assertEqual(set(data["today"][0]), {"task", "reason", "due", "project", "age_days",
                                                 "times", "hint"})
        self.assertEqual(data["for_date"], "2026-11-13")
        self.assertLess(size, 3_000, "the digest reads this file daily")

    def test_note_keeps_created_and_links_resolve(self):
        root = vault()
        task(root, "T", project="Alpha")
        d, h = digest(root, states={})
        td.write(root, d, h, TODAY)
        d2, h2 = digest(root, states={}, today=TODAY + datetime.timedelta(days=1))
        td.write(root, d2, h2, TODAY + datetime.timedelta(days=1))
        text = open(os.path.join(root, td.OUT_NOTE), encoding="utf-8").read()
        self.assertIn("created: 2026-11-13\nupdated: 2026-11-14", text)
        self.assertIn("- [[T]]: [[Alpha]], open 13 days", text)

    def test_task_skill_calls(self):
        # The plugin's task skill runs the script bare, with --json and with --write.
        import contextlib
        import io
        root = vault()
        task(root, "T", project="Alpha")
        base = ["--root", root, "--no-github", "--today", "2026-11-13"]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(td.main(base), 0)
        self.assertIn("# Task Digest", out.getvalue())
        self.assertFalse(os.path.exists(os.path.join(root, td.OUT_NOTE)), "bare call writes nothing")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(td.main(base + ["--json"]), 0)
        self.assertEqual(json.loads(out.getvalue())["for_date"], "2026-11-13")
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            self.assertEqual(td.main(base + ["--write"]), 0)
        self.assertTrue(os.path.exists(os.path.join(root, td.OUT_NOTE)))

    def test_when(self):
        self.assertEqual(td.when(datetime.date(2026, 11, 13), TODAY), "due today")
        self.assertEqual(td.when(datetime.date(2026, 11, 14), TODAY), "due tomorrow")
        self.assertEqual(td.when(datetime.date(2026, 11, 12), TODAY), "overdue 1 day")
        self.assertEqual(td.when(datetime.date(2026, 11, 3), TODAY), "overdue 10 days")


class TestPublish(unittest.TestCase):
    def git(self, cwd, *a):
        return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True).stdout

    def setUp(self):
        self.origin = tempfile.mkdtemp(prefix="td-origin-")
        self.git(self.origin, "init", "-q", "--bare", "-b", "main")
        self.root = vault()
        task(self.root, "T")
        for a in (("init", "-q", "-b", "main"), ("config", "user.email", "t@t"), ("config", "user.name", "t"),
                  ("add", "-A"), ("commit", "-qm", "init"), ("remote", "add", "origin", self.origin),
                  ("push", "-q", "origin", "main")):
            self.git(self.root, *a)

    def run_publish(self, today=TODAY):
        d, h = digest(self.root, states={}, today=today)
        return td.publish(self.root, td.write(self.root, d, h, today), today)

    def test_pushes_to_main_then_unchanged(self):
        sha = self.run_publish()
        self.assertEqual(self.git(self.origin, "rev-parse", "--short", "main").strip(), sha)
        self.assertEqual(self.run_publish(), "unchanged")

    def test_main_moved_is_rebased(self):
        other = tempfile.mkdtemp(prefix="td-other-")
        self.git(other, "clone", "-q", self.origin, ".")
        for a in (("config", "user.email", "o@o"), ("config", "user.name", "o")):
            self.git(other, *a)
        with open(os.path.join(other, "wiki", "log.md"), "a") as fh:
            fh.write("\nmore\n")
        self.git(other, "commit", "-qam", "elsewhere")
        self.git(other, "push", "-q", "origin", "main")
        self.run_publish()
        log = self.git(self.origin, "log", "--format=%s", "main")
        self.assertEqual(log.splitlines()[:2], ["Task digest for 2026-11-13", "elsewhere"])


class TestSkillFiles(unittest.TestCase):
    def test_frontmatter_style(self):
        text = (REPOP / "skills" / "task" / "SKILL.md").read_text(encoding="utf-8")
        fm = re.match(r"\A---\n(.*?)\n---\n", text, re.S).group(1)
        self.assertIn("name: task\n", fm + "\n")
        self.assertRegex(fm, r'description: ".*Triggers on: .+"')
        tools = re.search(r"^allowed-tools: (.+)$", fm, re.M).group(1)
        self.assertEqual([t.strip() for t in tools.split(",")][0], "Bash")
        self.assertNotIn("\u2014", text)

    def test_named_files_exist(self):
        self.assertTrue((REPOP / "_templates" / "task.md").is_file())
        base = (REPOP / "skills" / "task" / "references" / "Open Tasks.base").read_text(encoding="utf-8")
        self.assertIn('file.inFolder("wiki/tasks")', base)
        self.assertNotIn("\t", base)
        self.assertEqual(len(re.findall(r"^  - type: table$", base, re.M)), 3)


if __name__ == "__main__":
    unittest.main(verbosity=1)

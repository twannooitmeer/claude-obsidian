#!/usr/bin/env python3
"""Today's task list from the task notes: what is open, what looks done, what to do today.

    task-digest.py                        # print today's digest, write nothing (same as `show`)
    task-digest.py show --json            # the digest as JSON
    task-digest.py show --write           # print, and also write the three files below
    task-digest.py run                    # write the three files below
    task-digest.py run --publish          # ... then commit them and push
    task-digest.py show --no-github       # skip the pull request lookup
    task-digest.py show --today 2026-05-04
    task-digest.py --root <vault>

Session-end task notes (skills/task) are one note per thing left for a person. A Base
shows them to whoever opens Obsidian; this picks a short list for the day and flags the
pending ones that look done already, for a morning routine or a glance. There is no model
in it: everything here has one right answer.

  - Looks done. A pending task is FLAGGED, never closed, with the evidence:
      strong  a log entry from after it was created closes it in the log's own words:
              "Closed: [[Task]]", "Done as not needed: [[Task]]", "[[Task]] is done";
      strong  its title is one merge ("Merge PR 515 for X") and that pull request is
              merged, read from GitHub in one GraphQL request;
      hint    the pull requests its title names are merged, but the title has a step
              after the merge ("... and apply it", "Apply PR 468");
      hint    a pull request or issue it links closed AFTER the task was last updated,
              and none it links is still open (merged ones from before are background);
      hint    its `## Outcome` is written while `status` is still pending.
    A strong flag keeps the task off today's list; a hint does not.
  - Today's list, at most `limit` tasks, in this order:
      1. overdue, or due within `due_soon_days`, soonest first;
      2. moving: its project (or the task itself) appears in a log entry of the last
         `moving_days` days, at most `moving_max` of them;
      3. waiting: the rest by when they were last on the list (never first), then oldest
         first, so every task comes round in turn. A task due more than `far_days` out is
         left for its date.
  - Outstanding: counts of pending, overdue, due soon, open for over `old_days` days, and
    what changed since the previous run.

Files written by `run` and `--write`:
  .vault-meta/task-digest.json          what a reader of the digest needs: today's list,
                                        the flags and counts, about 2 KB; `for_date` is
                                        the date the list is for, so a reader can tell
                                        today's from a stale one
  .vault-meta/task-digest-history.json  the pending tasks, for "since the previous run",
                                        and when each was last on the list and how often
  wiki/meta/Task Digest.md              the same, for Obsidian, rewritten each run

GitHub. Pull requests and issues a task names or links are looked up with `gh api graphql`,
one request for all of them. Without `gh`, a login or a network the lookup is skipped and
the digest says so (`--no-github` skips it on purpose). Which repositories: a task names
them as a URL (`github.com/owner/repo/pull/5`) or as `owner/repo#5`; a bare `repo#5` needs
`owner` in the config.

Config, all optional: `.vault-meta/task-digest.config.json`

    {
      "owner": "you",                       // owner for a bare `repo#5`
      "gh_command": ["gh"],                 // the command that runs `api graphql ...`
      "timezone": "Europe/Amsterdam",       // IANA name; default: this machine's date
      "limit": 5, "due_soon_days": 3, "far_days": 14, "moving_days": 3,
      "moving_max": 2, "old_days": 30, "looks_done_max": 5, "outstanding_due_days": 7,
      "publish": {"remote": "origin", "branch": "main",
                  "message": "Task digest for {date}"},
      "note_path": "wiki/meta/Task Digest.md",
      "note_intro": ["> [!note] ..."],      // the lines under the title
      "note_related": ["[[Open Tasks.base|Open Tasks]]"]
    }

(The // comments are explanation; JSON takes none.) The tasks folder is where
`wiki-mode.py route task` puts a task, so a vault that moves it in .vault-meta/mode.json is
followed. The vault is `--root`, else the folder above this script when that is a vault
(vendored), else the nearest folder above the current one that has `wiki/` or `.vault-meta/`.

Exit 0: shown or written. 1: git failed under --publish. 2: bad arguments.
Python 3.8 or later, standard library only. Tests: tests/test_task_digest.py
"""
import argparse
import datetime
import importlib.util
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

CONFIG_FILE = ".vault-meta/task-digest.config.json"
DEFAULTS = {
    "owner": "",
    "gh_command": ["gh"],
    "timezone": "",
    "limit": 5,
    "due_soon_days": 3,
    "far_days": 14,
    "moving_days": 3,
    "moving_max": 2,
    "old_days": 30,
    "looks_done_max": 5,
    "outstanding_due_days": 7,
    "publish": {"remote": "origin", "branch": "main", "message": "Task digest for {date}"},
    "note_path": "wiki/meta/Task Digest.md",
    "note_intro": [
        "> [!note] Rewritten by `scripts/task-digest.py`; edits here are lost.",
        "> Today's list and the pending tasks that look done. Nothing is closed for you:",
        "> a flagged task stays `pending` until you set it `done` or `rejected`.",
    ],
    "note_related": [],
}
# Module-level names kept for callers and tests that read them.
LIMIT = DEFAULTS["limit"]
OLD_DAYS = DEFAULTS["old_days"]

TASKS_DIR = "wiki/tasks"
LOG = "wiki/log.md"
OUT_JSON = ".vault-meta/task-digest.json"
OUT_HISTORY = ".vault-meta/task-digest-history.json"
OUT_NOTE = DEFAULTS["note_path"]

FM_RE = re.compile(r"\A---\n(.*?)\n---\n", re.S)
KEY_RE = re.compile(r"^([A-Za-z_]+):\s*(.*)$")
LINK_RE = re.compile(r"\[\[([^\]|#]+)")
OUTCOME_RE = re.compile(r"^## Outcome[ \t]*\n(.*?)(?=^## |\Z)", re.S | re.M)
URL_REF_RE = re.compile(r"github\.com/([\w.-]+)/([\w.-]+)/(?:pull|issues)/(\d+)")
SHORT_REF_RE = re.compile(r"(?<![\w/.#-])(?:([\w.-]+)/)?([a-z][\w.-]*)#(\d+)\b")
TITLE_PR_RE = re.compile(r"\b(?:PR|pull request)\s*#?(\d+)", re.I)
LOG_HEAD_RE = re.compile(r"^## \[(\d{4}-\d\d-\d\d)\][^\n]*$", re.M)
# The log's own way of closing a task: "Closed: [[A]], [[B]]", "Done: [[A]]",
# "closed as not needed: [[A]]", or "[[A]] is done". A closing word anywhere
# else on the line is not enough: "Task: [[A]]. Closed: [[B]]" closes B only,
# and "[[A]] closed; what is left for me: [[B]]" closes A only.
CLOSE_LIST_RE = re.compile(
    r"\b(?:closed|done|finished|resolved|completed)(?:\s+as\s+[\w -]{1,30}?)?:\s*"
    r"((?:\[\[[^\]]+\]\](?:,\s*|\s+and\s+)?)+)", re.I)
CLOSED_AFTER_RE = (r"\[\[{}(?:\|[^\]]*)?\]\]\s+(?:is\s+|was\s+)?(?:now\s+)?"
                   r"(?:done|closed|finished|resolved|completed)\b")
SINGLE_MERGE_RE = re.compile(r"^(?:Merge|Approve|Review)\b", re.I)


# --- config ----------------------------------------------------------------------

def load_config(root):
    """DEFAULTS with .vault-meta/task-digest.config.json laid over them."""
    cfg = json.loads(json.dumps(DEFAULTS))
    path = os.path.join(root, *CONFIG_FILE.split("/")) if root else ""
    if path and os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as fh:
                user = json.load(fh)
        except (OSError, ValueError) as exc:
            raise ValueError("{}: {}".format(CONFIG_FILE, exc))
        if not isinstance(user, dict):
            raise ValueError("{}: expected a JSON object".format(CONFIG_FILE))
        for k, v in user.items():
            if k == "publish" and isinstance(v, dict):
                cfg["publish"].update(v)
            elif k in cfg:
                cfg[k] = v
    return cfg


# --- reading the vault ---------------------------------------------------------

def parse_date(s):
    try:
        return datetime.date.fromisoformat((s or "").strip().strip("\"'")[:10])
    except ValueError:
        return None


def frontmatter(text):
    text = text.replace("\r\n", "\n")
    m = FM_RE.match(text)
    if not m:
        return {}, text
    fm, key = {}, None
    for line in m.group(1).splitlines():
        km = KEY_RE.match(line)
        if km:
            key = km.group(1)
            val = km.group(2).strip()
            fm[key] = [] if val == "" else val.strip("\"'")
            if val in ("null", "~"):
                fm[key] = ""
        elif key and line.strip().startswith("- ") and isinstance(fm.get(key), list):
            fm[key].append(line.strip()[2:].strip().strip("\"'"))
    return fm, text[m.end():]


def first_link(value):
    m = LINK_RE.search(value or "") if isinstance(value, str) else None
    return m.group(1).strip() if m else ""


def tasks_folder(root):
    """The folder `wiki-mode.py route task` answers, else wiki/tasks."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "wiki-mode.py")
    if os.path.isfile(path):
        try:
            spec = importlib.util.spec_from_file_location("wiki_mode", path)
            wm = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(wm)
            cfg = wm.load_config(pathlib.Path(root))
            rel = wm.route(cfg["config"][cfg["mode"]], "task", "x")
            return os.path.dirname(str(rel)).replace("\\", "/")
        except Exception:  # an unknown key or an odd mode.json: use the default
            pass
    return TASKS_DIR


def load_tasks(root, cfg=None, folder=None):
    cfg = cfg or load_config(root)
    tasks = []
    d = os.path.join(root, *(folder or tasks_folder(root)).split("/"))
    if not os.path.isdir(d):
        return tasks
    for f in sorted(os.listdir(d)):
        if not f.endswith(".md"):
            continue
        with open(os.path.join(d, f), encoding="utf-8") as fh:
            text = fh.read()
        fm, body = frontmatter(text)
        if fm.get("type") != "task":
            continue
        outcome = OUTCOME_RE.search(body)
        related = fm.get("related") if isinstance(fm.get("related"), list) else []
        tasks.append({
            "name": f[:-3],
            "status": fm.get("status") or "",
            "created": parse_date(fm.get("created")),
            "updated": parse_date(fm.get("updated")),
            "due": parse_date(fm.get("due") if isinstance(fm.get("due"), str) else ""),
            "project": first_link(fm.get("project")),
            "outcome": (outcome.group(1).strip() if outcome else ""),
            "refs": find_refs(" ".join(related) + "\n" + body, cfg["owner"]),
        })
    return tasks


def find_refs(text, owner=""):
    refs = set()
    for o, r, n in URL_REF_RE.findall(text):
        refs.add((o.lower(), r.lower(), int(n)))
    for o, r, n in SHORT_REF_RE.findall(text):
        o = o or owner
        if o:
            refs.add((o.lower(), r.lower(), int(n)))
    return refs


def log_entries(root, since):
    """(date, text) for each log entry dated on or after `since`."""
    path = os.path.join(root, *LOG.split("/"))
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        text = fh.read().replace("\r\n", "\n")
    heads = list(LOG_HEAD_RE.finditer(text))
    out = []
    for i, h in enumerate(heads):
        d = parse_date(h.group(1))
        if d and d >= since:
            end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
            out.append((d, text[h.start():end]))
    return out


# --- GitHub --------------------------------------------------------------------

def github_states(refs, runner=None, cfg=None):
    """{(owner, repo, number): (state, closed date or None)} in one GraphQL request.

    state is MERGED, CLOSED or OPEN.

    None when the request could not be made (no gh, no login, no network).
    A reference GitHub does not know is simply absent from the answer.
    """
    if not refs:
        return {}
    gh = list((cfg or DEFAULTS)["gh_command"])
    # Full path: on Windows CreateProcess does not apply PATHEXT, so a bare "gh" misses gh.cmd shims.
    gh[0] = shutil.which(gh[0]) or gh[0]
    repos = sorted({(o, r) for o, r, _ in refs})
    parts, alias = [], {}
    for i, (o, r) in enumerate(repos):
        nums = sorted(n for oo, rr, n in refs if (oo, rr) == (o, r))
        inner = " ".join(
            f"n{n}: issueOrPullRequest(number: {n}) {{ ... on PullRequest {{ state closedAt }} "
            f"... on Issue {{ state closedAt }} }}" for n in nums)
        parts.append(f"r{i}: repository(owner: {json.dumps(o)}, name: {json.dumps(r)}) {{ {inner} }}")
        alias[f"r{i}"] = (o, r)
    query = "query { " + " ".join(parts) + " }"
    run = runner or (lambda q: subprocess.run(
        gh + ["api", "graphql", "-f", "query=" + q],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
        timeout=60).stdout)
    try:
        answer = json.loads(run(query) or "null")
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    data = (answer or {}).get("data")
    if not isinstance(data, dict):
        return None
    states = {}
    for a, repo in data.items():
        for key, item in (repo or {}).items():
            if isinstance(item, dict) and item.get("state"):
                states[alias[a] + (int(key[1:]),)] = (item["state"], parse_date(item.get("closedAt")))
    return states


# --- deciding ------------------------------------------------------------------

def looks_done(task, states, entries):
    """(strength, evidence) or None."""
    after = re.compile(CLOSED_AFTER_RE.format(re.escape(task["name"])), re.I)
    for d, text in entries:
        if task["created"] and d < task["created"]:
            continue
        listed = any(task["name"] in LINK_RE.findall(m.group(1)) for m in CLOSE_LIST_RE.finditer(text))
        if listed or after.search(text):
            return "strong", f"the log of {d.isoformat()} closes it"
    # A hint, not more: an Outcome often records partial progress.
    outcome_hint = ("hint", "an Outcome is written but the status is still pending") \
        if task["outcome"] else None
    if not states:
        return outcome_hint
    named = {int(n) for n in TITLE_PR_RE.findall(task["name"])}
    named |= {int(n) for _, _, n in SHORT_REF_RE.findall(task["name"])}
    named_refs = sorted(r for r in task["refs"] if r[2] in named and r in states)
    if named and {r[2] for r in named_refs} == named \
            and all(states[r][0] == "MERGED" for r in named_refs):
        merged = "merged: " + ", ".join(f"{r[1]}#{r[2]}" for r in named_refs)
        # "Merge PR 515 for X" is done when 515 is merged; "Merge PR 454 and
        # apply it" or "Apply PR 468" has a step after the merge.
        if SINGLE_MERGE_RE.match(task["name"]) and " and " not in task["name"]:
            return "strong", merged
        return "hint", merged + "; the step after the merge may still be open"
    if named_refs:
        shut = [r for r in named_refs if states[r][0] == "CLOSED"]
        if shut:
            return "hint", "closed without merging, superseded?: " + \
                ", ".join(f"{r[1]}#{r[2]}" for r in shut)
        return outcome_hint
    # Pull requests linked as background are usually merged already when the
    # task is written. Only one that closed after the task was last touched
    # says something happened since.
    since = task["updated"] or task["created"]
    later = sorted(r for r in task["refs"] if r in states and states[r][0] in ("MERGED", "CLOSED")
                   and since and states[r][1] and states[r][1] > since)
    open_refs = [r for r in task["refs"] if r in states and states[r][0] == "OPEN"]
    if later and not open_refs:
        return "hint", "closed since the task was last updated: " + \
            ", ".join(f"{r[1]}#{r[2]}" for r in later[:4])
    return outcome_hint


def moving(task, entries, today, days=None):
    since = today - datetime.timedelta(days=DEFAULTS["moving_days"] if days is None else days)
    needles = ["[[" + task["name"]] + (["[[" + task["project"]] if task["project"] else [])
    for d, text in entries:
        if d >= since and any(n in text for n in needles):
            return d
    return None


def build(tasks, entries, states, today, history, cfg=None):
    cfg = cfg or DEFAULTS
    pending = [t for t in tasks if t["status"] == "pending"]
    flags = {}
    for t in pending:
        f = looks_done(t, states, entries)
        if f:
            flags[t["name"]] = f

    def age(t):
        return (today - t["created"]).days if t["created"] else 0

    chosen, reasons = [], {}

    def take(t, why):
        if t["name"] not in reasons and len(chosen) < cfg["limit"]:
            chosen.append(t)
            reasons[t["name"]] = why

    eligible = [t for t in pending if flags.get(t["name"], ("",))[0] != "strong"]
    for t in sorted((t for t in eligible if t["due"] and (t["due"] - today).days <= cfg["due_soon_days"]),
                    key=lambda t: (t["due"], t["name"])):
        take(t, "overdue" if t["due"] < today else "due")
    moved = [(moving(t, entries, today, cfg["moving_days"]), t) for t in eligible]
    for d, t in sorted(((d, t) for d, t in moved if d), key=lambda x: (-x[0].toordinal(), x[1]["name"])):
        if sum(1 for w in reasons.values() if w == "moving") < cfg["moving_max"]:
            take(t, "moving")
    rest = [t for t in eligible if not (t["due"] and (t["due"] - today).days > cfg["far_days"])]
    shown = history.get("shown", {})
    for t in sorted(rest, key=lambda t: (shown.get(t["name"], {}).get("last", ""),
                                          t["created"] or today, t["name"])):
        take(t, "waiting")

    new_shown = {}
    for t in pending:
        h = dict(shown.get(t["name"], {}))
        if t["name"] in reasons and h.get("last") != today.isoformat():
            h = {"first": h.get("first", today.isoformat()), "last": today.isoformat(),
                 "times": h.get("times", 0) + 1}
        if h:
            new_shown[t["name"]] = h

    prev_pending = set(history["pending"]) if "pending" in history else None
    now_pending = {t["name"] for t in pending}
    counts = {
        "pending": len(pending),
        "overdue": sum(1 for t in pending if t["due"] and t["due"] < today),
        "due_soon": sum(1 for t in pending
                        if t["due"] and 0 <= (t["due"] - today).days <= cfg["outstanding_due_days"]),
        "older_30": sum(1 for t in pending if age(t) > cfg["old_days"]),
        "new": len(now_pending - prev_pending) if prev_pending is not None else None,
        "closed": len(prev_pending - now_pending) if prev_pending is not None else None,
    }
    today_items = [{
        "task": t["name"],
        "reason": reasons[t["name"]],
        "due": t["due"].isoformat() if t["due"] else None,
        "project": t["project"] or None,
        "age_days": age(t),
        "times": new_shown.get(t["name"], {}).get("times", 1),
        "hint": flags[t["name"]][1] if t["name"] in flags else None,
    } for t in chosen]
    flagged = sorted(flags.items(), key=lambda kv: (kv[1][0] != "strong", kv[0]))
    digest = {
        "schema": 1,
        "for_date": today.isoformat(),
        "github": "skipped" if states is None else "checked",
        "counts": counts,
        "today": today_items,
        "looks_done": [{"task": n, "strength": s, "evidence": e}
                       for n, (s, e) in flagged[:cfg["looks_done_max"]]],
        "looks_done_total": len(flagged),
        "oldest": None,
    }
    if pending:
        o = min(pending, key=lambda t: (t["created"] or today, t["name"]))
        digest["oldest"] = {"task": o["name"], "age_days": age(o)}
    return digest, {"pending": sorted(now_pending), "shown": new_shown}


# --- writing -------------------------------------------------------------------

def when(due, today):
    days = (due - today).days
    if days < 0:
        return f"overdue {-days} day{'s' if days != -1 else ''}"
    return {0: "due today", 1: "due tomorrow"}.get(days, f"due {due.isoformat()}")


def note(digest, today, created, cfg=None):
    cfg = cfg or DEFAULTS

    def line(i):
        bits = []
        if i["due"]:
            bits.append(when(datetime.date.fromisoformat(i["due"]), today))
        elif i["reason"] == "moving":
            bits.append("its project moved this week")
        if i["project"]:
            bits.append(f"[[{i['project']}]]")
        bits.append(f"open {i['age_days']} days")
        if i["times"] > 1:
            bits.append(f"on the list {i['times']} times")
        if i["hint"]:
            bits.append(f"maybe done: {i['hint']}")
        return f"- [[{i['task']}]]: " + ", ".join(bits)

    c = digest["counts"]
    related = (["related:"] + ['  - "{}"'.format(r) for r in cfg["note_related"]]
               if cfg["note_related"] else ["related: []"])
    out = ["---", "type: meta", 'title: "Task Digest"', f"created: {created}",
           f"updated: {today.isoformat()}", "tags: []", "status: active"] + related + [
        "---", "", "# Task Digest", ""] + list(cfg["note_intro"]) + [
        "", f"## Today, {today.isoformat()}", ""]
    out += [line(i) for i in digest["today"]] or ["Nothing pending."]
    out += ["", "## Looks done, close it?", ""]
    if digest["looks_done"]:
        out += [f"- [[{d['task']}]] ({d['strength']}): {d['evidence']}" for d in digest["looks_done"]]
        if digest["looks_done_total"] > len(digest["looks_done"]):
            out.append(f"- and {digest['looks_done_total'] - len(digest['looks_done'])} more")
    else:
        out.append("None found.")
    if digest["github"] == "skipped":
        out.append("\nPull requests were not checked on this run (no GitHub login).")
    out += ["", "## Outstanding", "",
            f"{c['pending']} pending: {c['overdue']} overdue, {c['due_soon']} due within "
            f"{cfg['outstanding_due_days']} days, "
            f"{c['older_30']} open for more than {cfg['old_days']} days."]
    if c["new"] is not None:
        out.append(f"Since the previous run: {c['new']} new, {c['closed']} closed.")
    if digest["oldest"]:
        out.append(f"Open longest: [[{digest['oldest']['task']}]] ({digest['oldest']['age_days']} days).")
    return "\n".join(out) + "\n"


def read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def write(root, digest, history, today, cfg=None):
    cfg = cfg or DEFAULTS
    note_rel = cfg["note_path"]
    note_path = os.path.join(root, *note_rel.split("/"))
    created = today.isoformat()
    if os.path.exists(note_path):
        with open(note_path, encoding="utf-8") as fh:
            created = (frontmatter(fh.read())[0].get("created") or created)
    files = {
        OUT_JSON: json.dumps(digest, indent=1, ensure_ascii=False) + "\n",
        OUT_HISTORY: json.dumps(history, indent=1, ensure_ascii=False, sort_keys=True) + "\n",
        note_rel: note(digest, today, created, cfg),
    }
    for rel, content in files.items():
        p = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
    return list(files)


def git(root, *args, check=True):
    r = subprocess.run(["git", *args], cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       universal_newlines=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:2])} failed: {(r.stderr or r.stdout).strip()[-300:]}")
    return r


def publish(root, paths, today, retries=3, cfg=None):
    """Commit the written files and push them to the configured branch. They are
    written by this job only, so a push refused because the branch moved is
    rebased and tried again."""
    pub = (cfg or DEFAULTS)["publish"]
    remote, branch = pub["remote"], pub["branch"]
    git(root, "add", *paths)
    if git(root, "diff", "--cached", "--quiet", check=False).returncode == 0:
        return "unchanged"
    git(root, "commit", "-q", "-m", pub["message"].format(date=today.isoformat()))
    for attempt in range(retries):
        if git(root, "push", "-q", remote, f"HEAD:refs/heads/{branch}", check=False).returncode == 0:
            return git(root, "rev-parse", "--short", "HEAD").stdout.strip()
        git(root, "fetch", "-q", remote, branch)
        if git(root, "rebase", "-q", f"{remote}/{branch}", check=False).returncode != 0:
            git(root, "rebase", "--abort", check=False)
            raise RuntimeError(f"rebase onto {remote}/{branch} conflicted")
    raise RuntimeError(f"push to {branch} refused {retries} times")


# --- main ----------------------------------------------------------------------

def local_today(tz=""):
    if tz:
        try:
            from zoneinfo import ZoneInfo
            return datetime.datetime.now(ZoneInfo(tz)).date()
        except Exception:  # no tzdata (Windows, slim images): fall back to UTC
            return datetime.datetime.now(datetime.timezone.utc).date()
    return datetime.date.today()


def default_root():
    """The folder above this script when it is a vault (vendored), else the vault found from cwd."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    is_plugin = os.path.isdir(os.path.join(here, ".claude-plugin"))
    if not is_plugin and any(os.path.isdir(os.path.join(here, m)) for m in ("wiki", ".vault-meta")):
        return here
    cur = os.path.abspath(os.getcwd())
    while True:
        if any(os.path.isdir(os.path.join(cur, m)) for m in ("wiki", ".vault-meta")):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            return os.path.abspath(os.getcwd())
        cur = parent


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    # No command is `show`.
    ap.add_argument("command", nargs="?", default="show", choices=["show", "run"])
    ap.add_argument("--root", help="vault root (default: see the module help)")
    ap.add_argument("--today", type=datetime.date.fromisoformat, help="YYYY-MM-DD (default: today)")
    ap.add_argument("--no-github", action="store_true", help="skip the pull request lookup")
    ap.add_argument("--publish", action="store_true", help="with run: commit the files and push")
    ap.add_argument("--json", action="store_true", help="print the digest as JSON")
    ap.add_argument("--write", action="store_true", help="print, and write the files as run does")
    ap.add_argument("--limit", type=int, help="tasks on today's list (config: limit)")
    ap.add_argument("--soon", type=int, help="days that count as due soon (config: due_soon_days)")
    ap.add_argument("--stale", type=int, help="days open that count as old (config: old_days)")
    a = ap.parse_args(argv)
    if a.publish and a.command != "run":
        ap.error("--publish needs run")

    root = os.path.abspath(a.root) if a.root else default_root()
    try:
        cfg = load_config(root)
    except ValueError as exc:
        print("task-digest: " + str(exc), file=sys.stderr)
        return 2
    for flag, key in ((a.limit, "limit"), (a.soon, "due_soon_days"), (a.stale, "old_days")):
        if flag is not None:
            cfg[key] = flag
    today = a.today or local_today(cfg["timezone"])
    tasks = load_tasks(root, cfg)
    pending = [t for t in tasks if t["status"] == "pending"]
    earliest = min((t["created"] for t in pending if t["created"]), default=today)
    entries = log_entries(root, min(earliest, today - datetime.timedelta(days=cfg["moving_days"])))
    states = None if a.no_github else github_states(set().union(*(t["refs"] for t in pending)), cfg=cfg)
    history = read_json(os.path.join(root, *OUT_HISTORY.split("/")))
    digest, new_history = build(tasks, entries, states, today, history, cfg)

    if a.command == "show":
        if a.json:
            print(json.dumps(digest, indent=1, ensure_ascii=False))
        else:
            print(note(digest, today, today.isoformat(), cfg), end="")
        if a.write:
            print("task-digest: wrote " + ", ".join(write(root, digest, new_history, today, cfg)),
                  file=sys.stderr)
        return 0
    paths = write(root, digest, new_history, today, cfg)
    if a.publish:
        try:
            print("task-digest: pushed", publish(root, paths, today, cfg=cfg))
        except RuntimeError as e:
            print(f"task-digest: {e}", file=sys.stderr)
            return 1
    else:
        print("task-digest: wrote " + ", ".join(paths))
    return 0


if __name__ == "__main__":
    sys.exit(main())

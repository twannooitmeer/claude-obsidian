#!/usr/bin/env python3
"""A digest of the task notes: what is open, overdue, old, or looks done.

Session-end task notes (skills/task) are one note per thing left for a
person. A Base shows them to whoever opens Obsidian; this prints the same
picture as text, for a weekly routine or a morning glance.

    python3 task-digest.py                      # Markdown digest to stdout
    python3 task-digest.py --json               # the same as JSON
    python3 task-digest.py --write              # also write wiki/meta/Task Digest.md
    python3 task-digest.py --today 2026-05-04   # pretend it is that day
    python3 task-digest.py --root <vault>

What it reports, all from the notes and wiki/log.md, no model and no network:

  overdue      pending, `due` before today
  due soon     pending, `due` within --soon days (default 7)
  stale        pending and not updated for --stale days (default 30)
  looks done   pending, but a log entry dated on or after the task's
               `created` closes it in so many words ("Closed: [[Task]]",
               "Done: [[Task]]", "[[Task]] is done"), or its `## Outcome` is
               already written. Flagged, never closed: a person decides.
  today        at most --limit tasks to look at first: overdue and due soon
               (soonest first), then the oldest pending

The tasks folder is where `wiki-mode.py route task` puts a task, so a vault
that moves it in .vault-meta/mode.json is followed. Exit 0, or 2 on bad
arguments. Python 3.8 or later, standard library only.
"""
import argparse
import datetime
import importlib.util
import json
import os
import pathlib
import re
import sys

FM_RE = re.compile(r"\A---\n(.*?)\n---\n", re.S)
KEY_RE = re.compile(r"^([A-Za-z_]+):\s*(.*)$")
LINK_RE = re.compile(r"\[\[([^\]|#]+)")
OUTCOME_RE = re.compile(r"^## Outcome[ \t]*\n(.*?)(?=^## |\Z)", re.S | re.M)
LOG_HEAD_RE = re.compile(r"^## \[(\d{4}-\d\d-\d\d)\][^\n]*$", re.M)
CLOSE_LIST_RE = re.compile(
    r"\b(?:closed|done|finished|resolved|completed)(?:\s+as\s+[\w -]{1,30}?)?:\s*"
    r"((?:\[\[[^\]]+\]\](?:,\s*|\s+and\s+)?)+)", re.I)
CLOSED_AFTER = (r"\[\[{}(?:\|[^\]]*)?\]\]\s+(?:is\s+|was\s+)?(?:now\s+)?"
                r"(?:done|closed|finished|resolved|completed)\b")
NOTE = "wiki/meta/Task Digest.md"


def parse_date(s):
    try:
        return datetime.date.fromisoformat(str(s or "").strip().strip("\"'")[:10])
    except ValueError:
        return None


def tasks_folder(root):
    """The folder `wiki-mode.py route task` answers, else wiki/tasks."""
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, "wiki-mode.py")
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
    return "wiki/tasks"


def frontmatter(text):
    m = FM_RE.match(text.replace("\r\n", "\n"))
    if not m:
        return {}, text
    fm = {}
    for line in m.group(1).splitlines():
        km = KEY_RE.match(line)
        if km:
            v = km.group(2).strip()
            fm[km.group(1)] = "" if v in ("null", "~") else v.strip("\"'")
    return fm, text[m.end():]


def load_tasks(root, folder):
    out = []
    d = os.path.join(root, folder)
    if not os.path.isdir(d):
        return out
    for f in sorted(os.listdir(d)):
        if not f.endswith(".md"):
            continue
        with open(os.path.join(d, f), encoding="utf-8") as fh:
            fm, body = frontmatter(fh.read())
        if fm.get("type") != "task":
            continue
        outcome = OUTCOME_RE.search(body.replace("\r\n", "\n"))
        link = LINK_RE.search(fm.get("project", ""))
        out.append({
            "name": f[:-3], "status": fm.get("status", ""),
            "created": parse_date(fm.get("created")), "updated": parse_date(fm.get("updated")),
            "due": parse_date(fm.get("due")), "project": link.group(1).strip() if link else "",
            "outcome": bool(outcome and outcome.group(1).strip()),
        })
    return out


def log_entries(root):
    path = os.path.join(root, "wiki", "log.md")
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    heads = list(LOG_HEAD_RE.finditer(text))
    return [(parse_date(h.group(1)),
             text[h.start():heads[i + 1].start() if i + 1 < len(heads) else len(text)])
            for i, h in enumerate(heads)]


def closed_in_log(task, entries):
    since = task["created"] or datetime.date.min
    name = task["name"].lower()
    for d, text in entries:
        if not d or d < since:
            continue
        for m in CLOSE_LIST_RE.finditer(text):
            if name in [n.strip().lower() for n in LINK_RE.findall(m.group(1))]:
                return d
        if re.search(CLOSED_AFTER.format(re.escape(task["name"])), text, re.I):
            return d
    return None


def digest(root, today, soon=7, stale=30, limit=5):
    folder = tasks_folder(root)
    tasks = load_tasks(root, folder)
    pending = [t for t in tasks if t["status"] == "pending"]
    entries = log_entries(root)

    def row(t, why):
        return {"name": t["name"], "project": t["project"],
                "due": t["due"].isoformat() if t["due"] else "", "why": why}

    overdue = [t for t in pending if t["due"] and t["due"] < today]
    due_soon = [t for t in pending if t["due"] and today <= t["due"] <= today + datetime.timedelta(days=soon)]
    old = [t for t in pending if (t["updated"] or t["created"] or today) <= today - datetime.timedelta(days=stale)]
    looks_done = []
    for t in pending:
        d = closed_in_log(t, entries)
        if d:
            looks_done.append(row(t, "closed in the log on " + d.isoformat()))
        elif t["outcome"]:
            looks_done.append(row(t, "Outcome written, status still pending"))
    flagged = set(r["name"] for r in looks_done)
    first = sorted(overdue + due_soon, key=lambda t: t["due"])
    rest = sorted((t for t in pending if t not in first),
                  key=lambda t: (t["created"] or today, t["name"]))
    pick = [t for t in first + rest if t["name"] not in flagged][:limit]
    return {
        "for_date": today.isoformat(), "folder": folder,
        "counts": {"pending": len(pending), "overdue": len(overdue), "due_soon": len(due_soon),
                   "stale": len(old), "looks_done": len(looks_done)},
        "today": [row(t, "overdue" if t in overdue else "due soon" if t in due_soon else "oldest open")
                  for t in pick],
        "overdue": [row(t, "") for t in sorted(overdue, key=lambda t: t["due"])],
        "looks_done": looks_done,
        "stale": [row(t, "") for t in old],
    }


def markdown(dg):
    c = dg["counts"]
    out = ["# Task digest {}".format(dg["for_date"]), "",
           "{pending} pending: {overdue} overdue, {due_soon} due soon, {stale} stale, "
           "{looks_done} look done.".format(**c), ""]

    def section(title, rows):
        out.extend(["## " + title, ""])
        if not rows:
            out.append("- none")
        for r in rows:
            bits = [b for b in (r["project"] and "[[{}]]".format(r["project"]),
                                r["due"] and "due " + r["due"], r["why"]) if b]
            out.append("- [[{}]]".format(r["name"]) + (" ({})".format(", ".join(bits)) if bits else ""))
        out.append("")

    section("Look at first", dg["today"])
    section("Looks done, close or reopen", dg["looks_done"])
    section("Overdue", dg["overdue"])
    section("Not touched for a while", dg["stale"])
    return "\n".join(out).rstrip("\n") + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Digest of the task notes.")
    ap.add_argument("--root", default=".", help="vault root (default: current folder)")
    ap.add_argument("--today", help="YYYY-MM-DD (default: today)")
    ap.add_argument("--json", action="store_true", help="print JSON instead of Markdown")
    ap.add_argument("--write", action="store_true", help="also write " + NOTE)
    ap.add_argument("--soon", type=int, default=7, help="days that count as due soon")
    ap.add_argument("--stale", type=int, default=30, help="days without an update that count as stale")
    ap.add_argument("--limit", type=int, default=5, help="tasks in 'look at first'")
    a = ap.parse_args(argv)
    today = parse_date(a.today) if a.today else datetime.date.today()
    if today is None:
        print("task-digest.py: --today must be YYYY-MM-DD", file=sys.stderr)
        return 2
    root = os.path.abspath(a.root)
    dg = digest(root, today, a.soon, a.stale, a.limit)
    md = markdown(dg)
    print(json.dumps(dg, indent=2) if a.json else md, end="" if not a.json else "\n")
    if a.write:
        path = os.path.join(root, NOTE)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        head = ("---\ntype: meta\ntitle: \"Task Digest\"\ncreated: {d}\nupdated: {d}\n"
                "tags: []\nstatus: active\n---\n\n").format(d=dg["for_date"])
        with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as fh:
            fh.write(head + md)
        os.replace(path + ".tmp", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())

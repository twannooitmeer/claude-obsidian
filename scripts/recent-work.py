#!/usr/bin/env python3
"""Find work done outside the vault since the last ingest, for the ingest-recent-work skill.

Work on other repositories lands as commits and pull requests there, not in the
vault. This lists them since a watermark and says which project notes already
mention each repository, so a session has somewhere to file the result. It only
reads and prints. The one thing it writes is the watermark, and only when you ask
(`--set-watermark`, after the notes are filed).

Repositories come from `.vault-meta/work-repos.json` (all names invented):

    {
      "repos": [
        {"name": "harbour-app", "path": "~/code/harbour-app", "github": "you/harbour-app"},
        {"name": "dock-tools", "root": "code", "path": "dock-tools"},
        {"name": "remote-only", "github": "you/remote-only"}
      ]
    }

`path` is a local checkout (`~` expanded). With `root`, `path` is relative to that
file root on this device (docs/file-roots.md). `github` is `owner/name`: pull
requests are fetched with `gh` only when `gh` is installed and signed in, and
only for repos that have it. Without a `path`, a repo has no local commits.

    recent-work.py                    # since the last recorded ingest (default: 7 days back)
    recent-work.py --since 2026-01-05
    recent-work.py --days 14 --json
    recent-work.py --set-watermark    # AFTER filing; writes .vault-meta/last-work-ingest.json

Options: --root DIR (vault), --config FILE, --wiki DIR (default: wiki).

Stdlib only, Python 3.8 or later. Tests: tests/test_recent_work.py
"""
import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(".vault-meta", "work-repos.json")
WATERMARK = os.path.join(".vault-meta", "last-work-ingest.json")
MAX_NOTES = 6


def run(cmd, cwd=None):
    """stdout of a command, or None when it fails or is missing."""
    try:
        r = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           universal_newlines=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def stamp(dt):
    """ISO-8601 UTC to the second (a date alone would re-list the same day's work)."""
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def normalise(value):
    """A bare date or a timestamp in, a UTC timestamp out (naive means UTC)."""
    value = value.strip()
    if "T" not in value:
        value += "T00:00:00"
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    dt = datetime.fromisoformat(value)
    return stamp(dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc))


def find_root(start):
    here = os.path.abspath(start)
    while True:
        if any(os.path.isdir(os.path.join(here, m)) for m in ("wiki", ".vault-meta")):
            return here
        parent = os.path.dirname(here)
        if parent == here:
            return os.path.abspath(start)
        here = parent


def read_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def load_file_roots():
    spec = importlib.util.spec_from_file_location("file_roots", os.path.join(HERE, "file-roots.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def repo_path(entry, vault, roots):
    """(local path or None, warning or None) for a config entry."""
    path = entry.get("path")
    if not path:
        return None, None
    if entry.get("root"):
        try:
            base, _ = roots.resolve_root(roots.read_ledger(vault), entry["root"], roots.hostname())
            return roots.join_sub(base, path), None
        except roots.LedgerError as exc:
            return None, "%s: root %r not available here (%s)" % (
                entry.get("name", path), entry["root"], str(exc).split(".")[0])
    return os.path.expanduser(path), None


def local_commits(path, since):
    out = run(["git", "log", "--all", "--since=" + since, "--no-merges",
               "--format=%h%x1f%ad%x1f%s", "--date=short"], cwd=path)
    rows = []
    for line in (out or "").split("\n"):
        parts = line.split("\x1f")
        if len(parts) == 3:
            rows.append({"sha": parts[0], "date": parts[1], "subject": parts[2]})
    return rows


def pull_requests(gh, slug, since):
    """Merged since `since`, plus every open PR, through gh. None when gh fails."""
    rows = []
    for state, extra in (("merged", ["--search", "merged:" + since[:10] + "..*"]), ("open", [])):
        out = run([gh, "pr", "list", "--repo", slug, "--state", state, "--limit", "50",
                   "--json", "number,title,url,createdAt,mergedAt"] + extra)
        if out is None:
            return None
        try:
            data = json.loads(out)
        except ValueError:
            return None
        for pr in data:
            merged = (pr.get("mergedAt") or "")
            if state == "merged" and merged < since[:19]:
                continue  # the search is by day; keep only what is after the watermark
            rows.append({"number": pr.get("number"), "title": pr.get("title"), "state": state,
                         "url": pr.get("url"), "created": (pr.get("createdAt") or "")[:10],
                         "merged": merged[:10] or None})
    return rows


def notes_mentioning(vault, wiki, terms):
    """Wiki notes that mention one of the terms. Project notes first, at most MAX_NOTES."""
    pattern = re.compile(r"(?<![\w-])(" + "|".join(re.escape(t) for t in terms) + r")(?![\w-])",
                         re.IGNORECASE)
    hits = []
    top = os.path.join(vault, wiki)
    for dirpath, dirnames, filenames in os.walk(top):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for fn in sorted(filenames):
            if not fn.endswith(".md"):
                continue
            path = os.path.join(dirpath, fn)
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    text = fh.read()
            except (OSError, UnicodeDecodeError):
                continue
            if not pattern.search(text):
                continue
            head = text.split("\n---", 1)[0] if text.startswith("---") else ""
            is_project = bool(re.search(r"^type:\s*['\"]?project", head, re.M))
            rel = os.path.relpath(path, vault).replace(os.sep, "/")
            if rel in ("wiki/log.md", "wiki/index.md"):
                continue  # these name everything; they say nothing about where to file
            hits.append((not is_project, rel))
    return [rel for _, rel in sorted(hits)][:MAX_NOTES]


def build(vault, config, since, wiki="wiki", use_gh=True):
    report = {"since": since, "repos": [], "warnings": []}
    gh = shutil.which("gh") if use_gh else None
    roots = load_file_roots()
    for entry in config.get("repos", []):
        name = entry.get("name") or entry.get("github") or entry.get("path")
        path, warning = repo_path(entry, vault, roots)
        if warning:
            report["warnings"].append(warning)
        item = {"name": name, "path": path, "github": entry.get("github"), "commits": [],
                "pull_requests": [], "project_notes": []}
        if path:
            if os.path.isdir(os.path.join(path, ".git")) or os.path.isfile(os.path.join(path, ".git")):
                item["commits"] = local_commits(path, since)
            else:
                report["warnings"].append("%s: %s is not a git checkout" % (name, path))
        if entry.get("github") and gh:
            prs = pull_requests(gh, entry["github"], since)
            if prs is None:
                report["warnings"].append("%s: gh could not list pull requests (signed in?)" % name)
            else:
                item["pull_requests"] = prs
        if item["commits"] or item["pull_requests"]:
            terms = [t for t in (name, entry.get("github")) if t]
            item["project_notes"] = notes_mentioning(vault, wiki, terms)
            report["repos"].append(item)
    if use_gh and not gh and any(e.get("github") for e in config.get("repos", [])):
        report["warnings"].append("gh is not installed: pull requests were not listed")
    return report


def render(report):
    lines = ["since %s" % report["since"]]
    if not report["repos"]:
        lines.append("nothing new in the listed repositories")
    for repo in report["repos"]:
        lines.append("")
        lines.append("%s%s" % (repo["name"], " (%s)" % repo["github"] if repo["github"] else ""))
        for pr in repo["pull_requests"]:
            when = ("merged " + pr["merged"]) if pr["state"] == "merged" else "OPEN since " + pr["created"]
            lines.append("  PR #%s %s [%s] %s" % (pr["number"], pr["title"], when, pr["url"]))
        for c in repo["commits"]:
            lines.append("  %s %s %s" % (c["sha"], c["date"], c["subject"]))
        lines.append("  notes: %s" % (", ".join(repo["project_notes"]) or "none mention it yet"))
    for w in report["warnings"]:
        lines.append("")
        lines.append("warning: " + w)
    return "\n".join(lines)


def main(argv):
    ap = argparse.ArgumentParser(description="Commits and PRs since the last ingest.")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--since", help="a date or timestamp, e.g. 2026-01-05 or 2026-01-05T14:00:00+00:00")
    g.add_argument("--days", type=int, help="look back this many days")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--set-watermark", action="store_true",
                    help="record now as the last ingest; run it only AFTER filing")
    ap.add_argument("--no-gh", action="store_true", help="do not list pull requests, even if gh is installed")
    ap.add_argument("--root", help="vault root")
    ap.add_argument("--config", help="repo list (default: %s)" % CONFIG)
    ap.add_argument("--wiki", default="wiki", help="folder of notes to match against")
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    vault = args.root or find_root(os.getcwd())
    mark = os.path.join(vault, WATERMARK)

    if args.set_watermark:
        now = stamp(datetime.now(timezone.utc))
        os.makedirs(os.path.dirname(mark), exist_ok=True)
        with open(mark + ".tmp", "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"last_ingest": now}, fh, indent=2)
            fh.write("\n")
        os.replace(mark + ".tmp", mark)
        print("watermark set to %s" % now)
        return 0

    cfg_path = args.config or os.path.join(vault, CONFIG)
    try:
        config = read_json(cfg_path)
    except (OSError, ValueError) as exc:
        print("recent-work: cannot read %s (%s). Create it; see docs in --help." % (cfg_path, exc),
              file=sys.stderr)
        return 2
    if args.since:
        try:
            since = normalise(args.since)
        except ValueError:
            print("recent-work: cannot read --since %r" % args.since, file=sys.stderr)
            return 2
    elif args.days:
        since = stamp(datetime.now(timezone.utc) - timedelta(days=args.days))
    elif os.path.isfile(mark):
        try:
            since = normalise(read_json(mark)["last_ingest"])
        except (OSError, ValueError, KeyError, AttributeError, TypeError):
            print("recent-work: %s is unreadable; pass --since or --days." % mark, file=sys.stderr)
            return 2
    else:
        since = stamp(datetime.now(timezone.utc) - timedelta(days=7))

    report = build(vault, config, since, args.wiki, not args.no_gh)
    if args.json:
        json.dump(report, sys.stdout, indent=2, ensure_ascii=False)
        print()
    else:
        print(render(report))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

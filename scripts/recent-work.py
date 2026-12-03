#!/usr/bin/env python3
"""Find work done outside the vault since the last ingest, for the ingest-recent-work skill.

Work on other repositories lands as commits and pull requests there, not in the
vault. This lists them since a watermark and says which project notes already
mention each repository, so a session has somewhere to file the result. It only
reads and prints. The one thing it writes is the watermark, and only when you ask
(`--set-watermark`, after the notes are filed).

Which repositories. `.vault-meta/work-repos.json` is optional; every key in it is too (names
below are invented):

    {
      "repos": [
        {"name": "harbour-app", "path": "~/code/harbour-app", "github": "you/harbour-app"},
        {"name": "dock-tools", "root": "code", "path": "dock-tools"},
        {"name": "remote-only", "github": "you/remote-only"}
      ],
      "discover": false,
      "dev_root": "dev-repos",
      "account_prs": false,
      "output": "text",
      "include_merges": false,
      "gh_command": ["gh"],
      "notes_exclude": ["wiki/log.md", "wiki/index.md"],
      "max_depth": 5,
      "skip_dirs": ["node_modules", ".venv", "venv", "vendor", "dist", "build", ".next", "__pycache__"]
    }

* `repos` is a list you keep. `path` is a local checkout (`~` expanded). With `root`, `path` is
  relative to that file root on this device (docs/file-roots.md). `github` is `owner/name`: its
  pull requests are fetched with `gh` when `gh` is installed and signed in. Without a `path`, a
  repo has no local commits.
* Discovery. With no `repos` (or `"discover": true`) every git repository under the file root
  named by `dev_root` (default `dev-repos`) is scanned for commits, nested ones included,
  linked worktrees counted once, the vault itself left out. The root is resolved for this
  device from `.vault-meta/file-roots.json`: this device's own path, and only when the device
  is not registered at all the root's `default`. `max_depth` and `skip_dirs` bound the walk.
* `account_prs` (default: on when discovering, off otherwise) lists the pull requests you
  authored on GitHub across all repositories, merged since the watermark and every open one,
  as the top-level `prs`. This is how work from a session that cannot push to the vault shows up.
* `output` is `text` or `json`, what a bare call prints; `--json` and `--text` override it.
* `include_merges` lists merge commits too. `gh_command` is the command that runs `pr list` and
  `search prs` (default `gh`). `notes_exclude` names the notes left out when looking for the
  notes that mention a repository (a log mentions everything; use `[]` to count it).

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
DEFAULTS = {
    "repos": [],
    "discover": None,          # None: discover when no repos are listed
    "dev_root": "dev-repos",
    "account_prs": None,       # None: on when discovering
    "output": "text",
    "include_merges": False,
    "gh_command": ["gh"],
    "notes_exclude": ["wiki/log.md", "wiki/index.md"],
    "max_depth": 5,
    "skip_dirs": ["node_modules", ".venv", "venv", "vendor", "dist", "build",
                  ".next", "__pycache__"],
}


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


def default_root():
    """The folder above this script when it is a vault (vendored), else the vault found from cwd."""
    here = os.path.dirname(HERE)
    if not os.path.isdir(os.path.join(here, ".claude-plugin")) and any(
            os.path.isdir(os.path.join(here, m)) for m in ("wiki", ".vault-meta")):
        return here
    return find_root(os.getcwd())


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


def local_commits(path, since, merges=False):
    out = run(["git", "log", "--all", "--since=" + since] + ([] if merges else ["--no-merges"])
              + ["--format=%h%x1f%ad%x1f%s", "--date=short"], cwd=path)
    rows = []
    for line in (out or "").split("\n"):
        parts = line.split("\x1f")
        if len(parts) == 3:
            rows.append({"sha": parts[0], "date": parts[1], "subject": parts[2]})
    return rows


def pull_requests(gh, slug, since):
    """Merged since `since`, plus every open PR, through gh (a command list). None when gh fails."""
    gh = list(gh)
    rows = []
    for state, extra in (("merged", ["--search", "merged:" + since[:10] + "..*"]), ("open", [])):
        out = run(gh + ["pr", "list", "--repo", slug, "--state", state, "--limit", "50",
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


def notes_mentioning(vault, wiki, terms, exclude=("wiki/log.md", "wiki/index.md")):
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
            if rel in exclude:
                continue  # a log and an index name everything; they say nothing about where to file
            hits.append((not is_project, rel))
    return [rel for _, rel in sorted(hits)][:MAX_NOTES]


def dev_root(roots, vault, name):
    """(folder or None, warning or None) for the file root that holds the code checkouts.

    This device's own path wins. Only a device that is not registered at all may use the
    root's `default`: on a registered device a missing path means "not used here", and
    another machine's default would be a wrong folder.
    """
    try:
        ledger = roots.read_ledger(vault)
    except roots.LedgerError as exc:
        return None, "%s: file roots unreadable (%s)" % (name, str(exc).split(".")[0])
    paths = (ledger["roots"].get(name) or {}).get("paths") or {}
    host = roots.hostname()
    key, value = roots._ci_get(paths, host)
    if key is not None and value:
        return os.path.expanduser(value), None
    if roots._ci_get(ledger["machines"], host)[0] is None and paths.get("default"):
        return os.path.expanduser(paths["default"]), None
    return None, ("%s root does not resolve on this device; local commits were not scanned. "
                  "Register it in .vault-meta/file-roots.json (docs/file-roots.md)." % name)


def find_git_repos(root, max_depth=5, skip=()):
    """Git repositories under root, nested ones included, one checkout per real repository.

    A tooling repository checked out under another project is its own repository, so the
    walk goes on below a repository instead of stopping at it. A linked worktree shares its
    repository's history and would repeat its commits under another name, so checkouts are
    grouped by their common git dir and one is kept.
    """
    if not root or not os.path.isdir(root):
        return []
    root = os.path.realpath(root)
    skip = set(skip) | {".git"}
    found = []
    for dirpath, dirnames, _ in os.walk(root):
        depth = 0 if dirpath == root else len(os.path.relpath(dirpath, root).split(os.sep))
        if depth >= max_depth:
            dirnames[:] = []
            continue
        dirnames[:] = sorted(d for d in dirnames if d not in skip and not d.startswith("."))
        if os.path.exists(os.path.join(dirpath, ".git")):
            found.append(dirpath)
    by_repo = {}
    for repo in sorted(set(found)):
        common = (run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                      cwd=repo) or "").strip()
        by_repo.setdefault(common or repo, repo)
    return sorted(by_repo.values())


def account_prs(gh, since):
    """Pull requests you authored on any repository: merged since `since`, and every open one.

    Open ones matter most: a session that cannot push to the vault leaves a branch and a
    pull request awaiting review, which a merged-only search would miss. They are returned
    whatever their age. None when gh fails. `mergedAt` is a valid filter here but not an
    output field; a merged request's merge time comes back as closedAt.
    """
    out, seen = [], set()
    for extra, state in ((["--merged-at", since[:10] + "..*"], "merged"), (["--state", "open"], "open")):
        raw = run(list(gh) + ["search", "prs", "--author", "@me"] + extra
                  + ["--limit", "60", "--json", "repository,number,title,closedAt,createdAt,url"])
        if raw is None:
            return None
        try:
            rows = json.loads(raw or "[]")
        except ValueError:
            return None
        for pr in rows:
            if state == "merged" and (pr.get("closedAt") or "") < since[:19]:
                continue  # the search is by day; keep only what is after the watermark
            repo = pr.get("repository") or {}
            name = repo.get("nameWithOwner") or repo.get("name", "")
            if (name, pr.get("number")) in seen:
                continue
            seen.add((name, pr.get("number")))
            out.append({"repo": name, "number": pr.get("number"), "title": pr.get("title"),
                        "state": state, "created": (pr.get("createdAt") or "")[:10],
                        "merged": (pr.get("closedAt") or "")[:10] if state == "merged" else None,
                        "url": pr.get("url")})
    return out


def build(vault, config, since, wiki="wiki", use_gh=True):
    cfg = dict(DEFAULTS)
    cfg.update(config)
    repos = list(cfg["repos"])
    discover = cfg["discover"] if cfg["discover"] is not None else not repos
    want_prs = cfg["account_prs"] if cfg["account_prs"] is not None else discover
    exclude = set(cfg["notes_exclude"])
    report = {"since": since, "prs": [], "repos": [], "warnings": []}
    gh_cmd = list(cfg["gh_command"])
    # Resolve the program to its full path: on Windows CreateProcess does not apply PATHEXT,
    # so a bare "gh" would not start gh.bat or gh.cmd shims that shutil.which finds.
    found = shutil.which(gh_cmd[0]) if use_gh else None
    gh = [found] + gh_cmd[1:] if found else None
    roots = load_file_roots()

    def add(item, entry, name):
        if item["commits"] or item["pull_requests"]:
            terms = [t for t in (name, entry.get("github")) if t]
            item["project_notes"] = notes_mentioning(vault, wiki, terms, exclude)
            report["repos"].append(item)

    listed = set()
    for entry in repos:
        name = entry.get("name") or entry.get("github") or entry.get("path")
        path, warning = repo_path(entry, vault, roots)
        if warning:
            report["warnings"].append(warning)
        item = {"name": name, "path": path, "github": entry.get("github"), "commits": [],
                "pull_requests": [], "project_notes": []}
        if path:
            listed.add(os.path.realpath(path))
            if os.path.isdir(os.path.join(path, ".git")) or os.path.isfile(os.path.join(path, ".git")):
                item["commits"] = local_commits(path, since, cfg["include_merges"])
            else:
                report["warnings"].append("%s: %s is not a git checkout" % (name, path))
        if entry.get("github") and gh:
            prs = pull_requests(gh, entry["github"], since)
            if prs is None:
                report["warnings"].append("%s: gh could not list pull requests (signed in?)" % name)
            else:
                item["pull_requests"] = prs
        add(item, entry, name)

    if discover:
        folder, warning = dev_root(roots, vault, cfg["dev_root"])
        if warning:
            report["warnings"].append(warning)
            if not repos:
                report["warnings"].append(
                    "no repositories to look at: list them in .vault-meta/work-repos.json "
                    "(see recent-work.py --help) or register the %s file root" % cfg["dev_root"])
        me = os.path.realpath(vault)
        for repo in find_git_repos(folder, cfg["max_depth"], cfg["skip_dirs"]):
            real = os.path.realpath(repo)
            if real == me or real in listed:
                continue
            item = {"name": os.path.basename(repo), "path": repo, "github": None,
                    "commits": local_commits(repo, since, cfg["include_merges"]),
                    "pull_requests": [], "project_notes": []}
            add(item, {}, item["name"])

    if want_prs:
        if gh:
            prs = account_prs(gh, since)
            if prs is None:
                report["warnings"].append("gh could not search pull requests (signed in?)")
            else:
                report["prs"] = prs
    if use_gh and not gh and (want_prs or any(e.get("github") for e in repos)):
        report["warnings"].append("gh is not installed: pull requests were not listed")
    return report


def render(report):
    lines = ["since %s" % report["since"]]
    if report.get("prs"):
        lines.append("")
        lines.append("pull requests you authored")
        for pr in report["prs"]:
            when = ("merged " + pr["merged"]) if pr["state"] == "merged" else "OPEN since " + pr["created"]
            lines.append("  %s#%s %s [%s] %s" % (pr["repo"], pr["number"], pr["title"], when, pr["url"]))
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
    ap.add_argument("--text", action="store_true", help="readable output (the default; overrides config)")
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
    vault = os.path.abspath(args.root) if args.root else default_root()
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
    config = {}
    if args.config or os.path.isfile(cfg_path):
        try:
            config = read_json(cfg_path)
            if not isinstance(config, dict):
                raise ValueError("expected a JSON object")
        except (OSError, ValueError) as exc:
            print("recent-work: cannot read %s (%s)." % (cfg_path, exc), file=sys.stderr)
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
    as_json = args.json or (config.get("output") == "json" and not args.text)
    if as_json:
        json.dump(report, sys.stdout, indent=2, ensure_ascii=False)
        print()
    else:
        print(render(report))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""Move closed years out of wiki/log.md into wiki/log/log-<year>.md.

wiki/log.md only grows; a busy vault reaches a megabyte in months. Once the
folds in wiki/folds/ cover every entry of a year, the log itself is no longer
needed in log.md for that year: the folds summarise it and link to the pages.
This script moves such a year's entries, unchanged and newest first, into
wiki/log/log-<year>.md, where search still finds them. The `log-` prefix keeps the
name unique: wikilinks are name-only, and a yearly periodic note is called <year>.

    python3 wiki-log-rotate.py                 # dry run: say what would move
    python3 wiki-log-rotate.py --apply         # move it
    python3 wiki-log-rotate.py --root <vault>  # run from elsewhere

Rules:
  - the current year is never touched (`--today` sets it, for tests);
  - a year moves only when no entry of it is unfolded, as scripts/wiki-fold.py
    counts them (the fold entries themselves count as covered);
  - a year moves whole, or not at all;
  - an entry already in the year file is not written twice, so a second run
    changes nothing, and a run after an interrupted one finishes the job;
  - the year file is written before log.md, so an interruption never loses an
    entry; with --apply, log.md gets one entry saying what moved.

Works with and without git. In a git vault, run it on its own branch and
merge it like any other change: union merge keeps a log entry another branch
added meanwhile.

Exit 0: done or nothing to do. 1: wiki-fold.py not found or log unreadable.
2: bad arguments. Python 3.8 or later, standard library only.
"""
import argparse
import datetime
import importlib.util
import os
import re
import sys

HEAD_RE = re.compile(r"^## \[(\d{4})-\d{2}-\d{2}\]")


def load_fold(here):
    path = os.path.join(here, "wiki-fold.py")
    if not os.path.isfile(path):
        raise SystemExit("wiki-log-rotate.py: needs wiki-fold.py next to it ({})".format(path))
    spec = importlib.util.spec_from_file_location("wiki_fold", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def split_log(text):
    """(head, [(year, line_no, block)]) where head is everything above the first entry."""
    lines = text.split("\n")
    head, entries, cur = [], [], None
    for i, line in enumerate(lines):
        m = HEAD_RE.match(line)
        if m:
            cur = [m.group(1), i + 1, [line]]
            entries.append(cur)
        elif cur is None:
            head.append(line)
        else:
            cur[2].append(line)
    return "\n".join(head), [(y, n, "\n".join(b).rstrip("\n")) for y, n, b in entries]


def year_file_text(year, existing, blocks, today):
    """The year file with `blocks` added, newest first, none twice."""
    if existing is None:
        head = ("---\ntype: meta\ntitle: \"Log {y}\"\ncreated: {t}\nupdated: {t}\n"
                "tags: []\nstatus: mature\nrelated:\n  - \"[[log]]\"\n---\n\n# Log {y}\n\n"
                "The entries of {y}, moved out of [[log]] by `scripts/wiki-log-rotate.py` once "
                "the folds in `wiki/folds/` covered them. Newest first; never edited.\n").format(
                    y=year, t=today)
        old = []
    else:
        head, old = split_log(existing)
        old = [b for _, _, b in old]
        head = re.sub(r"(?m)^updated: .*$", "updated: " + today, head, count=1)
    have = set(b.strip() for b in old)
    new = [b for b in blocks if b.strip() not in have]
    merged = sorted(old + new, key=lambda b: b[4:14], reverse=True)
    return head.rstrip("\n") + "\n\n" + "\n\n".join(merged) + "\n", len(new)


def atomic_write(path, text):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, path)


def plan(root, today, fold):
    log_path = os.path.join(root, "wiki", "log.md")
    with open(log_path, encoding="utf-8") as fh:
        text = fh.read().replace("\r\n", "\n")
    head, entries = split_log(text)
    open_years = {}
    for e in fold.unfolded(root):
        y = e["date"][:4]
        open_years[y] = open_years.get(y, 0) + 1
    years = sorted(set(y for y, _, _ in entries))
    closed = [y for y in years if y < str(today.year)]
    movable = [y for y in closed if y not in open_years]
    waiting = {y: open_years[y] for y in closed if y in open_years}
    return text, head, entries, movable, waiting


def main(argv=None):
    ap = argparse.ArgumentParser(description="Move closed, folded years out of wiki/log.md.")
    ap.add_argument("--root", default=".", help="vault root (default: current folder)")
    ap.add_argument("--apply", action="store_true", help="write; without it, only report")
    ap.add_argument("--today", help="YYYY-MM-DD; the current year is never moved")
    a = ap.parse_args(argv)
    try:
        today = datetime.date.fromisoformat(a.today) if a.today else datetime.date.today()
    except ValueError:
        print("wiki-log-rotate.py: --today must be YYYY-MM-DD", file=sys.stderr)
        return 2
    root = os.path.abspath(a.root)
    fold = load_fold(os.path.dirname(os.path.abspath(__file__)))
    try:
        text, head, entries, movable, waiting = plan(root, today, fold)
    except (OSError, fold.FoldError) as e:
        print("wiki-log-rotate.py: {}".format(e), file=sys.stderr)
        return 1

    for y, n in sorted(waiting.items()):
        print("{}: {} unfolded entr{}, stays in log.md until a fold covers {}".format(
            y, n, "y" if n == 1 else "ies", "it" if n == 1 else "them"))
    if not movable:
        print("nothing to move")
        return 0

    moved = {}
    for y in movable:
        moved[y] = [b for yy, _, b in entries if yy == y]
        print("{}: {} entries -> wiki/log/log-{}.md{}".format(
            y, len(moved[y]), y, "" if a.apply else " (dry run)"))
    if not a.apply:
        print("run again with --apply to move them")
        return 0

    iso = today.isoformat()
    os.makedirs(os.path.join(root, "wiki", "log"), exist_ok=True)
    for y, blocks in moved.items():
        path = os.path.join(root, "wiki", "log", "log-" + y + ".md")
        existing = None
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as fh:
                existing = fh.read().replace("\r\n", "\n")
        out, added = year_file_text(y, existing, blocks, iso)
        atomic_write(path, out)

    keep = [b for yy, _, b in entries if yy not in moved]
    summary = ", ".join("{} entries of {} to wiki/log/log-{}.md".format(len(b), y, y)
                        for y, b in sorted(moved.items()))
    note = ("## [{}] log | Moved closed years out of the log\n"
            "- Moved {}, all covered by folds, by `scripts/wiki-log-rotate.py`.").format(iso, summary)
    body = "\n\n".join([note] + keep)
    top = head.rstrip("\n") + "\n\n" if head.strip() else ""
    atomic_write(os.path.join(root, "wiki", "log.md"), top + body + "\n")
    print("moved: " + summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())

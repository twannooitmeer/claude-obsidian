#!/usr/bin/env python3
"""A git merge driver for wiki/hot.md that merges by thread, not by line.

hot.md is rewritten whole by every session, so git's line merge reports a
conflict whenever two branches both touched it, even when they changed
different threads. Union merge is worse: it splices two versions of the same
line together. This driver reads the file as sections (`## Heading`) of
bullets keyed on their bold name (`- **Name**: ...`) and merges each thread
on its own:

  - a thread changed (or added, or removed) on one side takes that side;
  - a thread changed the same way on both sides is kept once;
  - a thread changed differently on both sides keeps both versions between
    conflict markers, and only then does the driver exit non-zero;
  - the `## Last Updated` section and date-valued frontmatter keys such as
    `updated:` take the newer date (two different lines with the same newest
    date are both kept);
  - anything else (the text before the first section, prose in a section,
    a frontmatter key) is merged as one unit with the same three rules.

Set-up, once per clone (git does not copy config with a repository):

    # .gitattributes
    wiki/hot.md merge=hot

    git config merge.hot.name "hot.md merge by thread"
    git config merge.hot.driver "python3 <path>/hot-merge.py %O %A %B %L"

Without the `git config` lines git ignores the attribute and falls back to
its normal line merge, so the attribute is safe to commit. GitHub's merge
button never runs a custom driver: merge the base branch into your branch
locally first. Full notes: skills/wiki/references/hot-merge.md.

    python3 hot-merge.py BASE OURS THEIRS [MARKER_SIZE]

Writes the result over OURS. Exit 0: merged. 1: at least one thread changed
differently on both sides (markers left in the file). 2: bad arguments.

Python 3.8 or later, standard library only.
"""
import re
import sys

BULLET_RE = re.compile(r"^[-*+] ")
KEY_RE = re.compile(r"^[-*+] \*\*(.+?)\*\*")
DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")
FM_KEY_RE = re.compile(r"^([A-Za-z0-9_-]+):")
NEWEST_SECTIONS = ("last updated",)


# --- parsing -----------------------------------------------------------------

def split_frontmatter(text):
    lines = text.split("\n")
    if lines and lines[0] == "---":
        for i in range(1, len(lines)):
            if lines[i] == "---":
                return lines[1:i], lines[i + 1:]
    return None, lines


def parse_frontmatter(lines):
    """Ordered (key, text) pairs; a list or block value travels with its key."""
    items = []
    for line in lines:
        m = FM_KEY_RE.match(line)
        if m or not items:
            items.append([m.group(1) if m else "", [line]])
        else:
            items[-1][1].append(line)
    return [(k, "\n".join(v)) for k, v in items]


def parse_items(lines):
    """A section body as ordered (key, text) pairs.

    A bullet with a bold name is keyed on that name; any other bullet or
    paragraph is keyed on its own text, so it behaves as a set member.
    Indented and continuation lines travel with the item above them. A blank
    line before an item is remembered in its text as a leading newline."""
    items, cur, blank = [], None, False
    for line in lines:
        if not line.strip():
            blank = True
            continue
        starts = cur is None or BULLET_RE.match(line) or (blank and not line[0].isspace())
        if starts:
            cur = [None, [("\n" if blank and items else "") + line]]
            items.append(cur)
        else:
            cur[1].append(line)
        blank = False
    out, seen = [], {}
    for _, text_lines in items:
        text = "\n".join(text_lines)
        first = text.lstrip("\n").split("\n", 1)[0]
        m = KEY_RE.match(first)
        key = "name:" + m.group(1).strip() if m else "text:" + text.strip()
        seen[key] = seen.get(key, 0) + 1
        if seen[key] > 1:
            key = "{}#{}".format(key, seen[key])
        out.append((key, text))
    return out


def parse(text):
    """{'fm': [(key, text)] or None, 'pre': str, 'sections': [(heading, [(key, text)])]}"""
    fm, body = split_frontmatter(text.replace("\r\n", "\n"))
    while body and body[-1] == "":
        body.pop()
    pre, sections, cur = [], [], None
    for line in body:
        if line.startswith("## "):
            cur = (line.rstrip(), [])
            sections.append(cur)
        elif cur is None:
            pre.append(line)
        else:
            cur[1].append(line)
    return {
        "fm": parse_frontmatter(fm) if fm is not None else None,
        "pre": "\n".join(pre).rstrip("\n"),
        "sections": [(h, parse_items(b)) for h, b in sections],
    }


# --- merging -----------------------------------------------------------------

class Result:
    def __init__(self, marker):
        self.marker = marker
        self.conflicts = 0

    def conflict(self, ours, theirs):
        self.conflicts += 1
        n = self.marker
        lead = "\n" if (ours or theirs or "").startswith("\n") else ""
        return "{}{} ours\n{}\n{}\n{}\n{} theirs".format(
            lead, "<" * n, (ours or "").strip("\n"), "=" * n,
            (theirs or "").strip("\n"), ">" * n)


def norm(s):
    return None if s is None else s.strip()


def three_way(base, ours, theirs, res):
    """One unit: the side that changed wins; both changed differently is a conflict."""
    if norm(ours) == norm(theirs):
        return ours
    if norm(ours) == norm(base):
        return theirs
    if norm(theirs) == norm(base):
        return ours
    return res.conflict(ours, theirs)


def newer_date(base, ours, theirs, res):
    """Both sides give a date: keep the newer one."""
    do = DATE_RE.search(ours or "")
    dt = DATE_RE.search(theirs or "")
    if do and dt and norm(ours) != norm(base) and norm(theirs) != norm(base):
        return ours if do.group(1) >= dt.group(1) else theirs
    return three_way(base, ours, theirs, res)


def merge_keyed(base, ours, theirs, res, unit=three_way):
    """Merge ordered (key, text) lists key by key, keeping ours' order and
    placing a key new on their side after the key it follows there."""
    b, o, t = dict(base), dict(ours), dict(theirs)
    order = [k for k, _ in ours]
    last = None
    for k, _ in theirs:
        if k not in order:
            order.insert(order.index(last) + 1 if last in order else len(order), k)
        last = k
    out = []
    for k in order:
        v = unit(b.get(k), o.get(k), t.get(k), res)
        if v is not None:
            out.append((k, v))
    if out and out[0][1].startswith("\n"):
        out[0] = (out[0][0], out[0][1].lstrip("\n"))
    return out


def newest_items(base, ours, theirs, res):
    """Last Updated: the item(s) with the newest date from either side."""
    if [x for _, x in ours] == [x for _, x in base]:
        return theirs
    if [x for _, x in theirs] == [x for _, x in base]:
        return ours

    def date(text):
        m = DATE_RE.search(text)
        return m.group(1) if m else ""

    pool = ours + [i for i in theirs if i[1].strip() not in [x.strip() for _, x in ours]]
    if not any(date(x) for _, x in pool):
        return merge_keyed(base, ours, theirs, res)
    top = max(date(x) for _, x in pool)
    keep = [(k, x) for k, x in pool if date(x) == top]
    return [(k, x.lstrip("\n")) for k, x in keep]


def merge(base_text, ours_text, theirs_text, marker=7):
    """Returns (merged text, number of conflicts)."""
    res = Result(marker)
    B, O, T = parse(base_text), parse(ours_text), parse(theirs_text)
    parts = []

    if O["fm"] is not None or T["fm"] is not None:
        fm = merge_keyed(B["fm"] or [], O["fm"] or [], T["fm"] or [], res, unit=newer_date)
        parts.append("---\n" + "\n".join(v for _, v in fm) + "\n---")

    pre = three_way(B["pre"], O["pre"], T["pre"], res)
    if pre and pre.strip():
        parts.append(pre.strip("\n"))

    bs, os_, ts = (dict(x["sections"]) for x in (B, O, T))
    order = [h for h, _ in O["sections"]]
    last = None
    for h, _ in T["sections"]:
        if h not in order:
            order.insert(order.index(last) + 1 if last in order else len(order), h)
        last = h
    for h in order:
        bi, oi, ti = bs.get(h, []), os_.get(h), ts.get(h)
        if oi is None or ti is None:
            # A section only one side has: dropped by one side if base had it.
            side = oi if ti is None else ti
            if h in bs and [x for _, x in side] == [x for _, x in bi]:
                continue
            items = side
        elif h.lstrip("# ").strip().lower() in NEWEST_SECTIONS:
            items = newest_items(bi, oi, ti, res)
        else:
            items = merge_keyed(bi, oi, ti, res)
        body = "\n".join(v for _, v in items)
        parts.append(h + ("\n\n" + body if body.strip() else ""))

    return "\n\n".join(parts) + "\n", res.conflicts


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) not in (3, 4, 5):
        print(__doc__.split("\n\n")[0], file=sys.stderr)
        print("usage: hot-merge.py BASE OURS THEIRS [MARKER_SIZE] [PATH]", file=sys.stderr)
        return 2
    marker = 7
    if len(argv) >= 4:
        try:
            marker = int(argv[3])
        except ValueError:
            print("hot-merge.py: marker size must be a number", file=sys.stderr)
            return 2
    texts = []
    for p in argv[:3]:
        with open(p, encoding="utf-8") as fh:
            texts.append(fh.read())
    merged, conflicts = merge(texts[0], texts[1], texts[2], marker)
    with open(argv[1], "w", encoding="utf-8", newline="\n") as fh:
        fh.write(merged)
    if conflicts:
        print("hot-merge.py: {} thread(s) changed differently on both sides; "
              "markers left in the file".format(conflicts), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

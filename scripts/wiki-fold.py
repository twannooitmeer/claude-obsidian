#!/usr/bin/env python3
"""Fold the oldest unfolded wiki/log.md entries into wiki/folds/, unattended.

  python3 wiki-fold.py status                   # backlog and the next batch
  python3 wiki-fold.py prompt --out DIR [-n N]  # write the next N prompts
  python3 wiki-fold.py check DIR/<fold id>.json # check an answer to one
  python3 wiki-fold.py run [--max-folds N]      # fold, with the model
  python3 wiki-fold.py run --answers DIR        # fold, answers from files
  python3 wiki-fold.py run --publish            # ... then branch and pull request

Run from the vault root (the folder that holds wiki/), or pass --root; a copy
kept in the vault's scripts/ also finds the vault from anywhere. Python
3.8 or later, standard library only. Made to be scheduled: see
docs/scheduled-fold.md.

What the script decides, with no model:
  - which entries are unfolded. A fold's `children:` records each entry's
    title, matched against the log headings once wiki links, quotes and
    spacing are normalised. A claim that matches no title is assigned to that
    date's oldest unmatched entry, so the count per date is always "entries
    in the log minus children in the folds";
  - the batch: the 2^k oldest unfolded entries (by date, then log order);
    fewer than that and nothing is folded;
  - the fold id, frontmatter, children, each entry's page, the table, the
    Child Pages list, the index line and the log entry.

What the model writes (JSON, see SCHEMA): one summary per entry, the scope's
themes, the key outcomes, the cross-entry themes and the contradictions, each
citing entry numbers. The script then checks the answer and refuses it,
asking once more with the reasons, when:
  - an entry has no summary, or an outcome or theme cites no entry, or a
    theme fewer than two;
  - a number in it does not occur in the entries it cites ("N concept pages"
    must be in the source);
  - a [[wiki link]] in it is not linked in the entries it cites.

The model is `claude -p` in safe mode with no tools. WIKI_FOLD_MODEL_CMD
overrides it: any command that reads the prompt on stdin and prints the JSON.
Or skip the model: `prompt` writes the prompts, a session answers them, and
`run --answers DIR` folds from those files.

Without git, `run` writes in place. In a git vault, `run --publish` needs a
clean checkout, a remote called origin and the `gh` CLI: it commits the folds
on a new branch `fold/<date>-<sha>`, pushes it and opens a pull request
against --base (default: origin's default branch). It never merges unless
--merge is given; then the merge is pinned to the pushed head commit, and if
the base moved meanwhile it is merged in locally (where log.md's merge=union
applies, which GitHub's merge does not) and tried again, three times in all.
--check-cmd CMD runs CMD in the vault before and after folding and compares which
tests fail (--fail-pattern says how to read them from the output); a failure the
folds add stops the push, one that was already there does not. WIKI_FOLD_MERGE=1
makes --merge the default for unattended runs (--no-merge turns it off).

.vault-meta/fold.json, when the vault has one, sets the defaults of `run`, so a
scheduled command line stays short: base, merge, check_cmd (`{python}` in it is
this Python), fail_pattern, check_only_with_publish and related (extra
[[links]] on every fold page). A flag on the command line wins over the file,
and WIKI_FOLD_MERGE wins over its `merge`. See docs/scheduled-fold.md.

Footprint per run: one model call per fold (about 15 KB of prompt for k=4);
with --publish one push and one or two GitHub API calls. Nothing at all when
there is nothing to fold.

Exit 0: folded, or nothing to fold. 1: a model answer was refused twice, the
model or git failed, or the check got worse. 2: bad arguments.
"""
import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from datetime import date


def atomic_write(path, text):
    """Replace `path` with `text` in one step: a crash or a full disk leaves
    the old file whole. Keeps the file's mode; writes LF."""
    d = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(dir=d, prefix="." + os.path.basename(path) + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        if os.path.exists(path):
            shutil.copymode(path, tmp)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise

DEFAULT_MODEL = "sonnet"
HEAD_RE = re.compile(r"^## \[(\d{4}-\d{2}-\d{2})\]\s*(.*?)\s*$")
FOLD_OP = re.compile(r"^fold\s*\|")
LINK_RE = re.compile(r"\[\[(.+?)\]\]")
NUM_RE = re.compile(r"\d+(?:[.,:]\d+)*")
# An entry id such as E5. The prompt numbers the entries E1..En and forbids them in
# the text; a model that slips is told so, instead of the 5 being read as an invented number.
ENTRY_ID_RE = re.compile(r"\bE\d+\b")

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["themes_in_scope", "summaries", "key_outcomes", "cross_entry_themes",
                 "contradictions"],
    "properties": {
        "themes_in_scope": {"type": "array", "items": {"type": "string"},
                            "minItems": 1, "maxItems": 4},
        "summaries": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["entry", "text"],
            "properties": {"entry": {"type": "integer"}, "text": {"type": "string"}}}},
        "key_outcomes": {"type": "array", "minItems": 3, "maxItems": 7, "items": {
            "type": "object", "additionalProperties": False, "required": ["text", "entries"],
            "properties": {"text": {"type": "string"},
                           "entries": {"type": "array", "items": {"type": "integer"}}}}},
        "cross_entry_themes": {"type": "array", "maxItems": 4, "items": {
            "type": "object", "additionalProperties": False, "required": ["text", "entries"],
            "properties": {"text": {"type": "string"},
                           "entries": {"type": "array", "items": {"type": "integer"}}}}},
        "contradictions": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["text", "entries"],
            "properties": {"text": {"type": "string"},
                           "entries": {"type": "array", "items": {"type": "integer"}}}}},
    },
}


class FoldError(Exception):
    pass


# --- reading the log and the folds -------------------------------------------

def norm_title(s):
    """The comparison form of a title: what a fold's `title:` and the log
    heading agree on once markup is gone."""
    s = s.replace("\\|", "|")
    s = re.sub(r"\[\[([^\]|]+)\|([^\]]+)\]\]", r"\2", s)
    s = re.sub(r"\[\[([^\]]+)\]\]", r"\1", s)
    s = re.sub(r"[*`\"']", "", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def read_log(root):
    """Every non-fold entry, oldest first: date, op, title, body, position."""
    path = os.path.join(root, "wiki", "log.md")
    if not os.path.isfile(path):
        raise FoldError(f"no wiki/log.md under {root}; run from the vault root or pass --root")
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().split("\n")
    entries, cur = [], None
    for i, line in enumerate(lines):
        m = HEAD_RE.match(line)
        if m:
            if cur:
                entries.append(cur)
            rest = m.group(2)
            if FOLD_OP.match(rest):
                cur = None
                continue
            op, title = ("", rest)
            if "|" in rest.split("[[")[0]:
                op, title = (p.strip() for p in rest.split("|", 1))
            cur = {"date": m.group(1), "op": op or "note", "title": title,
                   "heading": line, "body": [], "line": i + 1}
        elif cur is not None:
            if line.startswith("## ") or line.startswith("# "):
                entries.append(cur)
                cur = None
            else:
                cur["body"].append(line)
    if cur:
        entries.append(cur)
    for e in entries:
        e["body"] = "\n".join(e["body"]).strip()
    # The log is newest at the top; within a date, lower in the file is older.
    entries.reverse()
    entries.sort(key=lambda e: e["date"])  # stable: keeps log order per date
    return entries


def unquote_yaml(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] == '"':
        return v[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    if len(v) >= 2 and v[0] == v[-1] == "'":
        return v[1:-1].replace("''", "'")
    return v


def read_fold_children(root):
    """(date, title) of every child of every fold page."""
    folds = os.path.join(root, "wiki", "folds")
    out = []
    if not os.path.isdir(folds):
        return out
    for f in sorted(os.listdir(folds)):
        if not f.endswith(".md"):
            continue
        with open(os.path.join(folds, f), encoding="utf-8") as fh:
            m = re.match(r"^---\n(.*?)\n---\n", fh.read(), re.S)
        if not m:
            continue
        for d, rest in re.findall(r'^  - date: "([\d-]+)"\n((?:    .*\n?)*)', m.group(1) + "\n", re.M):
            t = re.search(r"^    title: (.*)$", rest, re.M)
            out.append((d, unquote_yaml(t.group(1)) if t else ""))
    return out


def unfolded(root):
    """The log entries no fold claims, oldest first.

    By title first. What a date's folds claim beyond the titles they match
    is taken from that date's oldest unmatched entries, so the number left
    per date is always log minus claimed."""
    entries = read_log(root)
    by_date = {}
    for e in entries:
        by_date.setdefault(e["date"], []).append(e)
    spare = {}
    for d, t in read_fold_children(root):
        pool = [e for e in by_date.get(d, []) if not e.get("_folded")]
        n = norm_title(t)
        hit = next((e for e in pool if norm_title(e["title"]) == n), None)
        if hit:
            hit["_folded"] = True
        else:
            spare[d] = spare.get(d, 0) + 1
    for d, k in spare.items():
        for e in by_date.get(d, []):
            if k == 0:
                break
            if not e.get("_folded"):
                e["_folded"] = True
                k -= 1
    return [e for e in entries if not e.get("_folded")]


# --- one batch -----------------------------------------------------------------

def link_target(raw):
    return raw.split("\\|")[0].split("|")[0].split("#")[0].replace("\\", "").strip()


def note_names(root):
    names = set()
    for base in ("wiki", "raw", ".raw", "_templates"):
        for r, dirs, files in os.walk(os.path.join(root, base)):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for f in files:
                names.add((f[:-3] if f.endswith(".md") else f).lower())
    return names


def primary_page(e):
    """The page an entry is about: the first link in its title, else its
    Location line, else the first link in its body."""
    for text in (e["title"],):
        m = LINK_RE.search(text)
        if m:
            return link_target(m.group(1))
    loc = re.search(r"^- Location:\s*`?([^`\n]+?\.md)`?\s*$", e["body"], re.M)
    if loc:
        return os.path.basename(loc.group(1))[:-3]
    m = LINK_RE.search(e["body"])
    return link_target(m.group(1)) if m else ""


def fold_id_for(root, k, batch):
    base = f"fold-k{k}-from-{batch[0]['date']}-to-{max(e['date'] for e in batch)}-n{len(batch)}"
    fid, n = base, 1
    while os.path.exists(os.path.join(root, "wiki", "folds", fid + ".md")):
        n += 1
        fid = f"{base}-pass{n}"
    return fid


def build_prompt(batch, fold_id, errors=None):
    parts = [
        "You are writing the summary parts of a fold page: a rollup of "
        f"{len(batch)} entries from a personal wiki's operations log. The rules are strict, "
        "because a script checks your answer and refuses it otherwise.",
        "",
        "- Extractive only. Every statement comes from the entries it cites. No outside "
        "knowledge, no interpretation the entries do not state.",
        "- A number may appear only if it occurs in an entry you cite. Do not count or add "
        "things up yourself unless the entry states the total.",
        "- A [[wiki link]] may appear only if a cited entry links the same note. Plain "
        "names are fine.",
        "- Cite entries by their number, E1 to E%d, in the `entries` fields (integers). Do not "
        "write dates or entry numbers into the text; the script adds the citations." % len(batch),
        "- Plain, terse English. Never use an em dash; use a comma, a colon or a full stop.",
        "- summaries: exactly one per entry, one sentence of at most 40 words, the most "
        "important concrete fact or change in that entry.",
        "- themes_in_scope: two to four short noun phrases naming what this batch is mostly about.",
        "- key_outcomes: three to seven concrete results (an artefact, a decision, a fix), "
        "each citing the entries it comes from.",
        "- cross_entry_themes: zero to four patterns, each supported by at least two entries. "
        "Leave it empty rather than invent one.",
        "- contradictions: where a later entry corrects or overturns an earlier one, say "
        "both sides and cite both. Empty if none.",
        "",
        "Answer with only the JSON object, no prose and no code fence. Shape:",
        json.dumps({"themes_in_scope": ["..."],
                    "summaries": [{"entry": 1, "text": "..."}],
                    "key_outcomes": [{"text": "...", "entries": [1, 4]}],
                    "cross_entry_themes": [{"text": "...", "entries": [2, 7]}],
                    "contradictions": []}),
        "",
        f"Fold: {fold_id}",
        "",
    ]
    if errors:
        parts += ["Your previous answer was refused for these reasons. Fix every one:", ""]
        parts += [f"- {x}" for x in errors] + [""]
    for i, e in enumerate(batch, 1):
        parts += [f"=== E{i} ===", e["heading"], e["body"], ""]
    return "\n".join(parts)


def entry_text(e):
    return e["heading"] + "\n" + e["body"]


def nums(text):
    return {t.replace(",", "") for t in NUM_RE.findall(ENTRY_ID_RE.sub(" ", text))}


def entry_ids(text):
    return sorted(set(ENTRY_ID_RE.findall(text)), key=lambda x: int(x[1:]))


def links(text):
    return {link_target(x).lower() for x in LINK_RE.findall(text)}


def check_answer(ans, batch):
    """Every reason to refuse the answer; empty when it is usable."""
    errs = []
    if not isinstance(ans, dict):
        return ["the answer is not a JSON object"]
    n = len(batch)
    src_nums = [nums(entry_text(e)) for e in batch]
    src_links = [links(entry_text(e)) for e in batch]

    def check_text(where, text, cited):
        if not isinstance(text, str) or not text.strip():
            errs.append(f"{where}: empty text")
            return
        if "\n" in text.strip():
            errs.append(f"{where}: more than one line")
        for x in entry_ids(text):
            errs.append(f"{where}: entry id {x} in the text; cite entries only in "
                        f"`entries` and describe what the entry did")
        have_n = set().union(*(src_nums[i - 1] for i in cited)) if cited else set()
        for x in sorted(nums(text) - have_n):
            errs.append(f"{where}: the number {x} is in none of the entries it cites "
                        f"({', '.join('E%d' % i for i in cited)})")
        have_l = set().union(*(src_links[i - 1] for i in cited)) if cited else set()
        for x in sorted(links(text) - have_l):
            errs.append(f"{where}: [[{x}]] is linked in none of the entries it cites")

    def cited_ok(where, ids, least):
        if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids):
            errs.append(f"{where}: `entries` must be a list of entry numbers")
            return []
        bad = [i for i in ids if not 1 <= i <= n]
        if bad:
            errs.append(f"{where}: no entry numbered {bad}")
        good = sorted(set(i for i in ids if 1 <= i <= n))
        if len(good) < least:
            errs.append(f"{where}: cites {len(good)} entries, needs at least {least}")
        return good

    themes = ans.get("themes_in_scope")
    if not isinstance(themes, list) or not 1 <= len(themes) <= 4 or \
            not all(isinstance(t, str) and t.strip() for t in themes):
        errs.append("themes_in_scope: one to four non-empty phrases")
    else:
        allnums = set().union(*src_nums)
        for t in themes:
            for x in entry_ids(t):
                errs.append(f"themes_in_scope: entry id {x} in the text; describe "
                            f"what the entry did instead")
            for x in sorted(nums(t) - allnums):
                errs.append(f"themes_in_scope: the number {x} is in no entry")
            for x in sorted(links(t) - set().union(*src_links)):
                errs.append(f"themes_in_scope: [[{x}]] is linked in no entry")

    seen = {}
    for s in ans.get("summaries") or []:
        i = s.get("entry") if isinstance(s, dict) else None
        if not isinstance(i, int) or not 1 <= i <= n:
            errs.append(f"summaries: no entry numbered {i!r}")
            continue
        if i in seen:
            errs.append(f"summaries: E{i} has more than one summary")
        seen[i] = s.get("text")
        check_text(f"summary of E{i}", s.get("text"), [i])
    missing = [i for i in range(1, n + 1) if i not in seen]
    if missing:
        errs.append("summaries: none for " + ", ".join("E%d" % i for i in missing))

    outs = ans.get("key_outcomes")
    if not isinstance(outs, list) or not 3 <= len(outs) <= 7:
        errs.append("key_outcomes: three to seven items")
    for j, o in enumerate(outs or [], 1):
        if not isinstance(o, dict):
            errs.append(f"key outcome {j}: not an object")
            continue
        check_text(f"key outcome {j}", o.get("text"), cited_ok(f"key outcome {j}", o.get("entries"), 1))
    th = ans.get("cross_entry_themes")
    if not isinstance(th, list) or len(th) > 4:
        errs.append("cross_entry_themes: a list of at most four")
    for j, o in enumerate(th or [], 1):
        if not isinstance(o, dict):
            errs.append(f"theme {j}: not an object")
            continue
        check_text(f"theme {j}", o.get("text"), cited_ok(f"theme {j}", o.get("entries"), 2))
    co = ans.get("contradictions")
    if not isinstance(co, list):
        errs.append("contradictions: a list, empty when there are none")
    for j, o in enumerate(co or [], 1):
        if not isinstance(o, dict):
            errs.append(f"contradiction {j}: not an object")
            continue
        check_text(f"contradiction {j}", o.get("text"), cited_ok(f"contradiction {j}", o.get("entries"), 2))
    return errs


# --- rendering -------------------------------------------------------------------

def clean(text):
    text = re.sub("\\s*\u2014\\s*", ", ", text.strip())  # no em dash survives
    return re.sub(r"\s+", " ", text)


def cell(text):
    return clean(text).replace("\\|", "|").replace("|", "\\|")


def plain_title(t):
    t = re.sub(r"\[\[([^\]|]+)(?:\\?\|([^\]]+))?\]\]", lambda m: m.group(2) or m.group(1), t)
    return t


def yq(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def cite(ids, batch):
    ds = sorted({batch[i - 1]["date"] for i in ids})
    word = "entry" if len(ids) == 1 else "entries"
    return f"({word} {', '.join(str(i) for i in ids)}; {', '.join(ds)})"


def render_fold(fid, k, batch, ans, today, names, model, related=None):
    """`related`: extra {note: what it is} links, listed before [[log]] and [[index]]."""
    related = related or {}
    pages = [primary_page(e) for e in batch]
    summ = {s["entry"]: s["text"] for s in ans["summaries"]}
    frm, to = batch[0]["date"], max(e["date"] for e in batch)
    fm = ["---", "type: fold",
          f"title: {yq(f'Fold k{k}: {frm} to {to}, n{len(batch)}' + (' (' + fid.rsplit('-', 1)[1].replace('pass', 'pass ') + ')' if '-pass' in fid else ''))}",
          f"fold_id: {yq(fid)}", f"batch_exponent: {k}", f"entry_count: {len(batch)}",
          "entry_range:", f"  from: {yq(frm)}", f"  to: {yq(to)}",
          f"created: {yq(today)}", f"updated: {yq(today)}",
          "tags:", f'  - "fold/k{k}"', "status: mature",
          f"generator: {yq('scripts/wiki-fold.py, ' + model)}",
          "children:"]
    for e, p in zip(batch, pages):
        fm += [f"  - date: {yq(e['date'])}", f"    op: {yq(e['op'])}", f"    title: {yq(e['title'])}",
               f"    page: {yq('[[' + p + ']]' if p else '')}",
               f"    page_missing: {'false' if p and p.lower() in names else 'true'}"]
    fm += ["related:"] + [f"  - {yq('[[' + n + ']]')}" for n in related]
    fm += ['  - "[[log]]"', '  - "[[index]]"', "---", ""]

    themes = "; ".join(clean(t) for t in ans["themes_in_scope"])
    body = [f"# Fold k{k}: {frm} to {to}, n{len(batch)}", "", "## Scope", "",
            f"Level-{k} fold of the {len(batch)} oldest unfolded log entries, spanning {frm} to {to}, "
            f"written by `scripts/wiki-fold.py` ({model}) and checked by it: every number and link "
            f"below occurs in the entries it cites. Dominant themes: {themes}.", "",
            "## Child Entries", "",
            "| # | Date | Op | Title | Page | Summary (extractive) |",
            "|---|---|---|---|---|---|"]
    for i, (e, p) in enumerate(zip(batch, pages), 1):
        pg = f"[[{p}]]" if p else "source missing"
        body.append(f"| {i} | {e['date']} | {cell(e['op'])} | {cell(plain_title(e['title']))} | {pg} | {cell(summ[i])} |")
    body += ["", "## Key Outcomes", ""]
    body += [f"- {clean(o['text'])} {cite(sorted(set(o['entries'])), batch)}" for o in ans["key_outcomes"]]
    body += ["", "## Cross-entry Themes", ""]
    if ans["cross_entry_themes"]:
        body += [f"- {clean(o['text'])} (supported by {cite(sorted(set(o['entries'])), batch)[1:]}"
                 for o in ans["cross_entry_themes"]]
    else:
        body.append("No cross-entry themes identified; entries are independent within this range.")
    body += ["", "## Contradictions or Corrections", ""]
    if ans["contradictions"]:
        body += [f"- {clean(o['text'])} {cite(sorted(set(o['entries'])), batch)}" for o in ans["contradictions"]]
    else:
        body.append("- None detected.")
    body += ["", "## Child Pages", ""]
    seen = []
    for p in pages:
        if p and p not in seen:
            seen.append(p)
    body += [f"- [[{p}]]" for p in seen]
    body += ["", "## Related", ""] + [f"- [[{n}]]" + (f" - {w}" if w else "") for n, w in related.items()]
    body += ["- [[log]] - source entries", "- [[index]] - vault catalog", ""]
    return "\n".join(fm + body)



def add_to_index(root, fid, k, batch):
    path = os.path.join(root, "wiki", "index.md")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    line = (f"- [[{fid}]]: k{k} rollup of {len(batch)} entries, {batch[0]['date']} to "
            f"{max(e['date'] for e in batch)}")
    if "\n## Folds\n" in text:
        text = text.replace("\n## Folds\n\n", f"\n## Folds\n\n{line}\n", 1) \
            if "\n## Folds\n\n" in text else text.replace("\n## Folds\n", f"\n## Folds\n\n{line}\n", 1)
    else:
        text = text.rstrip("\n") + f"\n\n## Folds\n\n{line}\n"
    atomic_write(path, text)


def add_to_log(root, fid, k, batch, today, left, model):
    path = os.path.join(root, "wiki", "log.md")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    entry = (f"## [{today}] fold | batch-exponent-k{k} rollup of {len(batch)} entries\n"
             f"- Location: wiki/folds/{fid}.md\n"
             f"- Range: {batch[0]['date']} to {max(e['date'] for e in batch)}\n"
             f"- Children: {len(batch)} log entries\n"
             f"- Written by `scripts/wiki-fold.py` ({model}); {left} unfolded entries left after it.\n\n")
    m = re.search(r"^## \[", text, re.M)
    text = text[:m.start()] + entry + text[m.start():] if m else text.rstrip("\n") + "\n\n" + entry
    atomic_write(path, text)


# --- the model -------------------------------------------------------------------

def model_cmd(model):
    env = os.environ.get("WIKI_FOLD_MODEL_CMD")
    if env:
        if os.name == "nt":
            # shlex's POSIX mode eats the backslashes of C:\Python\python.exe; keep them, drop the quotes
            return [t[1:-1] if len(t) > 1 and t[0] == t[-1] and t[0] in "'\"" else t
                    for t in shlex.split(env, posix=False)]
        return shlex.split(env)
    return ["claude", "-p", "--safe-mode", "--model", model, "--no-session-persistence",
            "--tools", "", "--output-format", "json", "--json-schema", json.dumps(SCHEMA)]


def parse_answer(out):
    """The answer object from `claude -p --output-format json`, or from a
    command that printed the object itself."""
    out = out.strip()
    try:
        obj = json.loads(out)
    except json.JSONDecodeError:
        obj = None
    if isinstance(obj, dict) and obj.get("type") == "result":
        if obj.get("is_error"):
            raise FoldError(f"model error: {str(obj.get('result'))[:300]}")
        if isinstance(obj.get("structured_output"), dict):
            return obj["structured_output"]
        out = str(obj.get("result") or "").strip()
        obj = None
    if obj is None:
        out = re.sub(r"^```(?:json)?\s*|\s*```$", "", out)
        try:
            obj = json.loads(out)
        except json.JSONDecodeError as e:
            raise FoldError(f"the model's answer is not JSON: {e}") from e
    return obj


def ask_model(prompt, model, timeout):
    cmd = model_cmd(model)
    with tempfile.TemporaryDirectory() as cwd:  # outside the vault: no CLAUDE.md, no hooks
        try:
            r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=cwd,
                               timeout=timeout, encoding="utf-8", errors="replace")
        except FileNotFoundError as e:
            raise FoldError(f"model command not found: {cmd[0]}") from e
        except subprocess.TimeoutExpired as e:
            raise FoldError(f"model command timed out after {timeout}s") from e
    if r.returncode != 0 and not r.stdout.strip():
        raise FoldError(f"model command exited {r.returncode}: {(r.stderr or '').strip()[-300:]}")
    return parse_answer(r.stdout)


# --- git and GitHub ----------------------------------------------------------------

def sh(args, root, check=True, **kw):
    # shutil.which finds gh.cmd and the like, which CreateProcess does not look for by itself
    args = [shutil.which(args[0]) or args[0]] + list(args[1:])
    r = subprocess.run(args, cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)
    if check and r.returncode != 0:
        raise FoldError(f"{' '.join(args[:3])} failed: {(r.stderr or r.stdout).strip()[-400:]}")
    return r.stdout.strip()


# One failing test per line: unittest ("FAIL: test_x (mod.Class)", "ERROR: ...") or pytest
# ("FAILED tests/a.py::test_x - message"). Group 1 is the test's id. unittest's closing
# "FAILED (failures=2)" is a count, not a test: it would differ whenever the count does.
FAIL_RE = r"^(?:FAIL|ERROR|FAILED)[: ]\s*(?!\()(\S.*?)(?: - .*)?\s*$"
CHECK_FAILED = "(the check itself failed)"


def check_command(cmd):
    """`cmd` with `{python}` replaced by this interpreter, quoted for the shell, so a
    check written once runs the same Python on every platform."""
    if "{python}" not in cmd:
        return cmd
    exe = subprocess.list2cmdline([sys.executable]) if os.name == "nt" else shlex.quote(sys.executable)
    return cmd.replace("{python}", exe)


def failing_checks(root, cmd, pattern=FAIL_RE):
    """The set of failing tests `cmd` (a shell command run in the vault) reports.
    A command that exits non-zero without any line matching `pattern` counts as one
    failure of its own, so a check that cannot name its failures still compares."""
    r = subprocess.run(check_command(cmd), shell=True, cwd=root, capture_output=True, text=True, timeout=600,
                       encoding="utf-8", errors="replace")
    found = set()
    for m in re.finditer(pattern, (r.stdout or "") + "\n" + (r.stderr or ""), re.M):
        found.add(m.group(1) if m.groups() else m.group(0))
    if r.returncode != 0 and not found:
        found = {CHECK_FAILED}
    return found


def default_base(root):
    """origin's default branch, else the branch checked out."""
    ref = sh(["git", "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD"], root, check=False)
    if ref.startswith("origin/"):
        return ref[len("origin/"):]
    cur = sh(["git", "branch", "--show-current"], root)
    if not cur:
        raise FoldError("detached HEAD and no origin/HEAD: pass --base")
    return cur


# What gh says when the base branch requires checks that are still running. It names --auto itself.
WAITS_FOR_CHECKS = re.compile(r"base branch policy|required status check|--auto\b", re.I)


def publish(root, folds, today, base, merge=False, retries=3):
    branch = f"fold/{today}-{sh(['git', 'rev-parse', '--short', 'HEAD'], root)}"
    sh(["git", "switch", "-c", branch], root)
    paths = ["wiki/folds", "wiki/log.md"]
    if os.path.exists(os.path.join(root, "wiki", "index.md")):
        paths.append("wiki/index.md")
    sh(["git", "add"] + paths, root)
    title = (f"Fold the log: {len(folds)} k{folds[0]['k']} rollup{'s' if len(folds) > 1 else ''}, "
             f"{folds[0]['from']} to {folds[-1]['to']}")
    msg = "\n".join([title, ""] + [f"- {f['id']}" for f in folds] +
                    ["", "Written by scripts/wiki-fold.py."])
    sh(["git", "commit", "-q", "-m", msg], root)
    sh(["git", "push", "-q", "origin", f"HEAD:refs/heads/{branch}"], root)
    body = ("Fold by `scripts/wiki-fold.py`: extractive rollups of the oldest unfolded "
            "`wiki/log.md` entries, checked by the script (every number and link occurs in "
            "the entries it cites).\n\n" +
            "\n".join(f"- `wiki/folds/{f['id']}.md` ({f['from']} to {f['to']})" for f in folds) +
            ("\n\nOpened by the script, which merges it, or asks GitHub to once the required checks "
             "pass. If it stays open, a check failed or merging the base branch in hit a conflict."
             if merge else
             "\n\n`wiki/log.md` is merged with `merge=union`, which GitHub's merge button does not "
             "apply: if GitHub reports a conflict in it, merge the base branch into this one locally."))
    url = sh(["gh", "pr", "create", "--base", base, "--head", branch, "--title", title,
              "--body", body], root)
    if not merge:
        return url
    number = url.rstrip("/").rsplit("/", 1)[-1]
    for attempt in range(retries):
        head = sh(["git", "rev-parse", "HEAD"], root)
        r = subprocess.run([shutil.which("gh") or "gh", "pr", "merge", number, "--merge", "--delete-branch",
                            "--match-head-commit", head], cwd=root, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        if r.returncode == 0:
            return url
        if WAITS_FOR_CHECKS.search(r.stderr + r.stdout):
            # The base requires status checks that have not run yet. Ask GitHub to merge when they pass; never --admin.
            sh(["gh", "pr", "merge", number, "--merge", "--delete-branch", "--auto", "--match-head-commit", head], root)
            return url
        if attempt == retries - 1:
            break
        sh(["git", "fetch", "-q", "origin", base], root)
        m = subprocess.run(["git", "merge", "-q", "--no-edit", f"origin/{base}"], cwd=root,
                           capture_output=True, text=True)
        if m.returncode != 0:
            subprocess.run(["git", "merge", "--abort"], cwd=root, capture_output=True)
            raise FoldError(f"{url} left open: merging origin/{base} conflicts")
        sh(["git", "push", "-q", "origin", f"HEAD:refs/heads/{branch}"], root)
    raise FoldError(f"{url} left open: merge refused {retries} times: {(r.stderr or r.stdout).strip()[-300:]}")


# --- commands ----------------------------------------------------------------------

def next_batches(root, k, count):
    left = unfolded(root)
    size = 2 ** k
    return [left[i:i + size] for i in range(0, min(len(left) // size, count) * size, size)], len(left)


def cmd_status(a):
    left = unfolded(a.root)
    size = 2 ** a.k
    print(f"{len(left)} unfolded log entries; a k={a.k} batch is {size}: "
          f"{len(left) // size} full batch{'es' if len(left) // size != 1 else ''} ready.")
    for e in left[:size] if len(left) >= size else []:
        print(f"  {e['date']}  {e['op']:<10} {e['title'][:90]}")
    return 0


def cmd_prompt(a):
    batches, _ = next_batches(a.root, a.k, a.n)
    os.makedirs(a.out, exist_ok=True)
    # Ids as the folds will be named, written one after another.
    taken = set()
    for b in batches:
        fid = fold_id_for(a.root, a.k, b)
        base = fid.split("-pass")[0]
        n = int(fid.split("-pass")[1]) if "-pass" in fid else 1
        while fid in taken:
            n += 1
            fid = f"{base}-pass{n}"
        taken.add(fid)
        with open(os.path.join(a.out, fid + ".prompt.md"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(build_prompt(b, fid))
        with open(os.path.join(a.out, fid + ".batch.json"), "w", encoding="utf-8", newline="\n") as fh:
            json.dump(b, fh, ensure_ascii=False, indent=1)
        print(fid)
    if not batches:
        print("nothing to fold", file=sys.stderr)
    return 0


def cmd_check(a):
    """Check <fold id>.json against the <fold id>.batch.json `prompt` wrote."""
    stem = a.answer[:-5] if a.answer.endswith(".json") else a.answer
    with open(stem + ".batch.json", encoding="utf-8") as fh:
        batch = json.load(fh)
    with open(stem + ".json", encoding="utf-8") as fh:
        try:
            errs = check_answer(parse_answer(fh.read()), batch)
        except FoldError as e:
            errs = [str(e)]
    for x in errs:
        print(x)
    print("ok" if not errs else f"{len(errs)} problem{'s' if len(errs) > 1 else ''}")
    return 1 if errs else 0


# .vault-meta/fold.json: the vault's defaults for `run`, each with the type it must have.
CONFIG = os.path.join(".vault-meta", "fold.json")
CONFIG_KEYS = {"base": str, "merge": bool, "check_cmd": str, "fail_pattern": str,
               "check_only_with_publish": bool, "related": dict}


def load_config(root):
    """The vault's fold.json as a dict ({} when there is none). An unknown key or a
    wrong type is refused, so a typo cannot silently turn a safety check off."""
    path = os.path.join(root, CONFIG)
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            cfg = json.load(fh)
    except ValueError as e:
        raise FoldError(f"{CONFIG}: not valid JSON: {e}")
    if not isinstance(cfg, dict):
        raise FoldError(f"{CONFIG}: must be a JSON object")
    for key, val in cfg.items():
        if key.startswith("_"):
            continue  # "_comment" and the like
        if key not in CONFIG_KEYS:
            raise FoldError(f"{CONFIG}: unknown key {key!r} (known: {', '.join(sorted(CONFIG_KEYS))})")
        if not isinstance(val, CONFIG_KEYS[key]):
            raise FoldError(f"{CONFIG}: {key} must be a {CONFIG_KEYS[key].__name__}")
    for n, w in cfg.get("related", {}).items():
        if not isinstance(w, str) or "[" in n or "]" in n:
            raise FoldError(f"{CONFIG}: related maps a note name (no brackets) to a short description")
    if "fail_pattern" in cfg:
        try:
            re.compile(cfg["fail_pattern"])
        except re.error as e:
            raise FoldError(f"{CONFIG}: fail_pattern: {e}")
    return cfg


def run_settings(a, cfg):
    """Merge the command line over fold.json over the built-in defaults, onto `a`."""
    if a.base is None:
        a.base = cfg.get("base")
    if a.check_cmd is None:
        a.check_cmd = cfg.get("check_cmd")
    a.check_cmd = a.check_cmd or None  # --check-cmd "" turns a configured check off
    if a.fail_pattern is None:
        a.fail_pattern = cfg.get("fail_pattern", FAIL_RE)
    if a.check_cmd and cfg.get("check_only_with_publish") and not a.publish:
        a.check_cmd = None
    env = os.environ.get("WIKI_FOLD_MERGE")
    if a.no_merge:
        a.merge = False
    elif not a.merge:
        a.merge = env == "1" if env in ("0", "1") else cfg.get("merge", False)
    a.related = cfg.get("related", {})


def cmd_run(a):
    today = a.today or date.today().isoformat()
    if not os.path.isfile(os.path.join(a.root, "wiki", "log.md")):
        raise FoldError(f"no wiki/log.md under {a.root}; run from the vault root or pass --root")
    run_settings(a, load_config(a.root))
    base, failing_before, merge = None, set(), a.merge
    if a.publish:
        if not os.path.exists(os.path.join(a.root, ".git")):
            raise FoldError("--publish needs a git vault; without git, run without it to write in place")
        if sh(["git", "status", "--porcelain"], a.root):
            raise FoldError("the checkout has uncommitted changes; --publish needs a clean one")
        base = a.base or default_base(a.root)
    if a.check_cmd:
        failing_before = failing_checks(a.root, a.check_cmd, a.fail_pattern)
    os.makedirs(os.path.join(a.root, "wiki", "folds"), exist_ok=True)
    names = note_names(a.root)
    folds, failed = [], None
    model = a.model if not a.answers else f"{a.model}, answers from files"
    for _ in range(a.max_folds):
        batches, _ = next_batches(a.root, a.k, 1)
        if not batches:
            break
        b = batches[0]
        fid = fold_id_for(a.root, a.k, b)
        try:
            ans = answer_for(a, b, fid)
        except FoldError as e:
            # The folds already written this run still go out; this one is
            # asked again tomorrow.
            failed = e
            break
        with open(os.path.join(a.root, "wiki", "folds", fid + ".md"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(render_fold(fid, a.k, b, ans, today, names, model, a.related))
        left = len(unfolded(a.root))
        add_to_index(a.root, fid, a.k, b)
        add_to_log(a.root, fid, a.k, b, today, left, model)
        folds.append({"id": fid, "k": a.k, "from": b[0]["date"], "to": max(e["date"] for e in b)})
        print(f"folded {fid}; {left} unfolded left")
    if not folds and not failed:
        print("nothing to fold")
        return 0
    if folds and a.check_cmd:
        new = failing_checks(a.root, a.check_cmd, a.fail_pattern) - failing_before
        if new:
            raise FoldError(f"`{a.check_cmd}` fails more after the folds, nothing published: "
                            + "; ".join(sorted(new)))
    if folds and a.publish:
        print(publish(a.root, folds, today, base, merge=merge))
    if failed:
        raise failed
    return 0


def answer_for(a, b, fid):
    """A checked answer for batch `b`: from the answers folder, or from the
    model, which is asked a second time with the reasons it was refused."""
    errors = None
    for _ in range(1 if a.answers else 2):
        if a.answers:
            p = os.path.join(a.answers, fid + ".json")
            if not os.path.exists(p):
                raise FoldError(f"no answer file {p}")
            with open(p, encoding="utf-8") as fh:
                ans = parse_answer(fh.read())
        else:
            ans = ask_model(build_prompt(b, fid, errors), a.model, a.timeout)
        errors = check_answer(ans, b)
        if not errors:
            return ans
    raise FoldError(f"{fid}: answer refused:\n  " + "\n  ".join(errors[:30]))


def default_root():
    """The working directory when it holds wiki/log.md; else the vault this copy lives in
    as <vault>/scripts/wiki-fold.py; else the working directory (and `run` says so)."""
    here = os.getcwd()
    if os.path.isfile(os.path.join(here, "wiki", "log.md")):
        return here
    vault = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if os.path.isfile(os.path.join(vault, "wiki", "log.md")):
        return vault
    return here


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--root", help="the vault root, the folder that holds wiki/ (default: here, or the "
                   "vault this copy sits in as scripts/wiki-fold.py)")
    p.add_argument("-k", type=int, default=4, help="batch exponent: 2^k entries per fold (default 4)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    pp = sub.add_parser("prompt")
    pp.add_argument("--out", required=True)
    pp.add_argument("-n", type=int, default=1, help="how many batches (default 1)")
    pc = sub.add_parser("check")
    pc.add_argument("answer", help="DIR/<fold id>.json, next to the .batch.json `prompt` wrote")
    pr = sub.add_parser("run")
    pr.add_argument("--max-folds", type=int, default=4)
    pr.add_argument("--model", default=os.environ.get("WIKI_FOLD_MODEL", DEFAULT_MODEL))
    pr.add_argument("--answers", help="read <fold id>.json from this folder instead of asking a model")
    pr.add_argument("--publish", action="store_true", help="git vault: commit on a new branch, push, open a pull request")
    pr.add_argument("--base", help="the pull request's base branch (default: fold.json's base, "
                    "else origin's default branch)")
    pr.add_argument("--merge", action="store_true",
                    help="with --publish: also merge the pull request (WIKI_FOLD_MERGE=1 or fold.json's "
                    "merge makes this the default)")
    pr.add_argument("--no-merge", action="store_true", help="leave the pull request open, whatever the default")
    pr.add_argument("--check-cmd", help="a command that must not start failing tests because of the folds; "
                    "tests that already fail before folding are ignored. {python} is this Python. "
                    "Default: fold.json's check_cmd; \"\" turns it off")
    pr.add_argument("--fail-pattern",
                    help="regex (multiline) that finds one failing test per match in the check's output; "
                    "group 1 is its id (default: fold.json's fail_pattern, else unittest and pytest failure lines)")
    pr.add_argument("--timeout", type=int, default=600)
    pr.add_argument("--today", help=argparse.SUPPRESS)
    a = p.parse_args(argv)
    if not 1 <= a.k <= 6:
        p.error("k must be 1 to 6")
    a.root = a.root or default_root()
    try:
        return {"status": cmd_status, "prompt": cmd_prompt, "check": cmd_check,
                "run": cmd_run}[a.cmd](a)
    except FoldError as e:
        print(f"wiki-fold: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

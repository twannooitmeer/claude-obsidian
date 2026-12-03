#!/usr/bin/env python3
"""vault-doctor.py: the mechanical half of a wiki health check.

Everything a script can decide, a script decides: frontmatter, `type:` against
folder, `status` values, tag rules, file names, links that resolve, alias
collisions, orphans, the hot cache budget and whole HTML attachments. What a
model is for (stale claims, missing cross-references, empty sections) stays
with the wiki-lint skill, which runs this first.

Python 3.8+, standard library only. Read-only: it never writes to the vault.

Usage
-----
  vault-doctor.py [--vault PATH] [--json] [--check a,b] [--skip a,b]
  vault-doctor.py --list-checks

Finding the vault: `--vault`, else `$WIKI_VAULT`, else the nearest directory at
or above the current one holding `.vault-meta/` or `wiki/`.
Exit codes: 0 clean, 1 findings, 2 usage error.

Finding this script (the convention every skill uses)
    python3 "${CLAUDE_PLUGIN_ROOT:-.}/scripts/vault-doctor.py"

Configuration (all optional): `.vault-meta/doctor.json`
-----------------------------------------------------
{
  "scan_roots": ["wiki"],            # where notes live; default wiki/ else the vault
  "exclude": ["wiki/drafts/*"],      # extra globs (vault-relative) left out of scanning
  "required_frontmatter": ["type", "status", "created", "updated", "tags"],
  "statuses": ["seed", "active", "done"],      # canonical status values
  "extra_types": ["meta", "fold"],   # types allowed beyond the mode's routing keys
  "flat_tags_allowed": [],           # tags allowed without a namespace
  "tag_namespaces": [],              # when set, the first segment must be one of these
  "hot_budget_words": 500,
  "html_dirs": ["_attachments"],
  "orphan_exempt": ["wiki/meta/*"]   # extra globs exempt from the orphan check
}

The type-to-folder rule comes from `scripts/wiki-mode.py`, so it follows
`.vault-meta/mode.json` and works in every mode: a note whose `type:` has a
routing key must sit under the deepest routed folder that contains it, and that
folder must route its type.

Allowlist: `.vault-meta/doctor-allow.txt`
-----------------------------------------
One exemption per line: `<check> <glob>` (vault-relative path, `/` separators).
`*` as the check matches every check. `#` starts a comment. An entry that
matches no finding is itself reported (`stale-allow`), so the list cannot rot.
Built in, with no entry needed: `log.md` and everything under `folds/` are
historical records, exempt from the link and alias checks.
"""

import argparse
import fnmatch
import importlib.util
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote

HERE = Path(__file__).resolve().parent

CHECKS = {
    "frontmatter": "required fields present, frontmatter closed",
    "type-folder": "type: sits in the folder its routing key names",
    "status": "status is one of the canonical values",
    "tags": "namespaced tags that do not echo type:",
    "filename": "no characters Windows or Obsidian refuse",
    "unique-name": "one note per file name",
    "dead-link": "wikilinks that resolve",
    "md-link": "Markdown path links that resolve",
    "alias": "an alias names one note only",
    "orphan": "every note has an inbound link",
    "hot-budget": "hot cache within its word budget",
    "html": "HTML attachments are whole documents",
    "stale-allow": "allowlist entries that still match something",
}

DEFAULTS = {
    "required_frontmatter": ["type", "status", "created", "updated", "tags"],
    "statuses": ["seed", "developing", "active", "mature", "evergreen",
                 "planning", "draft", "proposed", "done", "archived",
                 "pending", "resolved", "rejected", "evaluating"],
    "extra_types": ["meta", "fold", "index", "log", "hot", "overview", "dashboard"],
    "flat_tags_allowed": [],
    "tag_namespaces": [],
    "hot_budget_words": 500,
    "html_dirs": ["_attachments"],
    "orphan_exempt": [],
    "exclude": [],
}

SKIP_DIRS = {".git", ".obsidian", ".claude", ".vault-meta", ".trash",
             "node_modules", "_templates", "_attachments"}
CATALOG = {"index", "log", "hot", "overview", "dashboard", "wiki map", "getting-started"}
STRUCTURAL = {"meta", "fold"}
BAD_NAME_CHARS = set(':*?"<>|\\')


# ── helpers ─────────────────────────────────────────────────────────────────

def load_module(filename, name):
    p = HERE / filename
    if not p.is_file():
        return None
    spec = importlib.util.spec_from_file_location(name, str(p))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def rel(path, vault):
    return path.relative_to(vault).as_posix()


def read(path):
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def split_frontmatter(text):
    """(block_lines | None, body, body_first_line, closed)."""
    text = text.lstrip("﻿")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, text, 1, True
    for i in range(1, len(lines)):
        if lines[i].strip() in ("---", "..."):
            return lines[1:i], "\n".join(lines[i + 1:]), i + 2, True
    return lines[1:], "", len(lines) + 1, False


def unquote_scalar(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        return v[1:-1]
    return v


def parse_block(lines):
    """A small YAML subset: scalars, inline lists, block lists. Enough for
    frontmatter; anything fancier is kept as a raw string."""
    out = {}
    key = None
    for raw in lines:
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        m = re.match(r"^([A-Za-z0-9_\-]+)\s*:\s*(.*)$", raw)
        if m and not raw.startswith((" ", "\t")):
            key, val = m.group(1), re.sub(r"\s+#.*$", "", m.group(2)).strip()
            if val.startswith("[") and val.endswith("]"):
                inner = val[1:-1].strip()
                out[key] = [unquote_scalar(x) for x in _split_csv(inner)] if inner else []
            elif val == "":
                out[key] = None
            else:
                out[key] = unquote_scalar(val)
            continue
        m = re.match(r"^\s*-\s+(.*)$", raw)
        if m and key is not None:
            if not isinstance(out.get(key), list):
                out[key] = []
            out[key].append(unquote_scalar(re.sub(r"\s+#.*$", "", m.group(1))))
    return out


def _split_csv(s):
    parts, cur, q = [], "", None
    for ch in s:
        if q:
            cur += ch
            if ch == q:
                q = None
        elif ch in "\"'":
            q = ch
            cur += ch
        elif ch == ",":
            parts.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        parts.append(cur.strip())
    return parts


def as_list(v):
    if v is None:
        return []
    if isinstance(v, list):
        return [str(x) for x in v if str(x).strip()]
    return [x.strip() for x in str(v).split(",") if x.strip()]


def blank_code(text):
    """Replace fenced code, inline code and HTML comments with spaces, keeping
    line numbers, so link patterns inside examples are not read as links."""
    def blank(m):
        return re.sub(r"[^\n]", " ", m.group(0))
    text = re.sub(r"(?ms)^[ \t]*(```|~~~).*?^[ \t]*\1[^\n]*$", blank, text)
    text = re.sub(r"(?s)<!--.*?-->", blank, text)
    text = re.sub(r"`[^`\n]*`", blank, text)
    return text


WIKILINK = re.compile(r"(!?)\[\[([^\]\n]+)\]\]")
MDLINK = re.compile(r"(?<!\!)\[[^\]\n]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")


class Note:
    def __init__(self, path, vault):
        self.path = path
        self.rel = rel(path, vault)
        self.stem = path.stem
        text = read(path)
        block, body, self.body_line, self.closed = split_frontmatter(text)
        self.has_fm = block is not None
        self.fm = parse_block(block) if block else {}
        self.body = body
        self.text = text

    def links(self):
        """Yield (line, kind, target, embed) from the body and frontmatter."""
        text = blank_code(self.text)
        for n, line in enumerate(text.splitlines(), 1):
            for m in WIKILINK.finditer(line):
                yield n, "wiki", m.group(2), bool(m.group(1))
            for m in MDLINK.finditer(line):
                yield n, "md", m.group(1), False


# ── the vault ───────────────────────────────────────────────────────────────

class Vault:
    def __init__(self, root, cfg):
        self.root = root
        self.cfg = cfg
        self.excluded = list(cfg["exclude"])
        raw = self.raw_dir_names()
        self.all_files = []
        self.md = []
        for dirpath, dirs, files in os.walk(str(root)):
            dirs[:] = sorted(d for d in dirs if d not in (".git", ".obsidian", "node_modules", ".claude"))
            for f in sorted(files):
                p = Path(dirpath) / f
                self.all_files.append(p)
                if f.lower().endswith(".md"):
                    self.md.append(p)
        self.raw_dirs = raw
        roots = cfg.get("scan_roots")
        if not roots:
            roots = ["wiki"] if (root / "wiki").is_dir() else ["."]
        self.scan_roots = [r.strip("/") for r in roots]
        self.notes = []
        self.by_rel = {}
        for p in self.md:
            r = rel(p, root)
            n = Note(p, root)
            self.by_rel[r] = n
        for r, n in self.by_rel.items():
            if self.in_scan(r):
                self.notes.append(n)
        self._index()

    def raw_dir_names(self):
        return {"raw", ".raw"}

    def in_scan(self, r):
        parts = r.split("/")
        if parts[0] in self.raw_dirs or any(p in SKIP_DIRS or p.startswith(".") for p in parts[:-1]):
            return False
        if any(fnmatch.fnmatch(r, g) for g in self.excluded):
            return False
        for sr in self.scan_roots:
            if sr in ("", ".") or r == sr or r.startswith(sr + "/"):
                return True
        return False

    def _index(self):
        self.stems = {}
        for p in self.md:
            self.stems.setdefault(p.stem.casefold(), []).append(rel(p, self.root))
        self.names = {}
        for p in self.all_files:
            self.names.setdefault(p.name.casefold(), []).append(rel(p, self.root))
        self.paths = {rel(p, self.root).casefold() for p in self.all_files}

    def resolve_wiki(self, target, embed):
        """The vault-relative path a wikilink points at, or None."""
        t = target.split("|", 1)[0].split("#", 1)[0].strip()
        # `[[Note\|alias]]` is the escaped pipe a link needs inside a table.
        if t.endswith("\\"):
            t = t[:-1].rstrip()
        if not t:
            return "SELF"
        if "{{" in t or "<%" in t:
            return "SELF"
        t = t.replace("\\", "/")
        tl = t.casefold()
        if "/" in t:
            for cand in (tl, tl + ".md"):
                for r in self.paths:
                    if r == cand or r.endswith("/" + cand):
                        return r
            return None
        ext = os.path.splitext(tl)[1]
        # A dot in a note's name ("example.com 2026", "v0.30.5") is not an extension:
        # a note by that whole name wins.
        if ext and ext != ".md" and tl not in self.stems:
            hit = self.names.get(tl)
            return hit[0] if hit else None
        stem = tl[:-3] if tl.endswith(".md") else tl
        hit = self.stems.get(stem)
        if hit:
            return hit[0]
        if embed:
            hit = self.names.get(tl)
            return hit[0] if hit else None
        return None

    def resolve_md(self, target, source):
        t = unquote(target.split("#", 1)[0].split("?", 1)[0]).strip().strip("<>")
        if not t:
            return "SELF"
        if re.match(r"^[a-zA-Z][a-zA-Z0-9+.\-]*:", t) or t.startswith("//"):
            return "EXTERNAL"
        base = self.root if t.startswith("/") else source.path.parent
        p = os.path.normpath(str(base / t.lstrip("/")))
        try:
            rp = Path(p).relative_to(self.root).as_posix()
        except ValueError:
            return None
        if Path(p).exists():
            return rp
        return None


# ── configuration ───────────────────────────────────────────────────────────

def load_config(root):
    cfg = {k: (list(v) if isinstance(v, list) else v) for k, v in DEFAULTS.items()}
    p = root / ".vault-meta" / "doctor.json"
    if p.is_file():
        try:
            user = json.loads(read(p))
            if not isinstance(user, dict):
                raise ValueError("top level is not an object")
        except ValueError as e:
            raise SystemExit("vault-doctor.py: cannot parse {}: {}".format(p, e))
        cfg.update({k: v for k, v in user.items() if not k.startswith("_")})
    return cfg


def load_allow(root):
    p = root / ".vault-meta" / "doctor-allow.txt"
    out = []
    if p.is_file():
        for n, line in enumerate(read(p).splitlines(), 1):
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            bits = line.split(None, 1)
            if len(bits) == 1:
                bits = ["*", bits[0]]
            out.append({"check": bits[0], "glob": bits[1].strip(), "line": n, "hits": 0})
    return out


def route_tables(root):
    """(folder -> set of keys, archive folders) from wiki-mode.py, or None."""
    wm = load_module("wiki-mode.py", "wiki_mode")
    if wm is None:
        return None
    cfg = wm.load_config(root)
    mode = cfg["config"][cfg["mode"]]
    folders = {}
    archive = set()
    for key, r in mode["routes"].items():
        folder = r.get("folder", "")
        for fk, fv in mode["folders"].items():
            folder = folder.replace("{" + fk + "}", fv)
        folder = folder.strip("/")
        if not folder:
            continue
        folders.setdefault(folder, set()).add(key)
        if key == "archive":
            archive.add(folder)
    return cfg["mode"], folders, archive


# ── checks ──────────────────────────────────────────────────────────────────

class Doctor:
    def __init__(self, root):
        self.root = root
        self.cfg = load_config(root)
        self.v = Vault(root, self.cfg)
        self.allow = load_allow(root)
        self.findings = []
        self.mode = None

    def add(self, check, path, msg, line=None):
        self.findings.append({"check": check, "path": path, "line": line, "message": msg})

    def historical(self, rel_path):
        parts = rel_path.split("/")
        return parts[-1].casefold() == "log.md" or "folds" in parts[:-1]

    # frontmatter, status, tags, type-folder
    def check_notes(self, on):
        req = self.cfg["required_frontmatter"]
        statuses = set(self.cfg["statuses"])
        flat_ok = set(t.casefold() for t in self.cfg["flat_tags_allowed"])
        spaces = [s.casefold().strip("/") for s in self.cfg["tag_namespaces"]]
        tables = None
        if "type-folder" in on:
            tables = route_tables(self.root)
            if tables:
                self.mode = tables[0]
        for n in self.v.notes:
            if "frontmatter" in on:
                if not n.has_fm:
                    self.add("frontmatter", n.rel, "no frontmatter block")
                    continue
                if not n.closed:
                    self.add("frontmatter", n.rel, "frontmatter is never closed (no closing ---)")
                    continue
                missing = [k for k in req if k not in n.fm or n.fm[k] in (None, "")
                           and k != "tags"]
                if missing:
                    self.add("frontmatter", n.rel, "missing fields: " + ", ".join(missing))
            if not n.has_fm or not n.closed:
                continue
            typ = n.fm.get("type")
            typ = typ.strip() if isinstance(typ, str) else None
            if "status" in on and n.fm.get("status") not in (None, ""):
                s = n.fm["status"]
                if not isinstance(s, str) or s not in statuses:
                    self.add("status", n.rel, "status {!r} is not canonical (one of: {})".format(
                        s, ", ".join(sorted(statuses))))
            if "tags" in on:
                self.check_tags(n, typ, flat_ok, spaces)
            if tables and typ:
                self.check_type_folder(n, typ, tables)

    def check_tags(self, n, typ, flat_ok, spaces):
        for raw in as_list(n.fm.get("tags")):
            tag = raw.lstrip("#").strip()
            tl = tag.casefold()
            if not tag:
                continue
            if re.search(r"[^\w/\-]", tag, re.UNICODE):
                self.add("tags", n.rel, "tag {!r} has a character Obsidian does not accept".format(tag))
                continue
            if typ and tl == typ.casefold():
                self.add("tags", n.rel, "tag {!r} repeats type: {}; use a namespaced tag".format(tag, typ))
                continue
            if "/" not in tag:
                if tl not in flat_ok:
                    self.add("tags", n.rel, "tag {!r} is not namespaced (domain/...)".format(tag))
                continue
            if spaces and tl.split("/")[0] not in spaces:
                self.add("tags", n.rel, "tag {!r}: namespace not one of {}".format(tag, ", ".join(spaces)))

    def check_type_folder(self, n, typ, tables):
        _, folders, archive = tables
        extra = set(self.cfg["extra_types"]) | STRUCTURAL
        keys = set()
        for ks in folders.values():
            keys |= ks
        if typ in extra:
            return
        if typ not in keys:
            self.add("type-folder", n.rel, "type {!r} has no routing key in mode {} (known: {})".format(
                typ, self.mode, ", ".join(sorted(keys | extra))))
            return
        parent = n.rel.rsplit("/", 1)[0] if "/" in n.rel else ""
        best = None
        for folder in folders:
            if parent == folder or parent.startswith(folder + "/"):
                if best is None or len(folder) > len(best):
                    best = folder
        if best is None:
            where = sorted(f for f, ks in folders.items() if typ in ks)
            self.add("type-folder", n.rel, "type {} belongs under {}".format(typ, " or ".join(where)))
            return
        if best in archive or typ in folders[best]:
            return
        where = sorted(f for f, ks in folders.items() if typ in ks)
        self.add("type-folder", n.rel, "type {} sits in {} (holds {}); it belongs under {}".format(
            typ, best, ", ".join(sorted(folders[best])), " or ".join(where)))

    # names
    def check_names(self, on):
        seen = {}
        for n in self.v.notes:
            if "filename" in on:
                bad = sorted(set(c for c in n.path.name if c in BAD_NAME_CHARS))
                if bad:
                    self.add("filename", n.rel, "file name contains " + " ".join(repr(c) for c in bad))
            seen.setdefault(n.stem.casefold(), []).append(n.rel)
        if "unique-name" in on:
            for stem, paths in sorted(seen.items()):
                if len(paths) > 1:
                    for p in paths:
                        self.add("unique-name", p, "file name is shared with: " +
                                 ", ".join(x for x in paths if x != p))

    # links
    def check_links(self, on):
        inbound = {r: 0 for r in self.v.by_rel}
        for src in self.v.by_rel.values():
            hist = self.historical(src.rel)
            scanned = self.v.in_scan(src.rel)
            for line, kind, target, embed in src.links():
                if kind == "wiki":
                    hit = self.v.resolve_wiki(target, embed)
                    if hit is None:
                        if scanned and not hist and "dead-link" in on:
                            self.add("dead-link", src.rel, "[[{}]] does not resolve".format(
                                target.split("|", 1)[0]), line)
                    elif hit not in ("SELF",) and hit in inbound and hit != src.rel:
                        inbound[hit] += 1
                else:
                    hit = self.v.resolve_md(target, src)
                    if hit is None:
                        if scanned and not hist and "md-link" in on:
                            self.add("md-link", src.rel, "link ({}) points at nothing".format(target), line)
                    elif hit not in ("SELF", "EXTERNAL") and hit in inbound and hit != src.rel:
                        inbound[hit] += 1
        if "orphan" in on:
            exempt = list(self.cfg["orphan_exempt"])
            for n in self.v.notes:
                if inbound.get(n.rel):
                    continue
                if n.stem.casefold() in CATALOG or self.historical(n.rel):
                    continue
                if n.fm.get("type") in STRUCTURAL:
                    continue
                if any(fnmatch.fnmatch(n.rel, g) for g in exempt):
                    continue
                self.add("orphan", n.rel, "no note links here")

    def check_aliases(self):
        owners = {}
        for n in self.v.notes:
            for a in as_list(n.fm.get("aliases")):
                owners.setdefault(a.casefold(), []).append((a, n))
        for key, lst in sorted(owners.items()):
            notes = {n.rel for _, n in lst}
            clash = [r for r in self.v.stems.get(key, []) if r not in notes]
            if len(notes) > 1:
                for a, n in lst:
                    self.add("alias", n.rel, "alias {!r} is also claimed by: {}".format(
                        a, ", ".join(sorted(notes - {n.rel}))))
            elif clash:
                a, n = lst[0]
                self.add("alias", n.rel, "alias {!r} is the name of {}".format(a, clash[0]))

    # hot cache
    def check_hot(self):
        budget = int(self.cfg["hot_budget_words"])
        for n in self.v.notes:
            if n.stem.casefold() == "hot" and n.rel.count("/") <= 1:
                words = len(re.findall(r"\S+", n.body))
                if words > budget:
                    self.add("hot-budget", n.rel, "hot cache is {} words; budget is {}".format(words, budget))

    # html
    def check_html(self):
        dirs = [d.strip("/") for d in self.cfg["html_dirs"]]
        for p in self.v.all_files:
            r = rel(p, self.root)
            if not r.lower().endswith((".html", ".htm")):
                continue
            if not any(r == d or r.startswith(d + "/") for d in dirs):
                continue
            head = read(p)[:4096].lower()
            miss = []
            if not re.match(r"\s*<!doctype html", head.lstrip("﻿")):
                miss.append("<!doctype html>")
            if not re.search(r"<meta[^>]+charset\s*=", head):
                miss.append("<meta charset>")
            if not re.search(r"<html[^>]+lang\s*=", head):
                miss.append("<html lang>")
            if not re.search(r"<meta[^>]+name\s*=\s*[\"']viewport", head):
                miss.append("viewport meta")
            if miss:
                self.add("html", r, "not a whole document, missing: " + ", ".join(miss))

    # driver
    def run(self, only=None, skip=()):
        on = set(CHECKS) - {"stale-allow"}
        if only:
            on = set(only)
        on -= set(skip)
        self.check_notes(on)
        if on & {"filename", "unique-name"}:
            self.check_names(on)
        if on & {"dead-link", "md-link", "orphan"}:
            self.check_links(on)
        if "alias" in on:
            self.check_aliases()
        if "hot-budget" in on:
            self.check_hot()
        if "html" in on:
            self.check_html()
        self.apply_allow(report_stale=(only is None and not skip))
        order = list(CHECKS)
        self.findings.sort(key=lambda f: (f["path"], order.index(f["check"]), f["line"] or 0, f["message"]))
        return self.findings

    def apply_allow(self, report_stale):
        kept = []
        for f in self.findings:
            hit = False
            for a in self.allow:
                if a["check"] in ("*", f["check"]) and fnmatch.fnmatch(f["path"], a["glob"]):
                    a["hits"] += 1
                    hit = True
            if not hit:
                kept.append(f)
        self.findings = kept
        if report_stale:
            for a in self.allow:
                if a["hits"] == 0:
                    self.add("stale-allow", ".vault-meta/doctor-allow.txt",
                             "entry '{} {}' matches no finding; remove it".format(a["check"], a["glob"]),
                             a["line"])


def render_text(d, findings):
    out = []
    for f in findings:
        loc = f["path"] + (":{}".format(f["line"]) if f["line"] else "")
        out.append("{}  [{}] {}".format(loc, f["check"], f["message"]))
    counts = {}
    for f in findings:
        counts[f["check"]] = counts.get(f["check"], 0) + 1
    out.append("")
    out.append("{} notes scanned, {} finding{}{}".format(
        len(d.v.notes), len(findings), "" if len(findings) == 1 else "s",
        (": " + ", ".join("{} {}".format(v, k) for k, v in sorted(counts.items()))) if counts else ""))
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Mechanical health check for a wiki vault.")
    ap.add_argument("--vault")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--check", help="comma-separated checks to run (default: all)")
    ap.add_argument("--skip", help="comma-separated checks to leave out")
    ap.add_argument("--list-checks", action="store_true")
    args = ap.parse_args(argv)
    if args.list_checks:
        for k, v in CHECKS.items():
            print("{:<12} {}".format(k, v))
        return 0
    only = [c.strip() for c in args.check.split(",")] if args.check else None
    skip = [c.strip() for c in args.skip.split(",")] if args.skip else []
    for c in (only or []) + skip:
        if c not in CHECKS:
            print("vault-doctor.py: unknown check {!r}; see --list-checks".format(c), file=sys.stderr)
            return 2
    if args.vault:
        root = Path(args.vault).resolve()
    else:
        wm = load_module("wiki-mode.py", "wiki_mode")
        root = wm.find_vault() if wm else Path.cwd().resolve()
    if not root.is_dir():
        print("vault-doctor.py: no such folder: {}".format(root), file=sys.stderr)
        return 2
    d = Doctor(root)
    findings = d.run(only, skip)
    if args.json:
        counts = {}
        for f in findings:
            counts[f["check"]] = counts.get(f["check"], 0) + 1
        print(json.dumps({"vault": str(root), "mode": d.mode, "notes": len(d.v.notes),
                          "counts": counts, "findings": findings}, indent=2))
    else:
        print(render_text(d, findings))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())

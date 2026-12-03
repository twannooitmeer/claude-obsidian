#!/usr/bin/env python3
"""wiki-mode.py: where does a new note go?

One question, one answer: given a routing key (usually the note's `type:`),
a name and the note's tags, print the vault-relative path the note belongs
at. Every skill that creates a page asks this script instead of hardcoding a
folder.

The vault's conventions are configuration, not code. Folder names, the
destination of each routing key and the optional tag-driven subfolder rules
are read from `.vault-meta/mode.json`; anything it leaves out falls back to
the built-in defaults below. PARA is the default mode.

Finding the vault
-----------------
`--vault PATH`, else `$WIKI_VAULT`, else the nearest directory at or above
the current one that holds `.vault-meta/` or `wiki/`, else the current
directory. The script itself may live in the plugin (installed) or in the
vault's own `scripts/` (vendored); either way it routes for the vault.

Finding this script (the convention every skill uses)
-----------------------------------------------------
    python3 "${CLAUDE_PLUGIN_ROOT:-.}/scripts/wiki-mode.py" ...
Installed as a plugin, CLAUDE_PLUGIN_ROOT points at the plugin. Vendored
into a vault, it is unset and `./scripts/` (the vault root) is used.

CLI
---
  wiki-mode.py route KEY NAME [--tags a,b] [--mode M]   print the path
  wiki-mode.py keys [--mode M]                          list routing keys
  wiki-mode.py folders [--mode M]                       folders to scaffold
  wiki-mode.py raw                                      print the raw folder
  wiki-mode.py get                                      print the mode
  wiki-mode.py config                                   print effective config
  wiki-mode.py set MODE                                 write the mode
  wiki-mode.py id                                       mint a Zettelkasten ID
  wiki-mode.py templates                                list mode templates
    (from the plugin's skills/, else a .claude/skills/ folder beside it or
    in the vault, where vendored skills live)

A routing key is a destination selector. It mostly matches a note's `type:`
(project, concept, synthesis ...), but `session` and `research` are keys
with no frontmatter type of the same name.

Exit codes: 0 ok, 2 unknown routing key or usage error, 3 unknown mode.

mode.json shape (every field optional)
--------------------------------------
{
  "schema_version": 2,
  "mode": "para",
  "raw_folder": "raw",
  "config": {
    "para": {
      "folders": {"projects": "wiki/1. Projects", "resources": "wiki/3. Resources"},
      "routes": {
        "project": {"folder": "{projects}",
                    "subfolders": [{"folder": "work", "tags": ["domain/work"]},
                                   {"folder": "home", "tags": ["domain/home"]}]},
        "recipe":  {"folder": "{resources}/recipes"},
        "goal":    null
      }
    }
  }
}

A route is {"folder", "name", "prefix", "subfolders", "fallback"}:
  folder      destination; `{projects}` etc. expand from `folders`
  name        "title" keeps case and spaces (default), "slug" hyphenates
              and keeps case, "slug-lower" hyphenates and lowercases
  prefix      prepended to the name unless already there ("Research - ")
  subfolders  ordered rules; the first that matches wins (below)
  fallback    subfolder used when rules exist and none matched
  id          true prefixes a Zettelkasten ID (zettelkasten mode)
A route given in mode.json updates the built-in one field by field; null
removes the key.

A subfolder rule is {"folder", "tags", "all", "subfolder_from", "aliases",
"missing"}:
  tags        matches when ANY of these rule tags matches a note tag
  all         matches when EVERY one of these rule tags matches a note tag;
              with both, both must hold. A rule with neither never matches.
              A rule tag matches a note tag that equals it or sits under it
              as a namespace ("domain/home" matches "domain/home/garden");
              written "=client" it matches the tag "client" only, not
              "client/acme".
  subfolder_from  a tag namespace ("client"); the note's tag "client/acme"
              then adds "acme" under the rule's folder. With several such
              tags the first in sorted order that can be used wins.
  aliases     {"tag value": "folder name"} applied to the derived value
  missing     what happens when no derived folder exists on disk yet (the
              router never creates folders):
                "parent" (default) the note goes to the rule's folder and
                         the router warns on stderr (exit 0) that the folder
                         is meant to hold subfolders, not loose notes
                "skip"   the rule does not match; the next rule is tried
                "use"    the derived folder is used although it is absent
              Existence is checked under the vault root, so a library
              caller passes `vault=` to route(); without it no derived
              folder counts as existing.
"""

import argparse
import copy
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent

VALID_MODES = ("para", "generic", "lyt", "zettelkasten")
DEFAULT_MODE = "para"

# Keys every mode answers. A mode may add more (para adds project, area ...).
COMMON_KEYS = ("source", "entity", "concept", "session", "research",
               "synthesis", "question", "comparison")

PARA_DEFAULT = {
    "folders": {
        "projects": "wiki/1. Projects",
        "areas": "wiki/2. Areas",
        "resources": "wiki/3. Resources",
        "archives": "wiki/4. Archives",
        "tasks": "wiki/tasks",
    },
    "routes": {
        "project":    {"folder": "{projects}"},
        "area":       {"folder": "{areas}"},
        "domain":     {"folder": "{areas}"},
        "goal":       {"folder": "{areas}"},
        "decision":   {"folder": "{areas}"},
        "concept":    {"folder": "{resources}/concepts"},
        "entity":     {"folder": "{resources}",
                       "subfolders": [
                           {"folder": "people", "tags": ["person", "people", "contact"]},
                           {"folder": "software", "tags": [
                               "tool", "software", "app", "library", "framework",
                               "service", "product"]},
                       ],
                       "fallback": "incoming"},
        "resource":   {"folder": "{resources}"},
        "source":     {"folder": "{resources}/sources", "name": "slug"},
        "session":    {"folder": "{resources}/sources", "name": "slug"},
        "research":   {"folder": "{resources}/synthesis", "prefix": "Research - "},
        "synthesis":  {"folder": "{resources}/synthesis"},
        "comparison": {"folder": "{resources}/synthesis"},
        "question":   {"folder": "{resources}/questions", "prefix": "Research - "},
        "archive":    {"folder": "{archives}"},
        "task":       {"folder": "{tasks}"},
    },
}

GENERIC_DEFAULT = {
    "folders": {"wiki": "wiki"},
    "routes": {
        "source":     {"folder": "{wiki}/sources", "name": "slug"},
        "entity":     {"folder": "{wiki}/entities"},
        "concept":    {"folder": "{wiki}/concepts"},
        "session":    {"folder": "{wiki}/sessions", "name": "slug"},
        "research":   {"folder": "{wiki}/concepts"},
        "synthesis":  {"folder": "{wiki}/questions"},
        "question":   {"folder": "{wiki}/questions"},
        "comparison": {"folder": "{wiki}/comparisons"},
    },
}

LYT_DEFAULT = {
    "folders": {"notes": "wiki/notes", "mocs": "wiki/mocs"},
    "routes": dict({k: {"folder": "{notes}", "name": "slug"} for k in COMMON_KEYS},
                   moc={"folder": "{mocs}"}),
}

ZETTEL_DEFAULT = {
    "folders": {"root": "wiki"},
    "routes": {k: {"folder": "{root}", "name": "slug", "id": True} for k in COMMON_KEYS},
}

DEFAULTS = {"para": PARA_DEFAULT, "generic": GENERIC_DEFAULT,
            "lyt": LYT_DEFAULT, "zettelkasten": ZETTEL_DEFAULT}

# v1 (upstream v1.8) mode.json keys, still read so an older file keeps working.
LEGACY_FOLDER_KEYS = {
    "para": {"projects_folder": "projects", "areas_folder": "areas",
             "resources_folder": "resources", "archives_folder": "archives"},
    "lyt": {"notes_folder": "notes", "moc_folder": "mocs"},
    "zettelkasten": {"root_folder": "root"},
}
LEGACY_GENERIC_ROUTES = {"sources_folder": ("source",), "entities_folder": ("entity",),
                         "concepts_folder": ("concept", "research"),
                         "sessions_folder": ("session",)}


class UnknownKey(Exception):
    pass


# ── vault and config ────────────────────────────────────────────────────────

def find_vault(explicit=None):
    if explicit:
        return Path(explicit).resolve()
    env = os.environ.get("WIKI_VAULT")
    if env:
        return Path(env).resolve()
    here = Path.cwd().resolve()
    for d in (here,) + tuple(here.parents):
        if (d / ".vault-meta").is_dir() or (d / "wiki").is_dir():
            return d
    return here


def mode_path(vault):
    return vault / ".vault-meta" / "mode.json"


def detect_default_mode(vault):
    """No mode.json: PARA, unless this is an older vault already laid out the
    generic way (wiki/concepts or wiki/entities and no PARA folder)."""
    w = vault / "wiki"
    legacy = (w / "concepts").is_dir() or (w / "entities").is_dir()
    para = any((w / f).is_dir() for f in ("1. Projects", "3. Resources"))
    return "generic" if legacy and not para else DEFAULT_MODE


def read_file_config(vault):
    p = mode_path(vault)
    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("top level is not an object")
        return data
    except (ValueError, OSError) as e:
        print("wiki-mode.py: cannot parse {}: {}; using defaults.".format(p, e),
              file=sys.stderr)
        return None


def merge_mode(mode, user):
    """Built-in defaults for `mode`, updated by the user's section."""
    eff = copy.deepcopy(DEFAULTS[mode])
    if not isinstance(user, dict):
        return eff
    for old, new in LEGACY_FOLDER_KEYS.get(mode, {}).items():
        if isinstance(user.get(old), str):
            eff["folders"][new] = user[old].rstrip("/")
    if mode == "generic":
        for old, keys in LEGACY_GENERIC_ROUTES.items():
            if isinstance(user.get(old), str):
                for k in keys:
                    eff["routes"][k]["folder"] = user[old].rstrip("/")
    for k, v in (user.get("folders") or {}).items():
        if isinstance(v, str):
            eff["folders"][k] = v.rstrip("/")
    for k, v in (user.get("routes") or {}).items():
        if v is None:
            eff["routes"].pop(k, None)
        elif isinstance(v, dict):
            eff["routes"].setdefault(k, {}).update(v)
    return eff


def load_config(vault):
    data = read_file_config(vault) or {}
    mode = data.get("mode") or detect_default_mode(vault)
    if mode not in VALID_MODES:
        print("wiki-mode.py: unknown mode {!r} in mode.json; using {}.".format(
            mode, DEFAULT_MODE), file=sys.stderr)
        mode = DEFAULT_MODE
    user_modes = data.get("config") or {}
    return {
        "schema_version": 2,
        "mode": mode,
        "configured_at": data.get("configured_at"),
        "raw_folder": data.get("raw_folder"),
        "config": {m: merge_mode(m, user_modes.get(m)) for m in VALID_MODES},
    }


def save_mode(vault, mode):
    """Write `mode` into mode.json, keeping every other field the user set."""
    data = read_file_config(vault) or {}
    data["schema_version"] = 2
    data["mode"] = mode
    data["configured_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta = vault / ".vault-meta"
    meta.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="mode.", suffix=".tmp", dir=str(meta))
    try:
        with open(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        os.replace(tmp, str(mode_path(vault)))
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def raw_folder(vault, cfg):
    """`raw_folder` from mode.json, else `raw/` or `.raw/` if one exists,
    else `raw` (the default for a new vault)."""
    if cfg.get("raw_folder"):
        return cfg["raw_folder"].rstrip("/")
    for name in ("raw", ".raw"):
        if (vault / name).is_dir():
            return name
    return "raw"


# ── names ───────────────────────────────────────────────────────────────────

def slugify(name):
    """Hyphenated, case kept, Unicode word characters kept."""
    s = re.sub(r"[^\w\-]+", "-", name, flags=re.UNICODE)
    s = re.sub(r"-+", "-", s).strip("-")
    return s or "untitled"


def safe_name(name):
    """Case and spaces kept; path separators, characters Windows or Obsidian
    refuse in a filename, control characters and a leading dot or hyphen are
    removed, so the name cannot leave its folder or hide."""
    cleaned = re.sub(r'[/\\<>:"|?*\x00-\x1f]+', "", name).strip()
    cleaned = cleaned.lstrip(".-").strip()
    return cleaned or "untitled"


def safe_folder(folder):
    """Drop empty, `.` and `..` segments from a configured folder."""
    parts = [p for p in re.split(r"[/\\]+", folder) if p not in ("", ".", "..")]
    return "/".join(parts)


_last_zettel_id = ""


def mint_zettel_id():
    """YYYYMMDDHHMMSSffffff, UTC. The clock on Windows ticks about every
    15 ms, so two rapid calls can read the same time; a repeat is bumped by
    one so IDs from one process are always distinct and increasing."""
    global _last_zettel_id
    zid = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
    if zid <= _last_zettel_id:
        zid = str(int(_last_zettel_id) + 1).zfill(20)
    _last_zettel_id = zid
    return zid


# ── routing ─────────────────────────────────────────────────────────────────

def tag_matches(rule_tag, tag):
    """A rule tag matches the tag and every tag under it as a namespace;
    written `=tag` it matches that exact tag only."""
    rule_tag = rule_tag.lower().strip()
    if rule_tag.startswith("="):
        return tag == rule_tag[1:].strip().rstrip("/")
    rule_tag = rule_tag.rstrip("/")
    return tag == rule_tag or tag.startswith(rule_tag + "/")


def rule_matches(rule, tags):
    """`tags`: any one must match. `all`: every one must match. A rule with
    neither never matches."""
    any_of = rule.get("tags") or []
    all_of = rule.get("all") or []
    if not any_of and not all_of:
        return False
    if any_of and not any(tag_matches(rt, t) for rt in any_of for t in tags):
        return False
    return all(any(tag_matches(rt, t) for t in tags) for rt in all_of)


def derived_folders(rule, tags):
    """Folder names a `subfolder_from` rule derives from the note's tags, in
    sorted tag order: the first segment under the namespace, mapped through
    `aliases`. `client/acme` gives `acme`."""
    ns = str(rule.get("subfolder_from") or "").lower().strip().strip("/")
    if not ns:
        return []
    aliases = {str(k).lower(): v for k, v in (rule.get("aliases") or {}).items()}
    out = []
    for t in sorted(tags):
        if not t.startswith(ns + "/"):
            continue
        value = t[len(ns) + 1:].split("/")[0]
        name = safe_folder(str(aliases.get(value, value)))
        if name and name not in out:
            out.append(name)
    return out


def pick_subfolder(route, tags, base=None):
    """(subfolder, matched, settled). '' when the route has no rules.

    matched is False when rules exist and none matched (the fallback was
    used). settled is False when the matching rule derives its subfolder from
    a tag (`subfolder_from`) and no derived folder could be used, so the note
    lands in the rule's own folder, which is meant to hold subfolders only.

    `base` is the route's folder on disk (a Path) and is needed to check that
    a derived folder exists; without it no derived folder counts as existing.
    """
    rules = route.get("subfolders") or []
    for rule in rules:
        if not rule_matches(rule, tags):
            continue
        folder = rule.get("folder", "")
        if not rule.get("subfolder_from"):
            return folder, True, True
        missing = rule.get("missing", "parent")
        names = derived_folders(rule, tags)
        if missing == "use" and names:
            return safe_folder(folder + "/" + names[0]), True, True
        for n in names:
            sub = safe_folder(folder + "/" + n)
            if base is not None and (base / sub).is_dir():
                return sub, True, True
        if missing == "skip":
            continue
        return folder, True, False
    if rules:
        return route.get("fallback", ""), False, True
    return "", True, True


def route_folder(mode_cfg, r):
    folder = r.get("folder", "")
    for fk, fv in mode_cfg["folders"].items():
        folder = folder.replace("{" + fk + "}", fv)
    return safe_folder(folder)


def normalise_tags(tags):
    return [t.lower().strip().lstrip("#") for t in tags if t and t.strip()]


def route_detail(mode_cfg, key, name, tags=(), vault=None):
    """(path, matched, settled) for a new note; see pick_subfolder.
    Raises UnknownKey."""
    routes = mode_cfg["routes"]
    if key not in routes:
        raise UnknownKey(key)
    r = routes[key]
    tagset = normalise_tags(tags)
    folder = route_folder(mode_cfg, r)
    base = Path(vault) / folder if vault is not None else None
    sub, matched, settled = pick_subfolder(r, tagset, base)
    if sub:
        folder = safe_folder(folder + "/" + sub)

    title = safe_name(name)
    prefix = r.get("prefix", "")
    if prefix and not title.startswith(prefix):
        title = prefix + title
    style = r.get("name")
    if style == "slug":
        base_name = slugify(title)
    elif style == "slug-lower":
        base_name = slugify(title).lower()
    else:
        base_name = title
    if r.get("id"):
        base_name = mint_zettel_id() + "-" + base_name
    return (folder + "/" if folder else "") + base_name + ".md", matched, settled


def route(mode_cfg, key, name, tags=(), vault=None):
    """Vault-relative path for a new note. Raises UnknownKey. Pass `vault`
    (the vault root) so `subfolder_from` rules can see which folders exist."""
    return route_detail(mode_cfg, key, name, tags, vault)[0]


def scaffold_folders(mode_cfg):
    """Folders a new vault in this mode starts with: every named folder, every
    route destination and every subfolder rule (not fallbacks, which stay
    empty until something lands there)."""
    out = set()
    for v in mode_cfg["folders"].values():
        out.add(safe_folder(v))
    for r in mode_cfg["routes"].values():
        folder = route_folder(mode_cfg, r)
        out.add(folder)
        for rule in r.get("subfolders") or []:
            if rule.get("folder"):
                out.add(safe_folder(folder + "/" + rule["folder"]))
    return sorted(f for f in out if f)


def unmatched_hint(mode_cfg, key, tags):
    r = mode_cfg["routes"].get(key) or {}
    _, matched, _ = pick_subfolder(r, normalise_tags(tags))
    return not matched


def find_templates(vault):
    """(root, templates dir): the plugin's own `skills/`, else skills
    vendored under `.claude/skills/` next to this script's parent, else
    under the vault's `.claude/skills/`. None when none exists."""
    cands = [(PLUGIN_ROOT, PLUGIN_ROOT / "skills"),
             (PLUGIN_ROOT, PLUGIN_ROOT / ".claude" / "skills")]
    if vault is not None:
        cands.append((vault, vault / ".claude" / "skills"))
    for root, skills in cands:
        tdir = skills / "wiki-mode" / "templates"
        if tdir.is_dir():
            return root, tdir
    return None


# ── CLI ─────────────────────────────────────────────────────────────────────

def main(argv=None):
    ap = argparse.ArgumentParser(description="Route a new wiki note to its folder.")
    ap.add_argument("--vault", help="vault root (default: $WIKI_VAULT or found from cwd)")
    sub = ap.add_subparsers(dest="cmd")

    sp = sub.add_parser("route", help="print the path for a new note")
    sp.add_argument("key")
    sp.add_argument("name")
    sp.add_argument("--tags", default="", help="comma-separated tags")
    sp.add_argument("--mode", default=None)

    sk = sub.add_parser("keys", help="list routing keys")
    sk.add_argument("--mode", default=None)

    sf = sub.add_parser("folders", help="list the folders a new vault starts with")
    sf.add_argument("--mode", default=None)
    sub.add_parser("raw", help="print the raw source folder")
    sub.add_parser("get", help="print the current mode")
    sub.add_parser("config", help="print the effective config")
    ss = sub.add_parser("set", help="write the mode to .vault-meta/mode.json")
    ss.add_argument("mode")
    sub.add_parser("id", help="mint a Zettelkasten ID")
    sub.add_parser("templates", help="list per-mode template files")

    args = ap.parse_args(argv)
    if not args.cmd:
        ap.print_usage(sys.stderr)
        return 2

    if args.cmd == "id":
        print(mint_zettel_id())
        return 0

    vault = find_vault(args.vault)

    if args.cmd == "templates":
        found = find_templates(vault)
        if not found:
            print("wiki-mode.py: no wiki-mode/templates folder under {} or a "
                  ".claude/skills/ folder.".format(PLUGIN_ROOT / "skills"), file=sys.stderr)
            return 2
        root, tdir = found
        for f in sorted(tdir.rglob("*.md")):
            print(f.relative_to(root).as_posix())
        return 0

    cfg = load_config(vault)

    mode = getattr(args, "mode", None) if args.cmd in ("route", "keys", "folders") else None
    if args.cmd == "set":
        mode = args.mode
    if mode is not None and mode not in VALID_MODES:
        print("wiki-mode.py: unknown mode {!r}. Modes: {}.".format(
            mode, ", ".join(VALID_MODES)), file=sys.stderr)
        return 3
    mode = mode or cfg["mode"]

    if args.cmd == "get":
        print(cfg["mode"])
        return 0
    if args.cmd == "config":
        print(json.dumps(cfg, indent=2, ensure_ascii=False))
        return 0
    if args.cmd == "raw":
        print(raw_folder(vault, cfg))
        return 0
    if args.cmd == "set":
        save_mode(vault, mode)
        print("mode set: {}".format(mode))
        return 0
    if args.cmd == "folders":
        for f in scaffold_folders(cfg["config"][mode]):
            print(f)
        return 0
    if args.cmd == "keys":
        for k in sorted(cfg["config"][mode]["routes"]):
            print(k)
        return 0

    # route
    mode_cfg = cfg["config"][mode]
    tags = [t for t in args.tags.split(",") if t.strip()]
    try:
        path, matched, settled = route_detail(mode_cfg, args.key, args.name, tags, vault)
        print(path)
    except UnknownKey:
        print("wiki-mode.py: no routing key {!r} in {} mode.\n"
              "Known keys: {}.\n"
              "Decide where this kind of note belongs and add a route for it in "
              ".vault-meta/mode.json; do not hardcode a folder around the refusal."
              .format(args.key, mode, ", ".join(sorted(mode_cfg["routes"]))),
              file=sys.stderr)
        return 2
    if not matched:
        print("wiki-mode.py: no subfolder rule matched these tags; used the "
              "route's fallback. Add a tag or a rule if it belongs elsewhere.",
              file=sys.stderr)
    elif not settled:
        print("wiki-mode.py: no subfolder for this note under {}/. Pick one (an "
              "existing one or a new one) or add a tag that names it; this folder "
              "is meant to hold subfolders, not loose notes.".format(
                  path.rsplit("/", 1)[0]), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())

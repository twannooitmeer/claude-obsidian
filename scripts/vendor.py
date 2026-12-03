#!/usr/bin/env python3
"""
Copy this plugin's skills and helpers into a vault, and keep the copy current
by a three-way merge, so the vault's own edits survive every refresh.

Usage (run from the vault root, or pass --root):
  vendor.py init   [--repo URL_OR_PATH] [--track TRACK] [--name NAME]
  vendor.py check  [--only NAME]
  vendor.py apply  [--only NAME] [--to REF] [--report FILE]
  vendor.py verify [--only NAME]

  init    Copy the plugin's files into the vault at the tracked ref and record
          the commit they came from (`base`) in .claude/skills/upstreams.json.
          A file the vault already has with other content is kept, not
          overwritten, and listed. Exit 0: copied. Exit 1: copied, but some
          files were kept (read the list). Refuses an upstream already recorded.
  check   Has the source moved since `base`? One line per upstream.
          Exit 0: up to date. Exit 10: at least one update available.
  apply   Merge the source's changes since `base` into the vault, write the
          result, and move `base` forward. --to picks a ref instead of the
          tracked one (needs --only). Exit 0: applied cleanly or nothing to do.
          Exit 1: applied, but a person must look: conflicts (left as
          labelled diff3 markers) or flags, both listed in the report.
  verify  No conflict markers left in any vendored path, and every `checks`
          command passes. Exit 0 or 1.

  Any error (network, bad config, a failed git call): exit 2.

TRACK is `branch:<name>` (default `branch:lite`) or `latest-tag` (the highest
vX.Y.Z tag). The plugin's repository also carries the tags of the project it
was forked from, so `latest-tag` is only right once this line tags its own
releases; until then track the branch.

How a file is merged on `apply`:

  base   = the source at the recorded commit
  ours   = the vault's file now
  theirs = the source at the new commit

  source unchanged (base == theirs)            -> leave ours alone
  vault never changed it (ours == base)        -> take theirs
  both changed                                 -> git merge-file --diff3
  added in the source, absent here             -> add
  deleted in the source, unchanged here        -> delete
  deleted in the source, changed here          -> keep ours, FLAG
  changed in the source, deleted here          -> leave deleted, FLAG
  path under `exclude`                         -> never touched; reported
  file only in the vault                       -> never touched

Line endings: a text file that differs from `base` only by CRLF (a Windows
checkout) counts as unchanged, so it is updated rather than merged line by line.

`base` moves forward even when conflicts are left in files: the markers are
relative to the new base, and merging again from the old one would apply the
source's changes twice. `verify` is what stops a conflicted copy from being
used or committed.

Python 3.8+ standard library, and git on PATH. The vault itself needs no git.
"""
import argparse
import datetime
import json
import pathlib
import re
import stat
import subprocess
import sys
import tempfile

CONFIG = ".claude/skills/upstreams.json"
DEFAULT_REPO = "https://github.com/twannooitmeer/claude-obsidian"
DEFAULT_NAME = "obsidian-claude-wiki"
DEFAULT_TRACK = "branch:lite"

# What `init` copies: the skills, the agents they dispatch, every helper the
# skills call (scripts/, the search tool and the page templates), and the licence, which MIT asks
# to travel with the copy. Setup scripts, docs and tests stay in the plugin.
DEFAULT_PATHS = [
    {"from": "skills", "to": ".claude/skills"},
    {"from": "agents", "to": ".claude/agents"},
    {"from": "scripts", "to": "scripts"},
    {"from": "bin/vault-search", "to": "bin/vault-search"},
    {"from": "_templates", "to": "_templates"},
    {"from": "LICENSE", "to": ".claude/skills/LICENSE"},
]
DEFAULT_EXCLUDE = [".claude/skills/upstreams.json"]

ABOUT = ("Where each vendored copy came from, read and updated by scripts/vendor.py. "
         "`base` is the source commit the vault's copy is based on; `apply` three-way "
         "merges the source's changes since `base` into the vault's copy, so local edits "
         "survive, then moves `base` forward. Never edit `base` by hand except to record "
         "a refresh done by hand. `exclude` lists vault paths a refresh never touches. "
         "`hold` (a reason) makes check report and apply skip an upstream.")

# The labels merge-file writes into conflict markers. `verify` looks for
# exactly these, since a bare "=======" is also a Markdown setext heading.
OURS_LABEL = "vault"
MARKER_RE = re.compile(r"^(<<<<<<< vault$|\|\|\|\|\|\|\| source |>>>>>>> source )", re.M)
SEMVER_TAG = re.compile(r"^v?(\d+(?:\.\d+)*)$")
IGNORED_PARTS = {"__pycache__", ".DS_Store"}


class Failure(Exception):
    """An error that ends the run with exit 2."""


def git(*args, cwd=None, binary=False, check=True):
    p = subprocess.run(["git"] + list(args), cwd=cwd, capture_output=True)
    if check and p.returncode != 0:
        raise Failure("git {}: {}".format(" ".join(args), p.stderr.decode(errors="replace").strip()))
    return p.stdout if binary else p.stdout.decode()


# --- the source side ---------------------------------------------------------

class Source:
    """A temporary clone of the plugin's repository, read through git plumbing."""

    def __init__(self, repo, workdir, blobs):
        """blobs=False is enough for `check` (history only) and much smaller
        for a remote; `init` and `apply` need the contents and clone in full."""
        self.dir = pathlib.Path(workdir) / "clone"
        args = ["clone", "--quiet", "--no-checkout"]
        if not blobs and "://" in repo and not repo.startswith("file://"):
            args.append("--filter=blob:none")
        git(*(args + [repo, str(self.dir)]))

    def resolve(self, ref):
        return git("rev-parse", "--verify", ref + "^{commit}", cwd=self.dir).strip()

    def latest_tag(self):
        best = None
        for tag in git("tag", "--list", cwd=self.dir).split():
            m = SEMVER_TAG.match(tag)
            if m:
                key = tuple(int(x) for x in m.group(1).split("."))
                if best is None or key > best[0]:
                    best = (key, tag)
        if best is None:
            raise Failure("no release tag (vX.Y.Z) in the source; track branch:<name> instead")
        return best[1]

    def label(self, sha, branch=None):
        tags = [t for t in git("tag", "--points-at", sha, cwd=self.dir).split() if SEMVER_TAG.match(t)]
        if tags:
            return tags[0]
        return "{}@{}".format(branch, sha[:7]) if branch else sha[:7]

    def relation(self, base, new):
        """'same', 'ahead', 'behind' or 'diverged' (history was rewritten)."""
        if base == new:
            return "same"

        def is_ancestor(a, b):
            return subprocess.run(["git", "merge-base", "--is-ancestor", a, b],
                                  cwd=self.dir, capture_output=True).returncode == 0
        if is_ancestor(base, new):
            return "ahead"
        if is_ancestor(new, base):
            return "behind"
        return "diverged"

    def files(self, rev, path):
        """{relative path: (mode, blob sha)} under `path` at `rev`. A file
        path maps to the key ''. A missing path gives {}."""
        out = git("ls-tree", "-r", "-z", rev, "--", path, cwd=self.dir)
        result = {}
        for entry in filter(None, out.split("\0")):
            meta, full = entry.split("\t", 1)
            mode, kind, sha = meta.split()
            if kind != "blob":
                continue
            if full == path:
                result[""] = (mode, sha)
            elif full.startswith(path.rstrip("/") + "/"):
                result[full[len(path.rstrip("/")) + 1:]] = (mode, sha)
        return result

    def blob(self, sha):
        return git("cat-file", "blob", sha, cwd=self.dir, binary=True)

    def log(self, base, new, limit=60):
        return git("log", "--format=%h %s", "-{}".format(limit), "{}..{}".format(base, new),
                   cwd=self.dir).splitlines()


def target_ref(src, u, to):
    """(ref to move to, branch name when tracking a branch)."""
    if to:
        return to, None
    track = u.get("track", DEFAULT_TRACK)
    if track == "latest-tag":
        return src.latest_tag(), None
    if track.startswith("branch:"):
        branch = track.split(":", 1)[1]
        return "origin/" + branch, branch
    raise Failure("{}: unknown track {!r}; use branch:<name> or latest-tag".format(u["name"], track))


def where(src, u, new):
    rel = src.relation(u["base"], new)
    if rel == "diverged":
        raise Failure("{}: {} and base {} do not descend from one another; the source rewrote "
                      "history. Decide the new base by hand.".format(u["name"], new[:7], u["base"][:7]))
    return rel


# --- files -------------------------------------------------------------------

def is_binary(data):
    return data is not None and b"\0" in data[:8000]


def lf(data):
    """Text with CRLF turned into LF; binary data unchanged."""
    if data is None or is_binary(data):
        return data
    return data.replace(b"\r\n", b"\n")


def merge3(ours, base, theirs, base_label, new_label):
    """(merged bytes, conflict count) from git merge-file --diff3."""
    with tempfile.TemporaryDirectory() as d:
        paths = []
        for name, data in (("ours", ours), ("base", base or b""), ("theirs", theirs)):
            p = pathlib.Path(d) / name
            p.write_bytes(data)
            paths.append(str(p))
        p = subprocess.run(
            ["git", "merge-file", "-p", "--diff3",
             "-L", OURS_LABEL, "-L", "source " + base_label, "-L", "source " + new_label] + paths,
            capture_output=True)
        if p.returncode < 0 or p.returncode > 127:
            raise Failure("git merge-file failed: " + p.stderr.decode(errors="replace").strip())
        return p.stdout, p.returncode


def under(rel, prefixes):
    return any(rel == e or rel.startswith(e.rstrip("/") + "/") for e in prefixes)


def ignored(rel):
    parts = pathlib.PurePosixPath(rel).parts
    return any(p in IGNORED_PARTS for p in parts) or rel.endswith(".pyc")


def write_file(target, data, mode):
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    if mode == "100755":
        target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def walk(u):
    """(source path, vault path) for each mapping."""
    for m in u["paths"]:
        yield m["from"], m["to"]


def plan_and_apply(root, src, u, base, new, base_label, new_label):
    """Compute every outcome first and write only after the whole walk
    succeeded, so a failure halfway never leaves `base` naming the old
    commit over files already changed."""
    ops = []
    out = {k: [] for k in ("updated", "added", "deleted", "merged", "conflicts",
                            "kept_deleted_in_source", "not_recreated", "excluded", "binary")}
    for frm, to in walk(u):
        at_base, at_new = src.files(base, frm), src.files(new, frm)
        for rel in sorted(set(at_base) | set(at_new)):
            vault_rel = to if rel == "" else to + "/" + rel
            if ignored(vault_rel):
                continue
            b, n = at_base.get(rel), at_new.get(rel)
            if b and n and b[1] == n[1]:
                continue  # unchanged in the source
            if under(vault_rel, u.get("exclude", [])):
                out["excluded"].append(vault_rel)
                continue
            target = root / vault_rel
            ours = target.read_bytes() if target.is_file() else None
            b_data = src.blob(b[1]) if b else None
            n_data = src.blob(n[1]) if n else None

            if n is None:  # deleted in the source
                if ours is None:
                    continue
                if lf(ours) == lf(b_data):
                    out["deleted"].append(vault_rel)
                    ops.append((target, None, None))
                else:
                    out["kept_deleted_in_source"].append(vault_rel)
                continue
            if ours is None:
                if b is None:
                    out["added"].append(vault_rel)
                    ops.append((target, n_data, n[0]))
                else:
                    out["not_recreated"].append(vault_rel)
                continue
            if lf(ours) == lf(n_data):
                continue  # already what the source has now
            if b is not None and lf(ours) == lf(b_data):
                out["updated"].append(vault_rel)
                ops.append((target, n_data, n[0]))
                continue
            # Both sides changed it, or both added it differently.
            if is_binary(ours) or is_binary(n_data) or is_binary(b_data):
                out["binary"].append(vault_rel)
                continue
            merged, conflicts = merge3(lf(ours), b_data, n_data, base_label, new_label)
            (out["conflicts"] if conflicts else out["merged"]).append(vault_rel)
            ops.append((target, merged, None))
    for target, data, mode in ops:
        if data is None:
            target.unlink()
        else:
            write_file(target, data, mode)
    return out


# --- config ------------------------------------------------------------------

def read_config(path):
    if not path.is_file():
        raise Failure("no {}; run `vendor.py init` first".format(path))
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        raise Failure("{}: not valid JSON ({})".format(path, e))
    if not isinstance(cfg.get("upstreams"), list):
        raise Failure("{}: no `upstreams` list".format(path))
    return cfg


def write_config(path, cfg):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def select(cfg, only):
    ups = cfg["upstreams"]
    if only:
        ups = [u for u in ups if u.get("name") == only]
        if not ups:
            raise Failure("no upstream named {!r}".format(only))
    return ups


def run_checks(root, u):
    results = []
    for chk in u.get("checks", []):
        if "run" not in chk:
            continue
        try:
            p = subprocess.run(chk["run"], cwd=str(root), capture_output=True, text=True)
        except OSError as e:
            results.append((" ".join(chk["run"]), False, str(e)))
            continue
        detail = (p.stdout + p.stderr).strip().splitlines()
        results.append((" ".join(chk["run"]), p.returncode == 0,
                        detail[-1] if detail else "exit {}".format(p.returncode)))
    return results


def markers(root, u):
    hits = []
    for _, to in walk(u):
        base = root / to
        if base.is_file():
            files = [base]
        elif base.is_dir():
            files = sorted(p for p in base.rglob("*") if p.is_file())
        else:
            files = []
        for f in files:
            rel = f.relative_to(root).as_posix()
            if ignored(rel) or under(rel, u.get("exclude", [])):
                continue
            try:
                text = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if MARKER_RE.search(text):
                hits.append(rel)
    return hits


# --- commands ----------------------------------------------------------------

def cmd_init(root, config_path, repo, track, name):
    if (root / ".claude-plugin" / "plugin.json").is_file():
        raise Failure("{} is a plugin checkout, not a vault; pass --root <vault>".format(root))
    cfg = read_config(config_path) if config_path.is_file() else {"_about": ABOUT, "upstreams": []}
    if any(u.get("name") == name for u in cfg["upstreams"]):
        raise Failure("{!r} is already vendored here; use `check` and `apply`".format(name))
    u = {"name": name, "repo": repo, "track": track, "base": "", "base_label": "",
         "paths": [dict(m) for m in DEFAULT_PATHS], "exclude": list(DEFAULT_EXCLUDE), "checks": []}
    copied, same, kept = [], [], []
    with tempfile.TemporaryDirectory() as d:
        src = Source(repo, d, blobs=True)
        ref, branch = target_ref(src, u, None)
        sha = src.resolve(ref)
        ops = []
        for frm, to in walk(u):
            for rel, (mode, blob) in sorted(src.files(sha, frm).items()):
                vault_rel = to if rel == "" else to + "/" + rel
                if ignored(vault_rel) or under(vault_rel, u["exclude"]):
                    continue
                data = src.blob(blob)
                target = root / vault_rel
                if target.is_file():
                    (same if lf(target.read_bytes()) == lf(data) else kept).append(vault_rel)
                    continue
                ops.append((target, data, mode))
                copied.append(vault_rel)
        for target, data, mode in ops:
            write_file(target, data, mode)
        u["base"], u["base_label"] = sha, src.label(sha, branch)
    cfg["upstreams"].append(u)
    write_config(config_path, cfg)
    print("{}: vendored {} ({}) into {}: {} copied, {} already identical, {} kept".format(
        name, u["base_label"], sha[:7], root, len(copied), len(same), len(kept)))
    if kept:
        print("Kept the vault's own version of these (they differ from the source; the next "
              "`apply` merges the source's later changes into them):")
        for k in kept:
            print("  " + k)
    print("Recorded in " + str(config_path))
    return 1 if kept else 0


def cmd_check(config_path, only):
    cfg = read_config(config_path)
    behind = 0
    for u in select(cfg, only):
        with tempfile.TemporaryDirectory() as d:
            src = Source(u["repo"], d, blobs=False)
            ref, branch = target_ref(src, u, None)
            new = src.resolve(ref)
            rel = where(src, u, new)
            if rel == "same":
                print("{}: up to date at {} ({})".format(u["name"], u["base_label"], u["base"][:7]))
            elif rel == "behind":
                print("{}: up to date at {} ({}); the tracked {} ({}) is older, not moving "
                      "backwards".format(u["name"], u["base_label"], u["base"][:7], ref, new[:7]))
            elif u.get("hold"):
                print("{}: held at {} ({}); the source is at {} ({}). Hold: {}".format(
                    u["name"], u["base_label"], u["base"][:7], src.label(new, branch), new[:7], u["hold"]))
            else:
                n = len(src.log(u["base"], new, limit=10000))
                print("{}: {} ({}) -> {} ({}), {} commits".format(
                    u["name"], u["base_label"], u["base"][:7], src.label(new, branch), new[:7], n))
                behind += 1
    return 10 if behind else 0


def cmd_apply(root, config_path, only, to, report_path):
    cfg = read_config(config_path)
    if to and not only:
        raise Failure("--to needs --only: a ref names a commit in one source")
    ups = select(cfg, only)
    report = ["# Vendored copy refresh, " + datetime.date.today().isoformat(), ""]
    needs_person = False
    for u in ups:
        if u.get("hold") and not (only and to):
            print("{}: held at {}, skipped ({})".format(u["name"], u["base_label"], u["hold"]))
            report += ["## " + u["name"], "", "Held at {}, not refreshed: {}".format(u["base_label"], u["hold"]), ""]
            continue
        with tempfile.TemporaryDirectory() as d:
            src = Source(u["repo"], d, blobs=True)
            src.resolve(u["base"])  # fails loudly if base is not in the source
            ref, branch = target_ref(src, u, to)
            new = src.resolve(ref)
            if where(src, u, new) in ("same", "behind"):
                print("{}: up to date at {}".format(u["name"], u["base_label"]))
                report += ["## " + u["name"], "", "Up to date at {}.".format(u["base_label"]), ""]
                continue
            new_label = src.label(new, branch)
            out = plan_and_apply(root, src, u, u["base"], new, u["base_label"], new_label)
            commits = src.log(u["base"], new)
            old_label, old_base = u["base_label"], u["base"]
            u["base"], u["base_label"] = new, new_label
            # Saved per upstream, right after its files: a later failure must
            # not leave this one's base behind what was already written.
            write_config(config_path, cfg)
            flagged = out["conflicts"] or out["kept_deleted_in_source"] or out["not_recreated"] or out["binary"]
            needs_person = needs_person or bool(flagged)
            print("{}: {} -> {}: {}".format(u["name"], old_label, new_label,
                                            ", ".join("{} {}".format(len(v), k) for k, v in out.items() if v)
                                            or "no vendored file changed"))
            report += section(u["name"], old_label, old_base, new_label, new, out, commits)
    for u in ups:
        for desc, ok, detail in run_checks(root, u):
            report.append("- check `{}`: {}  {}".format(desc, "ok" if ok else "FAILED", detail))
            needs_person = needs_person or not ok
    text = "\n".join(report) + "\n"
    if report_path:
        pathlib.Path(report_path).write_text(text, encoding="utf-8")
        print("Report: " + report_path)
    else:
        print(text)
    return 1 if needs_person else 0


def section(name, old_label, old_base, new_label, new, out, commits):
    lines = ["## {}: {} -> {}".format(name, old_label, new_label), "",
             "`{}` -> `{}`, {} commits shown.".format(old_base[:7], new[:7], len(commits)), ""]
    titles = [
        ("conflicts", "Conflicts (labelled diff3 markers left in the file; resolve by hand, then run verify)"),
        ("kept_deleted_in_source", "Deleted in the source but changed here (kept ours; decide)"),
        ("not_recreated", "Changed in the source but deleted here (left deleted; decide)"),
        ("binary", "Binary, changed on both sides (kept ours; decide)"),
        ("merged", "Merged cleanly (both sides changed)"),
        ("updated", "Updated (unchanged here)"),
        ("added", "Added in the source"),
        ("deleted", "Deleted in the source (unchanged here)"),
        ("excluded", "Changed in the source under an excluded path (not touched)"),
    ]
    for key, title in titles:
        if out[key]:
            lines += ["### " + title, ""] + ["- `{}`".format(p) for p in out[key]] + [""]
    if commits:
        lines += ["### Source commits", "", "```"] + commits + ["```", ""]
    return lines


def cmd_verify(root, config_path, only):
    cfg = read_config(config_path)
    ok = True
    for u in select(cfg, only):
        for h in markers(root, u):
            print("{}: conflict markers in {}".format(u["name"], h))
            ok = False
        for desc, passed, detail in run_checks(root, u):
            print("{}: check {}: {}  {}".format(u["name"], desc, "ok" if passed else "FAILED", detail))
            ok = ok and passed
    if ok:
        print("verify: ok")
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["init", "check", "apply", "verify"])
    ap.add_argument("--root", default=".", help="the vault (default: the current directory)")
    ap.add_argument("--config", help="default: <root>/" + CONFIG)
    ap.add_argument("--repo", default=DEFAULT_REPO, help="init: the source repository, URL or path")
    ap.add_argument("--track", default=DEFAULT_TRACK, help="init: branch:<name> or latest-tag")
    ap.add_argument("--name", default=DEFAULT_NAME, help="init: the upstream's name in the config")
    ap.add_argument("--only", help="check/apply/verify: one upstream by name")
    ap.add_argument("--to", help="apply: a ref to move to instead of the tracked one")
    ap.add_argument("--report", help="apply: write the report to this file instead of stdout")
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root).resolve()
    config_path = pathlib.Path(a.config) if a.config else root / CONFIG
    repo = a.repo
    if "://" not in repo and pathlib.Path(repo).is_dir():
        repo = str(pathlib.Path(repo).resolve())  # a later check runs from elsewhere
    try:
        if a.command == "init":
            return cmd_init(root, config_path, repo, a.track, a.name)
        if a.command == "check":
            return cmd_check(config_path, a.only)
        if a.command == "apply":
            return cmd_apply(root, config_path, a.only, a.to, a.report)
        return cmd_verify(root, config_path, a.only)
    except Failure as e:
        print("vendor: " + str(e), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

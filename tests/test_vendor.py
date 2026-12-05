#!/usr/bin/env python3
"""test_vendor.py: hermetic tests for scripts/vendor.py.

Each test builds a throwaway source repository shaped like the plugin
(skills/, agents/, scripts/, bin/vault-search, LICENSE) and a throwaway vault,
then runs the real script against them. Nothing touches the network or this
checkout. Standard library plus git; Python 3.8 or later.

Usage:
  python3 tests/test_vendor.py
"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
VENDOR = ROOT / "scripts" / "vendor.py"
CONFIG = ".claude/skills/upstreams.json"

PASSED = [0]
FAILED = []

GIT_ENV = dict(os.environ, GIT_AUTHOR_NAME="test", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="test", GIT_COMMITTER_EMAIL="test@example.invalid",
               GIT_CONFIG_NOSYSTEM="1")


def check(label, cond, detail=""):
    if cond:
        PASSED[0] += 1
        print("OK   " + label)
    else:
        FAILED.append(label)
        print("FAIL " + label + ("\n     " + detail if detail else ""))


def git(cwd, *args):
    p = subprocess.run(["git"] + list(args), cwd=str(cwd), env=GIT_ENV, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError("git {}: {}".format(" ".join(args), p.stderr))
    return p.stdout.strip()


def vendor(root, *args):
    p = subprocess.run([sys.executable, str(VENDOR)] + list(args) + ["--root", str(root)],
                       capture_output=True, text=True, env=GIT_ENV)
    return p.returncode, p.stdout + p.stderr


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def read(path):
    return path.read_bytes().decode("utf-8")


SKILL = "---\nname: wiki\ndescription: test\n---\n\n# Wiki\n\nline one\nline two\nline three\n\nend\n"


def make_source(d):
    src = pathlib.Path(d) / "plugin"
    src.mkdir()
    git(src, "init", "-q")
    git(src, "config", "core.autocrlf", "false")
    git(src, "checkout", "-q", "-b", "lite")
    write(src / "skills" / "wiki" / "SKILL.md", SKILL)
    write(src / "skills" / "save" / "SKILL.md", "---\nname: save\n---\nsave\n")
    write(src / "skills" / "old" / "SKILL.md", "---\nname: old\n---\nold\n")
    write(src / "skills" / "kept" / "SKILL.md", "---\nname: kept\n---\nkept\n")
    write(src / "agents" / "wiki-ingest.md", "agent\n")
    write(src / "scripts" / "wiki-mode.py", "print('mode')\n")
    write(src / "bin" / "vault-search", "print('search')\n")
    write(src / "_templates" / "task.md", "template\n")
    write(src / "skills" / "wiki" / "references" / "gitattributes-template", "wiki/log.md merge=union\n")
    write(src / "skills" / "task" / "references" / "Open Tasks.base", "views: []\n")
    write(src / "extras" / "dragonscale" / "x.py", "not vendored\n")
    write(src / "bin" / "setup-vault.sh", "echo not vendored\n")
    write(src / "docs" / "x.md", "not vendored\n")
    write(src / "LICENSE", "MIT\n")
    git(src, "add", "-A")
    git(src, "commit", "-q", "-m", "first")
    return src


def commit(src, msg):
    git(src, "add", "-A")
    git(src, "commit", "-q", "-m", msg)
    return git(src, "rev-parse", "HEAD")


def new_vault(d, name="vault"):
    v = pathlib.Path(d) / name
    v.mkdir()
    return v


def init(src, vault, *extra):
    return vendor(vault, "init", "--repo", str(src), "--track", "branch:lite", *extra)


def test_init():
    with tempfile.TemporaryDirectory() as d:
        src = make_source(d)
        vault = new_vault(d)
        write(vault / "wiki" / "index.md", "mine\n")
        rc, out = init(src, vault)
        check("init: exit 0", rc == 0, out)
        for rel in (".claude/skills/wiki/SKILL.md", ".claude/agents/wiki-ingest.md",
                    "scripts/wiki-mode.py", "bin/vault-search", ".claude/skills/LICENSE",
                    "_templates/task.md", ".claude/skills/wiki/references/gitattributes-template",
                    ".claude/skills/task/references/Open Tasks.base"):
            check("init: copies " + rel, (vault / rel).is_file())
        check("init: leaves setup scripts and docs in the plugin",
              not (vault / "bin" / "setup-vault.sh").exists() and not (vault / "docs").exists()
              and not (vault / "extras").exists() and not (vault / "scripts" / "dragonscale").exists())
        check("init: leaves the vault's own files alone", read(vault / "wiki" / "index.md") == "mine\n")
        cfg = json.loads(read(vault / CONFIG))
        u = cfg["upstreams"][0]
        check("init: records the source commit", u["base"] == git(src, "rev-parse", "HEAD"))
        check("init: records repo and track", u["repo"] == str(src.resolve()) and u["track"] == "branch:lite")
        check("init: base label names the branch", u["base_label"].startswith("lite@"), u["base_label"])
        rc, out = init(src, vault)
        check("init: refuses a second init of the same upstream", rc == 2 and "already vendored" in out, out)


def test_init_keeps_existing():
    with tempfile.TemporaryDirectory() as d:
        src = make_source(d)
        vault = new_vault(d)
        write(vault / ".claude" / "skills" / "save" / "SKILL.md", "my own save\n")
        rc, out = init(src, vault)
        check("init over an existing different file: exit 1", rc == 1, out)
        check("init over an existing different file: kept, and listed",
              read(vault / ".claude/skills/save/SKILL.md") == "my own save\n" and ".claude/skills/save/SKILL.md" in out, out)


def test_init_refuses_plugin_checkout():
    with tempfile.TemporaryDirectory() as d:
        src = make_source(d)
        write(src / ".claude-plugin" / "plugin.json", "{}\n")
        rc, out = vendor(src, "init", "--repo", str(src), "--track", "branch:lite")
        check("init: refuses to vendor into a plugin checkout", rc == 2 and "plugin checkout" in out, out)


def test_check_and_apply():
    with tempfile.TemporaryDirectory() as d:
        src = make_source(d)
        vault = new_vault(d)
        init(src, vault)
        rc, out = vendor(vault, "check")
        check("check: up to date is exit 0", rc == 0 and "up to date" in out, out)

        # Vault edits: one line in wiki's SKILL.md, the whole of kept/SKILL.md,
        # a file of its own.
        sk = vault / ".claude/skills/wiki/SKILL.md"
        write(sk, read(sk).replace("line one", "line one, edited in the vault"))
        write(vault / ".claude/skills/kept/SKILL.md", "---\nname: kept\n---\nkept, changed here\n")
        write(vault / ".claude/skills/mine/SKILL.md", "vault only\n")

        # Source edits: another line of wiki's SKILL.md, save changed, a new
        # skill, old deleted (unchanged in the vault), kept deleted (changed
        # in the vault), a new helper.
        write(src / "skills/wiki/SKILL.md", SKILL.replace("end", "end, edited in the source"))
        write(src / "skills/save/SKILL.md", "---\nname: save\n---\nsave v2\n")
        write(src / "skills/new/SKILL.md", "---\nname: new\n---\nnew\n")
        (src / "skills/old/SKILL.md").unlink()
        (src / "skills/kept/SKILL.md").unlink()
        write(src / "scripts/wiki-fold.py", "print('fold')\n")
        new = commit(src, "second")

        rc, out = vendor(vault, "check")
        check("check: an update is exit 10", rc == 10 and "1 commits" in out, out)

        report = pathlib.Path(d) / "report.md"
        rc, out = vendor(vault, "apply", "--report", str(report))
        text = read(sk)
        check("apply: both edits survive in one file",
              "edited in the vault" in text and "edited in the source" in text, text)
        check("apply: file unchanged here takes the source's version",
              read(vault / ".claude/skills/save/SKILL.md").endswith("save v2\n"))
        check("apply: adds a new skill and a new helper",
              (vault / ".claude/skills/new/SKILL.md").is_file() and (vault / "scripts/wiki-fold.py").is_file())
        check("apply: deletes what the source deleted and the vault never changed",
              not (vault / ".claude/skills/old/SKILL.md").exists())
        check("apply: keeps a file the source deleted but the vault changed",
              (vault / ".claude/skills/kept/SKILL.md").is_file())
        check("apply: never touches a file only in the vault",
              read(vault / ".claude/skills/mine/SKILL.md") == "vault only\n")
        check("apply: a flag means exit 1", rc == 1, out)
        rep = read(report)
        check("apply: report lists the flag and the merge",
              "Deleted upstream but changed here" in rep and "Merged cleanly" in rep, rep)
        cfg = json.loads(read(vault / CONFIG))
        check("apply: base moves forward", cfg["upstreams"][0]["base"] == new)
        rc, out = vendor(vault, "check")
        check("check after apply: up to date", rc == 0, out)
        rc, out = vendor(vault, "verify")
        check("verify after a clean merge: exit 0", rc == 0, out)


def test_conflict_and_verify():
    with tempfile.TemporaryDirectory() as d:
        src = make_source(d)
        vault = new_vault(d)
        init(src, vault)
        sk = vault / ".claude/skills/wiki/SKILL.md"
        write(sk, read(sk).replace("line two", "line two, the vault's way"))
        write(src / "skills/wiki/SKILL.md", SKILL.replace("line two", "line two, the source's way"))
        commit(src, "conflict")
        rc, out = vendor(vault, "apply")
        text = read(sk)
        check("apply conflict: exit 1", rc == 1, out)
        check("apply conflict: labelled markers in the file",
              "<<<<<<< vault\n" in text and "||||||| upstream lite@" in text and ">>>>>>> upstream lite@" in text, text)
        check("apply conflict: both versions present", "the vault's way" in text and "the source's way" in text)
        check("apply conflict: the report says so", "Conflicts" in out, out)
        rc, out = vendor(vault, "verify")
        check("verify: fails on leftover markers", rc == 1 and ".claude/skills/wiki/SKILL.md" in out, out)
        # Resolve by hand, keeping a Markdown setext heading, which uses a
        # bare "=======" line and must not count as a marker.
        write(sk, SKILL.replace("line two", "line two, resolved") + "\nTitle\n=======\n")
        rc, out = vendor(vault, "verify")
        check("verify: passes once resolved, setext heading allowed", rc == 0, out)


def test_crlf_counts_as_unchanged():
    with tempfile.TemporaryDirectory() as d:
        src = make_source(d)
        vault = new_vault(d)
        init(src, vault)
        sk = vault / ".claude/skills/wiki/SKILL.md"
        sk.write_bytes(sk.read_bytes().replace(b"\n", b"\r\n"))
        write(src / "skills/wiki/SKILL.md", SKILL.replace("line two", "line two, newer"))
        commit(src, "newer")
        rc, out = vendor(vault, "apply")
        check("CRLF copy: updated, not conflicted", rc == 0 and "line two, newer" in read(sk), out)


def test_exclude_and_hold():
    with tempfile.TemporaryDirectory() as d:
        src = make_source(d)
        vault = new_vault(d)
        init(src, vault)
        cfg_path = vault / CONFIG
        cfg = json.loads(read(cfg_path))
        cfg["upstreams"][0]["exclude"].append(".claude/skills/save")
        write(cfg_path, json.dumps(cfg))
        write(src / "skills/save/SKILL.md", "changed\n")
        commit(src, "save changed")
        rc, out = vendor(vault, "apply")
        check("exclude: the path is not touched", read(vault / ".claude/skills/save/SKILL.md") != "changed\n")
        check("exclude: and the report names it", "excluded" in out, out)

        cfg = json.loads(read(cfg_path))
        cfg["upstreams"][0]["hold"] = "waiting for a decision"
        write(cfg_path, json.dumps(cfg))
        write(src / "skills/wiki/SKILL.md", "held change\n")
        commit(src, "held")
        rc, out = vendor(vault, "check")
        check("hold: check reports it without counting an update", rc == 0 and "held at" in out, out)
        rc, out = vendor(vault, "apply")
        check("hold: apply skips it", rc == 0 and read(vault / ".claude/skills/wiki/SKILL.md") != "held change\n", out)


def test_errors():
    with tempfile.TemporaryDirectory() as d:
        vault = new_vault(d)
        rc, out = vendor(vault, "check")
        check("check without a config: exit 2", rc == 2 and "init" in out, out)
        rc, out = vendor(vault, "init", "--repo", str(pathlib.Path(d) / "missing"))
        check("init from a missing source: exit 2", rc == 2, out)


def set_config(vault, fn):
    path = vault / CONFIG
    cfg = json.loads(read(path))
    fn(cfg)
    write(path, json.dumps(cfg, indent=2))


def test_checks_forbid():
    with tempfile.TemporaryDirectory() as d:
        src = make_source(d)
        vault = new_vault(d)
        init(src, vault)
        sk = ".claude/skills/wiki/SKILL.md"
        set_config(vault, lambda c: c["upstreams"][0].__setitem__("checks", [
            {"forbid": "SECRET", "in": sk, "why": "no secrets"},
            {"forbid_regex": r"^(?!\s*>).*\$\{ROOT\}", "in": sk, "why": "unquoted call"}]))
        rc, out = vendor(vault, "verify")
        check("checks: forbid and forbid_regex pass on a clean file", rc == 0 and "no secrets" in out, out)
        write(vault / sk, read(vault / sk) + "> quoted ${ROOT} is allowed\n")
        rc, out = vendor(vault, "verify")
        check("checks: forbid_regex lets a quoted line through", rc == 0, out)
        write(vault / sk, read(vault / sk) + "run ${ROOT}/x and SECRET\n")
        rc, out = vendor(vault, "verify")
        check("checks: forbid and forbid_regex fail verify, with the why",
              rc == 1 and out.count("FAILED") == 2 and "no secrets" in out and "unquoted call" in out, out)


def test_file_mappings_and_outside():
    with tempfile.TemporaryDirectory() as d:
        src = make_source(d)
        vault = new_vault(d)
        write(vault / "scripts" / "wiki_mode.py", "print('mode')\n")
        write(vault / "scripts" / "keep.py", "mine\n")
        base = git(src, "rev-parse", "HEAD")
        write(vault / CONFIG, json.dumps({"upstreams": [{
            "name": "helpers", "repo": str(src), "track": "branch:lite", "base": base,
            "base_label": "lite@" + base[:7],
            "paths": [{"from": "scripts/wiki-mode.py", "to": "scripts/wiki_mode.py"}, "bin/vault-search"],
            "exclude": ["bin/vault-search"], "checks": []}]}))
        write(src / "scripts" / "wiki-mode.py", "print('mode v2')\n")
        write(src / "bin" / "vault-search", "print('search v2')\n")
        write(src / "docs" / "x.md", "outside\n")
        commit(src, "second")
        report = pathlib.Path(d) / "r.md"
        rc, out = vendor(vault, "apply", "--report", str(report))
        check("paths: a single file is renamed on the way in",
              read(vault / "scripts/wiki_mode.py") == "print('mode v2')\n"
              and not (vault / "scripts/wiki-mode.py").exists(), out)
        check("paths: a bare string maps to itself, and exclude covers a file",
              not (vault / "bin/vault-search").exists() and "bin/vault-search" in read(report), read(report))
        check("paths: the report lists changes outside the mapped paths",
              "outside the vendored paths" in read(report) and "docs/x.md" in read(report), read(report))
        check("paths: a file only in the vault is untouched", read(vault / "scripts/keep.py") == "mine\n")


def test_two_upstreams_only_and_default_root():
    with tempfile.TemporaryDirectory() as d:
        a = make_source(d)
        other = pathlib.Path(d) / "other"
        other.mkdir()
        git(other, "init", "-q")
        git(other, "checkout", "-q", "-b", "main")
        write(other / "x.txt", "one\n")
        git(other, "add", "-A")
        git(other, "commit", "-q", "-m", "one")
        vault = new_vault(d)
        init(a, vault)
        sha = git(other, "rev-parse", "HEAD")
        set_config(vault, lambda c: c["upstreams"].append({
            "name": "other", "repo": str(other), "track": "branch:main", "base": sha,
            "base_label": "main@" + sha[:7], "paths": [{"from": "x.txt", "to": "third/x.txt"}],
            "exclude": [], "checks": []}))
        write(vault / "third" / "x.txt", "one\n")
        write(other / "x.txt", "two\n")
        commit(other, "two")
        rc, out = vendor(vault, "check", "--only", "other")
        check("--only: names one upstream", rc == 10 and "other:" in out and "obsidian-claude-wiki" not in out, out)
        rc, out = vendor(vault, "check", "--only", "nope")
        check("--only: an unknown name is exit 2", rc == 2, out)
        rc, out = vendor(vault, "apply", "--only", "other", "--report", str(pathlib.Path(d) / "r.md"))
        check("apply --only: moves one upstream only", read(vault / "third/x.txt") == "two\n", out)
        # default root: the folder above the script, when it holds the config
        (vault / "scripts").mkdir(exist_ok=True)
        (vault / "scripts" / "vendor.py").write_bytes(VENDOR.read_bytes())
        p = subprocess.run([sys.executable, str(vault / "scripts" / "vendor.py"), "verify"],
                           cwd=d, capture_output=True, text=True, env=GIT_ENV)
        check("default root: the script's vault, whatever the current directory",
              p.returncode == 0 and "verify: ok" in p.stdout, p.stdout + p.stderr)


def allow_file(vault, entries):
    write(vault / ".claude/skills/vendor-allow.json", json.dumps({"allow": entries}))


def test_drift():
    with tempfile.TemporaryDirectory() as d:
        src = make_source(d)
        vault = new_vault(d)
        init(src, vault)
        cache = str(pathlib.Path(d) / "cache")
        args = ("drift", "--cache", cache)
        rc, out = vendor(vault, *args)
        check("drift: a fresh copy is clean", rc == 0 and "drift: none" in out, out)
        sk = vault / ".claude/skills/wiki/SKILL.md"
        write(sk, read(sk).replace("line one", "line one, mine"))
        (vault / ".claude/skills/old/SKILL.md").unlink()
        write(vault / ".claude/skills/mine/SKILL.md", "vault only\n")
        write(vault / ".claude/skills/upstreams.json.bak", "x")
        rc, out = vendor(vault, *args)
        check("drift: lists an edited and a deleted file, undeclared",
              rc == 1 and "wiki/SKILL.md differs" in out and "modified" in out
              and "old/SKILL.md" in out and "deleted" in out, out)
        check("drift: a file only in the vault is not drift", "mine" not in out, out)
        allow_file(vault, [{"path": ".claude/skills/wiki", "why": "reworded for the vault"},
                           {"path": ".claude/skills/old/SKILL.md", "why": "dropped on purpose"}])
        rc, out = vendor(vault, *args)
        check("drift: the allow-list (a folder or a file, with a reason) clears it", rc == 0, out)
        allow_file(vault, [{"path": ".claude/skills/wiki", "why": "x"},
                           {"path": ".claude/skills/old/SKILL.md", "why": "x"},
                           {"path": ".claude/skills/save", "why": "no longer needed"}])
        rc, out = vendor(vault, *args)
        check("drift: an entry that matches no drift is stale and fails",
              rc == 1 and "matches no drift" in out and "skills/save" in out, out)
        allow_file(vault, [{"path": ".claude/skills/wiki"}])
        rc, out = vendor(vault, *args)
        check("drift: an entry without a reason is an error", rc == 2 and "why" in out, out)
        allow_file(vault, [{"path": ".claude/skills/wiki", "why": "x"},
                           {"path": ".claude/skills/old", "why": "x"}])
        rc, out = vendor(vault, "drift", "--cache", cache, "--allow", str(vault / ".claude/skills/vendor-allow.json"))
        check("drift: --allow names the file", rc == 0, out)
        write(sk, SKILL.replace("line one", "line one") + "")
        write(vault / ".claude/skills/old/SKILL.md", "---\nname: old\n---\nold\n")
        write(vault / ".claude/skills/wiki/SKILL.md", SKILL.replace("\n", "\r\n"))
        allow_file(vault, [])
        rc, out = vendor(vault, *args)
        check("drift: CRLF alone is not drift", rc == 0, out)


def test_drift_offline_with_local_and_remote():
    with tempfile.TemporaryDirectory() as d:
        src = make_source(d)
        vault = new_vault(d)
        init(src, vault)
        write(vault / ".claude/skills/wiki/SKILL.md", "changed\n")
        # a local source needs no cache and no network
        rc, out = vendor(vault, "drift", "--offline")
        check("drift --offline: a local source is read directly", rc == 1 and "wiki/SKILL.md" in out, out)
        # a remote-looking source with no cache cannot be read offline
        set_config(vault, lambda c: c["upstreams"][0].__setitem__("repo", "https://example.invalid/x.git"))
        rc, out = vendor(vault, "drift", "--offline", "--cache", str(pathlib.Path(d) / "empty"))
        check("drift --offline: no cached clone is an error, not a pass", rc == 2 and "--offline" in out, out)


def test_private_upstream_unreachable_is_skipped():
    with tempfile.TemporaryDirectory() as d:
        src = make_source(d)
        vault = new_vault(d)
        init(src, vault)
        gone = str(pathlib.Path(d) / "does-not-exist")
        cache = str(pathlib.Path(d) / "cache")
        # a public upstream that cannot be reached is still an error
        set_config(vault, lambda c: c["upstreams"][0].__setitem__("repo", gone))
        for cmd in ("check", "apply", "drift"):
            extra = ("--cache", cache) if cmd == "drift" else ()
            rc, out = vendor(vault, cmd, *extra)
            check(cmd + ": an unreachable public upstream is exit 2", rc == 2, out)
        # marked private, it is skipped with a message and the exit code is clean
        set_config(vault, lambda c: c["upstreams"][0].__setitem__("private", True))
        for cmd in ("check", "apply", "drift"):
            extra = ("--cache", cache) if cmd == "drift" else ()
            rc, out = vendor(vault, cmd, *extra)
            check(cmd + ": an unreachable private upstream is skipped, exit 0",
                  rc == 0 and "skipped, private upstream not reachable" in out, out)
        # an allow-list entry of the skipped upstream is not called stale
        allow_file(vault, [{"path": ".claude/skills/wiki/SKILL.md", "upstream": "obsidian-claude-wiki", "why": "x"}])
        rc, out = vendor(vault, "drift", "--cache", cache)
        check("drift: allow entries of a skipped upstream are not stale", rc == 0 and "matches no drift" not in out, out)


def main():
    for t in (test_init, test_init_keeps_existing, test_init_refuses_plugin_checkout,
              test_check_and_apply, test_conflict_and_verify, test_crlf_counts_as_unchanged,
              test_exclude_and_hold, test_errors, test_checks_forbid,
              test_file_mappings_and_outside, test_two_upstreams_only_and_default_root,
              test_drift, test_drift_offline_with_local_and_remote,
              test_private_upstream_unreachable_is_skipped):
        t()
    print("\n{} passed, {} failed".format(PASSED[0], len(FAILED)))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Bring an existing vault up on a new device, and report what differs.

For a machine that already has a clone or a synced copy of a vault. (Making a
new vault is `bin/new-vault.*` and the /wiki scaffold, not this.)

    device-setup.py check [--json]       # read-only report (the default)
    device-setup.py register --label TEXT [--path ROOT=FOLDER ...] [--profile NAME]

`check` looks at: the prerequisites (Python 3.8 or later, Git, and the `claude`
command, which is optional), whether the vault is a git repository and which
remotes it has, whether this device is in the file-roots ledger and where each
root resolves (docs/file-roots.md), which device profile it has
(docs/device-profiles.md), and which Obsidian community plugins the vault lists
that are not installed on this device.

`register` writes this device into `.vault-meta/file-roots.json` (and, with
`--profile`, into `.vault-meta/device-profiles.json`). Nothing else.

What it never does: add or change a git remote, write a git identity, download
an Obsidian plugin, copy a secret, or commit. A remote URL is printed with any
credentials masked. Options: --root DIR (vault), --host NAME.

Stdlib only, Python 3.8 or later. Tests: tests/test_device_setup.py
"""
import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"),
                                                  os.path.join(HERE, name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def git(vault, *args):
    try:
        r = subprocess.run(["git", "-C", vault] + list(args), stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, universal_newlines=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def mask(url):
    """A remote URL without any user:password@ part."""
    return re.sub(r"^([a-z][a-z0-9+.-]*://)[^/@]*@", r"\1", url, flags=re.I)


def obsidian_report(vault):
    obs = os.path.join(vault, ".obsidian")
    out = {"present": os.path.isdir(obs), "missing_plugins": [], "listed_plugins": []}
    listing = os.path.join(obs, "community-plugins.json")
    if os.path.isfile(listing):
        try:
            with open(listing, "r", encoding="utf-8") as fh:
                ids = [str(i) for i in json.load(fh)]
        except (OSError, ValueError, TypeError):
            ids = []
        out["listed_plugins"] = ids
        out["missing_plugins"] = [i for i in ids if not os.path.isdir(
            os.path.join(obs, "plugins", i))]
    return out


def build_report(vault, host):
    fr, dp = _load("file-roots"), _load("device-profile")
    report = {"host": host, "vault": vault}
    report["prerequisites"] = {
        "python": "%d.%d.%d" % sys.version_info[:3],
        "python_ok": sys.version_info >= (3, 8),
        "git": shutil.which("git") is not None,
        "claude": shutil.which("claude") is not None,
    }
    g = {"repository": git(vault, "rev-parse", "--is-inside-work-tree") == "true"}
    if g["repository"]:
        remotes = {}
        for line in (git(vault, "remote", "-v") or "").split("\n"):
            parts = line.split()
            if len(parts) >= 2 and "(fetch)" in line:
                remotes[parts[0]] = mask(parts[1])
        g["remotes"] = remotes
        g["user_name"] = bool(git(vault, "config", "user.name"))
        g["user_email"] = bool(git(vault, "config", "user.email"))
        g["branch"] = git(vault, "rev-parse", "--abbrev-ref", "HEAD")
        g["upstream"] = git(vault, "rev-parse", "--abbrev-ref", "@{upstream}")
    report["git"] = g

    ledger = fr.read_ledger(vault)
    registered = fr._ci_get(ledger["machines"], host)[0] is not None
    roots = {}
    for name in sorted(ledger["roots"]):
        try:
            path, source = fr.resolve_root(ledger, name, host)
            roots[name] = {"path": path, "source": source, "exists": os.path.isdir(path)}
        except fr.LedgerError as exc:
            roots[name] = {"path": None, "problem": str(exc).split(".")[0]}
    report["file_roots"] = {"ledger_present": os.path.isfile(os.path.join(vault, fr.LEDGER)),
                            "registered": registered, "roots": roots}
    try:
        profile = dp.load(vault, host)
        report["device_profile"] = {"file_present": os.path.isfile(os.path.join(vault, dp.CONFIG)),
                                    "profile": profile.name if profile else None}
    except dp.ProfileError as exc:
        report["device_profile"] = {"file_present": True, "profile": None, "error": str(exc)}
    report["obsidian"] = obsidian_report(vault)
    return report


def todo(r):
    """What still needs doing on this device, as plain sentences."""
    out = []
    p = r["prerequisites"]
    if not p["python_ok"]:
        out.append("Install Python 3.8 or later.")
    if not p["git"]:
        out.append("Install Git (the vault's helpers and hooks use it, and Git Bash on Windows).")
    if not p["claude"]:
        out.append("Install Claude Code if you want to run sessions on this device (optional).")
    g = r["git"]
    if g["repository"]:
        if not g["remotes"]:
            out.append("The vault has no git remote. Add one yourself if you want to push; "
                       "this tool never adds one.")
        if not (g["user_name"] and g["user_email"]):
            out.append("Set git user.name and user.email on this device.")
        if g["remotes"] and not g["upstream"]:
            out.append("The branch %s has no upstream; set it before pulling." % g["branch"])
    fr = r["file_roots"]
    if fr["ledger_present"] and not fr["registered"]:
        out.append("Register this device: device-setup.py register --label \"...\" "
                   "[--path ROOT=FOLDER ...].")
    for name, info in sorted(fr["roots"].items()):
        if fr["registered"] and info["path"] and not info["exists"]:
            out.append("Root %s resolves to %s, which does not exist here yet (sync pending?)."
                       % (name, info["path"]))
    ob = r["obsidian"]
    if not ob["present"]:
        out.append("Open this folder as a vault in Obsidian (Open folder as vault).")
    elif ob["missing_plugins"]:
        out.append("Install these community plugins in Obsidian (Settings, Community plugins): %s."
                   % ", ".join(ob["missing_plugins"]))
    if r["device_profile"].get("error"):
        out.append("Fix the device profile file: %s" % r["device_profile"]["error"])
    return out


def render(r):
    lines = ["device: %s" % r["host"], "vault:  %s" % r["vault"], ""]
    p = r["prerequisites"]
    lines.append("prerequisites")
    lines.append("  python %s %s" % (p["python"], "ok" if p["python_ok"] else "TOO OLD (need 3.8)"))
    lines.append("  git    %s" % ("ok" if p["git"] else "MISSING"))
    lines.append("  claude %s" % ("ok" if p["claude"] else "not found (optional)"))
    g = r["git"]
    lines.append("git")
    if not g["repository"]:
        lines.append("  not a git repository (fine: history is lost, nothing else)")
    else:
        for name, url in sorted(g["remotes"].items()):
            lines.append("  remote %s -> %s" % (name, url))
        if not g["remotes"]:
            lines.append("  no remotes")
        lines.append("  identity %s; upstream %s" % (
            "set" if g["user_name"] and g["user_email"] else "NOT SET", g["upstream"] or "none"))
    fr = r["file_roots"]
    lines.append("file roots")
    if not fr["ledger_present"]:
        lines.append("  no ledger (.vault-meta/file-roots.json); nothing to register")
    else:
        lines.append("  this device: %s" % ("registered" if fr["registered"] else "NOT REGISTERED"))
        for name, info in sorted(fr["roots"].items()):
            if info["path"]:
                lines.append("  %-18s %s (%s)%s" % (
                    name, info["path"], "ok" if info["exists"] else "FOLDER MISSING",
                    " [default path]" if info["source"] == "default" else ""))
            else:
                lines.append("  %-18s not available: %s" % (name, info["problem"]))
    dp = r["device_profile"]
    lines.append("device profile: %s" % (dp["profile"] or ("none" if dp["file_present"]
                                                          else "no profile file")))
    ob = r["obsidian"]
    lines.append("obsidian: %s; %d community plugins listed, %d not installed" % (
        "config present" if ob["present"] else "vault not opened here yet",
        len(ob["listed_plugins"]), len(ob["missing_plugins"])))
    items = todo(r)
    lines.append("")
    lines.append("to do on this device" if items else "nothing to do on this device")
    lines.extend("  - " + i for i in items)
    return "\n".join(lines)


def main(argv):
    ap = argparse.ArgumentParser(description="Set up an existing vault on this device.")
    ap.add_argument("--root", help="vault root")
    ap.add_argument("--host", help="device name")
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("check")
    c.add_argument("--json", action="store_true")
    g = sub.add_parser("register")
    g.add_argument("--label", help="human label for this device")
    g.add_argument("--path", action="append", default=[], metavar="ROOT=FOLDER")
    g.add_argument("--profile", help="device profile to put this device on")
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    fr, dp = _load("file-roots"), _load("device-profile")
    vault = args.root or fr.find_root(os.getcwd())
    host = args.host or fr.hostname()
    try:
        if args.cmd == "register":
            ledger = fr.read_ledger(vault)
            fr.cmd_register(vault, host, ledger, args.label, args.path)
            if args.profile:
                dp.assign(vault, host, args.profile)
                print("device profile: %s" % args.profile)
            return 0
        report = build_report(vault, host)
    except (fr.LedgerError, dp.ProfileError) as exc:
        print("device-setup: %s" % exc, file=sys.stderr)
        return 2
    if getattr(args, "json", False):
        report["todo"] = todo(report)
        print(json.dumps(report, indent=2))
    else:
        print(render(report))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

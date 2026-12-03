#!/usr/bin/env python3
"""Bring an existing vault up on a new device, and report what differs.

For a machine that already has a clone or a synced copy of a vault. (Making a
new vault is `bin/new-vault.*` and the /wiki scaffold, not this.)

    device-setup.py check [--json]       # read-only report (the default)
    device-setup.py register --label TEXT [--path ROOT=FOLDER ...] [--profile NAME]
    device-setup.py status [--json]      # per-root registration for this device, terse
    device-setup.py register-machine --label TEXT
    device-setup.py register --root NAME --path FOLDER   # one root, device already registered
    device-setup.py restore-profile [--dry-run]
    device-setup.py wizard [--check] [--no-profile]      # interactive walk through all of it
    device-setup.py root                 # print the vault this would act on

`check` looks at: the prerequisites (Python 3.8 or later, Git, and the `claude`
command, which is optional), whether the vault is a git repository and which
remotes it has, whether this device is in the file-roots ledger and where each
root resolves (docs/file-roots.md), which device profile it has
(docs/device-profiles.md), and which Obsidian community plugins the vault lists
that are not installed on this device.

`register` writes this device into `.vault-meta/file-roots.json` (and, with
`--profile`, into `.vault-meta/device-profiles.json`). With `--root NAME --path
FOLDER` it sets one root's folder for a device that is already registered.

`restore-profile` copies a tracked Obsidian profile, `.vault-meta/obsidian-profile/`
(top-level `*.json` such as appearance and the plugin lists, and `snippets/*`), into
`.obsidian/`, keeping a timestamped backup of whatever it overwrites. It never installs a
plugin or a theme, and never touches a plugin's own data file (those can hold keys).

`wizard` is the interactive walk: file roots (asking for each unregistered root's folder),
the profile, `detect-transport.sh`, then the manual checklist. Every step is skipped when
what it works from is not in the vault: no ledger, no profile folder, no script. A bare
call (and bin/setup-device.*) runs `check`, or `wizard` when `.vault-meta/device-setup.json`
says `"default_command": "wizard"` or `--check`/`--no-profile` is given.

Config, optional, `.vault-meta/device-setup.json` (every key too):

    {"default_command": "check",
     "profile_files": ["appearance.json", "snippets/mine.css"],   # default: found in the folder
     "profile_title": "...",              # the wizard's heading for that step
     "profile_restored_message": "...",   # the line printed after restore-profile
     "profile_manual_steps": ["..."],    # the lines after that
     "manual_steps": ["..."]}            # the checklist the wizard ends with

What it never does: add or change a git remote, write a git identity, download
an Obsidian plugin, copy a secret, or commit (the wizard prints the git commands).
A remote URL is printed with any credentials masked. Options: --root DIR (vault, default:
the folder above this script when it is a vault, else the nearest folder above the current
one with wiki/ or .vault-meta/), --host NAME.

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
import time

CONFIG = os.path.join(".vault-meta", "device-setup.json")
PROFILE = os.path.join(".vault-meta", "obsidian-profile")
HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name):
    # A vault may keep a helper under an importable name (device_profile.py).
    path = os.path.join(HERE, name + ".py")
    if not os.path.isfile(path):
        path = os.path.join(HERE, name.replace("-", "_") + ".py")
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), path)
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


def load_config(vault):
    path = os.path.join(vault, CONFIG)
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            cfg = json.load(fh)
    except (OSError, ValueError) as exc:
        raise ValueError("%s: %s" % (CONFIG, exc))
    if not isinstance(cfg, dict):
        raise ValueError("%s: expected a JSON object" % CONFIG)
    return cfg


def default_root(fr):
    """The folder above this script when it is a vault (vendored), else the vault found from cwd."""
    here = os.path.dirname(HERE)
    if not os.path.isdir(os.path.join(here, ".claude-plugin")) and any(
            os.path.isdir(os.path.join(here, m)) for m in ("wiki", ".vault-meta")):
        return here
    return fr.find_root(os.getcwd())


def build_status(fr, vault, host):
    """This device against each root of the ledger, by exact host name."""
    ledger = fr.read_ledger(vault)
    machines = ledger.get("machines", {})
    report = {"host": host, "machine_registered": host in machines,
              "machine_label": machines.get(host), "roots": {}}
    for name, root in ledger.get("roots", {}).items():
        path = (root.get("paths") or {}).get(host)
        report["roots"][name] = {"description": root.get("description", ""),
                                 "registered": path is not None, "path": path,
                                 "path_exists": os.path.isdir(path) if path else None}
    return report


def cmd_status(fr, vault, host, as_json):
    report = build_status(fr, vault, host)
    if as_json:
        print(json.dumps(report, indent=2))
        return 0
    print("Host: %s" % report["host"])
    if report["machine_registered"]:
        print("Registered in machines map: yes (%s)" % report["machine_label"])
    else:
        print("Registered in machines map: NO")
    print()
    for name, entry in report["roots"].items():
        if entry["registered"]:
            state = "OK" if entry["path_exists"] else "PATH MISSING ON DISK"
            print("[%-22s] %s: %s" % (state, name, entry["path"]))
        else:
            print("[%-22s] %s: %s" % ("NOT REGISTERED", name, entry["description"]))
    return 0


def cmd_register_machine(fr, vault, host, label):
    ledger = fr.read_ledger(vault)
    ledger["machines"][host] = label
    fr.write_ledger(vault, ledger)
    print("Registered host '%s' as '%s' in %s." % (host, label, os.path.join(vault, fr.LEDGER)))
    return 0


def cmd_register_root(fr, vault, host, root, path):
    """One root's folder for a device that is already in the machines map."""
    ledger = fr.read_ledger(vault)
    if root not in ledger["roots"]:
        print("ERR: unknown root '%s'. Known roots: %s" % (
            root, ", ".join(sorted(ledger["roots"])) or "(none defined)"), file=sys.stderr)
        return 2
    if host not in ledger["machines"]:
        print("ERR: host '%s' is not in the machines map yet. Run 'register-machine --label \"...\"' "
              "first." % host, file=sys.stderr)
        return 2
    ledger["roots"][root].setdefault("paths", {})[host] = path
    fr.write_ledger(vault, ledger)
    print("Registered '%s' -> %s for host '%s' in %s." % (root, path, host,
                                                          os.path.join(vault, fr.LEDGER)))
    print("Review the diff and commit it so other devices pick up the change.")
    return 0


def profile_files(vault, cfg):
    """(relative paths to restore, explicit): the configured list, else what the folder holds."""
    if isinstance(cfg.get("profile_files"), list):
        return [str(f) for f in cfg["profile_files"]], True
    base = os.path.join(vault, PROFILE)
    out = sorted(f for f in os.listdir(base) if f.endswith(".json")
                 and os.path.isfile(os.path.join(base, f)))
    snippets = os.path.join(base, "snippets")
    if os.path.isdir(snippets):
        out += ["snippets/" + f for f in sorted(os.listdir(snippets))
                if os.path.isfile(os.path.join(snippets, f))]
    return out, False


DEFAULT_PROFILE_STEPS = [
    "  - Community plugins: install each plugin Obsidian flags as configured-but-missing",
    "  - Appearance: install the theme named in appearance.json if it is not installed",
    "  - Appearance > CSS snippets: refresh the list and check the snippets are on",
    "  - Plugins that keep keys in their own data file: generate a fresh key on THIS device "
    "(this tool never copies one)",
]


def cmd_restore_profile(vault, cfg, dry_run):
    base = os.path.join(vault, PROFILE)
    obsidian = os.path.join(vault, ".obsidian")
    if not os.path.isdir(base):
        print("ERR: no tracked profile at %s" % base, file=sys.stderr)
        return 2
    files, explicit = profile_files(vault, cfg)
    print("Restoring tracked Obsidian profile into %s%s" % (obsidian, " (dry run)" if dry_run else ""))
    missing = False
    for rel in files:
        src = os.path.join(base, *rel.replace("\\", "/").split("/"))
        dst = os.path.join(obsidian, *rel.replace("\\", "/").split("/"))
        if not os.path.exists(src):
            print("  skip (not tracked): %s" % src, file=sys.stderr)
            missing = True
            continue
        if dry_run:
            print("  [dry-run] %s: %s" % ("would overwrite" if os.path.exists(dst) else "would create", dst))
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.exists(dst):
            backup = "%s.bak-%d" % (dst, int(time.time()))
            shutil.copy2(dst, backup)
            print("  backed up existing %s -> %s" % (dst, backup))
        shutil.copy2(src, dst)
        print("  wrote %s" % dst)
    if not files:
        print("  nothing to restore: the profile folder holds no .json or snippets/ files")
    if not dry_run:
        print()
        print(cfg.get("profile_restored_message") or "Restored the tracked profile.")
        print("Still needed by hand, inside Obsidian, on this device:")
        for line in cfg.get("profile_manual_steps") or DEFAULT_PROFILE_STEPS:
            print(line)
    return 1 if missing and explicit else 0


DEFAULT_MANUAL_STEPS = [
    "  1. Obsidian installed and this vault folder opened (Open folder as vault).",
    "  2. Community plugins installed for every ID in .obsidian/community-plugins.json",
    "     (Obsidian flags configured-but-missing plugins on open; install each via Browse).",
    "  3. Git identity and push access confirmed:",
    "       git config user.name / user.email",
    "       git ls-remote origin",
]


def ask(prompt):
    try:
        return input(prompt).strip()
    except EOFError:
        return ""


def cmd_wizard(fr, vault, host, cfg, check_only, do_profile):
    """The interactive walk. Each step needs its input in the vault and is skipped without it."""
    print("\u2550\u2550\u2550 device-setup: onboard this machine \u2550\u2550\u2550")
    print("Vault: %s" % vault)
    print("Host:  %s" % host)
    print()
    ledger_present = os.path.isfile(os.path.join(vault, fr.LEDGER))
    print("\u2500\u2500 External file roots \u2500\u2500")
    if not ledger_present:
        print("No ledger (%s): nothing to register." % fr.LEDGER.replace("\\", "/"))
    else:
        cmd_status(fr, vault, host, False)
    if check_only:
        return 0
    if ledger_present:
        report = build_status(fr, vault, host)
        print()
        if not report["machine_registered"]:
            label = ask("This host isn't in the machines map yet. Label it "
                        "(e.g. \"Work laptop (Windows)\"): ")
            if not label:
                print("ERR: a label is required to register this host.", file=sys.stderr)
                return 2
            cmd_register_machine(fr, vault, host, label)
        for name, entry in report["roots"].items():
            if entry["registered"]:
                continue
            print()
            print("\u2500\u2500 Root: %s \u2500\u2500" % name)
            print(entry["description"])
            if ask("Used on this device? [y/N] ")[:1].lower() == "y":
                folder = ask("Local path for '%s' on this device: " % name)
                if not os.path.isdir(folder):
                    print("WARN: '%s' does not exist on disk yet (sync client may still be catching up). "
                          "Registering it anyway." % folder)
                cmd_register_root(fr, vault, host, name, folder)
            else:
                print("Skipping '%s': not used on this device." % name)
    if do_profile and os.path.isdir(os.path.join(vault, PROFILE)):
        print()
        print("\u2500\u2500 %s \u2500\u2500" % (cfg.get("profile_title") or "Obsidian profile (tracked config)"))
        if os.path.isdir(os.path.join(vault, ".obsidian")):
            if ask("Restore the tracked profile into .obsidian/ now? [y/N] ")[:1].lower() == "y":
                cmd_restore_profile(vault, cfg, False)
            else:
                print("Skipped. Run 'device-setup.py restore-profile' whenever you're ready.")
        else:
            print("No .obsidian/ folder here yet: open this vault folder in Obsidian once first")
            print("(so Obsidian creates its config directory), then re-run:")
            print("  device-setup.py restore-profile")
    transport = os.path.join(HERE, "detect-transport.sh")
    bash = shutil.which("bash")
    if os.path.isfile(transport) and bash:
        print()
        print("\u2500\u2500 Transport detection \u2500\u2500")
        sys.stdout.flush()
        subprocess.call([bash, transport, "--force", "--root", vault])
    print()
    print("\u2500\u2500 Still needed by hand on this device \u2500\u2500")
    for line in cfg.get("manual_steps") or DEFAULT_MANUAL_STEPS:
        print(line)
    if ledger_present:
        print()
        print("If any external-file-root paths changed above, review and commit "
              ".vault-meta/file-roots.json")
        print("so every other device resolves against the updated ledger:")
        print("  git add .vault-meta/file-roots.json")
        print("  git commit -m \"vault: register %s in file-roots ledger\"" % host)
    return 0


def main(argv):
    ap = argparse.ArgumentParser(description="Set up an existing vault on this device.")
    ap.add_argument("--root", help="vault root")
    ap.add_argument("--host", help="device name")
    ap.add_argument("--check", action="store_true", help="wizard: show the file-roots status and stop")
    ap.add_argument("--no-profile", action="store_true", help="wizard: skip the profile step")
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("check")
    c.add_argument("--json", action="store_true")
    st = sub.add_parser("status", help="registration of this device per file root")
    st.add_argument("--json", action="store_true")
    m = sub.add_parser("register-machine", help="add or relabel this device in the machines map")
    m.add_argument("--label", required=True)
    g = sub.add_parser("register")
    g.add_argument("--label", help="human label for this device")
    g.add_argument("--path", action="append", default=[], metavar="ROOT=FOLDER",
                   help="ROOT=FOLDER, or just FOLDER with --root")
    g.add_argument("--profile", help="device profile to put this device on")
    g.add_argument("--root", dest="one_root", metavar="NAME",
                   help="set this one root's FOLDER (--path) for an already registered device")
    r = sub.add_parser("restore-profile", help="copy the tracked Obsidian profile into .obsidian/")
    r.add_argument("--dry-run", action="store_true")
    w = sub.add_parser("wizard", help="interactive walk through every step")
    w.add_argument("--check", dest="w_check", action="store_true")
    w.add_argument("--no-profile", dest="w_no_profile", action="store_true")
    sub.add_parser("root", help="print the vault this acts on")
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    fr, dp = _load("file-roots"), _load("device-profile")
    vault = os.path.abspath(args.root) if args.root else default_root(fr)
    host = args.host or fr.hostname()
    try:
        cfg = load_config(vault)
        cmd = args.cmd
        if cmd is None:
            wizard = args.check or args.no_profile or cfg.get("default_command") == "wizard"
            cmd = "wizard" if wizard else "check"
        if cmd == "root":
            print(vault)
            return 0
        if cmd == "status":
            return cmd_status(fr, vault, host, args.json)
        if cmd == "register-machine":
            return cmd_register_machine(fr, vault, host, args.label)
        if cmd == "restore-profile":
            return cmd_restore_profile(vault, cfg, args.dry_run)
        if cmd == "wizard":
            return cmd_wizard(fr, vault, host, cfg, args.check or getattr(args, "w_check", False),
                              not (args.no_profile or getattr(args, "w_no_profile", False)))
        if cmd == "register":
            if args.one_root:
                if len(args.path) != 1:
                    print("ERR: --root NAME wants exactly one --path FOLDER", file=sys.stderr)
                    return 2
                return cmd_register_root(fr, vault, host, args.one_root, args.path[0])
            ledger = fr.read_ledger(vault)
            fr.cmd_register(vault, host, ledger, args.label, args.path)
            if args.profile:
                dp.assign(vault, host, args.profile)
                print("device profile: %s" % args.profile)
            return 0
        report = build_report(vault, host)
    except (fr.LedgerError, dp.ProfileError, ValueError) as exc:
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

#!/usr/bin/env python3
"""External file roots: named folders outside the vault, resolved per device.

A vault stays light by keeping binaries (decks, PDFs, exports) and live code
checkouts out of itself. This ledger, `.vault-meta/file-roots.json`, names those
folders and says where each one lives on each device, because a synced folder is
mounted differently on every machine.

    {
      "machines": {"work-laptop": "Work laptop (Windows)", "home-mac": "Home Mac"},
      "roots": {
        "client-files": {
          "description": "Client decks and exports, synced by a cloud drive",
          "paths": {
            "work-laptop": "C:/Users/you/CloudDrive/Client Files",
            "home-mac": "~/Library/CloudStorage/CloudDrive/Client Files"
          }
        }
      }
    }

A project note points at a root with two frontmatter fields:

    external_root: client-files
    external_path: "Harbour Project"

Resolution is per hostname and never blind. A device must be listed in `machines`
(otherwise: "not registered", exit 3, and how to register). A root with no path
for a registered device is not available there (exit 4), unless the root has a
`default` path, which only a registered device may use and which `list` marks.

    file-roots.py list
    file-roots.py resolve client-files ["Harbour Project/slides"]
    file-roots.py note wiki/projects/Harbour.md        # resolve a note's external_root/external_path
    file-roots.py register --label "Work laptop" --path client-files="C:/Users/you/CloudDrive/Client Files"

Options: --root DIR (vault, default: nearest folder with wiki/ or .vault-meta/),
--host NAME (default: VAULT_DEVICE_NAME, else the machine's hostname).
`resolve` prints only the path, so `cd "$(file-roots.py resolve client-files)"` works.
It does not check that the folder exists; `list` says whether it does.

Stdlib only, Python 3.8 or later. Tests: tests/test_file_roots.py
"""
import argparse
import json
import os
import re
import socket
import sys

LEDGER = os.path.join(".vault-meta", "file-roots.json")


class LedgerError(Exception):
    def __init__(self, message, code=2):
        Exception.__init__(self, message)
        self.code = code


def hostname():
    return os.environ.get("VAULT_DEVICE_NAME") or socket.gethostname()


def find_root(start):
    here = os.path.abspath(start)
    while True:
        if any(os.path.isdir(os.path.join(here, m)) for m in ("wiki", ".vault-meta")):
            return here
        parent = os.path.dirname(here)
        if parent == here:
            return os.path.abspath(start)
        here = parent


def read_ledger(vault):
    path = os.path.join(vault, LEDGER)
    if not os.path.isfile(path):
        return {"machines": {}, "roots": {}}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise LedgerError("%s: %s" % (path, exc))
    if not isinstance(data, dict):
        raise LedgerError("%s: expected a JSON object" % path)
    data.setdefault("machines", {})
    data.setdefault("roots", {})
    return data


def write_ledger(vault, data):
    path = os.path.join(vault, LEDGER)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, path)


def _ci_get(mapping, key):
    """(actual key, value) for a case-insensitive key, or (None, None)."""
    for k, v in mapping.items():
        if k.lower() == key.lower():
            return k, v
    return None, None


def resolve_root(ledger, name, host):
    """(path, source) where source is 'host' or 'default'. Raises LedgerError."""
    if _ci_get(ledger["machines"], host)[0] is None:
        raise LedgerError(
            "device %r is not registered in %s. Run: file-roots.py register --host %s "
            "--label \"...\" --path %s=<folder on this device>" % (host, LEDGER, host, name), 3)
    root = ledger["roots"].get(name)
    if root is None:
        raise LedgerError("no root named %r in %s (roots: %s)"
                          % (name, LEDGER, ", ".join(sorted(ledger["roots"])) or "none"), 2)
    paths = root.get("paths") or {}
    key, value = _ci_get(paths, host)
    if key is not None and value:
        return os.path.expanduser(value), "host"
    if paths.get("default"):
        return os.path.expanduser(paths["default"]), "default"
    raise LedgerError("root %r has no path for device %r (not used on this device, or run "
                      "register --path %s=...)" % (name, host, name), 4)


def join_sub(base, sub):
    """base/sub, refusing a subpath that leaves the root."""
    if not sub:
        return base
    sub = sub.replace("\\", "/")
    parts = [p for p in sub.split("/") if p not in ("", ".")]
    if sub.startswith("/") or re.match(r"^[A-Za-z]:", sub) or ".." in parts:
        raise LedgerError("subpath %r must stay inside the root" % sub, 2)
    return os.path.join(base, *parts)


def note_fields(path):
    """external_root and external_path from a note's frontmatter."""
    with open(path, "r", encoding="utf-8-sig") as fh:
        lines = fh.read().split("\n")
    out = {}
    if lines and lines[0].strip() == "---":
        for line in lines[1:]:
            if line.strip() == "---":
                break
            m = re.match(r"^(external_root|external_path)\s*:\s*(.*?)\s*$", line)
            if m:
                out[m.group(1)] = m.group(2).strip("'\"")
    return out


def cmd_list(vault, host, ledger):
    registered = _ci_get(ledger["machines"], host)[0] is not None
    print("device: %s (%s)" % (host, "registered" if registered else "NOT REGISTERED"))
    if not ledger["roots"]:
        print("no roots in %s" % LEDGER)
    for name in sorted(ledger["roots"]):
        desc = ledger["roots"][name].get("description", "")
        try:
            path, source = resolve_root(ledger, name, host)
            state = "ok" if os.path.isdir(path) else "FOLDER MISSING"
            note = " [default path]" if source == "default" else ""
            print("  %-20s %s  (%s)%s  %s" % (name, path, state, note, desc))
        except LedgerError as exc:
            print("  %-20s unavailable: %s" % (name, str(exc).split(".")[0]))
    return 0


def cmd_register(vault, host, ledger, label, paths):
    machines = ledger["machines"]
    key = _ci_get(machines, host)[0]
    if key is None:
        if not label:
            raise LedgerError("a new device needs --label \"...\"")
        machines[host] = label
    elif label:
        machines[key] = label
    for spec in paths:
        if "=" not in spec:
            raise LedgerError("--path wants NAME=FOLDER, got %r" % spec)
        name, folder = spec.split("=", 1)
        root = ledger["roots"].setdefault(name.strip(), {"description": "", "paths": {}})
        paths_map = root.setdefault("paths", {})
        for old in [k for k in paths_map if k.lower() == host.lower()]:
            del paths_map[old]
        paths_map[host] = folder.strip().replace("\\", "/")
    write_ledger(vault, ledger)
    print("registered %s%s" % (host, (" with " + ", ".join(p.split("=")[0] for p in paths))
                               if paths else ""))
    return 0


def main(argv):
    ap = argparse.ArgumentParser(description="External file roots ledger.")
    ap.add_argument("--root", help="vault root")
    ap.add_argument("--host", help="device name")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("list")
    r = sub.add_parser("resolve")
    r.add_argument("name")
    r.add_argument("subpath", nargs="?", default="")
    n = sub.add_parser("note")
    n.add_argument("file")
    g = sub.add_parser("register")
    g.add_argument("--label", help="human label for this device")
    g.add_argument("--path", action="append", default=[], metavar="NAME=FOLDER",
                   help="where root NAME lives on this device (repeatable)")
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    vault = args.root or find_root(os.getcwd())
    host = args.host or hostname()
    try:
        ledger = read_ledger(vault)
        if args.cmd in (None, "list"):
            return cmd_list(vault, host, ledger)
        if args.cmd == "register":
            return cmd_register(vault, host, ledger, args.label, args.path)
        if args.cmd == "note":
            fields = note_fields(args.file)
            if "external_root" not in fields:
                raise LedgerError("%s has no external_root:" % args.file, 2)
            base, _ = resolve_root(ledger, fields["external_root"], host)
            print(join_sub(base, fields.get("external_path", "")))
            return 0
        base, _ = resolve_root(ledger, args.name, host)
        print(join_sub(base, args.subpath))
        return 0
    except (LedgerError, OSError) as exc:
        print("file-roots: %s" % exc, file=sys.stderr)
        return getattr(exc, "code", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

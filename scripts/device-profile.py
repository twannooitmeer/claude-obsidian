#!/usr/bin/env python3
"""Device profiles: what this machine may load from the vault.

A vault can hold notes that one device should not pull into a session: say
personal notes, on a laptop that belongs to an employer. A profile in
.vault-meta/device-profiles.json names the notes a device leaves out, and the
device is matched by hostname. Two things then load less:

  - the SessionStart hook, which prints wiki/hot.md: the `## ` sections a
    profile hides are left out (`session-start` below);
  - bin/vault-search, which leaves the hidden notes out of its index, so they
    appear in no result, `links`, `outline`, `tags` or `stats`.

This is a FILTER, not access control. The files are still on disk and readable
by anything that opens them; index.md, log.md and any note that quotes a
hidden one still mention it. It prevents loading hidden notes by accident.

A device whose hostname is not listed has no profile and loads everything.

Config shape (every name below is an invented example):

    {
      "machines": {"work-laptop": "work"},
      "hot_budget": {"budget": 500, "ceiling": 600},
      "profiles": {
        "work": {
          "description": "Work device: personal notes stay out.",
          "hidden_label": "Personal notes",
          "hide_tags": ["domain/personal", "domain/finance/personal"],
          "hide_folders": ["wiki/people/", "wiki/health/"],
          "hide_paths": ["Journal/"],
          "hide_hot_sections": ["Personal Threads"]
        }
      }
    }

`hide_tags` matches a tag and everything below it (`domain/personal` also
hides `domain/personal/health`). `hide_folders` are path prefixes relative to
the vault root, matched ignoring case. `hide_paths` are path prefixes too,
matched exactly (case-sensitive, no leading slash). A note whose `project:`
links to a hidden note is hidden as well, so task notes follow their project.
`hide_hot_sections` are `## ` headings of wiki/hot.md. `hidden_label` is what
the session-start notice calls the hidden notes (default "Notes it hides").

`hot_budget` (top level, optional, for every device) makes session-start warn
when wiki/hot.md, below its frontmatter, has more words than `ceiling`
(default: `budget`). `advice` replaces the sentence after the warning.

    python3 scripts/device-profile.py                    # this device's profile
    python3 scripts/device-profile.py session-start      # what the hook prints
    python3 scripts/device-profile.py assign work        # put this device on a profile
    python3 scripts/device-profile.py unassign

Options: --root DIR (default: the nearest folder above the working directory
with wiki/ or .vault-meta/, else the folder above this script's folder when that
is a vault, as when the script is vendored into a vault's scripts/), --host NAME
(default: VAULT_DEVICE_NAME, else the machine's hostname).

The file works under either name, device-profile.py or device_profile.py, and
can be imported as a module. Stdlib only (no argparse: it runs on every session
start), Python 3.8 or later. Tests: tests/test_device_profile.py
"""
import json
import os
import re
import socket
import sys

CONFIG = os.path.join(".vault-meta", "device-profiles.json")
HOT_REL = "wiki/hot.md"
DEFAULT_LABEL = "Notes it hides"
DEFAULT_ADVICE = "Trim it before adding more; do not just append."
COMMANDS = ("show", "session-start", "assign", "unassign")
VAULT_MARKERS = ("wiki", ".vault-meta")
WIKILINK_RE = re.compile(r"\[\[([^\]|#^]+)")


class ProfileError(Exception):
    """The config cannot be read, or names a profile it does not define."""


class Profile(object):
    def __init__(self, name, machine, rules):
        self.name = name
        self.machine = machine
        self.description = str(rules.get("description", ""))
        self.hidden_label = str(rules.get("hidden_label") or DEFAULT_LABEL)
        self.hide_tags = [str(t).strip("/ ").lower() for t in rules.get("hide_tags", [])]
        self.hide_folders = [str(p).replace("\\", "/").lstrip("/").lower()
                             for p in rules.get("hide_folders", [])]
        # hide_paths: exact, case-sensitive prefixes of the vault-relative path.
        self.hide_paths = [str(p).replace("\\", "/") for p in rules.get("hide_paths", [])]
        self.hot_sections = [str(h).strip().lower() for h in rules.get("hide_hot_sections", [])]

    def hides(self, rel, tags):
        """True when a note is hidden by its own path or tags."""
        rel = rel.replace("\\", "/")
        if any(p and rel.startswith(p) for p in self.hide_paths):
            return True
        rel = rel.lower()
        if any(p and rel.startswith(p) for p in self.hide_folders):
            return True
        for tag in tags:
            tag = str(tag).strip().lstrip("#").lower()
            if any(tag == t or tag.startswith(t + "/") for t in self.hide_tags if t):
                return True
        return False

    def hidden_set(self, notes):
        """Rel paths of the notes this profile hides.

        ``notes`` is a list of (rel, tags, project), ``project`` being the raw
        `project:` frontmatter value or None. A note hidden by its own path or
        tags is in the set, and so is a note whose project links to one by file
        name: a task note has no tags of its own and follows its project. One
        step only; a note that follows a project does not pass that on.
        bin/vault-search applies the same rule.
        """
        hidden = set(rel for rel, tags, _ in notes if self.hides(rel, tags))
        names = set(os.path.basename(rel)[:-3].lower() for rel in hidden)
        for rel, _, project in notes:
            if rel in hidden or not project:
                continue
            targets = set(t.strip().lower() for t in WIKILINK_RE.findall(str(project)))
            if targets & names:
                hidden.add(rel)
        return hidden

    def hides_section(self, rel, heading):
        """True for a hot.md section this profile hides (also when it is searched)."""
        return (rel.replace("\\", "/") == HOT_REL
                and heading.strip().lower() in self.hot_sections)

    def strip_hot(self, text):
        """hot.md without the `## ` sections this profile hides."""
        out, skipping = [], False
        for line in text.split("\n"):
            if line.startswith("#"):
                level = len(line) - len(line.lstrip("#"))
                heading = line.lstrip("#").strip().lower()
                if level <= 2:
                    skipping = level == 2 and heading in self.hot_sections
            if not skipping:
                out.append(line)
        return "\n".join(out)


def hostname():
    return os.environ.get("VAULT_DEVICE_NAME") or socket.gethostname()


def is_vault(path):
    return any(os.path.isdir(os.path.join(path, m)) for m in VAULT_MARKERS)


def find_root(start):
    here = os.path.abspath(start)
    while True:
        if is_vault(here):
            return here
        parent = os.path.dirname(here)
        if parent == here:
            return os.path.abspath(start)
        here = parent


def default_root(cwd=None):
    """The vault above the working directory, else the one this script sits in."""
    cwd = os.path.abspath(cwd or os.getcwd())
    root = find_root(cwd)
    if is_vault(root):
        return root
    beside = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return beside if is_vault(beside) else cwd


def read_config(root):
    """The parsed config, or None when the file does not exist."""
    path = os.path.join(root, CONFIG)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise ProfileError("%s: %s" % (path, exc))
    if not isinstance(data, dict):
        raise ProfileError("%s: expected a JSON object" % path)
    return data


def load(root, host=None):
    """This device's Profile, or None when the device has none."""
    return profile_for(read_config(root), root, host)


def profile_for(config, root, host=None):
    if config is None:
        return None
    host = host or hostname()
    machines = {k.lower(): (k, v) for k, v in (config.get("machines") or {}).items()}
    if host.lower() not in machines:
        return None
    machine, name = machines[host.lower()]
    rules = (config.get("profiles") or {}).get(name)
    if not isinstance(rules, dict):
        raise ProfileError("%s: machine %s names profile %r, which is not defined"
                           % (os.path.join(root, CONFIG), machine, name))
    return Profile(name, machine, rules)


def hot_words(text):
    """Words in hot.md below its frontmatter, the count the budget is about."""
    body = text
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            body = text[end + 4:]
    return len(body.split())


def hot_budget(config):
    """(budget, ceiling, advice) from the config's `hot_budget`, or None when unset.

    A value that is not usable switches the warning off rather than failing the hook.
    """
    raw = (config or {}).get("hot_budget")
    if not isinstance(raw, dict):
        return None
    try:
        budget = int(raw["budget"])
        ceiling = int(raw.get("ceiling", budget))
    except (KeyError, TypeError, ValueError):
        return None
    return budget, ceiling, str(raw.get("advice") or DEFAULT_ADVICE)


def session_start(root, host=None):
    """What the SessionStart hook prints: the hot cache, filtered for this device."""
    path = os.path.join(root, *HOT_REL.split("/"))
    if not os.path.isfile(path):
        return ""
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    config = read_config(root)
    profile = profile_for(config, root, host)
    if profile is None:
        lines = [text]
    else:
        lines = ["Device profile: %s (%s). %s %s are left out of this hot cache and of "
                 "bin/vault-search on this device; do not open them."
                 % (profile.name, profile.machine, profile.description, profile.hidden_label),
                 "", profile.strip_hot(text)]
    budget = hot_budget(config)
    if budget is not None:
        n = hot_words(text)
        if n > budget[1]:
            lines.append("WARNING: hot.md is %d words, over its ~%d-word budget (ceiling %d). %s"
                         % (n, budget[0], budget[1], budget[2]))
    return "\n".join(lines)


def assign(root, host, name):
    config = read_config(root) or {}
    if name is not None and name not in (config.get("profiles") or {}):
        raise ProfileError("no profile named %r in %s; define it first" % (name, CONFIG))
    machines = config.setdefault("machines", {})
    for key in [k for k in machines if k.lower() == host.lower()]:
        del machines[key]
    if name is not None:
        machines[host] = name
    path = os.path.join(root, CONFIG)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(config, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, path)


class UsageError(Exception):
    pass


def parse_args(argv):
    """(command, profile, root, host) from argv; argparse is not used, see the docstring."""
    opts, pos, i = {"root": None, "host": None}, [], 0
    while i < len(argv):
        arg = argv[i]
        key = arg[2:].split("=", 1)[0] if arg.startswith("--") else None
        if key in opts:
            if "=" in arg:
                opts[key] = arg.split("=", 1)[1]
            elif i + 1 < len(argv):
                i += 1
                opts[key] = argv[i]
            else:
                raise UsageError("--%s needs a value" % key)
        elif arg.startswith("-") and arg != "-":
            raise UsageError("unknown option %s" % arg)
        else:
            pos.append(arg)
        i += 1
    command = pos[0] if pos else "show"
    if command not in COMMANDS:
        raise UsageError("unknown command %r; one of: %s" % (command, ", ".join(COMMANDS)))
    if len(pos) > 2 or (len(pos) == 2 and command != "assign"):
        raise UsageError("too many arguments")
    return command, (pos[1] if len(pos) == 2 else None), opts["root"], opts["host"]


def main(argv):
    if any(a in ("-h", "--help") for a in argv):
        print(__doc__)
        return 0
    try:
        command, name, root, host = parse_args(argv)
    except UsageError as exc:
        print("device-profile: %s" % exc, file=sys.stderr)
        return 2
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    root = root or default_root()
    host = host or hostname()
    try:
        if command == "session-start":
            sys.stdout.write(session_start(root, host))
            return 0
        if command in ("assign", "unassign"):
            if command == "assign" and not name:
                print("assign needs a profile name", file=sys.stderr)
                return 2
            assign(root, host, name if command == "assign" else None)
            print("%s: %s" % (host, ("profile " + name) if command == "assign"
                              else "no profile"))
            return 0
        profile = load(root, host)
    except ProfileError as exc:
        if command == "session-start":
            # Fail closed: on a misconfigured device print no hot cache at all.
            # Exit 0 so the hook does not fall through to another interpreter.
            print("device profile error, hot cache not loaded: %s" % exc)
            return 0
        print("device-profile: %s" % exc, file=sys.stderr)
        return 2
    if profile is None:
        print("%s: no device profile; everything loads." % host)
    else:
        print("%s: profile %s. %s" % (profile.machine, profile.name, profile.description))
        print("  hides tags: %s" % (", ".join(profile.hide_tags) or "-"))
        print("  hides folders: %s" % (", ".join(profile.hide_folders) or "-"))
        print("  hides paths: %s" % (", ".join(profile.hide_paths) or "-"))
        print("  hides notes whose project: links to a hidden note")
        print("  hides hot.md sections: %s" % (", ".join(profile.hot_sections) or "-"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

# Vendoring: the skills inside the vault

There are two ways to give a vault these skills:

- **Install the plugin** (README, "Install"). Claude Code keeps it in its own plugin folder on
  each machine and updates it from the marketplace. Simple, and right for a vault you only
  open on machines where you installed the plugin.
- **Vendor it**: copy the skills and their helpers into the vault itself, commit them with the
  vault, and refresh the copy now and then with `scripts/vendor.py`.

This page is about the second.

## Why a vault carries its own copy

A cloud session (a scheduled routine, Claude Code on the web, a session another session
started) clones the vault's repository and works in that clone. It loads the skills it finds
in the clone's `.claude/skills/`. A plugin installed on your laptop lives in your laptop's
Claude Code folder, not in the repository, so the cloud session does not have it. Marketplace
plugins configured for the repository have also failed to appear in cloud sessions. Skills
inside the repository are the one thing every session sees.

The same goes for several agents working on one vault (a desktop session, a routine, another
coding agent): with the skills in the vault, they all run the same version, the version that
is in git, and a change to a skill is reviewed like any other change.

A vendored copy can also carry your own edits: a skill reworded for your vault, a rule
added. `vendor.py apply` keeps those edits when it brings in the plugin's newer version.

## Never both

Do not install the plugin in a vault that has a vendored copy. Claude Code would load every
skill twice, once from `.claude/skills/wiki/` as `wiki` and once from the plugin as
`obsidian-claude-wiki:wiki`, and either may answer a request. The two copies may differ (your
edits, a different version), so which one ran is a matter of luck. If the plugin is installed
for your user, disable it for this vault: in the vault's `.claude/settings.json`, set
`"enabledPlugins": {"obsidian-claude-wiki@twannooitmeer": false}`, or install it with
`--scope local` only in the folders where you want it.

## The commands

`scripts/vendor.py` is one file, Python 3.8 or later, standard library only. It needs `git` on
the machine that runs it; the vault does not need to be a git repository.

### `init`: the first copy

Run from the plugin (any clone of this repository) or with the copy the plugin installed:

```bash
python3 <plugin>/scripts/vendor.py init --root /path/to/vault
```

It clones the source repository (by default `https://github.com/twannooitmeer/claude-obsidian`,
branch `lite`) into a temporary folder and copies, at that commit:

| From the plugin | Into the vault |
|---|---|
| `skills/` | `.claude/skills/` |
| `agents/` | `.claude/agents/` |
| `scripts/` | `scripts/` |
| `_templates/` | `_templates/` |
| `bin/vault-search` | `bin/vault-search` |
| `LICENSE` | `.claude/skills/LICENSE` |

The setup scripts, docs, tests and hooks stay in the plugin. A file the vault already has
with other content is not overwritten: it is listed, and `init` exits 1 so you read the list.
Files the vault has that the plugin does not are never touched.

`init` records where the copy came from in `.claude/skills/upstreams.json`:

```json
{
  "_about": "...",
  "upstreams": [
    {
      "name": "obsidian-claude-wiki",
      "repo": "https://github.com/twannooitmeer/claude-obsidian",
      "track": "branch:lite",
      "base": "<the commit the copy came from>",
      "base_label": "lite@1a2b3c4",
      "paths": [{"from": "skills", "to": ".claude/skills"}, "..."],
      "exclude": [".claude/skills/upstreams.json"],
      "checks": []
    }
  ]
}
```

Options: `--repo` (a URL or a local clone), `--track` (`branch:<name>`, or `latest-tag` for
the highest `vX.Y.Z` tag), `--name`. Keep `branch:lite` for now: the repository also carries
the tags of the project it was forked from, so `latest-tag` would pick one of those.

The file holds a list, so a vault can vendor more than one source (another skill collection,
say) under its own `name`, each with its own `paths`. `--only <name>` limits the other
commands to one of them.

Commit the copy and `upstreams.json` together.

### `check`: has the plugin moved?

```bash
python3 scripts/vendor.py check
```

Run from the vault root (or pass `--root`). It fetches the source's history only and prints
one line per upstream: up to date, or how many commits it is behind. Exit 0 when up to date,
10 when an update is available, 2 on an error. Cheap enough for a weekly routine.

### `apply`: bring the changes in

```bash
python3 scripts/vendor.py apply --report vendor-report.md
```

For every file under the mapped paths it compares three versions: the source at `base` (what
the vault's copy started from), the vault's file now, and the source at the new commit.

| Situation | Result |
|---|---|
| The source did not change the file | Left alone |
| You never changed the file | Replaced by the new version |
| Both changed it | Merged line by line (`git merge-file --diff3`) |
| Both changed the same lines | Conflict markers, labelled `<<<<<<< vault` and `>>>>>>> upstream <label>`, with the base in between |
| New in the source | Added |
| Deleted in the source, unchanged here | Deleted |
| Deleted in the source, changed here | Kept, and flagged |
| Changed in the source, deleted here | Left deleted, and flagged |
| Under an `exclude` path | Never touched; listed |
| Only in the vault | Never touched |

A text file that differs from `base` only in line endings (a Windows checkout with CRLF)
counts as unchanged. Then `base` moves forward to the new commit, and the report lists every
file by outcome plus the source's commit messages. Exit 0 when everything merged cleanly, 1
when a person must look (conflicts or flags), 2 on an error, in which case nothing was
written.

`base` moves forward even when conflicts are left: the markers are relative to the new
commit, and merging again from the old one would apply the same changes twice. Resolve the
markers by hand.

`--to <ref>` (with `--only`) moves to a specific commit or tag instead of the tracked one,
for catching up one step at a time. An upstream with a `hold` (a reason string) in
`upstreams.json` is reported by `check` and skipped by `apply` unless named with `--only` and
`--to`.

To drop a skill you do not want, delete its folder: `apply` leaves it deleted and flags it
when the source changes it. Add its path to `exclude` to stop the flag.

### `verify`: nothing half-merged

```bash
python3 scripts/vendor.py verify
```

Fails (exit 1) while any vendored file still holds conflict markers, and runs any `checks`
listed for the upstream, each with an optional `why`:

| Check | Meaning |
|---|---|
| `{"run": ["python3", "tests/..."]}` | a command run from the vault root; passes on exit 0 |
| `{"forbid_regex": "<regex>", "in": "<file>"}` | fails if any line of the file matches (multiline) |
| `{"forbid": "<text>", "in": "<file>"}` | fails if the text occurs in the file |

It does not trip over a Markdown heading underlined with `=======`, because it looks for the
labelled markers only. Run it before committing a refresh.

### `drift`: a copy that quietly diverged

```bash
python3 scripts/vendor.py drift [--allow FILE] [--cache DIR] [--offline]
```

Lists every vendored file that differs from the recorded `base` (edited, or deleted here) and
is not named in the allow-list. A file only in the vault, a path under `exclude`, and a CRLF-only
difference do not count. Exit 1 on undeclared drift and on a stale allow-list entry (one that
matches no drift any more, so the exceptions never outlive their reason); exit 0 otherwise.
Run it from a vault's tests.

The allow-list defaults to `vendor-allow.json` next to the config; each entry needs a reason,
and `path` is a file or a folder (`upstream` optionally limits it to one upstream):

```json
{"allow": [
  {"path": ".claude/skills/wiki", "why": "reworded for this vault's conventions"},
  {"path": "scripts/device_profile.py", "why": "renamed from device-profile.py", "upstream": "obsidian-claude-wiki"}
]}
```

It needs the `base` commit locally. A source that is a local path is read directly. A remote
one is cloned once into `--cache` (default `~/.cache/vendor-py`) and fetched only when `base`
is missing, so a primed cache runs with no network; `--offline` never fetches and exits 2 when
the commit is not there.

### `paths`, `track` and `hold`

`paths` entries are `{"from": ..., "to": ...}` pairs relative to the source and the vault. Each
side may be a folder or one file, and a file may take another name
(`scripts/device-profile.py` to `scripts/device_profile.py`). A bare string means the same path
on both sides. `track` is `branch:<name>` or `latest-tag`; an entry without one means
`latest-tag`. `--root` defaults to the folder above the script when that holds the config,
otherwise the current directory.

## How a skill finds its helpers

The skills call helpers by one convention, written in `skills/wiki/SKILL.md` under "Helper
scripts":

```bash
WM="${CLAUDE_PLUGIN_ROOT:-.}/scripts/wiki-mode.py"
```

Installed as a plugin, Claude Code sets `CLAUDE_PLUGIN_ROOT` to the plugin's folder, so the
helper comes from the plugin. Vendored, the variable is unset, the path becomes
`./scripts/wiki-mode.py`, and that is where `vendor.py` put it, relative to the vault root,
where sessions run. The search skill does the same with a fallback:

```bash
VS="${CLAUDE_PLUGIN_ROOT}/bin/vault-search"; [ -f "$VS" ] || VS="bin/vault-search"
```

This is also why `vendor.py` copies `scripts/`, `_templates/` and `bin/vault-search` to the vault root and
not under `.claude/`.

## What a vendored copy does not get

- **Hooks.** A plugin's `hooks/hooks.json` is loaded only for an installed plugin. To have
  them in a vendored vault, copy the entries into the vault's `.claude/settings.json` under
  `"hooks"`, and replace `${CLAUDE_PLUGIN_ROOT}/scripts/` with `scripts/` in each command.
  `hooks/README.md` says what each one does.
- **Slash commands** (`commands/`). The skills are invocable by name (`/wiki`, `/save`),
  which covers them.
- **Automatic updates.** The copy changes only when you run `apply`.

## Committing

In a git vault, the vendored files are ordinary files: commit `init`'s copy, and commit each
refresh as its own change with the report in the commit message or pull request. In a
cloud-synced vault without git, the copy works the same; you lose only the history of the
refreshes.

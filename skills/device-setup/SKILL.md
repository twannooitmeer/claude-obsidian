---
name: device-setup
description: "Set up a new or unregistered device against an existing vault: check the prerequisites (Python 3.8+, Git, Claude Code), register this machine's hostname in the file-roots ledger and optionally on a device profile, and report what differs from the vault's setup (git remotes, missing Obsidian community plugins, roots that do not exist yet). Never adds a git remote, installs a plugin or copies a secret. Distinct from the /wiki scaffold, which creates a NEW vault. Triggers on: set up this device, new device setup, onboard this machine, set up my new laptop, continue working on a new computer, register this machine, register this device, what is different on this device."
allowed-tools: Read, Write, Edit, Bash
---

# device-setup: an existing vault on a new machine

The vault already exists: you cloned it, or a cloud drive synced it. What it cannot carry is
whatever is specific to a machine: where the synced folders are mounted, whether Obsidian has
been opened on it, which plugins are installed, whether git has an identity. This skill finds
those gaps and fills the ones that are safe to fill. To make a **new** vault, use the `/wiki`
scaffold or `bin/new-vault.*`.

## What it will and will not do

| It does | It never does |
|---|---|
| Check Python 3.8+, Git, the `claude` command | Add, change or remove a git remote |
| Add this hostname to `.vault-meta/file-roots.json` and set its folders (`docs/file-roots.md`) | Write a git identity, a token or an SSH key |
| Put the hostname on a device profile when asked (`docs/device-profiles.md`) | Download or install an Obsidian plugin or theme |
| Report remotes (credentials masked), missing plugins, roots whose folder is missing | Copy a secret or an API key between devices |
| Restore a tracked Obsidian profile (appearance, plugin lists, snippets) into `.obsidian/`, backing up what it overwrites | Touch a plugin's own data file, or any key or token |
| Print what is left to do | Commit anything |

## Workflow

### 1. Read the report

From the vault folder (or pass `--root <vault>`):

```bash
bash bin/setup-device.sh            # macOS, Linux, Git Bash, cloud shell
powershell -File bin/setup-device.ps1   # Windows without Git Bash
```

Both find a Python 3.8+ and run `scripts/device-setup.py check`. It is read-only. Add `--json`
(`... check --json`) when you want to read the result programmatically. Inside a Claude Code plugin the scripts live in
`${CLAUDE_PLUGIN_ROOT}`; run them there with `--root <vault>`.

The report ends with "to do on this device". Work through that list; do not invent steps that are
not on it.

### 2. Register the device

Only if the report says the device is **not registered** (or a root has no folder here). Ask the
user for each folder; never guess one. Cloud-drive folders mount under a different name on every
OS and tenant, so a plausible-looking path is usually wrong.

```bash
python3 scripts/device-setup.py register --label "Work laptop" \
    --path client-files="C:/Users/you/CloudDrive/Client Files"
# and, if this device should leave some notes out of sessions:
python3 scripts/device-setup.py register --label "Work laptop" --profile work
```

The same ledger can be filled one root at a time, for a device that is already registered:

```bash
python3 scripts/device-setup.py status                     # per root: registered, folder exists
python3 scripts/device-setup.py register-machine --label "Work laptop"
python3 scripts/device-setup.py register --root client-files --path "C:/Users/you/CloudDrive/Client Files"
```

Not every root applies to every machine: skip one the user does not use here. This changes
`.vault-meta/file-roots.json` (and `device-profiles.json` with `--profile`). Say so and offer to
commit it; do not commit silently.

### 3. Restore the tracked Obsidian profile (when the vault has one)

Obsidian's own config (`.obsidian/`) usually stays out of git, so a vault can carry a hand-picked,
secret-free copy in `.vault-meta/obsidian-profile/`: top-level `*.json` files (appearance, core and
community plugin lists) and `snippets/*.css`. After Obsidian has opened the folder once (so
`.obsidian/` exists):

```bash
python3 scripts/device-setup.py restore-profile --dry-run   # what it would write
python3 scripts/device-setup.py restore-profile             # write it, backing up what it replaces
```

It copies config only. The plugins and the theme still have to be installed from inside Obsidian,
and a plugin whose data file holds a key (a local API plugin, a sync plugin) needs a fresh key on
this device; this tool never reads or copies one. Without a profile folder the command stops with
exit 2 and the other steps carry on.

`python3 scripts/device-setup.py wizard` (or `bin/setup-device.sh --check`, `--no-profile`) runs
the roots, the profile, `scripts/detect-transport.sh` and a closing checklist as one interactive
walk, asking before each write and skipping each step whose input is not in the vault. It is for a
person at a terminal; when you drive the setup in chat, use the subcommands above. A vault tunes
the text it prints, and which profile files it restores, in `.vault-meta/device-setup.json`
(`scripts/device-setup.py --help` lists the keys).

### 4. What stays manual

- **Obsidian**: install it, then Open folder as vault. "Create new vault" nests a vault inside the
  folder. If the report lists community plugins that are not installed, the user installs them from
  Settings, Community plugins. This tool does not download plugin code.
- **Git**: a missing identity (`git config user.name` / `user.email`) and a missing remote are the
  user's to set. If the vault should have a remote, ask which URL and then run `git remote add`
  yourself only after they say so. A vault inside a OneDrive or similar synced folder should not
  hold `.git` at all.
- **Secrets**: API keys and tokens are per device; generate a fresh one, never copy it from another
  machine.

### 5. Check again, then log

Run the report once more; "nothing to do on this device" means done. If the device was really
onboarded (not just checked), add an entry at the top of `wiki/log.md` with the device label and
anything unusual.

Search needs no device step: `bin/vault-search` is standard-library Python and indexes in memory.

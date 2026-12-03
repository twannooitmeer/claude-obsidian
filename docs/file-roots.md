# External file roots

A vault stays light and portable when it holds Markdown only. Decks, PDFs, spreadsheets,
exports and live code checkouts belong in folders outside it: a synced cloud folder for the
files, a plain local folder for code that has its own git history and must not sit inside a
synced one. The trouble is that the same folder is mounted somewhere else on every machine.

`.vault-meta/file-roots.json` is the ledger that names those folders and says where each one
is on each device. `scripts/file-roots.py` reads and writes it.

## The ledger

```json
{
  "machines": {
    "work-laptop": "Work laptop (Windows)",
    "home-mac": "Home Mac"
  },
  "roots": {
    "client-files": {
      "description": "Client decks and exports, synced by a cloud drive",
      "paths": {
        "work-laptop": "C:/Users/you/CloudDrive/Client Files",
        "home-mac": "~/Library/CloudStorage/CloudDrive/Client Files"
      }
    },
    "code": {
      "description": "Local checkouts, never synced",
      "paths": { "default": "~/code" }
    }
  }
}
```

It is plain data that holds hostnames and folder paths, so it goes in git with the vault only if
you are happy for those names to be in the history. A public vault should not.

## Resolution

For `resolve <root>` on this device:

1. The device must be in `machines`. If not, the answer is **not registered** (exit 3), with the
   command to register it. There is no fallback to another device's path: a path set up on one
   machine is wrong on most others, and a cloud folder mounts under a different tenant name on
   each OS.
2. If the root has a path for this hostname (case-insensitive), that is the answer.
3. Else, a registered device may use the root's `default`, if it has one. `list` marks such a
   path `[default path]`.
4. Else the root is not used on this device (exit 4).

`~` is expanded. A `subpath` is joined on and may not contain `..` or be absolute.

## Commands

```bash
python3 scripts/file-roots.py list                              # every root, as resolved here
python3 scripts/file-roots.py resolve client-files              # prints the path, nothing else
python3 scripts/file-roots.py resolve client-files "Harbour Project/slides"
python3 scripts/file-roots.py note wiki/projects/Harbour.md     # resolve a note's pointer
python3 scripts/file-roots.py register --label "Work laptop" \
    --path client-files="C:/Users/you/CloudDrive/Client Files"
```

`register` adds this device to `machines` (a new device needs `--label`) and sets its path on
each named root, creating the root when it is new. `--host NAME` or `VAULT_DEVICE_NAME`
overrides the hostname.

## Pointing a project note at a root

```yaml
external_root: client-files
external_path: "Harbour Project"
```

The folder for that project is the root's path on this device plus `external_path`. A session that
needs a project's files, or must write a generated deck or PDF for it, resolves the folder with
`file-roots.py note <note>` instead of guessing a location or asking for a pasted path.

## What goes where

- In the vault (`raw/`): small text that is fine to diff and keep in history.
- In a root: binaries and anything with its own `.git`.

To set a new machine up, the `device-setup` skill (`bin/setup-device.sh`) registers the device and
asks for each root's folder.

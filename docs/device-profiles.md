# Device profiles

A vault can hold notes that one machine should not pull into a session: personal notes on a
laptop that belongs to an employer, say. A device profile names what a device leaves out, and
the device is matched by hostname.

**This is a filter, not access control.** The files stay on disk and anything that opens them
can read them; `index.md`, `wiki/log.md` and any note that quotes a hidden one still mention it.
It stops hidden notes from being loaded by accident. If a note must not reach a device, keep it
off the device.

## What changes on a device with a profile

| Where | Effect |
|---|---|
| SessionStart hook | `wiki/hot.md` is printed without the `## ` sections the profile hides, under a one-line notice. |
| `bin/vault-search` | Hidden notes are not indexed, so no search, `links`, `outline`, `tags` or `stats` returns them. A passage in another note that links to a hidden note (by file name, title or alias) is left out too. The output says how many notes and passages were left out. |

A device that is not listed, and a vault without the file, behave as before.

## `.vault-meta/device-profiles.json`

```json
{
  "machines": {
    "work-laptop": "work"
  },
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
```

- `machines` maps a hostname (case-insensitive) to a profile name. Find yours with `hostname`.
- `hide_tags`: a tag and everything below it. `domain/personal` hides `domain/personal/health`
  and not `domain/personally`.
- `hide_folders`: path prefixes from the vault root, case-insensitive. A leading `/` is ignored.
- `hide_paths`: path prefixes from the vault root, matched exactly: case-sensitive, with `/` as
  the separator (a `\` in a note's path is read as `/`) and no leading `/`. `Journal/` hides
  `Journal/2026/Day.md` but not `journal/x.md`, `Journals/x.md` or `wiki/Journal/x.md`; leave
  out the trailing `/` to match file names that start with the prefix too. Use it when the
  prefix must not catch a folder that differs only in case; otherwise either key works, and
  both may be used together.
- **Project inheritance.** A note whose `project:` frontmatter links to a hidden note is hidden
  as well, so a task note, which usually has no tags of its own, follows its project. The link
  is matched on the hidden note's file name (`[[Family Budget]]`, `[[Family Budget|budget]]`,
  or one entry of a list); a link to its title or an alias does not count. It goes one step:
  a note whose project is a note hidden this way is not hidden by it.
- `hide_hot_sections`: `## ` headings in `wiki/hot.md`; their `###` subsections go with them.
- `hidden_label`: what the one-line notice above the hot cache calls the hidden notes
  ("Personal notes are left out of this hot cache ..."). Default: `Notes it hides`.
- `hot_budget` (top level, optional, applies to every device): the hook adds a warning line
  below the hot cache when `wiki/hot.md`, below its frontmatter, has more whitespace-separated
  words than `ceiling` (default: `budget`). The line names the count, the budget and the
  ceiling, followed by `advice` (default: `Trim it before adding more; do not just append.`).
  Leave the key out for no warning. A value that cannot be read switches the warning off; it
  never stops the hot cache from loading.

The file belongs in git with the vault, so every device reads the same one.

## Commands

```bash
python3 scripts/device-profile.py                # which profile this device has
python3 scripts/device-profile.py assign work    # put this device on the profile "work"
python3 scripts/device-profile.py unassign
python3 scripts/device-profile.py session-start  # what the hook prints
```

`--root DIR` names the vault. Without it the script uses the nearest folder above the working
directory that has `wiki/` or `.vault-meta/`, and when there is none, the folder above its own
`scripts/` folder if that is a vault. So a vault can vendor the file under either name,
`scripts/device-profile.py` or `scripts/device_profile.py`, call it from its own hook, and import
it as a module (`load`, `session_start`, `hot_words`, `Profile`, `ProfileError`). The script uses
no `argparse`, so a vault test that pins its imports to `json`, `os`, `re`, `socket` and `sys`
passes.

`--host NAME` or the environment variable `VAULT_DEVICE_NAME` overrides the hostname, for testing
a profile from another machine: `VAULT_DEVICE_NAME=work-laptop bin/vault-search "plank"`.

## Fails closed

If the file is unreadable, or a device names a profile that is not defined, the hook prints a
notice instead of `hot.md` and `bin/vault-search` refuses to search (exit 2). If Python is missing
on a device that has a profile file, the hook prints a notice too. A broken profile never turns
into everything loading.

## Search service

`bin/vault-search` drops hidden notes from the results of the optional search service as well, but
the query itself still goes to the service. Do not set `VAULT_SEARCH_URL` on a device whose profile
exists to keep content away from that service's operator.

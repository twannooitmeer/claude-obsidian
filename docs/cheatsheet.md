# Cheat sheet

## Say this

| To | Say |
|---|---|
| Set up or check the vault | `/wiki` |
| Add a source | `ingest raw/articles/<file>` |
| Add a web page | `ingest https://...` |
| Add everything new | `ingest all new files in raw/` |
| Ask the vault | `what do you know about <topic>?` |
| Keep an answer | `save this` |
| Research something new | `research <topic>` |
| Health check | `lint the wiki` |
| Roll up the log | `fold the log` |
| Leave yourself a to-do | `leave me a task to ...` |
| Catch up on work in other repos | `ingest recent work` |
| Use the vault on a new machine | `set up this device` |
| See or change where notes go | `/wiki-mode` |
| Find notes | `find notes about <topic>` |
| Add to a canvas | `/canvas` |

## Run this

From the vault root. Installed as a plugin, the files are in the plugin's folder; vendored,
they are in the vault.

```bash
python3 bin/vault-search "a question in your own words"
python3 bin/vault-search --tag domain/x --type project --status active
python3 bin/vault-search links "Note Name"        # what links in and out
python3 bin/vault-search outline "Note Name"      # headings with line numbers
python3 scripts/wiki-mode.py route concept "Name" --tags domain/x   # where a note goes
python3 scripts/wiki-mode.py get                  # current mode
python3 scripts/wiki-fold.py status               # unfolded log entries
python3 scripts/vault-doctor.py                   # mechanical health check, read-only
python3 scripts/task-digest.py                    # open, overdue and old task notes
python3 scripts/recent-work.py                    # commits and PRs elsewhere since the last ingest
python3 scripts/device-setup.py check             # what differs on this device
python3 scripts/vendor.py check                   # vendored copy behind the plugin?
```

On Windows, use `python` or `py -3` if `python3` is not found, and run shell scripts in Git
Bash.

## Where things are

| Path | What |
|---|---|
| `raw/` | Sources; never edited |
| `wiki/hot.md` | Recent context, rewritten each session |
| `wiki/log.md` | What happened, newest first, never edited |
| `wiki/index.md` | Catalog of notes |
| `wiki/1. Projects/` | Work in motion |
| `wiki/2. Areas/` | Ongoing responsibilities, decisions |
| `wiki/3. Resources/` | Concepts, people, software, sources, questions, synthesis |
| `wiki/4. Archives/` | Finished or inactive |
| `_templates/` | One template per note type |
| `.vault-meta/mode.json` | Mode, folder names, routing rules |

## Frontmatter, minimum

```yaml
---
type: concept
title: "Name"
created: 2026-01-01
updated: 2026-01-01
tags:
  - domain/x
status: developing
---
```

Tags are namespaced (`domain/...`) and never repeat the `type:`. Links are `[[Note Name]]`.

## Rules of thumb

- Search before creating a note; update rather than duplicate.
- One note, one thing.
- Read what an ingest wrote.
- No secrets in notes.
- Git or a synced folder, not both.

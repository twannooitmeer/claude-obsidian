---
name: task
description: "Session-end task notes: one note per thing left for the person when a session ends (a merge, a decision, a test on a device, a credential to enter), so it shows in an Obsidian Base instead of a recap that scrolls away. Searches before creating, files the note where wiki-mode routes a task, closes a finished one with an outcome line, installs the Open Tasks base, and prints a digest of what is open, overdue or looks done. Triggers on: leave a task, task for me, add a task note, what is left for me, open tasks, close the task, mark the task done, session-end tasks, task digest, which tasks are overdue, install the tasks base."
allowed-tools: Bash, Read, Write, Edit
---

# task: what a session leaves for the person

A session often ends with something only the person can do: merge a pull request, decide
between two options, test on a phone, enter a password. Written into the closing message, it
scrolls away. Written as a **task note**, it stays in `wiki/tasks/` and shows in the
**Open Tasks** base until someone closes it.

## When to write one

Before the session's wrap-up, for each thing left **for the person**:

- **Yes**: a merge, a review, a decision, a test on a device, a credential, a purchase, a call.
- **No**: work the session does in its next turn; a follow-up proposed as its own session;
  speculation; a step already on a project note's checklist. Nothing left: write nothing.

Task notes need no log entry and no status-tracker row; the session's own log entry is enough.

## Finding the tools

```bash
P="${CLAUDE_PLUGIN_ROOT}"; [ -n "$P" ] && [ -d "$P/scripts" ] || P="."
VS="$P/bin/vault-search"; MODE="$P/scripts/wiki-mode.py"; DIGEST="$P/scripts/task-digest.py"
```

Installed as a plugin, `${CLAUDE_PLUGIN_ROOT}` is the plugin's folder; vendored into a vault,
the same files sit under the vault's `bin/` and `scripts/`. Run everything from the vault
root. On Windows use `python` or `py -3` where `python3` is not found.

## Creating a task

1. **Name it as an imperative**, colon-free: `Review the draft budget`, `Merge PR 42 for the
   recipe site`, never `Budget follow-up`.
2. **Search first**, so one thing never becomes two notes:
   ```bash
   python3 "$VS" "review the draft budget" --type task --status pending
   ```
   If a pending task already covers it, update that note (body, `updated:`) and stop.
3. **Ask for the path**; never hardcode the folder:
   ```bash
   python3 "$MODE" route task "Review the draft budget"
   ```
   PARA answers `wiki/tasks/<name>.md`. A mode without a `task` route refuses (exit 2); then
   use `wiki/tasks/` and suggest adding `"routes": {"task": {"folder": "wiki/tasks"}}` for
   that mode in `.vault-meta/mode.json`.
4. **Write it from `_templates/task.md`** (the vault's copy if it has one, else the plugin's),
   with the Templater placeholders filled in:
   - `status: pending`
   - `project:` a wikilink to the project note, `"[[Recipe Site]]"`; empty when there is none
   - `due:` only for a real date (`YYYY-MM-DD`)
   - `session:` the session's title or a few words naming it
   - **Why it is yours**: one or two lines; the reasoning stays on the project note.
   - **Done when**: what the person will see when it is done.
   - **Outcome**: leave empty.

## Closing a task

When a session finishes a task, or finds it done:

- `status: done`, or `rejected` when it turned out not to be needed
- bump `updated:` to today
- one line under `## Outcome`: what happened, with a link if there is one

The base shows it under **Recently closed** for 14 days. Never delete a task note.

## The Open Tasks base

`references/Open Tasks.base` is an Obsidian Bases file (core plugin, Obsidian 1.9.10 or
later; no community plugin). Install it once per vault:

```bash
SKILL_DIR="${CLAUDE_PLUGIN_ROOT}/skills/task"; [ -d "$SKILL_DIR" ] || SKILL_DIR=".claude/skills/task"
[ -f "wiki/tasks/Open Tasks.base" ] || cp "$SKILL_DIR/references/Open Tasks.base" "wiki/tasks/"
```

It filters on `file.inFolder("wiki/tasks")`; if `wiki-mode.py route task` answers another
folder, change that line. Views: **Open by project**, **Due soon** (seven days), **Recently
closed** (fourteen days). Never overwrite a base the person has edited.

## The digest

```bash
python3 "$DIGEST"                 # Markdown: look at first, looks done, overdue, stale
python3 "$DIGEST" --json          # the same as JSON
python3 "$DIGEST" --write         # also writes wiki/meta/Task Digest.md
```

"Looks done" flags a pending task whose `## Outcome` is already written, or that a log entry
from after its creation closes in so many words (`Closed: [[Task]]`, `[[Task]] is done`). It
never closes anything: tell the person, and close it only when they agree. A weekly routine
for it is in `docs/routines.md`.

Tests: `tests/test_task_digest.py`.

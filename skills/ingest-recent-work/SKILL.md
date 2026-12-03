---
name: ingest-recent-work
description: "Pull work done outside the vault into the wiki: lists commits and merged or open pull requests since the last ingest across the repositories named in .vault-meta/work-repos.json, maps each repository to the project notes that already mention it, and files a log entry plus note updates. The script only reads; this skill does the filing. Triggers on: ingest recent work, what have I done since, catch the wiki up, sync my work into the wiki, ingest my commits, what did I miss, backfill the wiki, ingest cloud session work, what changed in my repos."
allowed-tools: Read, Write, Edit, Bash
---

# ingest-recent-work: catch the wiki up on work done elsewhere

Work on other repositories lands as commits and pull requests there, and a session in another
repository (a cloud session, say) often cannot write to the vault. This skill finds what happened
since the last ingest and files what is worth keeping.

## Set up once

Nothing is required. Without `.vault-meta/work-repos.json` the script discovers every git
repository under the file root named `dev-repos` (`docs/file-roots.md`) and also lists the pull
requests you authored on GitHub. To choose the repositories yourself, or to change any default,
create `.vault-meta/work-repos.json`. Names below are invented, every key is optional:

```json
{
  "repos": [
    {"name": "harbour-app", "path": "~/code/harbour-app", "github": "you/harbour-app"},
    {"name": "dock-tools", "root": "code", "path": "dock-tools"},
    {"name": "remote-only", "github": "you/remote-only"}
  ],
  "discover": false,
  "dev_root": "dev-repos",
  "account_prs": false,
  "output": "text",
  "include_merges": false,
  "notes_exclude": ["wiki/log.md", "wiki/index.md"]
}
```

- `repos`: a list you keep. `path` is a local checkout. With `root`, the path is relative to that
  external file root on this device, so one config works on every machine. `github`
  (`owner/name`): its pull requests are listed through `gh`, when `gh` is installed and signed in.
  `name` is also what the script searches the wiki for, together with `github`.
- Discovery is on when there is no `repos` list, or with `"discover": true` (listed and discovered
  repositories are merged). The root is this device's own folder from the ledger; a registered
  device without a folder for it is told so, and another machine's `default` is not used.
  `max_depth` and `skip_dirs` bound the walk; the vault itself and linked worktrees are left out.
- `account_prs`: also list the pull requests you authored anywhere, merged since the watermark and
  every open one (on by default when discovering).
- `output` is what a bare call prints, `text` or `json`; `--json` and `--text` override it.
- `include_merges` lists merge commits. `notes_exclude` is the notes left out when matching
  repositories to notes; `[]` counts the log too.
- `gh_command` (default `["gh"]`) is the command used for pull requests. `--no-gh` skips them.

## Workflow

### 1. Discover

```bash
python3 scripts/recent-work.py              # since the last recorded ingest (7 days without one)
python3 scripts/recent-work.py --days 14
python3 scripts/recent-work.py --since 2026-01-05 --json
```

It prints, per repository with news: merged pull requests since the watermark, **every open pull
request**, local commits on any branch since the watermark, and the wiki notes that mention the
repository (`project_notes`, project notes first; `log.md` and `index.md` are skipped by default,
they mention everything). With `account_prs`, the JSON also has a top-level `prs`: the pull requests
you authored in any repository, which is where a session that could not push to the vault leaves
its work. Warnings say what it could not do (no `gh`, a root that does not exist on this device).

An open pull request is **proposed** work. Say it is pending; never write it up as shipped.

### 2. Read before you write

Commit subjects are not knowledge. A log entry built from them is a changelog, which the repository
already has. For anything substantial read the change itself:

```bash
gh pr view <number> --repo <owner/name> --json title,body,files
git -C <path> show <sha> --stat
```

The wiki holds what the repository does not: what was tried and dropped, what turned out wrong,
what a future session needs to know. A dependency bump or a typo fix needs no page. If there is
nothing of that kind, one line in the log entry is enough.

### 3. Map to notes

Treat `project_notes` as a starting point. A repository that only appears in other notes may need
its own project note, or a section on an existing one; use `wiki-mode` for where a new note goes.
If a repository matches no note or several, ask the user rather than guess.

### 4. File it

Follow the vault's own conventions (the `wiki-ingest` skill and the vault's `CLAUDE.md`):

- Add one entry **at the top** of `wiki/log.md`, a piece of work per entry, not a repository or a
  commit per entry. Never edit past entries.
- Update the project notes you touched, and the status table if the vault keeps one.
- Add new pages to `wiki/index.md`. Rewrite `wiki/hot.md` only for work that is genuinely
  significant; it is a cache, rewritten whole.
- Work the user must still do goes in a task note, not in a recap that scrolls away.

### 5. Record the watermark, last

```bash
python3 scripts/recent-work.py --set-watermark
```

Only after the notes are written, because setting it early makes the next run skip work that was
never filed. It is a UTC timestamp, so a second run on the same day does not list what the first
already filed. This is the only thing the script writes. Open pull requests keep appearing on every
run on purpose: an unreviewed one ageing quietly is what the sweep should keep showing.

## Judgement

- Report reversals and failures as plainly as successes; a reverted approach is the story.
- Do not invent causation between things that happened the same day.
- Do not file commit-message prose as insight.

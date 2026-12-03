# WIKI.md: the vault schema

The reference for how a vault kept by the obsidian-claude-wiki skills is laid out and
written. The skills carry the procedures (`skills/<name>/SKILL.md`); `AGENTS.md` has the rules
in short. This file is the long form of the data model: where things go, what a note looks
like, and what the shared files contain.

## Three layers

| Layer | Folder | Who writes it |
|---|---|---|
| Sources | `raw/` (an older vault: `.raw/`) | You drop files in; agents never change their content |
| Wiki | `wiki/` | The agent, through the skills; you edit freely too |
| Schema | `AGENTS.md`, `CLAUDE.md`, `.vault-meta/`, `_templates/` | You, deliberately |

The raw folder's name comes from `python3 scripts/wiki-mode.py raw`; `raw_folder` in
`.vault-meta/mode.json` can name another.

## Folders (PARA, the default)

```
raw/
  articles/  transcripts/  assets/        add others as needed
wiki/
  index.md       catalog of notes
  log.md         operations, newest first
  hot.md         recent context
  overview.md    what the vault is about
  1. Projects/   work in motion, one note per project
  2. Areas/      ongoing responsibilities, goals, decisions (flat)
  3. Resources/
    concepts/  people/  software/  sources/  questions/  synthesis/
  4. Archives/   finished or inactive notes, any type
  tasks/         one note per thing left for a person after a session
  meta/          dashboards, lint reports
  folds/         log rollups (created by the first fold)
_templates/
.vault-meta/
  mode.json      the mode, folder names, routing rules
  locks/         page locks (git-ignored)
```

Every name above is configuration. `scripts/wiki-mode.py folders` lists what a new vault
gets, `config` prints the effective settings, and `route <type> "<name>" --tags ...` prints
the path for a new note. The other modes (Generic, LYT, Zettelkasten) and the six vault-type
presets are in `skills/wiki-mode/SKILL.md` and `skills/wiki/references/modes.md`.

### Placement rules

- A note's `type:` decides its folder, through the router. A note useful to a project is
  not project work: `1. Projects/` holds `type: project` notes only.
- `questions/` holds genuinely open questions. A question that has been answered becomes a
  `synthesis` note in `synthesis/`.
- `4. Archives/` keeps a note's original `type:`; archiving is a move, not a retype.
- A note is never moved just to tidy the tree. Links are by name, so a move never breaks
  one, but it does break a reader's memory of where things are.

## Frontmatter

Flat YAML; no nested objects, which Obsidian's Properties view cannot edit.

Every note:

```yaml
---
type: concept
title: "Human-readable title"
created: 2026-01-01
updated: 2026-01-01
tags:
  - domain/example
status: developing
related:
  - "[[Other Note]]"
sources:
  - "[[Source Page]]"
---
```

Types, one template each in `_templates/`:

| Type | Extra fields |
|---|---|
| `source` | `source_type`, `author`, `date_published`, `url`, `confidence` (high, medium, low), `key_claims` |
| `concept` | `complexity`, `domain`, `aliases` |
| `entity` | `entity_type` (person, organization, product, repository, place), `role`, `first_mentioned` |
| `project` | `aliases` |
| `decision` | `date`, `aliases` |
| `question` | `question`, `answer_quality` (draft, solid, definitive) |
| `synthesis` | `aliases` |
| `comparison` | `subjects`, `dimensions`, `verdict` |
| `resource` | `purpose` (a procedure, guide or checklist: how to do X, where a concept is what X is) |
| `task` | `project`, `due`, `session` |

Plus `meta` for `index.md`, `log.md`, `hot.md`, `overview.md` and dashboards, and `fold` for
pages in `wiki/folds/`.

### Status values

- Reference notes: `seed`, `developing`, `mature`, `evergreen`.
- Projects and deliverables: `planning`, `active`, `done`, `archived`.
- Decisions, questions, tasks: `pending`, `resolved`, `done`, `rejected`.

Use these; do not invent new values.

### Tags

Namespaced: `domain/...`, `client/...`, `project/...`, `sector/...`. A tag never repeats the
`type:` (no `concept` tag on a concept). `tags:` holds taxonomy only; links go in `related:`
and `sources:`.

## Links

- `[[Note Name]]`, by file name. File names are unique across the vault, so a link carries no
  path and survives any move.
- Display text: `[[File Name|shown text]]`. An alias in a note's `aliases:` helps search find
  it, but a link still names the file.
- A heading link names the heading as written: `[[Note#Some heading]]`.
- Every note built from a source lists the source page in `sources:`; a research hub lists
  every note it spawned in `related:`, and each of them lists the hub back.

## Shared files

### `wiki/hot.md`

About 500 words, overwritten whole, never appended. A session reads it first.

```markdown
---
type: meta
title: "Hot Cache"
updated: 2026-01-01
---
# Recent Context

## Last Updated
2026-01-01: what the last session did, in one line

## Key Recent Facts
- the most important current fact

## Recent Changes
- Created [[New Note]]; updated [[Existing Note]]

## Active Threads
- Thread name: one line on where it stands
```

One line per thread keeps a merge conflict between two sessions one line wide.

### `wiki/log.md`

Append-only, newest entry first, directly under the frontmatter. Past entries are never
edited; a correction is a new entry.

```markdown
## [2026-01-01] ingest | Source Title
- Source: raw/articles/file.md
- Summary: [[Source Title]]
- Created: [[Page One]], [[Page Two]]
- Updated: [[Page Three]]
- Key insight: one sentence
```

The operation is one word, such as `ingest`, `query`, `save`, `lint` or `fold`; the fold
looks for `fold` exactly. In git, `merge=union` keeps entries from two branches. The fold
rolls the oldest entries into `wiki/folds/`; see `docs/multi-session.md` and
`docs/scheduled-fold.md`.

### `wiki/index.md`

A catalog: one line per note under a heading per kind, `- [[Note]]: what it is`. Updated on
every ingest. In a large vault, search with `vault-search` rather than reading the index.

## Raw files

The content of a file in `raw/` is never changed. The one exception is ingest-tracking
frontmatter, stamped the first time a file is processed, because it travels with the file
through a rename:

```yaml
---
ingested: true
ingested_at: 2026-01-01
wiki_pages:
  - "wiki/3. Resources/sources/Source Title.md"
---
```

or, for a file deliberately not ingested:

```yaml
---
ingested: false
last_checked: 2026-01-01
skip_reason: "duplicate of an ingested source"
---
```

## Reading the vault economically

- `wiki/hot.md` first; it may hold the answer.
- Then `vault-search` and the passages it returns, not whole notes.
- Three to five notes per question; more means the question is too wide.
- Keep notes short: split one that covers two things.

## Git

Optional. With git: `.gitattributes` from `skills/wiki/references/gitattributes-template`
(LF line endings, `wiki/log.md merge=union`), and `skills/wiki/references/git-setup.md` for
the rest. Without git, in a synced folder, everything works except history and branches.
Never both a synced folder and `.git`.

## Visual layer

Optional: `skills/wiki/references/css-snippets.md` (folder colours, callouts such as
`[!contradiction]` and `[!gap]`), `skills/wiki/references/plugins.md` (recommended community
plugins), and the `canvas` and `obsidian-bases` skills.

# AGENTS.md

Instructions for any coding agent (Claude Code, Codex, Cursor, Gemini CLI, Copilot and
others) working in a vault that uses the obsidian-claude-wiki skills, or in this repository.
It is the one instruction file: `CLAUDE.md` imports it with `@AGENTS.md`, and other agents
read it directly. This repository is both the plugin and a small vault, so both parts below
apply here.

A vault can copy the first part as its own `AGENTS.md` and add a `CLAUDE.md` that holds the
line `@AGENTS.md` and whatever only Claude needs.

## Part 1: working in a vault

### Layout

```
raw/            sources: never edit their content (ingest-status frontmatter excepted)
wiki/           the notes the agent writes and keeps
  hot.md        recent context, about 500 words; read it first
  index.md      catalog of notes
  log.md        what happened, newest entry first; never edit a past entry
  overview.md   what the vault is about
_templates/     one template per note type
.vault-meta/    mode.json (the mode and routing rules), locks
```

In the default PARA mode, `wiki/` holds `1. Projects/`, `2. Areas/`, `3. Resources/` (with
`concepts/`, `people/`, `software/`, `sources/`, `questions/`, `synthesis/`), `4. Archives/`,
`tasks/` and `meta/`. A vault may name these differently; `.vault-meta/mode.json` is the
truth, not this list. An older vault may use `.raw/` instead of `raw/`.

### Finding notes

Search with `vault-search`, never with grep or a glob: grep finds only notes that use your
exact words.

```bash
python3 bin/vault-search "the question, in the user's words"
```

With the plugin installed, the tool is `${CLAUDE_PLUGIN_ROOT}/bin/vault-search`; vendored, it
is `bin/vault-search` in the vault. Read the `path:line` passages it returns, not whole notes.
Hits under `related via [[wikilinks]]` matched no keyword and are one link away from a strong
hit. A line starting `!!` means a term occurs in no note: say so rather than stretching a
weak match.

### Writing notes

- Every note has YAML frontmatter with at least `type`, `title`, `created`, `updated`,
  `tags`, `status`.
- The `type:` decides the folder. Ask the router instead of choosing a folder:
  `python3 scripts/wiki-mode.py route <type> "<name>" --tags <tags>` (or
  `${CLAUDE_PLUGIN_ROOT}/scripts/wiki-mode.py`). It refuses an unknown type with exit 2;
  then decide where the type belongs, do not invent a folder.
- Start a note from the matching file in `_templates/` when there is one.
- Tags are namespaced (`domain/...`, `client/...`, `project/...`) and never repeat the
  `type:`.
- Links are `[[Note Name]]`: file names are unique, so links carry no paths. An alias is
  display text: `[[File Name|shown text]]`.
- Search before creating; update an existing note rather than writing a second one.
- Research is named `Research - <topic>`: an open question goes to `questions/`, a finished
  write-up to `synthesis/`, and it links to every note it spawned, each linking back.
- Cite the source page from every note built from a source.

### After a change

- Add an entry at the **top** of `wiki/log.md`: `## [YYYY-MM-DD] <operation> | <title>`,
  then bullets. Never edit an older entry; a correction is a new entry.
- Rewrite `wiki/hot.md` whole at the end of a session: recent facts, recent changes, one
  line per open thread. Never append to it.
- Update `wiki/index.md` when a note is added.
- When another session or agent may write the same page, take a lock first:
  `bash scripts/wiki-lock.sh acquire <page>` and `release <page>` after.

### Git, when the vault has it

- `wiki/log.md` has `merge=union` in `.gitattributes`: two branches that each added an entry
  merge cleanly. Merge the base branch into your branch before its pull request is merged,
  because GitHub's merge button ignores the attribute.
- Never run `git init` in a vault unasked, and never inside a OneDrive, Dropbox or iCloud
  folder.

### Never

- Edit the body of a file in `raw/`.
- Write a secret (password, token, key) into a note.
- Commit large binaries; link to them where they live.

## Part 2: working on this repository

The plugin is `obsidian-claude-wiki`, the `lite` line of claude-obsidian. Read
[FORK.md](FORK.md) (six rules) and [ROADMAP.md](ROADMAP.md) before changing anything.

- **Skills are Markdown**, in `skills/<name>/SKILL.md`, with `name` and `description`
  frontmatter. A skill never requires a package to be installed.
- **Helpers are standard library only**: Python 3.8 or later (no 3.9+ syntax or library
  calls), or bash that runs in Git Bash (no `flock`, no GNU-only flags). No new dependency.
- **A helper is found by one convention**: `${CLAUDE_PLUGIN_ROOT:-.}/scripts/<helper>`, so it
  works installed as a plugin and vendored into a vault (`skills/wiki/SKILL.md`, "Helper
  scripts"; `docs/vendoring.md`).
- **Conventions are configuration**: folder names and routing come from
  `.vault-meta/mode.json` through `scripts/wiki-mode.py`, never from a path written in a skill.
- **Tests**: `make test` runs every `tests/test_*.py` and `tests/test_*.sh`. They are
  hermetic (throwaway folders and repositories, no network) and run in CI on Ubuntu, macOS
  and Windows (Git Bash), plus Python 3.8. A new helper comes with a test.
- **Manifests**: `claude plugin validate .` must pass. The version is in
  `.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json`; keep them equal.
- **Nothing private ships**: no client or employer names, hostnames, personal paths or
  credentials, in code, docs, tests or commit messages (`tests/test_no_private_names.py`).
- **No em-dashes** in anything written here; use a comma, a period or another sentence.
- **Changelog**: add what changed under the top section of `CHANGELOG.md`.
- **Upstream**: never open a pull request against the upstream repository from this line;
  pull requests go to `twannooitmeer/claude-obsidian`, base `lite`.

# About this fork

This is the `lite` line of [AgriciDaniel/claude-obsidian](https://github.com/AgriciDaniel/claude-obsidian),
maintained by Twan Nooitmeer. It branches from upstream **v1.9.2** (`cb93ff6`, 2026-05-28), the
last release before upstream rebuilt the product around a Python core. MIT licensed, as upstream;
`LICENSE` and `ATTRIBUTION.md` are kept.

## Why it exists

From v2.0.0 every upstream skill starts by locating a Python package (`claude_obsidian`, 3.11 or
later, about 1 MB by v3.0.1) and routes each vault write through it. Vault writes are refused on
native Windows (WSL is required), symlinks and junctions are refused, the raw folder is fixed at
`.raw/`, and the page types and PARA folders are fixed lists. That is a sound design for
transaction safety, and the wrong one for a vault that is edited from Windows laptops, a Mac and
cloud sessions, with its own conventions.

This line keeps the earlier shape and builds on it.

## Rules of this line

1. **Skills are Markdown.** A skill never needs a package to be importable before it can run.
2. **Helpers are small and standard-library only.** Python 3.8 or later, or POSIX shell that also
   runs in Git Bash. No `pip install`, no model download, no index to build, no local service.
3. **Every platform is a write platform.** Native Windows, macOS, Linux and a cloud clone. CI runs
   on all three operating systems; a helper that needs `flock`, GNU `date` or WSL does not ship.
4. **The vault's conventions are configuration, not code.** Folder names, page types, PARA
   subfolders and tag rules are read from `.vault-meta/`, with PARA as the default.
5. **It works without git, and with it.** A vault in OneDrive without `.git` loses history, not
   function. A vault in git gets multi-session safety (see `ROADMAP.md`).
6. **Nothing private ships.** No client names, hostnames or personal paths; a test checks it.

## Branches

| Branch | What it is |
|---|---|
| `lite` | This line. Becomes the default branch once the first port wave lands. |
| `main` | A mirror of upstream `main` as of v2.1.0, kept for reference and upstream pull requests. |
| `feat/stop-hook-fold-backlog-warning` | Upstream pull request 158, also wanted here. |

## Plugin name

The plugin is named `obsidian-claude-wiki`. Claude Code's `claude plugin validate` refuses a
third-party plugin whose name starts with `claude-`. The repository keeps the name
`claude-obsidian`.

## Taking changes from upstream

This line is going somewhere else than upstream: a plugin that runs in any place where you can
reach your vault. Upstream is checked from time to time for functionality worth adopting. Its v2
and v3 skill text assumes the core, so it is never merged wholesale; a change that stands by
itself (the defuddle URL safety contract of v2.0 is the example) is ported by hand and noted in
`CHANGELOG.md` with the upstream commit. Upstream's other vault modes (LYT, Zettelkasten,
Generic, vault types A to F) stay; PARA becomes the default.

## State of this branch

v1.9.2 with the hybrid retrieval pipeline, the bundled Obsidian community plugins, upstream's
demo vault, its audits and the per-tool rule files removed; auto-commit made opt-in; the
manifests renamed. The vault's own tools are not ported yet. Known at this point, on macOS:
`make test` fails in the lock, address and tiling tests because the v1.9.2 helpers call `flock`,
and `boundary-score.py` needs Python 3.10. Those are the first things the port replaces. See
`ROADMAP.md`.

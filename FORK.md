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
| `lite` | This line, the default branch. Plugin version 1.12.0. |
| `main` | A mirror of upstream `main` as of v2.1.0, kept for reference and upstream pull requests. Not for this line's work. |
| `upstream` (remote) | Upstream's repository. Nothing from this line is ever pushed or proposed there. |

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

Plugin `obsidian-claude-wiki` 1.12.0, on `lite`. Roadmap waves 0 to 3 and the "Later" list are
built (see `ROADMAP.md` and `CHANGELOG.md`): `vault-search`, PARA routing from
`.vault-meta/mode.json`, the scripted fold and log rotation, locks that run without `flock`,
`vault-doctor`, `vendor.py`, device profiles, file roots, device setup, recent-work ingest,
task notes, sub-session briefs, a routine pack, and CI on Windows, macOS and Linux. Hybrid
retrieval, the bundled community plugins and upstream's per-tool rule files are gone;
auto-commit is opt-in. 1.11.0 closed the gaps the first adopting vault found (router rules, `hide_paths`, the fold's failure comparison, the Windows `python` fallback). 1.12.0 made every helper cover what that vault's own copy did, and added `vendor.py drift`, so a vault vendors the files byte for byte and a test fails on drift. `make test` passes on macOS. DragonScale (addresses and tiling) sits in
`extras/` and is off.

## Next

- Real-Windows checks of the PowerShell scripts.
- Open the `.base` files in Obsidian.
- Run the routine prompts once.
- Review upstream periodically.
- Lessons from a second starter pack.

The vault-side adoption guide is `docs/vendoring.md`.

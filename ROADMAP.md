# Roadmap

Status words: **done**, **open** (not finished). Waves 0 to 3 and the "Later" table are done and
are in 1.10.0 (`CHANGELOG.md` has the detail); what is open is under "Next" at the end.

## Wave 0: the fork (done)

- Branch `lite` from v1.9.2; manifests renamed to `obsidian-claude-wiki`.
- Removed: hybrid retrieval (`bm25-index.py`, `contextual-prefix.py`, `rerank.py`,
  `retrieve.py`, the benchmark scripts, `bin/setup-retrieve.sh`, the `wiki-retrieve` skill and
  their tests). It needed a per-device setup run, a git-ignored index and a local Ollama, so it
  could not work in a cloud session. `vault-search` replaces it in wave 1.

## Wave 1: what the vault already runs (done)

Shipped: everything below, as `bin/vault-search`, `wiki-mode.py`, `wiki-fold.py`, `wiki-lock.sh`,
the skill changes and the Stop-hook warning.

| Item | What it brings | Source in the vault |
|---|---|---|
| `vault-search` | One search command, standard library only, indexed in memory on every run so it is never stale. Ranked passages as `path:line`, one-hop link-graph hits, query expansion from the vault's own words, an honest "not present anywhere". Filters by tag, type, status, path and date; `links`, `outline`, `tags`, `stats`. An optional remote service for search by meaning stays behind an environment variable. | `bin/vault-search`, its skill, `tests/test_vault_search.py`, `tests/eval_retrieval.py` |
| `wiki-query` on `vault-search` | Query reads search hits instead of scanning `index.md` by eye. | skill text |
| PARA as the standard | `/wiki` scaffolds PARA directly (`1. Projects` to `4. Archives`), instead of asking for vault type A to F and leaving PARA to a second skill. A page's `type:` decides its folder; `wiki-mode.py route <type> "<name>" --tags ...` answers the path and refuses an unknown key. Subfolders come from `.vault-meta/mode.json`, not from code. The other modes (Generic, LYT, Zettelkasten) stay available. | `scripts/wiki-mode.py`, `tests/test_wiki_mode.py`, `_templates/` |
| Visible raw folder | `raw/` by default, `.raw/` still recognised in an existing vault. A hidden folder is invisible in Obsidian and in most sync tools. | skill text |
| Namespaced tags | Tags are `domain/...`, `client/...`, and never repeat `type:`. Ingest, save, autoresearch and fold stop seeding flat tags. | skill text, fold and PARA templates |
| Multi-session `log.md` | Newest entry first, never edited, `merge=union` in `.gitattributes` so two branches that each add an entry merge without a conflict. A test pins it. | `.gitattributes`, `tests/test_log_union_merge.py` |
| Multi-session `hot.md` | Overwritten whole, never appended; one line per open thread so a conflict is one line wide; the SessionStart hook prints it. | hooks, skill text |
| Page locks that run everywhere | `wiki-lock.sh` without `flock`, tested on macOS and Git Bash. | `scripts/wiki-lock.sh`, `tests/test_wiki_lock.py` |
| Scripted fold | `wiki-fold.py`: the fold as a deterministic script instead of a skill a person starts, so it can be scheduled. | `scripts/wiki-fold.py`, `tests/test_wiki_fold.py` |
| Scheduled auto-fold | A routine prompt and a cron example that run the fold daily and open a pull request (git vault) or write in place (no git). With the Stop-hook warning when the log nears a fold batch (upstream pull request 158). | routine on the maintainer's devbox |
| Ingest that wires both ways | The source page is cited from every page built from it. Ingest status travels in the raw file's frontmatter, so it survives a rename. | `wiki-ingest` skill text |
| defuddle safety contract | https only; credentials, private hosts and cross-host redirects refused; current `defuddle parse` syntax. | `defuddle` skill text |
| Research hubs | `Research - <topic>`: open questions in `questions/`, finished write-ups in `synthesis/`, linked back from every page they spawned. | `autoresearch`, `save` skill text |

## Wave 2: the vault as something testable (done)

Shipped: `scripts/vault-doctor.py`, `tests/test_skills.py`, CI on three operating systems with
an install test, and `tests/test_no_private_names.py`.

- **`vault-doctor`**: one standard-library checker in place of the model-driven half of
  `wiki-lint`: type against folder, canonical `status`, tag rules, colon-free and unique
  filenames, wikilinks and Markdown path links that resolve, orphans, HTML attachments that are
  whole documents. Lint keeps the judgement calls (stale claims, missing cross-references).
- **Skills tested as skills**: frontmatter lint, a static security scan, and sample requests
  that must still reach the right skill.
- **CI on Windows, macOS and Ubuntu**, plus an install test from a throwaway `CLAUDE_CONFIG_DIR`,
  which is what found three install-breaking problems in a team starter pack.
- **Leak test**: hashed client and host names that must not appear anywhere in the repository.

## Wave 3: starter-pack fit (done)

Shipped: `bin/new-vault.*`, `bin/check.*`, `scripts/vendor.py`, the `/wiki` git question, and
`docs/` (install guide, ways of working, first week, cheat sheet, vendoring, search by meaning).

Lessons from rolling the plugin out to a team on Windows laptops:

- `new-vault` scripts for PowerShell and shell: create the folder, tell the user to **Open folder
  as vault** (Obsidian's "Create new vault" nests it), warn about `.git` inside OneDrive.
- `/wiki` asks before `git init`, and every hook is a no-op without `.git`.
- A `-CheckOnly` prerequisite check that needs only Claude Code, Git and Python 3.8.
- `vendor` command: copy the skills into a vault's `.claude/skills/`, because a cloud session
  loads only what is in the clone and marketplace plugins have failed to appear there.
- Docs in three pages: ways of working, first week, cheat sheet.
- **Vendoring explained** in the README and `docs/vendoring.md`: why a vault that is used from
  cloud sessions copies the skills into its own `.claude/skills/` (a cloud session loads only
  what is in the clone), how the `vendor` command does it, how a refresh three-way merges so
  local edits survive, and why a vault never installs the plugin on top of a vendored copy
  (every skill would load twice).
- **Search by meaning** in `docs/search-by-meaning.md`: how the optional service works (the
  same lexical ranking fused with a local multilingual embedding model in pgvector, with the
  local search as the fallback), the client contract behind `VAULT_SEARCH_URL`, and a link to
  the service's own repository. The service is not part of this plugin: it needs Python 3.12,
  Postgres and a model.

## Later (done)

All eleven shipped in 1.10.0.

| Idea | Why | Shipped as |
|---|---|---|
| A merge driver for `hot.md` | Union merge is wrong for it; a driver keyed on the thread name would let two sessions change different threads without a conflict.  `scripts/hot-merge.py` |
| Session-end task notes | One note per thing left for the human, surfaced in an Obsidian Base, instead of a recap that scrolls away.  skill `task`, `scripts/task-digest.py` |
| Device profiles | A work device leaves personal notes out of search and out of the hot cache. A filter, not access control.  `scripts/device-profile.py`, `docs/device-profiles.md` |
| External file roots | A ledger of named folders outside the vault for binaries and code, resolved per hostname.  `scripts/file-roots.py`, `docs/file-roots.md` |
| Device setup | Reproduce an existing vault's Obsidian profile and remotes on a new machine.  skill `device-setup`, `scripts/device-setup.py`, `bin/setup-device.*` |
| Recent-work ingest | Pull commits and merged pull requests from other repositories into project notes.  skill `ingest-recent-work`, `scripts/recent-work.py` |
| Sub-session briefs | A brief template so a session started by another session still writes log, status and hot cache.  `_templates/brief.md`, `docs/sub-sessions.md` |
| Log by year | Move closed years out of `log.md` once folds cover them; the file reaches 1 MB in six months.  `scripts/wiki-log-rotate.py` (`wiki/log/log-<year>.md`) |
| Bases instead of Dataview | Dashboards as native `.base` files, no community plugin.  `skills/wiki/references/bases-dashboards.md`, `.base` templates under `skills/` |
| Routine pack | Fold daily, doctor weekly, stale-task digest weekly, as ready prompts.  `docs/routines.md` |
| `AGENTS.md` first | One tool-neutral instruction file that `CLAUDE.md` imports, replacing the separate Cursor, Windsurf, Gemini and Copilot files.  `AGENTS.md`, and the scaffold writes the same pair |

## Switched off or removed

Decided 2026-12-03.

| Feature | State | Reason |
|---|---|---|
| Hybrid retrieval and `wiki-retrieve` | Removed | Replaced by `vault-search`. |
| PostToolUse auto-commit | Opt-in: create `.vault-meta/auto-commit.enabled` | It fights a branch and pull-request flow, and means nothing in a OneDrive vault. |
| SessionStart and PostCompact prompt hooks | Removed | They asked the model to re-read `hot.md` that the command hook already printed. |
| Bundled `.obsidian/` community plugins | Removed | Vendored third-party JavaScript; the scaffold recommends plugins instead. |
| Upstream's demo `wiki/` and `.raw/`, `docs/audits/`, `docs/releases/`, `install-guide.pdf`, `FUNDING.yml`, `CITATION.cff` | Removed | Upstream's own vault and release paperwork. |
| `.cursor/`, `.windsurf/`, `GEMINI.md`, `copilot-instructions.md`, `setup-multi-agent.sh` | Removed | One `AGENTS.md` instead. |
| `agents/verifier.md` | Removed | A pre-commit audit agent for upstream's own release process. |
| DragonScale addresses and tiling | Wave 1: off by default, moved to `extras/` | Tiling needs Ollama embeddings. The fold stays. |
| `canvas` skill's `/banana` integration | Wave 1: integration removed, canvas stays | Depends on a separate plugin. |
| `wiki-cli`, `detect-transport.sh`, MCP and REST references | Kept as optional, never on the default path | The file system is the transport that exists everywhere. |
| Vault types A to F, LYT and Zettelkasten modes | **Kept** | Several options stay on offer; PARA is the default. |

## Next (open)

1.11.0 closed the nine gaps the first adopting vault reported, and 1.12.0 made its remaining private copies unnecessary (one shared copy, with a drift check); `CHANGELOG.md` lists both.

- Run the PowerShell scripts (`bin/check.ps1`, `bin/new-vault.ps1`, `bin/setup-device.ps1`) on real Windows.
- Open the `.base` files (the dashboards and the Open Tasks base) in Obsidian.
- Run each routine prompt in `docs/routines.md` once, unattended.
- Review upstream periodically for changes worth porting by hand.
- Take lessons from a second starter pack, as the first one gave wave 3.

The vault-side adoption guide is `docs/vendoring.md`.

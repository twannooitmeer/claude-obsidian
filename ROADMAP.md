# Roadmap

Status words: **done**, **port** (exists in the maintainer's vault, needs its private
assumptions taken out), **build** (new), **decide** (needs a decision first).

## Wave 0: the fork (done)

- Branch `lite` from v1.9.2; manifests renamed to `obsidian-wiki`.
- Removed: hybrid retrieval (`bm25-index.py`, `contextual-prefix.py`, `rerank.py`,
  `retrieve.py`, the benchmark scripts, `bin/setup-retrieve.sh`, the `wiki-retrieve` skill and
  their tests). It needed a per-device setup run, a git-ignored index and a local Ollama, so it
  could not work in a cloud session. `vault-search` replaces it in wave 1.

## Wave 1: what the vault already runs (port)

| Item | What it brings | Source in the vault |
|---|---|---|
| `vault-search` | One search command, standard library only, indexed in memory on every run so it is never stale. Ranked passages as `path:line`, one-hop link-graph hits, query expansion from the vault's own words, an honest "not present anywhere". Filters by tag, type, status, path and date; `links`, `outline`, `tags`, `stats`. An optional remote service for search by meaning stays behind an environment variable. | `bin/vault-search`, its skill, `tests/test_vault_search.py`, `tests/eval_retrieval.py` |
| `wiki-query` on `vault-search` | Query reads search hits instead of scanning `index.md` by eye. | skill text |
| PARA as the standard | `/wiki` scaffolds PARA directly (`1. Projects` to `4. Archives`), instead of asking for vault type A to F and leaving PARA to a second skill. A page's `type:` decides its folder; `wiki-mode.py route <type> "<name>" --tags ...` answers the path and refuses an unknown key. Subfolders come from `.vault-meta/mode.json`, not from code. Generic mode stays for existing vaults. | `scripts/wiki-mode.py`, `tests/test_wiki_mode.py`, `_templates/` |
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

## Wave 2: the vault as something testable (port, then build)

- **`vault-doctor`**: one standard-library checker in place of the model-driven half of
  `wiki-lint`: type against folder, canonical `status`, tag rules, colon-free and unique
  filenames, wikilinks and Markdown path links that resolve, orphans, HTML attachments that are
  whole documents. Lint keeps the judgement calls (stale claims, missing cross-references).
- **Skills tested as skills**: frontmatter lint, a static security scan, and sample requests
  that must still reach the right skill.
- **CI on Windows, macOS and Ubuntu**, plus an install test from a throwaway `CLAUDE_CONFIG_DIR`,
  which is what found three install-breaking problems in the Tacstone starter pack.
- **Leak test**: hashed client and host names that must not appear anywhere in the repository.

## Wave 3: starter-pack fit (build)

Lessons from rolling the plugin out to a team on Windows laptops:

- `new-vault` scripts for PowerShell and shell: create the folder, tell the user to **Open folder
  as vault** (Obsidian's "Create new vault" nests it), warn about `.git` inside OneDrive.
- `/wiki` asks before `git init`, and every hook is a no-op without `.git`.
- Auto-commit on every edit becomes opt-in. It fights a branch and pull-request flow, and it is
  meaningless in a OneDrive vault.
- A `-CheckOnly` prerequisite check that needs only Claude Code, Git and Python 3.8.
- `vendor` command: copy the skills into a vault's `.claude/skills/`, because a cloud session
  loads only what is in the clone and marketplace plugins have failed to appear there.
- Docs in three pages: ways of working, first week, cheat sheet.

## Later (build, each needs a decision)

| Idea | Why |
|---|---|
| A merge driver for `hot.md` | Union merge is wrong for it; a driver keyed on the thread name would let two sessions change different threads without a conflict. |
| Session-end task notes | One note per thing left for the human, surfaced in an Obsidian Base, instead of a recap that scrolls away. |
| Device profiles | A work device leaves personal notes out of search and out of the hot cache. A filter, not access control. |
| External file roots | A ledger of named folders outside the vault for binaries and code, resolved per hostname. |
| Device setup | Reproduce an existing vault's Obsidian profile and remotes on a new machine. |
| Recent-work ingest | Pull commits and merged pull requests from other repositories into project notes. |
| Sub-session briefs | A brief template so a session started by another session still writes log, status and hot cache. |
| Log by year | Move closed years out of `log.md` once folds cover them; the file reaches 1 MB in six months. |
| Bases instead of Dataview | Dashboards as native `.base` files, no community plugin. |
| Routine pack | Fold daily, doctor weekly, stale-task digest weekly, as ready prompts. |
| `AGENTS.md` first | One tool-neutral instruction file that `CLAUDE.md` imports, replacing the separate Cursor, Windsurf, Gemini and Copilot files. |

## Candidates to switch off or remove (decide)

| Feature | Proposal | Reason |
|---|---|---|
| Hybrid retrieval and `wiki-retrieve` | Removed in wave 0 | Replaced by `vault-search`. |
| PostToolUse auto-commit | Off by default, opt-in | See wave 3. |
| SessionStart and PostCompact prompt hooks | Remove | They ask the model to re-read `hot.md` that the command hook already printed. |
| DragonScale addresses and tiling (`allocate-address.sh`, `tiling-check.py`, `boundary-score.py`, `setup-dragonscale.sh`) | Off by default, move to `extras/` | Tiling needs Ollama embeddings; addresses are unused in practice. The fold, which came from the same extension, stays. |
| Vault types A to F in `/wiki`; LYT and Zettelkasten modes | Keep Generic as the fallback, move the rest to `extras/` | PARA is the standard here. |
| Bundled `.obsidian/` community plugins (calendar, thino, banners, excalidraw) | Remove | Vendored third-party JavaScript in a skills repository; the scaffold can recommend plugins instead. |
| The demo `wiki/` content, `docs/audits/`, `install-guide.pdf`, `FUNDING.yml`, `CITATION.cff` | Remove | Upstream's own vault and release paperwork. |
| `.cursor/`, `.windsurf/`, `GEMINI.md`, `copilot-instructions.md`, `setup-multi-agent.sh` | Replace with one `AGENTS.md` | One file to keep true. |
| `wiki-cli` skill, `detect-transport.sh`, MCP and REST setup references | Keep as optional, never on the default path | The file system is the transport that exists everywhere. |
| `agents/verifier.md` | Remove | A pre-commit audit agent for upstream's own release process. |
| `canvas` skill's `/banana` image integration | Remove the integration, keep canvas | Depends on a separate paid plugin. |

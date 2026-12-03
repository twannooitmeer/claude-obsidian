# obsidian-claude-wiki

A Claude Code plugin that turns an Obsidian vault into a wiki that Claude keeps: you drop in
sources and ask questions, Claude files what it learns as linked Markdown notes, and the
next session starts from what the last one wrote. It follows Andrej Karpathy's
[LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) pattern.

This is the `lite` line of [AgriciDaniel/claude-obsidian](https://github.com/AgriciDaniel/claude-obsidian),
forked from its v1.9.2. It runs wherever you can reach your vault: native Windows, macOS,
Linux and a cloud session's clone of the vault. The skills are Markdown, and the helpers are
small Python 3.8 or shell scripts with nothing to install.

- [What you get](#what-you-get)
- [The six rules of this line](#the-six-rules-of-this-line)
- [Install](#install)
- [Quick start](#quick-start)
- [Skills](#skills)
- [Helpers](#helpers)
- [Vault layout: PARA and the other modes](#vault-layout-para-and-the-other-modes)
- [Several sessions, one vault](#several-sessions-one-vault)
- [Search](#search)
- [Vendoring: the skills inside the vault](#vendoring-the-skills-inside-the-vault)
- [More docs](#more-docs)
- [Relation to upstream](#relation-to-upstream)
- [Limits](#limits)

## What you get

- `/wiki` scaffolds a vault (PARA by default) and routes requests to the other skills.
- **Ingest**: a file, a URL or a batch becomes a source page plus the concept, entity and
  project pages it touches, each citing the source.
- **Query**: answers come from the vault's own notes, found with `vault-search`, with
  citations; a good answer can be filed back as a note.
- **Save, research, lint, fold**: file a conversation, run a research loop, check the
  vault's health, roll the log up.
- A **hot cache** (`wiki/hot.md`) that the next session reads first, and an append-only
  **log** (`wiki/log.md`).

## The six rules of this line

From [FORK.md](FORK.md), in plain words:

1. **Skills are Markdown.** No skill needs a package installed before it can run.
2. **Helpers are small and use only the standard library.** Python 3.8 or later, or shell
   that also runs in Git Bash. No `pip install`, no model download, no index to build, no
   local service.
3. **Every platform can write.** Native Windows, macOS, Linux and a cloud clone. CI runs on
   all three operating systems.
4. **Your conventions are configuration.** Folder names, page types and tag rules live in
   `.vault-meta/mode.json`, not in code. PARA is the default.
5. **Git is optional.** A vault in a synced folder without git loses history, not function.
   A vault in git gets safe work from several sessions at once.
6. **Nothing private ships.** No client names, hostnames or personal paths in this
   repository.

## Install

You need Claude Code, Git, Python 3.8 or later, and Obsidian. To check a machine (read-only,
exit code 0 when ready):

```bash
bash bin/check.sh                      # macOS, Linux, Git Bash
```

```powershell
powershell -ExecutionPolicy Bypass -File bin\check.ps1
```

Those scripts are in this repository; to run them before installing, clone it or download
the two files. On Windows, the skills run their shell snippets in Git Bash, which comes with
Git for Windows.

### As a plugin

Add the marketplace by its **HTTPS** URL, naming the `lite` branch, then install:

```bash
claude plugin marketplace add "https://github.com/twannooitmeer/claude-obsidian.git#lite"
claude plugin install obsidian-claude-wiki@twannooitmeer
```

Use the HTTPS URL, not the `owner/repo` GitHub shorthand: the shorthand makes Claude Code try
SSH first, which fails with "Host key verification failed" on a machine that has never
connected to github.com over SSH. The `#lite` matters too: the repository's default branch is
a mirror of upstream, not this line.

The same thing as settings, for example in a vault's `.claude/settings.json` so everyone who
opens it gets the plugin offered:

```json
{
  "extraKnownMarketplaces": {
    "twannooitmeer": {
      "source": {
        "source": "git",
        "url": "https://github.com/twannooitmeer/claude-obsidian.git",
        "ref": "lite"
      }
    }
  },
  "enabledPlugins": {
    "obsidian-claude-wiki@twannooitmeer": true
  }
}
```

The plugin is named `obsidian-claude-wiki` because `claude plugin validate` refuses a
third-party plugin name that starts with `claude-`. The repository keeps its name.

### Vendored into the vault instead

If the vault is used from cloud sessions or scheduled routines, copy the skills into the
vault rather than installing the plugin. See [Vendoring](#vendoring-the-skills-inside-the-vault).
Do one or the other, never both.

Step by step, with the Windows details: [docs/install-guide.md](docs/install-guide.md).

## Quick start

1. Make an empty folder for the vault:

   ```bash
   bash bin/new-vault.sh ~/Vault
   ```

   ```powershell
   powershell -ExecutionPolicy Bypass -File bin\new-vault.ps1 -Path "$HOME\Vault"
   ```

   It creates the folder and nothing in it, warns when the folder is inside OneDrive,
   Dropbox or a similar synced folder, and never runs `git init`.
2. In Obsidian, choose **Open folder as vault** and pick that folder. Not "Create new vault":
   given an existing folder as its location, it creates a second folder inside it, and
   Obsidian and Claude end up in different folders.
3. In a terminal, `cd` into the folder, start `claude`, and type `/wiki`. It asks what the
   vault is for, proposes PARA, scaffolds the folders, the index, log and hot cache, and asks
   whether to use git. In a synced folder, answer no.
4. Drop a source into `raw/articles/` and say `ingest <file>`. Ask `what do you know about
   <topic>?`. Say `save this` at the end of a useful conversation.

Then read [docs/first-week.md](docs/first-week.md); [docs/cheatsheet.md](docs/cheatsheet.md)
is one page to keep open, and [docs/ways-of-working.md](docs/ways-of-working.md) explains the
habits that keep a vault useful.

## Skills

| Skill | What it does | Say |
|---|---|---|
| `wiki` | Scaffolds a vault, checks its setup, routes to the skills below | `/wiki`, "set up the wiki" |
| `wiki-ingest` | Turns a file, URL or batch into source, concept and entity pages, cites the source everywhere, records ingest status in the raw file's frontmatter | "ingest raw/articles/x.md" |
| `wiki-query` | Answers from the vault: hot cache first, then `vault-search` hits, with citations | "what do you know about X?" |
| `vault-search` | Ranked search over every note, used instead of grep | "find notes about X" |
| `save` | Files the current conversation or an answer as a note | "save this" |
| `autoresearch` | Searches the web, reads sources, files a `Research - <topic>` hub and the pages it spawns | "research X" |
| `wiki-lint` | Health check: runs `vault-doctor` for everything a script can decide, then judges stale claims and missing cross-references | "lint the wiki" |
| `task` | One note per thing left for you when a session ends, listed in an Obsidian Base | "leave me a task to ..." |
| `ingest-recent-work` | Pulls commits and pull requests from other repositories into the project notes that mention them | "catch the wiki up on my work" |
| `device-setup` | Sets up an existing vault on a new machine: prerequisites, device registration, what differs | "set up this device" |
| `wiki-fold` | Rolls the oldest log entries up into `wiki/folds/` | "fold the log" |
| `wiki-mode` | Shows or changes the vault's mode and where each page type is filed | "which mode is this vault in?" |
| `defuddle` | Cleans a web page to Markdown before ingest, with URL safety checks | "clean this URL" |
| `canvas` | Adds notes, images and PDFs to an Obsidian canvas | `/canvas` |
| `obsidian-markdown` | Reference for wikilinks, callouts, embeds, properties | used by the others |
| `obsidian-bases` | Creates Obsidian `.base` views (tables, cards) over notes | "make a base of my projects" |
| `wiki-cli` | Optional: reads and writes through the Obsidian 1.12 command line when it is there; the file system is always the fallback | "use the obsidian cli" |
| `think` | A structured thinking loop for decisions and post-mortems | `/think` |

The plugin also ships slash commands (`/wiki`, `/save`, `/autoresearch`, `/canvas`), two
agents for parallel batch ingest and lint (`agents/`), and the hooks in `hooks/README.md`:
print the hot cache at session start, remind to rewrite it when wiki pages changed, and warn
when the log nears a fold batch. Auto-commit after each edit is off unless the vault has
`.vault-meta/auto-commit.enabled`. Without `.git`, the hooks that need git do nothing.

## Helpers

All standard library, Python 3.8 or later, or bash that runs in Git Bash.

| Helper | Does |
|---|---|
| `bin/vault-search` | Search; see [Search](#search) |
| `scripts/wiki-mode.py` | Where a new page goes: `route <type> "<name>" --tags ...` prints the path from `.vault-meta/mode.json`, and refuses a type it does not know (exit 2) rather than guessing. Also `folders`, `raw`, `keys`, `set`, `get`. |
| `scripts/wiki-fold.py` | The log fold as a script: picks the batch, renders the page, checks the model's prose against the entries it cites. Can run on a schedule ([docs/scheduled-fold.md](docs/scheduled-fold.md)). |
| `scripts/vault-doctor.py` | Read-only checker: frontmatter, type against folder, status values, tags, file names, links that resolve, orphans. Exit 1 on findings. |
| `scripts/hot-merge.py` | A git merge driver for `wiki/hot.md` that merges by thread (`skills/wiki/references/hot-merge.md`) |
| `scripts/wiki-log-rotate.py` | Moves a year out of `wiki/log.md` into `wiki/log/log-<year>.md` once folds cover it |
| `scripts/task-digest.py` | A digest of the task notes: open, overdue, old, or looking done |
| `scripts/wiki-lock.sh` | Advisory page locks for parallel writers, without `flock`, so it works on macOS and Git Bash |
| `scripts/detect-transport.sh` | Finds whether the Obsidian CLI or an MCP server is available (optional; the file system is the default) |
| `scripts/device-profile.py` | A per-device filter that leaves personal notes out of search and the hot cache ([docs/device-profiles.md](docs/device-profiles.md)) |
| `scripts/file-roots.py` | Resolves the ledger of folders outside the vault, per machine ([docs/file-roots.md](docs/file-roots.md)) |
| `scripts/device-setup.py` | Checks a new device against the vault and registers it |
| `scripts/recent-work.py` | Lists commits and pull requests in other repositories since the last ingest; only reads |
| `scripts/vendor.py` | Copies the skills and helpers into a vault and keeps that copy current; see [Vendoring](#vendoring-the-skills-inside-the-vault) |
| `bin/check.sh`, `bin/check.ps1` | Prerequisite check, read-only |
| `bin/new-vault.sh`, `bin/new-vault.ps1` | Creates an empty vault folder and prints the next steps |
| `bin/setup-device.sh`, `bin/setup-device.ps1` | Wrappers that run `scripts/device-setup.py` for the vault in this folder |
| `bin/setup-mode.sh` | Picks a mode interactively and creates its folders |

How a skill finds a helper in either layout: the skills resolve the path as
`${CLAUDE_PLUGIN_ROOT:-.}/scripts/<helper>`. Installed as a plugin, Claude Code sets
`CLAUDE_PLUGIN_ROOT` to the plugin's folder. Vendored, it is unset and the path is relative to
the vault root, where `vendor.py` put the helpers. `vault-search` tries
`${CLAUDE_PLUGIN_ROOT}/bin/vault-search` and falls back to `bin/vault-search`.

## Vault layout: PARA and the other modes

`/wiki` scaffolds PARA unless you pick something else:

```
raw/                  sources, never edited (ingest status in their frontmatter excepted)
wiki/
  index.md  log.md  hot.md  overview.md
  1. Projects/        work in motion
  2. Areas/           ongoing responsibilities, goals, decisions
  3. Resources/       concepts/ people/ software/ sources/ questions/ synthesis/
  4. Archives/        finished or inactive notes, any type
  tasks/  meta/
_templates/           one template per page type
.vault-meta/mode.json the mode and its routing rules
```

A note's `type:` decides its folder, and `scripts/wiki-mode.py route` answers the path, so no
skill hardcodes one. Folder names, subfolders and the tag rules that pick a subfolder are all
in `.vault-meta/mode.json`; change them there.

The other modes stay available: **Generic** (flat `concepts/`, `entities/`, `sources/`),
**LYT** (maps of content and atomic notes) and **Zettelkasten** (timestamped IDs, flat). The
six vault-type presets from upstream (website, repository, business, personal, research,
book) are described in `skills/wiki/references/modes.md`. Switch with `/wiki-mode` or
`bash bin/setup-mode.sh`; existing notes are not moved.

An existing vault with a hidden `.raw/` folder keeps it. New vaults get a visible `raw/`,
because Obsidian's file explorer and most sync tools hide dot-folders.

## Several sessions, one vault

Two sessions, a session and a scheduled routine, or a laptop and a cloud clone can work in
one vault at once. The rules are in [docs/multi-session.md](docs/multi-session.md):

- `wiki/log.md` is append-only, newest entry first, never edited. In a git vault,
  `.gitattributes` gives it `merge=union`, so two branches that each added an entry merge
  without a conflict.
- `wiki/hot.md` is overwritten whole, about 500 words, one line per open thread.
- A page two writers may touch is locked with `scripts/wiki-lock.sh`.
- A session started by another session gets a brief (`_templates/brief.md`) that names these
  files, so it keeps them up to date too: [docs/sub-sessions.md](docs/sub-sessions.md).
- Ready-made routines (fold daily, doctor and task digest weekly): [docs/routines.md](docs/routines.md).

The log only grows. `wiki-fold` rolls the oldest 16 entries (2^k, configurable) into a page in
`wiki/folds/`; the Stop hook says when a batch is ready. `scripts/wiki-fold.py` does the
deterministic part and can run daily as a routine or a cron job: it opens a pull request in a
git vault, or writes in place without git. See [docs/scheduled-fold.md](docs/scheduled-fold.md).

## Search

`bin/vault-search` is one Python file. It reads the whole vault on every run (about a second
for a thousand notes), so there is no index to build or keep fresh, and it works the same in
a cloud clone. It ranks heading-level sections by their words (BM25), boosts titles, aliases
and tags, adds notes one wikilink away from a strong hit, expands the query with the vault's
own words, and says plainly when a term occurs nowhere.

```bash
python3 bin/vault-search "how do we invoice per lesson"
python3 bin/vault-search --tag domain/finance --type project
python3 bin/vault-search links "Some Note"
python3 bin/vault-search outline "log"
```

The skills tell Claude to use it instead of grep, which finds only the notes that use your
exact words.

What words cannot do is find a note that answers the question in other words or another
language. For that there is an optional, separate service,
[vault-search-service](https://github.com/twannooitmeer/vault-search-service): set
`VAULT_SEARCH_URL` and `VAULT_SEARCH_TOKEN`, and `vault-search` asks it first and falls back to
the local search when it is unreachable. It needs Docker, Postgres and a local model, so it is
not part of the plugin. How it works and what it measurably adds:
[docs/search-by-meaning.md](docs/search-by-meaning.md).

## Vendoring: the skills inside the vault

A cloud session (a routine, Claude Code on the web) clones the vault's repository and loads
the skills it finds in that clone's `.claude/skills/`. A plugin installed on your laptop is
not there, and marketplace plugins have not reliably appeared in cloud sessions. A vault that
is used from the cloud, or by several agents, therefore carries its own copy:

```bash
python3 <plugin>/scripts/vendor.py init --root /path/to/vault   # copy, record the commit
python3 scripts/vendor.py check     # from the vault: has the plugin moved?
python3 scripts/vendor.py apply     # three-way merge; your own edits survive
python3 scripts/vendor.py verify    # fails while conflict markers are left
```

`init` copies `skills/` to `.claude/skills/`, `agents/` to `.claude/agents/`, `scripts/`, `_templates/` and
`bin/vault-search`, and the licence, and records the source commit in
`.claude/skills/upstreams.json`. `apply` merges each file from that recorded base, so an edit
you made to a skill is kept, and a clash is left as labelled conflict markers with a report.

Never install the plugin on top of a vendored copy: every skill would load twice, once as
`wiki` and once as `obsidian-claude-wiki:wiki`, and either may answer. The hooks do not come
with a vendored copy. Details: [docs/vendoring.md](docs/vendoring.md).

## More docs

| Page | About |
|---|---|
| [docs/install-guide.md](docs/install-guide.md), [docs/first-week.md](docs/first-week.md), [docs/cheatsheet.md](docs/cheatsheet.md), [docs/ways-of-working.md](docs/ways-of-working.md) | Install with the Windows details, the first week, one page to keep open, the habits |
| [docs/multi-session.md](docs/multi-session.md), [docs/sub-sessions.md](docs/sub-sessions.md), [docs/routines.md](docs/routines.md), [docs/scheduled-fold.md](docs/scheduled-fold.md) | Several sessions in one vault, briefs for sub-sessions, ready routine prompts, the scheduled fold |
| [docs/device-profiles.md](docs/device-profiles.md) | Leaving personal notes out of search and the hot cache on a work device |
| [docs/file-roots.md](docs/file-roots.md) | The ledger of folders outside the vault, resolved per machine |
| [docs/vendoring.md](docs/vendoring.md), [docs/search-by-meaning.md](docs/search-by-meaning.md) | Copying the skills into a vault; the optional search service |

## Relation to upstream

[AgriciDaniel/claude-obsidian](https://github.com/AgriciDaniel/claude-obsidian) is the original,
by AgriciDaniel, MIT licensed. This line branches from its v1.9.2, the last release before
upstream rebuilt every skill around a Python package that requires Python 3.11 and refuses
vault writes on native Windows. That design suits its goals; this line wants to run wherever
the vault is, so it keeps the earlier shape. Upstream is checked from time to time, and a
change that stands on its own is ported by hand and credited in [CHANGELOG.md](CHANGELOG.md)
(the defuddle URL safety rules of upstream v2.0 are one). The licence stays MIT;
[LICENSE](LICENSE) and [ATTRIBUTION.md](ATTRIBUTION.md) carry the credits. See
[FORK.md](FORK.md) and [ROADMAP.md](ROADMAP.md).

Removed or switched off since v1.9.2:

| What | Why |
|---|---|
| Hybrid retrieval (`wiki-retrieve`, BM25 index, contextual prefixes, rerank) | Needed a per-device index and a local Ollama, so it could not work in a cloud session. `vault-search` replaces it. |
| Bundled Obsidian community plugins | Third-party JavaScript in the repository; the scaffold recommends plugins instead. |
| Upstream's demo vault, audits, release notes and funding files | Upstream's own material. |
| Per-tool rule files for Cursor, Windsurf, Gemini and Copilot | One tool-neutral [AGENTS.md](AGENTS.md) instead. |
| The pre-commit verifier agent | Part of upstream's release process. |
| Prompt hooks that re-read the hot cache | The command hook already prints it. |
| Auto-commit after every edit | Now opt-in; it fights a branch and pull-request flow and means nothing without git. |
| DragonScale page addresses and tiling | Moved to `extras/dragonscale/`, off by default; tiling needs Ollama and addresses need `flock`. The fold stayed in the plugin. |
| The canvas skill's image-generation integration | Depended on a separate plugin. The canvas skill stays. |

## Limits

- The skills are instructions to a model. They file well most of the time, not always; read
  what was written, and run `lint the wiki` (or `scripts/vault-doctor.py` alone) now and then.
- The PowerShell scripts are written for Windows PowerShell 5.1 and PowerShell 7; CI runs the
  shell and Python on Windows, not the `.ps1` files.
- `extras/dragonscale/` is tested on Linux only and is outside the portability rules.
- `wiki-cli` needs Obsidian 1.12 or later with its command line enabled, and Obsidian
  running; nothing depends on it.
- A vendored copy does not get the hooks; copy them into the vault's `.claude/settings.json`
  if you want them (see [docs/vendoring.md](docs/vendoring.md)).
- `vault-search` without the service finds words, not meaning.
- `vendor.py` needs git on the machine that runs it (the vault itself does not need git).

## Contributing, security, privacy

[CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), [PRIVACY.md](PRIVACY.md).
Licence: MIT, see [LICENSE](LICENSE).

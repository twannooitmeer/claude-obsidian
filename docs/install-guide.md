# Install guide

Step by step, for a machine that has never run the plugin. The README has the short version.

## 1. Prerequisites

| | Why | Get it |
|---|---|---|
| Claude Code | Runs the skills | https://docs.claude.com/en/docs/claude-code/setup |
| Git | Installs the plugin from its repository; optional for the vault itself | https://git-scm.com/downloads |
| Python 3.8 or later | Runs the helpers (search, routing, fold, vendor) | https://www.python.org/downloads/ |
| Obsidian | Reads and edits the vault | https://obsidian.md/download |

Check them, read-only:

```bash
bash bin/check.sh
```

```powershell
powershell -ExecutionPolicy Bypass -File bin\check.ps1
```

Exit code 0 means ready; each missing item is printed with where to get it.

### Windows notes

- Install **Git for Windows**; it brings Git Bash, in which the skills run their shell
  snippets. Nothing needs WSL.
- When installing Python, tick **Add python.exe to PATH**. If `python3` opens the Microsoft
  Store, use `python` or `py -3`; the check script tries all three.
- `winget install Obsidian.Obsidian` installs Obsidian without a browser.
- Git on Windows can fail to clone under a very long path ("Filename too long"). Claude
  Code's plugin folder under your home folder is short enough; a deeply nested working
  folder may not be.

## 2. Install the plugin

```bash
claude plugin marketplace add "https://github.com/twannooitmeer/claude-obsidian.git#lite"
claude plugin install obsidian-claude-wiki@twannooitmeer
```

- **HTTPS, not `owner/repo`.** The GitHub shorthand makes Claude Code try SSH first, which
  fails with "Host key verification failed" on a machine that has never used SSH with
  github.com.
- **`#lite`.** The repository's default branch mirrors upstream; this line is `lite`.
- To try it without touching your own setup, point `CLAUDE_CONFIG_DIR` at an empty folder
  for those two commands and for the `claude` session after them.

To update later: `claude plugin marketplace update twannooitmeer`, then
`claude plugin update obsidian-claude-wiki@twannooitmeer`, then restart Claude Code.

If the vault will be used from cloud sessions, vendor the skills into it instead
([vendoring.md](vendoring.md)), and do not also install the plugin there.

## 3. Create the vault folder

```bash
bash bin/new-vault.sh ~/Vault
```

```powershell
powershell -ExecutionPolicy Bypass -File bin\new-vault.ps1 -Path "$HOME\Vault"
```

The script only creates the folder; `/wiki` builds the rest. It warns when the folder is in
OneDrive, Dropbox, iCloud or a similar synced folder: such a vault works well without git,
and must not get a `.git` folder. It never runs `git init`.

An existing vault works too; skip this step and use its folder.

## 4. Open it in Obsidian

In Obsidian's vault switcher, choose **Open folder as vault** and select the folder.

Do not use **Create new vault** with that folder as the location: Obsidian then creates a
new folder inside it, named after the vault, and registers the inner one. Claude would work
in the outer folder and Obsidian would show the inner one.

Recommended community plugins, all optional: Dataview (dashboards), Templater (templates on
note creation), and Obsidian Git if the vault is a git repository.

## 5. Scaffold

```bash
cd ~/Vault
claude
```

Type `/wiki`. It asks one question (what the vault is for), proposes PARA, and creates the
folders, `wiki/index.md`, `log.md`, `hot.md`, `overview.md`, the templates, an `AGENTS.md` and a `CLAUDE.md` that imports it
for the vault. Last, it asks whether to put the vault under git; in a synced folder, say no.

## 6. Check it worked

- `wiki/hot.md` exists, and a new session prints it at the start.
- `python3 <plugin>/scripts/wiki-mode.py get` prints `para`.
- `ingest` a small file from `raw/articles/` and find its page under
  `wiki/3. Resources/sources/`.

Then: [first-week.md](first-week.md).

## Optional

- Search by meaning: [search-by-meaning.md](search-by-meaning.md).
- A scheduled fold: [scheduled-fold.md](scheduled-fold.md).
- The DragonScale extras (page addresses, tiling lint; Linux, off by default):
  `extras/dragonscale/README.md`.
- The Obsidian command line or an MCP server as a write path: the `wiki-cli` skill and
  `skills/wiki/references/mcp-setup.md`. The file system works without either.

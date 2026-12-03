# Git Setup

Git is optional. A vault without `.git` (in OneDrive, Dropbox or a plain folder) loses
history, not function: every skill and hook works without it. Initialize git only when the
user says yes; it adds full history, protection against bad writes and safe work from several
sessions at once.

Do not put a `.git` folder inside a OneDrive, Dropbox or iCloud folder: the sync client
rewrites files under git and the repository corrupts. Keep a git vault outside synced folders
and use a remote instead.

---

## Initialize

```bash
cd "$VAULT_PATH"
git init
git add -A
git commit -m "Initial vault scaffold"
```

---

## .gitignore

A vault's `.gitignore` is the vault's own. A sensible start:

```
.obsidian/workspace.json
.obsidian/workspace-mobile.json
.trash/
.DS_Store
Thumbs.db
```

Do not ignore `*.base`: Obsidian Bases files are the vault's own content (dashboards, the
task list), as much as a note is.

`workspace.json` changes constantly as you move panes around. Excluding it keeps the diff clean.

---

## Obsidian Git Plugin

After installing the plugin (see `plugins.md`):

Settings > Obsidian Git:
- Auto backup interval: **15 minutes**
- Auto backup after file change: on
- Push on backup: on (if you have a remote)
- Commit message: `vault: auto backup {{date}}`

This runs silently in the background. You get a full history of every note without thinking about it.

---

## Remote (Optional)

To back up to GitHub:

```bash
git remote add origin https://github.com/yourname/your-vault
git push -u origin main
```

Keep the repo private if the vault contains personal notes.

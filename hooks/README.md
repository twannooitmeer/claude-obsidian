# Hooks

All hooks are in `hooks.json`. Each is a shell command that does nothing outside a vault.

| Event | What it does |
|---|---|
| `SessionStart` | Prints `wiki/hot.md` if it exists, and clears page locks older than an hour. |
| `PostToolUse` (Write, Edit) | Commits `wiki/`, the raw folder and `.vault-meta/` after an edit. **Off unless the vault has `.vault-meta/auto-commit.enabled`**, and never without `.git` or while a page lock is held. |
| `Stop` | In a git vault with changed wiki pages, reminds the session to rewrite `wiki/hot.md`. |

If a plugin hook's output does not reach the session in your Claude Code version
(`anthropics/claude-code#10875`), copy the entry into your own `~/.claude/settings.json`.

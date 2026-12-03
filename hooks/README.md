# Hooks

All hooks are in `hooks.json`. Each is one shell command that runs in bash (Git Bash on
Windows) in the session's working directory, and uses `${CLAUDE_PLUGIN_ROOT}` only to find
`scripts/wiki-lock.sh`. Outside a vault (no `wiki/` folder) every hook prints nothing and exits 0.
Without git, the hooks that only read the vault still work; the ones that need git do nothing.
`tests/test_hooks.py` runs each command in all three situations.

| Event | What it does | Needs git |
|---|---|---|
| `SessionStart` | Prints `wiki/hot.md` if it exists (through `scripts/device-profile.py` when `.vault-meta/device-profiles.json` exists, which leaves out the `## ` sections this device's profile hides; see `docs/device-profiles.md`), and clears page locks older than an hour (only where `.vault-meta/locks/` exists). | No |
| `PostToolUse` (Write, Edit) | Commits `wiki/`, the raw folder and `.vault-meta/` after an edit. **Off unless the vault has `.vault-meta/auto-commit.enabled`**, and never while a page lock is held. | Yes |
| `Stop` | Reminds the session to rewrite `wiki/hot.md` when wiki pages changed. | Yes |
| `Stop` | Warns, as a `systemMessage`, when the unfolded entries in `wiki/log.md` reach 85% of a fold batch (2^k, default k=4, so 14 of 16; set `WIKI_FOLD_BATCH_EXPONENT` to change k). Unfolded means: entries that are not `fold` entries, minus the children listed in `wiki/folds/*.md`. It never runs the fold. | No |

With a profile file the hook needs Python 3 and **fails closed**: if neither `python3` nor `python`
runs the script, or the file is unreadable, it prints a one-line notice instead of `hot.md`.

The rules behind `hot.md` and `log.md` are in `docs/multi-session.md`; scheduling the fold is
in `docs/scheduled-fold.md`.

If a plugin hook's output does not reach the session in your Claude Code version
(`anthropics/claude-code#10875`), copy the entry into your own `~/.claude/settings.json`.

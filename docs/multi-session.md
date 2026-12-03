# Several sessions, one vault

Two Claude Code sessions (or a session and a scheduled routine, or a laptop and a cloud clone)
can work in the same vault at the same time. Three files decide whether that goes well:
`wiki/log.md`, `wiki/hot.md` and the page you are both editing. Each has one rule.

## `wiki/log.md`: append-only, newest first

- A new entry goes at the **top**, directly under the frontmatter. Never edit or move a past
  entry; a correction is a new entry that says what it corrects.
- One heading per entry: `## [YYYY-MM-DD] <op> | <title>`, then its bullets.
- In a git vault, `.gitattributes` holds `wiki/log.md merge=union`. Two branches that each added
  an entry at the top then merge with both entries kept, instead of a conflict on the same
  spot. Union merge is only right because past entries never change: an edited line would come
  out twice.
- GitHub's merge button ignores `merge=union`, and git applies it only on a branch that already
  has the line. So **merge the base branch into your branch before its pull request merges**;
  that step resolves `log.md` by itself.
- `tests/test_log_union_merge.py` pins this: two branches merge cleanly and keep both entries,
  and `hot.md` still conflicts.
- The log only grows. `wiki-fold` rolls old entries up into `wiki/folds/`, and the Stop hook says
  when a batch is ready. Scheduling it: `docs/scheduled-fold.md`.

A new vault gets the attribute from `skills/wiki/references/gitattributes-template`, which also
pins LF line endings, so a Windows, a Mac and a Linux checkout never disagree about a file that
has not changed.

## `wiki/hot.md`: overwritten whole, never appended

- `hot.md` is a cache of recent context, about 500 words, read at the start of every session
  (the SessionStart hook prints it). It is not a journal: history lives in `log.md`.
- Rewrite it **whole** at the end of a session: Last Updated, Key Recent Facts, Recent Changes,
  Active Threads. Drop what is no longer recent.
- **One line per open thread**, the thread's name first. When two sessions both rewrite the
  file, the conflict is then one line wide and easy to settle by hand.
- It is deliberately **not** union-merged: union would splice two versions of the same line
  together. A conflict in `hot.md` is resolved by keeping the newer line per thread.

## Pages: take the lock

Before writing a wiki page, take its lock; release it after:

```bash
L="${CLAUDE_PLUGIN_ROOT}/scripts/wiki-lock.sh"
bash "$L" acquire "wiki/concepts/Foo.md" || { echo "someone else is writing it"; exit 75; }
# ... write the page ...
bash "$L" release "wiki/concepts/Foo.md"
```

Run it from the vault root (or set `WIKI_LOCK_VAULT`). Locks are files in
`.vault-meta/locks/`; one older than 60 seconds is taken over, and the SessionStart hook clears
any older than an hour. It needs bash and Python 3, and runs on Linux, macOS and Git Bash
(`tests/test_wiki_lock.py`). Locks protect sessions on one machine sharing one folder; sessions
on different machines are kept apart by branches and the merge rules above.

## Without git

A vault in a synced folder without `.git` keeps every rule above except the merge: `log.md`
still gets entries at the top, `hot.md` is still rewritten whole, and the locks still work
for sessions on the same machine. What it loses is history and a safe merge between devices,
so avoid two devices editing the same vault at once.

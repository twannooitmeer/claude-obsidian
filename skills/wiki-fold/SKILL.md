---
name: wiki-fold
description: "Rollup of wiki log entries into meta-pages. Folds the 2^k oldest unfolded entries of wiki/log.md into a structurally-idempotent fold page in wiki/folds/ that links back to its children. Extractive summarization (no invention). Prefers scripts/wiki-fold.py, which can run unattended on a schedule; the manual procedure is dry-run by default. Works with and without git. Triggers on: fold the log, run a fold, run wiki-fold, log rollup, roll up log entries, fold backlog."
---

# wiki-fold: Extractive Log Rollup

A flat fold over raw `wiki/log.md` entries: the 2^k oldest entries that no fold page claims yet become one page in `wiki/folds/`. Fold-of-folds (hierarchical level-stacking) is **out of scope**; see "Scope boundary" below.

A fold is **additive**: child log entries and their referenced pages are never modified, moved, or deleted. A fold is **extractive**: every outcome and theme in the output must be traceable to a specific child log entry. No invented facts, no synthesis beyond what the child entries support.

---

## The scripted path (preferred)

`scripts/wiki-fold.py` (in this plugin; Python 3.8+, standard library only) does every step that has one right answer: which entries are unfolded, the batch, the fold id, the frontmatter, the table, the Child Pages list, the index line and the log entry. A model writes only the prose (summaries, outcomes, themes, contradictions), and the script refuses an answer whose numbers or wiki links do not occur in the entries it cites. Run it from the vault root, or pass `--root`:

```bash
FOLD="${CLAUDE_PLUGIN_ROOT}/scripts/wiki-fold.py"    # or scripts/wiki-fold.py in a vault that vendors it
python3 "$FOLD" status                          # backlog, next batch
python3 "$FOLD" run --max-folds 1               # asks `claude -p` for the prose
python3 "$FOLD" prompt --out DIR -n 3           # or: write the prompts, answer them
python3 "$FOLD" check DIR/<fold id>.json        #     in this session, check each,
python3 "$FOLD" run --answers DIR --model "<who wrote them>"   # then fold
```

- **Without git**, `run` writes the fold page, the index line and the log entry in place. That is the whole job.
- **In a git vault**, `run --publish` commits the folds on a new branch `fold/<date>-<sha>`, pushes it and opens a pull request (needs a clean checkout, an `origin` remote and the `gh` CLI). It never merges unless `--merge` is passed or the vault's `.vault-meta/fold.json` sets `"merge": true`.
- **The vault's defaults** live in `.vault-meta/fold.json` (base branch, merge, a check command run before and after folding, related links on every fold page). Read it before running `run --publish`: with `merge` and `check_cmd` set there, the plain command merges and runs the check. Keys: `docs/scheduled-fold.md`.
- **On a schedule**: see `docs/scheduled-fold.md` in this plugin.

Inside a session the "prompt, answer, check, run --answers" route needs no separate model login: you write the answers. Use the manual procedure below only for a partial batch, a hand-picked range, or a fold the script refuses.

---

## Scope boundary (explicit)

This skill does **not** implement:
- Fold-of-folds / hierarchical level stacking (deferred to a future skill).
- Semantic-tiling dedup (optional, in `extras/dragonscale/`).

It **does** implement:
- Flat fold over raw log.md entries at a chosen batch exponent `k`.
- Structural idempotency via a deterministic fold ID.
- Extractive summarization with count-checking.

When referring to level in frontmatter, use `batch_exponent: k` (not `level: k`), because this skill does not produce hierarchical levels.

---

## Modes

| Mode | Writes? | Invocation |
|---|---|---|
| **dry-run (default)** | **No Write tool calls.** Emit fold content via Bash `cat`/`heredoc` to stdout only. | `fold the log, dry-run k=3` |
| **commit** | Uses Write/Edit tools. Compose full content first, then sequence writes. | `fold the log, commit k=3` (only after a clean dry-run) |

**Why stdout-only in dry-run**: a dry run must leave zero residue. In a vault that opted in to auto-commit (`.vault-meta/auto-commit.enabled`), the PostToolUse hook fires on any `Write|Edit` and stages pending wiki changes; Bash stdout does not fire it.

---

## Concurrency (v1.7+)

The fold-page write in commit mode MUST be preceded by `wiki-lock acquire`:

```bash
FOLD_PATH="wiki/folds/${FOLD_ID}.md"
bash "${CLAUDE_PLUGIN_ROOT}/scripts/wiki-lock.sh" acquire "$FOLD_PATH" || {
  echo "FAIL: another writer holds $FOLD_PATH; aborting fold."; exit 75
}
# ... write the fold via Write/Edit ...
bash "${CLAUDE_PLUGIN_ROOT}/scripts/wiki-lock.sh" release "$FOLD_PATH"
```

Fold pages are deterministically named (`fold-k{K}-from-{DATE}-to-{DATE}-n{COUNT}.md`), so two parallel folds with the same parameters target the same path. Without the lock, they could overwrite each other's outputs. The duplicate-detection check inside this skill (already documented below) handles the "fold already exists" case at the SKILL level; the lock handles the in-flight-write race at the OS level.

Dry-run mode does not acquire a lock (no writes happen).

See `skills/wiki-ingest/SKILL.md` §Concurrency for the full lock semantics.

---

## Deterministic fold ID

Every fold has an ID derived from its inputs:

```
fold-k{K}-from-{EARLIEST-DATE}-to-{LATEST-DATE}-n{COUNT}
```

Example: `fold-k3-from-2026-04-10-to-2026-04-23-n8`.

The filename in commit mode is `wiki/folds/{FOLD-ID}.md`. No date-of-creation in the filename. No timestamp in the title.

**Duplicate detection (required)**: before emitting any output, check if `wiki/folds/{FOLD-ID}.md` already exists. If so, report "Fold already exists at wiki/folds/{FOLD-ID}.md. Use --force to overwrite, or pick a different range." and stop. This is the no-op idempotency guarantee; byte-identical content is NOT guaranteed (LLM prose varies) but the filename and scope are.

---

## Parameters

- `k` (default 4): batch exponent. Batch size = `2^k`. Typical values: k=3 (8), k=4 (16), k=5 (32).
- `range` (optional): explicit entry range `entries 1-16`. Overrides k.
- `--force`: overwrite an existing fold with the same ID. Default no.
- `--commit`: write to wiki/. Without it, dry-run stdout-only.

If fewer than `2^k` log entries exist, report the shortfall and stop. Do not silently fold a partial batch.

---

## Procedure

### 1. Parse log entries

`wiki/log.md` is newest first, so the oldest entries are at the bottom. Skip `fold |` entries, and skip every entry already listed in some fold page's `children:` (match on date and title). Take the 2^k oldest that remain:

```
grep -n "^## \[" wiki/log.md | grep -v "\] fold |" | tail -{2^k}
```

`python3 scripts/wiki-fold.py status` prints the same list with the folded entries already removed. Record for each entry: line number, date, operation, title, and the following bullet lines until the next `## [` or end-of-section.

### 2. Extract child page identifiers

From each entry's bullet list, extract:
- `Location: wiki/path/to/page.md` (the primary page)
- `[[Wikilinks]]` inline
- `Pages created:` and `Pages updated:` lists

Build a structured children list:
```yaml
children:
  - date: "2026-04-23"
    op: "save"
    title: "Memory design v0.2, after review"
    page: "[[Memory Design]]"
  - ...
```

One record per log entry. Do not dedupe by page: if two entries both point to `[[Memory Design]]`, both records appear, distinguishable by date and title.

### 3. Read referenced pages (bounded)

Read only the pages that are not already captured fully in the log entry's bullets. Budget: 0-10 page reads. Hard ceiling: 15. If an entry's referenced page is missing, record `page_missing: true` and proceed.

### 4. Extractive summarization with count checks

Write the fold body per `references/fold-template.md`. **Rules**:

- **Extractive only.** Every outcome bullet and theme bullet must cite a specific child entry (e.g., `(from 2026-04-14 session)`) or a quoted line from that entry. Do not introduce events, counts, or interpretations not present in a child entry.
- **Log entry is the primary source.** If the log entry's bullets and the referenced meta-page disagree on a fact (e.g., a count), prefer the log-entry bullets and flag the mismatch as "source mismatch: log says X, meta says Y."
- **Count checks.** If you write "N concept pages" or "M repos updated," grep the source entries for the number and verify. Numeric mismatches are dry-run blockers.
- **No merging across entries without naming them.** A theme that spans multiple entries must name each contributing entry inline.
- **Uncertainty is a feature.** If an entry is ambiguous, say "ambiguous in source: [[Entry]]" rather than picking one interpretation.

### 5. Self-check before emitting

Before printing output, verify:
- Every child in `children:` frontmatter appears exactly once in the Child Entries table.
- Every entry in the table appears in the `children:` frontmatter.
- Every numeric claim in Key Outcomes is grep-verifiable against a child entry.
- The fold ID is deterministic and the file does not already exist (or `--force` is set).

If any check fails, abort and report the specific failure.

### 6. Emit

**Dry-run**: use Bash `cat <<'EOF' ... EOF` to stdout. Do not use Write. Print the fold ID and a one-line summary of what the commit step would do.

**Commit** (only after user says "commit the fold"):
1. `Write` the fold page to `wiki/folds/{FOLD-ID}.md`.
2. `Edit` `wiki/index.md` to add the fold link under a `## Folds` section (create section if missing).
3. `Edit` `wiki/log.md` to prepend one entry above the newest one (never edit an old entry):
   ```
   ## [YYYY-MM-DD] fold | batch-exponent-k{K} rollup of N entries
   - Location: wiki/folds/{FOLD-ID}.md
   - Range: {EARLIEST-DATE} to {LATEST-DATE}
   - Children: N log entries
   ```

Without git, that is the end. In a git vault, commit the three files together on a branch and open a pull request, as the rest of the session's work does; merge the base branch into it before the pull request merges (`wiki/log.md` is `merge=union`, which GitHub's merge button ignores). If the vault opted in to auto-commit, the hook commits each write instead; do not try to suppress it.

---

## Output schema

See `references/fold-template.md` for the canonical frontmatter and body layout.

---

## Invariants

1. **Structural idempotency**: same range + same k → same fold ID → duplicate detection prevents double-writes. LLM prose may vary across runs; the *location and scope* are fixed.
2. **Additive**: children are never modified.
3. **Bounded reads**: 0-15 child-page reads per fold.
4. **Extractive**: zero invented facts. Count checks enforced.
5. **No chaining**: wiki-fold does not invoke wiki-lint, wiki-ingest, autoresearch, or save.

---

## What NOT to do

- Do not use Write/Edit during dry-run. Bash stdout only.
- Do not include the current date in the fold filename or title. Use the child entry range.
- Do not silently dedupe children by page title. One record per log entry.
- Do not write "emergent themes" that span entries without naming which entries contribute.
- Do not claim byte-identical idempotency. Structural idempotency is the actual guarantee.
- Do not suppress or bypass the PostToolUse auto-commit hook where a vault has opted in to it.
- Do not update `wiki/hot.md`. Ownership stays with save/ingest skills.

---

## Reversal

Committed fold reversal (three commits, land in this order):
1. Remove the log.md fold entry.
2. Remove the index.md entry.
3. Delete the fold page file.

Or, in a git vault: `git revert` the fold commit (or the three auto-commits). Child pages are untouched in either path.

---

## Example dry-run sequence

User: "fold the log, dry-run k=3"

1. Parse the 8 oldest unfolded entries of `wiki/log.md`.
2. Build structured children list (8 records).
3. Read 0-10 referenced pages as needed.
4. Produce fold ID: `fold-k3-from-2026-04-10-to-2026-04-23-n8`.
5. Check `wiki/folds/fold-k3-from-2026-04-10-to-2026-04-23-n8.md` does not exist.
6. Write fold body following the template.
7. Run self-check (frontmatter/table consistency, count verification).
8. Emit via `cat <<'EOF' ... EOF` to stdout.
9. Report: "Dry-run complete. Fold ID: {FOLD-ID}. To commit: 'commit the fold'."

---

## How to think (10-principle mapping)

When working on this skill, apply the 10-principle loop. See [`skills/think/SKILL.md`](../think/SKILL.md) for the canonical framework.

| # | Principle | Application here |
|---|-----------|-------------------|
| 1 | OBSERVE (ext) | Read the 2^k oldest unfolded log entries FULLY. Skimming defeats extractive summarization. |
| 2 | OBSERVE (int) | Am I tempted to synthesize beyond what the child entries support? Extractive-only is the binding rule. |
| 3 | LISTEN | Which themes emerge naturally from the child entries? Don't impose themes from outside the children. |
| 4 | THINK | Extractive only. Every outcome must be traceable to a specific child entry. Count check at the end. |
| 5 | CONNECT (lat) | Cross-entry patterns ARE the value-add. The single-entry view misses these. |
| 6 | CONNECT (sys) | `wiki-fold.py` + wiki-lock + the log's union merge. Folds are how a long log stays readable. |
| 7 | FEEL | A good fold lets future-me skim a year of work in 5 minutes. Aim for that compression. |
| 8 | ACCEPT | Dry-run first. Commit only when the self-check passes. Honor the bounded-scope constraint (no fold-of-folds yet). |
| 9 | CREATE | Fold page at `wiki/folds/<fold-id>.md` linking to all child entries. |
| 10 | GROW | Fold-of-folds (hierarchical level-stacking) is v_next scope: note as you encounter it, don't sneak it in. |

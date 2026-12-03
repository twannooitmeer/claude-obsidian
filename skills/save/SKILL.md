---
name: save
description: >
  Save the current conversation, answer, or insight into the Obsidian wiki vault as a
  structured note. Analyzes the chat, determines the right note type, creates frontmatter,
  files it in the correct wiki folder, and updates index, log, and hot cache.
  Triggers on: "save this", "save that answer", "/save", "file this",
  "save to wiki", "save this session", "file this conversation", "keep this",
  "save this analysis", "add this to the wiki".
allowed-tools: Read Write Edit Glob Grep Bash
---

# save: File Conversations Into the Wiki

Good answers and insights shouldn't disappear into chat history. This skill takes what was just discussed and files it as a permanent wiki page.

The wiki compounds. Save often.

---

## Transport (v1.7+)

The session-note write itself follows the standard transport policy. Read `.vault-meta/transport.json` (auto-created by `bash scripts/detect-transport.sh`):

- **cli**: `obsidian-cli write "$VAULT" "$NOTE" < session.md`; see [`skills/wiki-cli/SKILL.md`](../wiki-cli/SKILL.md)
- **mcp-obsidian** / **mcpvault**: `mcp__obsidian-vault__write_note`
- **filesystem**: Claude's `Write` tool with absolute path

Full decision tree: [`wiki/references/transport-fallback.md`](../../wiki/references/transport-fallback.md). Index/log/hot updates use the same transport.

---

## Where the note goes

Never hardcode a folder. Pick the note type (table below), decide its tags, then ask the
router:

```bash
WM="${CLAUDE_PLUGIN_ROOT:-.}/scripts/wiki-mode.py"   # convention: skills/wiki, "Helper scripts"
NOTE_PATH=$(python3 "$WM" route synthesis "Why Notes Compound" --tags domain/pkm)
# para (default): wiki/3. Resources/synthesis/Why Notes Compound.md
```

If it exits 2 the type has no route in this vault: ask the user where such notes belong and
add a route to `.vault-meta/mode.json`, rather than writing around it. Mode follow-up: in LYT,
link the note from a MOC; in Zettelkasten, set `id:` to the filename's ID.

## Concurrency (v1.7+)

Session-note writes MUST be preceded by `wiki-lock acquire`:

```bash
# NOTE_PATH comes from the router (see "Where the note goes")
bash scripts/wiki-lock.sh acquire "$NOTE_PATH" || {
  echo "skipped: $NOTE_PATH currently locked by another writer"; exit 0
}
# … write the note via §Transport-selected method …
bash scripts/wiki-lock.sh release "$NOTE_PATH"
```

For multi-file saves (e.g., session note + index update + log append), acquire each lock in sorted-path order to avoid deadlocks. Index/log/hot updates lock just like content pages.

See `skills/wiki-ingest/SKILL.md` §Concurrency for the full lock semantics.

---

## Note Type Decision

Determine the best type from the conversation content. The routing key is what you pass to
`wiki-mode.py route`; the folder shown is the PARA default.

| Type (`type:`) | Routing key | PARA folder | Use when |
|---|---|---|---|
| synthesis | `synthesis` | `3. Resources/synthesis/` | A finished analysis, comparison or answer |
| synthesis | `research` | `3. Resources/synthesis/`, named `Research - <topic>` | A research hub that links to the pages it spawned |
| question | `question` | `3. Resources/questions/`, named `Research - <topic>` | A question that is still genuinely open |
| concept | `concept` | `3. Resources/concepts/` | Explaining or defining an idea, pattern or framework |
| resource | `resource` | `3. Resources/` | A procedure, guide or checklist ("how to do X") |
| source | `source` | `3. Resources/sources/` | Summary of external material discussed in the session |
| decision | `decision` | `2. Areas/` | A decision that was made, with its reasoning |
| project | `project` | `1. Projects/` | New work in motion (update the existing note if there is one) |
| source | `session` | `3. Resources/sources/` | Full session summary: everything discussed |

If the user specifies a type, use that. If not, pick the best fit. When in doubt, use
`synthesis`. A question that the conversation answered is a synthesis, not a question: an
open `Research - <topic>` in `questions/` moves to `synthesis/` once it is answered. When a
saved hub spawned other pages in the same pass, add `"[[<hub title>]]"` to each of their
`related:` so the hub is linked back.

## Save Workflow

**Step 0: Decide the destination root.** Check in order:

1. **User explicit override.** If the user said "save to this project's wiki" / "save to the personal vault" / a specific path, respect it.
2. **A `/save` rule in the project's CLAUDE.md** that names another vault. That vault is the destination; run the router against it (`python3 "$WM" --vault <that vault> route ...`) so its own `mode.json` decides the folder.
3. **Default.** The current vault.

**Then continue the workflow:**

1. **Scan** the current conversation. Identify the most valuable content to preserve.
2. **Ask** (if not already named): "What should I call this note?" Keep the name short and descriptive.
3. **Determine** note type using the table above.
4. **Extract** all relevant content from the conversation. Rewrite it in declarative present tense (not "the user asked" but the actual content itself).
5. **Create** the note at the path the router returned (per Step 0), from the matching `_templates/` file when one exists. Full frontmatter. If a note with the same path already exists, ASK before overwriting.
6. **Collect links**: identify any wiki pages mentioned in the conversation. Add them to `related` in frontmatter.
7. **Update** `wiki/index.md`. Add the new entry at the top of the relevant section.
8. **Append** to `wiki/log.md`. New entry at the TOP:
   ```
   ## [YYYY-MM-DD] save | Note Title
   - Type: [note type]
   - Location: [path the router returned]
   - From: conversation on [brief topic description]
   ```
9. **Update** `wiki/hot.md` to reflect the new addition.
10. **Confirm**: "Saved as [[Note Title]] in [folder]."

---

## Frontmatter Template

```yaml
---
type: <synthesis|question|concept|resource|source|decision|project>
title: "Note Title"
created: YYYY-MM-DD
updated: YYYY-MM-DD
tags:
  - domain/<topic>
status: developing
related:
  - "[[Any Wiki Page Mentioned]]"
sources:
  - "[[Source Page If Applicable]]"
---
```

Tags are namespaced (`domain/...`) and never repeat `type:`: no `synthesis` or `decision`
tag. Reuse tags the vault already has. Status values: `seed`, `developing`, `active`,
`mature`, `evergreen` for reference notes; `pending`, `resolved`, `rejected` for decisions
and questions.

For `question` type, add:
```yaml
question: "The original query as asked."
answer_quality: solid
```

For `decision` type, add:
```yaml
date: YYYY-MM-DD
status: resolved
```

---

## Writing Style

- Declarative, present tense. Write the knowledge, not the conversation.
- Not: "The user asked about X and Claude explained..."
- Yes: "X works by doing Y. The key insight is Z."
- Include all relevant context. Future sessions should be able to read this page cold.
- Link every mentioned concept, entity, or wiki page with wikilinks.
- Cite sources where applicable: `(Source: [[Page]])`.

---

## What to Save vs. Skip

Save:
- Non-obvious insights or synthesis
- Decisions with rationale
- Analyses that took significant effort
- Comparisons that are likely to be referenced again
- Research findings

Skip:
- Mechanical Q&A (lookup questions with obvious answers)
- Setup steps already documented elsewhere
- Temporary debugging sessions with no lasting insight
- Anything already in the wiki

If it's already in the wiki, update the existing page instead of creating a duplicate.

---

## How to think (10-principle mapping)

When working on this skill, apply the 10-principle loop. See [`skills/think/SKILL.md`](../think/SKILL.md) for the canonical framework.

| # | Principle | Application here |
|---|-----------|-------------------|
| 1 | OBSERVE (ext) | Read the full conversation. Identify the actual decisions and synthesis, not the verbatim transcript. |
| 2 | OBSERVE (int) | Am I in a save-everything mood? Some sessions don't have lasting insight; the Skip criteria exists for a reason. |
| 3 | LISTEN | Did the user specify destination or type? Their explicit override comes first; defaults come second. |
| 4 | THINK | Pick destination root (Step 0), then note type, then folder. Match path sanitization to destination convention. |
| 5 | CONNECT (lat) | Does this content already have a wiki page? Update vs create matters; duplicates pollute the index. |
| 6 | CONNECT (sys) | Index + log + hot cache + frontmatter relations all update together; atomicity matters. |
| 7 | FEEL | Filename future-me can read cold; frontmatter that supports search. Avoid noise that drowns the signal. |
| 8 | ACCEPT | Some sessions don't deserve saving. Honor the Skip criteria; don't archive everything. |
| 9 | CREATE | Write the note, append to log at top, update index, refresh hot cache. |
| 10 | GROW | Skipped saves are also signal; what threshold filtered them? Refine the type table over time. |

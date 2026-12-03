---
name: wiki-lint
description: "Health check the Obsidian wiki vault. Runs scripts/vault-doctor.py for everything a script can decide (frontmatter, type against folder, status, tags, file names, dead links, aliases, orphans, hot cache budget, HTML attachments), then reads the vault for what only a model can judge: stale claims, missing cross-references, missing pages, empty sections. Triggers on: lint, health check, clean up wiki, check the wiki, wiki maintenance, find orphans, wiki audit, dead links, broken links, frontmatter gaps."
allowed-tools: Bash, Read, Write, Edit, Glob, Grep
---

# wiki-lint: Wiki Health Check

Run lint after every 10-15 ingests, or weekly. Two layers, in this order:

1. **The doctor** (a script) decides everything that has one right answer.
2. **You** judge what does not: whether a claim is stale, whether two pages should link, whether a section is empty on purpose.

Ask before auto-fixing anything. Write the report to `wiki/meta/lint-report-YYYY-MM-DD.md`.

Finding the script (installed as a plugin, or vendored into the vault):

```bash
python3 "${CLAUDE_PLUGIN_ROOT:-.}/scripts/vault-doctor.py"
```

---

## Step 1: run the doctor

```bash
python3 "${CLAUDE_PLUGIN_ROOT:-.}/scripts/vault-doctor.py" --json
```

Exit 0 means clean, 1 means findings, 2 means a usage error. The JSON has `findings` (each with `check`, `path`, `line`, `message`) and `counts` per check. Use `--check a,b` or `--skip a,b` to narrow it; `--list-checks` names them all. It is read-only and needs no model, no index and no network.

| Check | What it decides |
|---|---|
| `frontmatter` | a block exists, is closed, holds the required fields |
| `type-folder` | the note's `type:` sits under the folder its routing key names in `.vault-meta/mode.json` (any mode) |
| `status` | `status:` is a canonical value |
| `tags` | tags are namespaced and never repeat `type:` |
| `filename` / `unique-name` | no `: * ? " < > \| \`, one note per file name |
| `dead-link` / `md-link` | wikilinks and Markdown path links resolve |
| `alias` | an alias names one note only |
| `orphan` | something links to the note |
| `hot-budget` | `hot.md` is within its word budget |
| `html` | an HTML attachment is a whole document (doctype, charset, lang, viewport) |
| `stale-allow` | an allowlist entry no longer matches anything |

**Do not re-derive these by reading pages.** If the doctor says a link is dead, it is. Do not grep for it again.

### Configuration and exemptions

- `.vault-meta/doctor.json` (optional): required fields, canonical statuses, extra types, flat tags allowed, tag namespaces, hot budget, HTML folders, orphan exemptions. Every key is documented in the script's header.
- `.vault-meta/doctor-allow.txt` (optional): one `<check> <glob>` per line for historical exemptions. Use it for a finding that is deliberately left, never to silence a finding you have not read. `log.md` and `folds/` are exempt from link checks without an entry.

If a finding looks like the doctor's rule is wrong for this vault, change the config and say so; do not allowlist a whole folder to get a clean run.

---

## Step 2: judgement checks (yours)

Work through these on the pages the doctor did not already flag:

1. **Stale claims.** Assertions on older pages that newer sources have contradicted or updated.
2. **Missing pages.** Concepts or entities mentioned in several pages but without a page of their own.
3. **Missing cross-references.** Entities named in a page without a wikilink. Use `vault-search` to find the page they should point at; never guess a link.
4. **Empty sections.** Headings with nothing under them that are not a deliberate placeholder.
5. **Stale index entries.** Items in `wiki/index.md` whose description no longer matches the page.
6. **Writing style.** Declarative present tense, sources cited where claims are made, uncertainty flagged `> [!gap]`, contradictions flagged `> [!contradiction]`.

Read the passage, not the whole vault. Start from pages the doctor reported, from `wiki/hot.md`, and from what `vault-search` returns for the subject.

---

## Lint report format

Create `wiki/meta/lint-report-YYYY-MM-DD.md`:

```markdown
---
type: meta
title: "Lint Report YYYY-MM-DD"
created: YYYY-MM-DD
updated: YYYY-MM-DD
tags: [meta/lint]
status: done
---

# Lint Report: YYYY-MM-DD

## Summary
- Notes scanned: N (from the doctor)
- Doctor findings: N (per check)
- Judgement findings: N
- Auto-fixed: N
- Needs review: N

## Doctor findings
One line per finding, grouped by check, copied from the JSON: [[Page]] (line): message.

## Stale claims
- [[Page Name]]: claim "X" may conflict with newer source [[Newer Source]].

## Missing pages
- "concept name": mentioned in [[Page A]], [[Page B]]. Suggest: create a concept page.

## Cross-reference gaps
- [[Entity Name]] mentioned in [[Page A]] without a wikilink.

## Empty sections
- [[Page]]: "## Heading".
```

Do not paste the doctor's full output into the report when it runs to hundreds of lines: give the counts and the first ten per check, and say the rest is one command away.

---

## Before auto-fixing

Show the report first and ask: "Should I fix these automatically, or do you want to review each one?"

Safe to auto-fix:
- Adding missing frontmatter fields with placeholder values
- Moving a note to the folder its `type:` names (`python3 "${CLAUDE_PLUGIN_ROOT:-.}/scripts/wiki-mode.py" route <type> "<name>" --tags ...` prints the path)
- Creating stub pages for missing entities
- Adding wikilinks for unlinked mentions

Needs review before fixing:
- Deleting orphan pages (they might be intentionally isolated)
- Resolving contradictions (requires human judgment)
- Merging duplicate pages
- Renaming a file (every inbound link changes with it)

After fixing, run the doctor again and report what is left.

---

## Optional: DragonScale checks

A vault that has adopted the DragonScale extras (`extras/dragonscale/`: `scripts/allocate-address.sh`, `.vault-meta/address-counter.txt`, `scripts/tiling-check.py`) also gets address validation and semantic tiling. They need `flock` or a local embedding model, so they are not part of the doctor. Detect them with `[ -x ./scripts/allocate-address.sh ]` and `[ -x ./scripts/tiling-check.py ]`; when absent, skip silently. Their rules and exit codes live in `extras/dragonscale/README.md`.

---

## Dataview dashboard and canvas map

On request, create or update `wiki/meta/dashboard.md`:

````markdown
---
type: meta
title: "Dashboard"
created: YYYY-MM-DD
updated: YYYY-MM-DD
tags: [meta/dashboard]
status: active
---
# Wiki Dashboard

## Recent Activity
```dataview
TABLE type, status, updated FROM "wiki" SORT updated DESC LIMIT 15
```

## Seed Pages (Need Development)
```dataview
LIST FROM "wiki" WHERE status = "seed" SORT updated ASC
```

## Open Questions
```dataview
LIST FROM "wiki" WHERE type = "question" AND status != "resolved" SORT created DESC
```
````

`wiki/meta/overview.canvas` is a visual domain map: one `file` node per domain page, edges where domains cross-reference heavily. See the `canvas` skill.

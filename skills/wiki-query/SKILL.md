---
name: wiki-query
description: "Answer questions using the Obsidian wiki vault. Reads the hot cache first, then searches with vault-search and reads the passages it ranks. Synthesizes answers with citations. Files good answers back as wiki pages. Supports quick, standard, and deep modes. Triggers on: what do you know about, query:, what is, explain, summarize, find in wiki, search the wiki, based on the wiki, wiki query quick, wiki query deep."
allowed-tools: Bash, Read, Glob, Grep
---

# wiki-query: Query the Wiki

The wiki has already done the synthesis work. Read strategically, answer precisely, and file good answers back so the knowledge compounds.

---

## Retrieval: always start with vault-search

Do **not** open `index.md` and guess which pages are relevant, and do **not**
grep. Past a few dozen notes both fail on recall. Start every Standard and Deep
query with the plugin's search tool:

```bash
VS="${CLAUDE_PLUGIN_ROOT}/bin/vault-search"; [ -f "$VS" ] || VS="bin/vault-search"
python3 "$VS" "<the user's question verbatim>" --limit 8
```

`${CLAUDE_PLUGIN_ROOT}` is filled in when the plugin is installed; in a vault
the skills were vendored into, it is empty and `bin/vault-search` in the vault
is used. On Windows, use `python` or `py -3` if `python3` is not found. Run it
from inside the vault, or add `--root <vault>`.

It ranks BM25 over heading-level sections, boosts title, alias, tag and heading
matches and query-term coverage, then expands one hop over the wikilink graph
to reach notes that discuss the subject in different words. Each hit gives
`path:line`: read that passage, not the whole note. Run
`python3 "$VS" outline "<note>"` first for anything large.

Standard library Python only: no setup, no index to refresh, no model, no API
key, no network. It works the same on a laptop and in a fresh cloud clone.

Act on both honesty signals in the output: hits under `related via [[wikilinks]]`
matched no keyword (check them before declaring a gap), and `!! not present
anywhere in the vault` means the terms are genuinely absent, so say so rather than
presenting a weak match as an answer.

Filters worth reaching for: `--tag`, `--type`, `--status`, `--scope`, `--since`.
Subcommands: `links` (backlinks and outlinks), `outline`, `tags`, `stats`.
Full reference: [`skills/vault-search/SKILL.md`](../vault-search/SKILL.md).

Read the passages with `Read`. The file system is the default transport; the
optional Obsidian CLI and MCP transports ([`skills/wiki-cli/SKILL.md`](../wiki-cli/SKILL.md))
are never required for a query.

Quick mode skips retrieval entirely (hot.md and index.md only, about 1,500 tokens).

If Python is not available at all, fall back to reading `wiki/index.md` and the
pages it points to, and say that the search tool could not run.

---

## Query Modes

Three depths. Choose based on the question complexity.

| Mode | Trigger | Reads | Token cost | Best for |
|------|---------|-------|------------|---------|
| **Quick** | `query quick: ...` or simple factual Q | hot.md + index.md only | ~1,500 | "What is X?", date lookups, quick facts |
| **Standard** | default (no flag) | hot.md + vault-search + 3-5 passages | ~3,000 | Most questions |
| **Deep** | `query deep: ...` or "thorough", "comprehensive" | Full wiki + optional web | ~8,000+ | "Compare A vs B across everything", synthesis, gap analysis |

---

## Quick Mode

Use when the answer is likely in the hot cache or index summary.

1. Read `wiki/hot.md`. If it answers the question, respond immediately.
2. If not, read `wiki/index.md`. Scan descriptions for the answer.
3. If found in index summary, respond and do not open any pages.
4. If not found, say "Not in quick cache. Run as standard query?"

Do not open individual wiki pages in quick mode.

---

## Standard Query Workflow

1. **Read** `wiki/hot.md` first. It may already have the answer or directly relevant context.
2. **Run** `python3 "$VS" "<question>" --limit 8`. This replaces scanning `index.md`:
   the ranker reads every section of every note, which you cannot do by eye.
3. **Read** the `path:line` hits it returns, 3-5 of them, the passage rather than the
   whole note. Follow wikilinks to depth-2 for key entities. No deeper.
4. **Synthesize** the answer in chat. Cite sources with wikilinks: `(Source: [[Page Name]])`.
5. **Offer to file** the answer: "This analysis seems worth keeping. Should I save it as `wiki/questions/answer-name.md`?"
6. Before reporting a **gap**, check the `related via [[wikilinks]]` hits and search again
   with the vault's own vocabulary. Only then say "I don't have enough on X. Want to find a source?"

---

## Deep Mode

Use for synthesis questions, comparisons, or "tell me everything about X."

1. Read `wiki/hot.md`.
2. Run `python3 "$VS" "<question>" --limit 25`, then again with the subject's other names
   and with `--tag`/`--type` filters. Use `python3 "$VS" links "<key note>"` to walk the
   graph out from each strong hit: that is where the notes worded differently live.
3. Read every relevant page. No skipping.
4. If wiki coverage is thin, offer to supplement with web search.
5. Synthesize a comprehensive answer with full citations.
6. Always file the result back as a wiki page. Deep answers are too valuable to lose.

---

## Token Discipline

Read the minimum needed:

| Start with | Cost (approx) | When to stop |
|------------|---------------|--------------|
| hot.md | ~500 tokens | If it has the answer |
| `vault-search` | ~600 tokens | Always for Standard and Deep: cheaper than index.md and it ranks every section |
| 3-5 wiki pages | ~300 tokens each | Usually sufficient |
| 10+ wiki pages | expensive | Only for synthesis across the entire wiki |

If hot.md has the answer, respond without reading further.

---

## Index Format Reference

The master index (`wiki/index.md`) looks like:

```markdown
## Domains
- [[Domain Name]]: description (N sources)

## Entities
- [[Entity Name]]: role (first: [[Source]])

## Concepts
- [[Concept Name]]: definition (status: developing)

## Sources
- [[Source Title]]: author, date, type

## Questions
- [[Question Title]]: answer summary
```

Scan the section headers first to determine which sections to read.

---

## Domain Sub-Index Format

Each domain folder has a `_index.md` for focused lookups:

```markdown
---
type: meta
title: "Entities Index"
updated: YYYY-MM-DD
---
# Entities

## People
- [[Person Name]]: role, org

## Organizations
- [[Org Name]]: what they do

## Products
- [[Product Name]]: category
```

Use sub-indexes when the question is scoped to one domain. Avoid reading the full master index for narrow queries.

---

## Filing Answers Back

Good answers compound into the wiki. Don't let insights disappear into chat history.

When filing an answer:

```yaml
---
type: question
title: "Short descriptive title"
question: "The exact query as asked."
answer_quality: solid
created: YYYY-MM-DD
updated: YYYY-MM-DD
tags: [question, <domain>]
related:
  - "[[Page referenced in answer]]"
sources:
  - "[[wiki/sources/relevant-source.md]]"
status: developing
---
```

Then write the answer as the page body. Include citations. Link every mentioned concept or entity.

After filing, add an entry to `wiki/index.md` under Questions and append to `wiki/log.md`.

---

## Gap Handling

If the question cannot be answered from the wiki:

1. Say clearly: "I don't have enough in the wiki to answer this well."
2. Identify the specific gap: "I have nothing on [subtopic]."
3. Suggest: "Want to find a source on this? I can help you search or process one."
4. Do not fabricate. Do not answer from training data if the question is about the specific domain in this wiki.

---

## How to think (10-principle mapping)

When working on this skill, apply the 10-principle loop. See [`skills/think/SKILL.md`](../think/SKILL.md) for the canonical framework.

| # | Principle | Application here |
|---|-----------|-------------------|
| 1 | OBSERVE (ext) | Read `wiki/hot.md` first, then search with `vault-search`, then the passages it points to. Don't skip the cache. |
| 2 | OBSERVE (int) | Am I synthesizing from training-data memory when I should be citing wiki pages? Check the source of each claim. |
| 3 | LISTEN | What is the user's REAL question? The surface query is often a proxy for a deeper need. |
| 4 | THINK | Quick / standard / deep mode? Match depth to question complexity, not eagerness. |
| 5 | CONNECT (lat) | Are there pages I missed that would CHANGE the answer? Cross-check related pages before answering. |
| 6 | CONNECT (sys) | Hot cache, then `vault-search` (keywords, aliases, link graph), then the pages: one retrieval pipeline. |
| 7 | FEEL | Cite specific pages, not vague references. Future-me wants traceability back to the source page. |
| 8 | ACCEPT | When the wiki doesn't have the answer, say so explicitly. Don't fabricate from training data. |
| 9 | CREATE | The answer with citations + an offer to file the answer if it's worth keeping. |
| 10 | GROW | Questions the wiki can't answer are content gaps: log them as autoresearch inputs. |

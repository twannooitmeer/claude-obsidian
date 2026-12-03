# Frontmatter Schema

Every wiki page starts with flat YAML frontmatter. No nested objects. Obsidian's Properties UI requires flat structure.

---

## Universal Fields

Every page, no exceptions:

```yaml
---
type: <project|area|decision|concept|entity|resource|source|synthesis|question|comparison|task|meta>
title: "Human-Readable Title"
created: 2026-04-07
updated: 2026-04-07
tags:
  - domain/<topic>
status: <see status values below>
related:
  - "[[Other Page]]"
sources:
  - "[[Source Page Title]]"
---
```

**status values** (use only these; normalise anything else on sight):
- Reference notes (concept, entity, resource, source, synthesis): `seed` (exists, barely
  populated), `developing` (real content, not complete), `active`, `mature`
  (comprehensive, well-linked), `evergreen` (unlikely to need updates)
- Projects and deliverables: `planning`, `draft`, `proposed`, `active`, `done`, `archived`
- Decisions, questions, tasks, software under evaluation: `pending`, `resolved`,
  `rejected`, `evaluating`

**Tags** are namespaced (`domain/...`, `topic/...`, `project/...`) and say what a note is
*about*. A tag never repeats the `type:` value: no `concept` tag on a `type: concept` page,
no `research` tag on a synthesis. `type:` already answers that, and a type-echo tag drifts
out of sync with it.

**`type:` decides the folder.** The router (`scripts/wiki-mode.py route <type> ...`) reads
it; never file a note by hand into a folder that holds another type. `4. Archives/` is the
one exception: archiving keeps the note's original type.

---

## Type-Specific Additions

### source

Add these fields after the universal fields:

```yaml
source_type: article    # article | video | podcast | paper | book | transcript | data
author: ""
date_published: YYYY-MM-DD
url: ""
confidence: high        # high | medium | low
key_claims:
  - "First key claim from this source"
  - "Second key claim"
```

### entity

```yaml
entity_type: person     # person | organization | product | repository | place
role: ""
first_mentioned: "[[Source Title]]"
```

### concept

```yaml
complexity: intermediate  # basic | intermediate | advanced
domain: ""
aliases:
  - "alternative name"
  - "abbreviation"
```

### comparison

```yaml
subjects:
  - "[[Thing A]]"
  - "[[Thing B]]"
dimensions:
  - "performance"
  - "cost"
  - "ease of use"
verdict: "One-line conclusion."
```

### question

```yaml
question: "The original query as asked."
answer_quality: solid   # draft | solid | definitive
```

### domain

```yaml
subdomain_of: ""        # leave empty for top-level domains
page_count: 0
```

---

## Rules

1. Use flat YAML only. Never nest objects.
2. Dates as `YYYY-MM-DD` strings, not ISO datetime.
3. Lists always use the `- item` format, not inline `[a, b, c]`.
4. Wikilinks in YAML fields must be quoted: `"[[Page Name]]"`.
5. Keep `related` and `sources` as wikilinks or URLs; `tags` holds only taxonomy tags.
6. Update `updated` every time you edit the page content.

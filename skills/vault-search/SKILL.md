---
name: vault-search
description: "Find notes in the vault. Ranked search over every note in about a second, with no setup on any machine. Use this INSTEAD OF Grep/Glob whenever you need to find vault content: Grep matches one literal string and misses every note that words the subject differently. Triggers on: find notes about, search the vault, what do we have on, which notes mention, where did I write about, related notes, backlinks, what links to, notes tagged, all notes about, before answering anything from the vault."
allowed-tools: Bash, Read
---

# vault-search: find the notes before you answer

`vault-search` is the front door to the vault. It is one Python 3.8+ file using
only the standard library: no install, no index to build, no model, no API key,
no MCP server, no network. It works the same on Windows, macOS, Linux and a
fresh cloud clone, and it builds its index in memory on every run, so it is
never stale.

## Finding the tool

The tool ships in the plugin's `bin/`, which is not inside the vault. Resolve
it once per session, then run it with Python from inside the vault:

```bash
VS="${CLAUDE_PLUGIN_ROOT}/bin/vault-search"; [ -f "$VS" ] || VS="bin/vault-search"
python3 "$VS" "the user's question, in their own words"
```

- **Installed as a plugin**: Claude Code fills in `${CLAUDE_PLUGIN_ROOT}`, so
  `$VS` is the plugin's copy.
- **Vendored into a vault** (the skills copied into the vault's `.claude/`,
  the tool into the vault's `bin/`): `${CLAUDE_PLUGIN_ROOT}` is empty, the
  first path does not exist, and `bin/vault-search` relative to the vault root
  is used.
- **Windows**: if `python3` is not found, use `python` or `py -3`. Always call
  it through Python; never rely on the shebang.

The vault root is the nearest folder at or above the current one that holds
`.obsidian/` or `wiki/`. From anywhere else, pass `--root <vault>`.

## The rule

**Never answer a question about vault content from `Grep`, `Glob`, or memory of
the folder tree.** In a vault of hundreds of notes, grep finds the notes that
happen to use your exact word and silently misses the rest. Search first, then
`Read` the two or three `path:line` hits that actually look relevant. Every
result line is a jump target: read the passage, not the whole note.

## What it gives you

Each hit prints the note title, `path:line` of the best-matching section, the
frontmatter facts (type, status, tags, updated), the heading it matched under,
and a snippet centred on your terms.

Results below a divider marked `related via [[wikilinks]]` matched **no keyword**.
They are one hop out on the link graph from a strong hit. This is the stage that
answers "find me everything on this subject" when the notes use different
vocabulary than the question. Check them before concluding something is absent.

A `+ also searched the vault's words for this: ...` line lists terms the tool
added to your query itself, mined from the strongest sections of a first pass.
That is how a question in your words reaches notes written in the vault's
words. If the added terms drifted off topic, the results probably did too, and
a more specific query will fix it.

Notes are also found by their own title, aliases and tags even when the body
never uses those words, so a declared alias is a real search handle. Adding an
alias to a note you struggled to find is a permanent one-line fix.

Two honesty signals, both worth acting on:

- `!! not present anywhere in the vault: <terms>`. Those words appear in **no**
  note. Do not report a near-miss as a find; rephrase, or say the vault is silent.
- `~ matched only as a word-stem: <terms>`. Matched loosely, so verify before citing.

## Commands

```bash
python3 "$VS" "invoice numbering"                   # ranked search (default)
python3 "$VS" "backup restore" --limit 20           # widen
python3 "$VS" "invoice numbering" --no-links        # keyword hits only
python3 "$VS" "renovation" --json                   # machine-readable
python3 "$VS" "meeting notes" --paths               # bare paths, for piping

python3 "$VS" --tag domain/finance --type project   # filter with no query
python3 "$VS" "backup" --scope wiki --since 2026-01-01

python3 "$VS" links "Some Note Title"               # backlinks + outlinks
python3 "$VS" outline "log"                         # headings + line numbers
python3 "$VS" tags                                  # tag inventory
python3 "$VS" stats                                 # what is indexed
```

Filters: `--tag` (repeatable, substring), `--type`, `--status`, `--path`,
`--scope wiki|raw|periodic|templates|other`, `--since YYYY-MM-DD`.

Use `outline` before `Read` on any large note. It turns `wiki/log.md` into a
list of line numbers so you can read the one section you need.

## Scopes and configuration

Hits are weighted by where the note lives: `wiki/` (synthesis) above a
periodic or daily-notes folder, above `raw/` or `.raw/` (sources), above
`_templates/`. Anything else sits between. This works without configuration on
a PARA vault (`wiki/1. Projects/` ...), a generic `wiki/` vault, and with
either `raw/` or `.raw/`.

A vault with other folder names, or folders that must stay out of search on
this machine, adds `.vault-meta/vault-search.json`:

```json
{
  "scopes": {"Sources": "raw", "Journal 2026": "periodic"},
  "exclude": ["Private/", "wiki/archive/"]
}
```

`scopes` maps a top-level folder to a scope; `exclude` lists path prefixes left
out of the index, and the output says how many notes it left out. It is a
filter for relevance, not access control: the files are still on disk.

A device listed in `.vault-meta/device-profiles.json` also leaves out the notes
its profile hides: by tag (`hide_tags`), by path prefix (`hide_folders`, any
case; `hide_paths`, exact case), and any note whose `project:` links to one of
those. Passages elsewhere that link to a hidden note go too, and the output says
how many notes and passages were left out. See `docs/device-profiles.md`.

## How to use it well

- **Query in natural language.** Stopwords are dropped and the ranker rewards
  coverage, so extra content words help rather than hurt.
- **Thin results usually mean wrong vocabulary, not an absent note.** Retry with
  the vault's own words. Check `tags` or the titles of whatever did come back
  before concluding the wiki has nothing.
- **`--scope wiki` when you want synthesis; drop it when you want the source.**
  Raw sources are weighted down but never excluded.
- **Follow `links` outward** when building context on an entity. The graph is
  denser than the folder tree.

## What it does not do

It is lexical and structural, not semantic. There are no embeddings, because
every embedding option costs the device independence that is the point. Query
expansion narrows the gap by learning the vault's vocabulary from a first pass,
but only from a query that already landed somewhere. A query sharing **no**
words with a note reaches it only through the wikilink graph. If a search comes
up empty and you believe the note exists, try the synonym yourself, then add it
to the note as an alias.

## Optional: search by meaning through a service

If `VAULT_SEARCH_URL` is set, a search first asks that service (for example
one that fuses this ranking with an embedding model) and falls back to the
local search when it is unset, unreachable or slow. The `@` line in the output
says which one answered; `--local` skips the service. Protocol and the other
variables (`VAULT_SEARCH_TOKEN`, `VAULT_SEARCH_TOKEN_FILE`, timeouts,
`VAULT_SEARCH_BASE`) are documented at the top of `bin/vault-search`. Nothing
is sent anywhere unless the variable is set.

## Tests

`python3 tests/test_vault_search.py` (stdlib unittest, fixture vaults built in
a temp folder). Ranking benchmark, for any change to scoring:
`python3 tests/eval_retrieval.py --against <other copy of the tool>`, on a
synthetic vault or on your own with `--root`.

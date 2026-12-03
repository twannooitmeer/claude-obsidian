# Search by meaning

The plugin's search, `bin/vault-search`, finds notes by their words. An optional service,
[vault-search-service](https://github.com/twannooitmeer/vault-search-service), adds search by
meaning on top of it. This page explains both halves, how the service was built, what it
measurably adds, and how to switch it on. The service is a separate project: it needs Docker,
Postgres with pgvector and a local model, which the plugin's rules (no install, no model, no
service) keep out of the plugin itself.

## The lexical tool first

`vault-search` is one Python file, standard library only. On every run it reads the whole
vault into memory, so there is nothing to build or refresh and it is never stale. It cuts
each note into heading-level sections and ranks them with BM25, boosts matches in a note's
title, aliases and tags, adds notes one wikilink away from a strong hit (marked as matched by
no keyword), expands the query with terms mined from its own best hits, and reports a term
that occurs in no note at all.

That is enough for most questions in a vault, and far better than grep, which finds only
the notes that use the exact string you typed.

## What words cannot do

- **Another language.** A question in English does not find a note written in Dutch, or the
  other way round, unless they share a borrowed term.
- **Other words.** A question that shares no word with the note that answers it finds that
  note only through the link graph, if at all.

Query expansion narrows the second gap, but it cannot start from a query that matched
nothing.

## How the service works

1. **A checkout of the vault.** The service clones the vault's git remote read-only and
   resets it to the tracked branch every few minutes; `POST /reindex` syncs at once.
2. **Sections as units.** It cuts the vault with `vault-search` itself, loaded as a module:
   one unit per heading-level section (title and heading prefixed, capped at about 512 model
   tokens) plus one unit per note for its title, aliases and tags. The service and the tool
   therefore never disagree about what a section is.
3. **A local multilingual model.** By default `bge-m3` (int8 ONNX, about 570 MB) on
   onnxruntime, on the CPU. Nothing of the vault leaves the machine. Multilingual because a
   personal vault often mixes languages, and a monolingual model would treat a question and
   its answer in two languages as unrelated. The model is pinned by revision and checked by
   SHA-256 before it is loaded.
4. **Vectors keyed by model and text**, in Postgres with pgvector. A vector's key is a hash
   of the model id and the unit's text, so a sync embeds only what it has not seen: an edit
   costs the sections it touched, a renamed or moved note costs nothing, and a model change
   re-embeds everything without a migration. Nearest neighbours are an exact scan, fast
   enough at the size of a personal vault.
5. **Score fusion with a share that follows the question.** The lexical list (the tool's own
   ranking, link hop included) and the vector list are each scaled to their own leader and
   mixed by score. The lexical share depends on the question: when one note holds every rare
   word of the question, words dominate (share 0.8); when no note does, meaning dominates
   (share 0.2). Rank fusion was tried first and lost: a question with no shared words still
   gets a full lexical list of weak hits, and rank fusion gives those the same weight as the
   vector hits, which drowns exactly the cases the vectors are for.
6. **The answer** has the shape of `vault-search --json`, plus per hit whether it matched by
   words, by meaning or both.

### Fallback and degradation

| What fails | What happens |
|---|---|
| The service is unreachable or slow (2 s to connect, 8 s to answer, configurable) | `vault-search` answers locally and says so |
| The model or the database fails during a search | The service answers with the lexical list |
| The first full embed is still running | Searches are answered by words meanwhile |
| An index run fails | The previous commit keeps serving |

Notes changed in your working copy since the commit the service indexed are searched
locally and listed in a block of their own, so an edit you have not pushed is still found.

## What it adds, measured

The service's design notes report one evaluation, on the original deployment: one personal
vault of about 1,200 notes in English and Dutch, through the service's ranking code with
bge-m3, before (lexical tool alone) and after (hybrid at the default weights). Their caveat:
every number comes from that one vault, nothing was re-measured for the public repository,
and the evaluation script and questions belong to that vault and are not published.

| Protocol | Cases | Top 1, before and after | Top 5, before and after |
|---|---|---|---|
| Meaning (hand-written questions) | 104 | 25.0%, 41.3% | 49.0%, 75.0% |
| of which: English question, Dutch note | 34 | 17.6%, 32.4% | 47.1%, 79.4% |
| of which: no word shared with the answer | 34 | 0.0%, 17.6% | 5.9%, 44.1% |
| Title | 1,241 | 74.8%, 79.6% | 95.2%, 96.9% |
| Alias | 752 | 89.0%, 90.6% | 98.9%, 99.3% |
| Passage (10 random body words) | 1,046 | 81.2%, 83.3% | 97.4%, 94.9% |

The known cost is passage top 5, down 2.5 points: a bag of exact words is what lexical search
is best at, and `vault-search --local` keeps the words-only ranking for that case. The
fusion weights were chosen on a smaller model before bge-m3 was measured, so they were not
tuned on these numbers. The full table, with MRR, is in the service's
[docs/design.md](https://github.com/twannooitmeer/vault-search-service/blob/main/docs/design.md).

What it costs, from the same deployment and given as an order of magnitude: about 1.3 GB of
memory with the model loaded (a 2 GB container limit), and a first full embed of 4 h 40 min
on an old 4-core laptop CPU. After that, a commit embeds a few sections.

## Switching it on

Run the service (its README: Docker Compose, a read-only git remote for the vault, about
3 GB of disk), then on each machine where you search:

```bash
export VAULT_SEARCH_URL=http://127.0.0.1:8096
export VAULT_SEARCH_TOKEN=<the service's SEARCH_TOKEN>
```

or put the token in a file and set `VAULT_SEARCH_TOKEN_FILE` to its path instead. A search
then prints a line saying the service answered (words and meaning, and the commit it
indexed); `--local` skips the service for one search. Other client settings, documented in
the tool's own help text: `VAULT_SEARCH_TIMEOUT` (seconds to wait for an answer, default 8),
`VAULT_SEARCH_CONNECT_TIMEOUT` (default 2), and `VAULT_SEARCH_BASE` (the git ref the service
indexes, default `origin/main`), which decides which local changes are searched separately.

Nothing in the skills changes: they call `vault-search` as before, and get better hits when
the service is there.

The contract, if you want to put something else behind the variable: the tool POSTs JSON
(the query, the limit and the same filters as on the command line) to
`$VAULT_SEARCH_URL/search` with the header `X-Search-Token`, and expects
`{"results": [{"path", "line", "heading", "score", ...}], "commit": ...}` back. Anything
else, or no answer in time, and the search is the local one.

The service has one token and no per-user permissions. To keep notes out of every answer,
use its `EXCLUDE_TAG_PREFIXES` and `EXCLUDE_PATH_PREFIXES` settings; they are applied on the
server, whatever a request asks.

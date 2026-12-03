# Privacy

The plugin collects nothing. It has no telemetry, analytics or usage tracking, and no server
of its own. Your vault is Markdown on your own disk, or in the sync service or git remote you
chose.

## What runs where

- The skills run inside your Claude Code session. What the session reads (notes, sources)
  goes to the model provider you use with Claude Code, under that provider's terms, as with
  any file Claude Code reads.
- The helpers (`vault-search`, `wiki-mode.py`, `wiki-fold.py`, `wiki-lock.sh`, `vendor.py`)
  run locally and make no network calls, except `vendor.py`, which clones the repository you
  vendor from.
- `vault-search` with `VAULT_SEARCH_URL` set sends your query, and the filters you pass, to
  that address. That is a service you run yourself ([docs/search-by-meaning.md](docs/search-by-meaning.md));
  unset, nothing leaves the machine.

## Network use you start

| What | Sends | When |
|---|---|---|
| `autoresearch` | Search queries and fetches of the pages found | Only when you ask for research |
| `defuddle`, URL ingest | A request to the URL you give (`https` only) | Only when you ingest a URL |
| `scripts/vendor.py` | A git clone of the source repository | `init`, `check`, `apply` |
| `vault-search` with a service | Your query to your service | Only with `VAULT_SEARCH_URL` set |

## Credentials

The plugin needs none. Do not put secrets in notes: a note can say where a secret is kept,
never what it is. `.gitignore` blocks common key and credential files as a second line of
defence, not as a guarantee.

## Reporting

A privacy or security concern: [SECURITY.md](SECURITY.md).

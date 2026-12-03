# Ways of working

A vault kept by Claude stays useful when a few habits hold. None of them is enforced by the
plugin; they are what keeps the notes worth reading six months from now.

## Sources in, never edited

- Everything that comes from outside (an article, a transcript, an export, meeting notes)
  goes into `raw/` first, then gets ingested. The raw file is never rewritten; the wiki
  pages built from it say what it means.
- Ingest status is written into the raw file's frontmatter (`ingested: true`, the pages it
  produced). That one exception keeps a rename from losing track of what was done.
- One source, one ingest. A batch is fine (`ingest all of raw/articles`), but read what came
  out before the next batch.

## The vault answers first

- Ask the vault before you ask the web: `what do you know about X?`. Claude reads the hot
  cache, searches with `vault-search`, and cites the notes it used.
- When an answer was worth having, say `save this`. Answers that stay in the chat are gone
  next session.
- When the vault has nothing, say so out loud and research it (`research X`); the research
  hub becomes a note too.

## One note, one thing

- A note covers one project, one concept, one person, one decision. When it covers two,
  split it.
- Update a note rather than writing a second one about the same thing. Search before
  creating; `vault-search` finds notes by title and alias even when the wording differs.
- A note's `type:` decides its folder. Let `wiki-mode.py route` place it; do not move notes
  around by hand to make the tree look tidy, since wikilinks are by name and do not care.

## Links over folders

- Link generously with `[[Note Name]]`. A note nobody links to is found only by a search
  that happens to use its words.
- A research note links to every page it spawned, and each of those links back.

## The log and the hot cache

- `wiki/log.md` gets one entry per operation, newest first, and past entries are never
  edited. It is the vault's memory of what happened.
- `wiki/hot.md` is rewritten whole at the end of a session: about 500 words on what is
  current and which threads are open. The next session starts by reading it.
- Fold the log when the Stop hook says a batch is ready, or schedule the fold
  ([scheduled-fold.md](scheduled-fold.md)).

## Read what was written

The skills are instructions to a model. Most notes come out right; some land in the wrong
folder, link to a note that does not exist, or repeat a claim the source did not make. Skim
what an ingest produced, and run `lint the wiki` every couple of weeks.

## Git or a synced folder

Choose one per vault:

- **Git** (outside any synced folder): every change has history, several sessions can work
  on branches, and a cloud session can clone the vault. Commit at the end of a session, or
  turn on auto-commit with `.vault-meta/auto-commit.enabled`.
- **A synced folder** (OneDrive, Dropbox, iCloud) without git: the sync service keeps file
  versions, and the vault opens on a second device. No branches, no cloud sessions. Do not
  add a `.git` folder inside a synced folder; the two fight over the same files.

Several sessions at once, in either setup: [multi-session.md](multi-session.md).

## What does not belong in the vault

- Secrets: passwords, tokens, keys. A note can say where a secret lives, never what it is.
- Large binaries: decks, videos, exports. Keep them next to the vault and link to them.
- Code with its own history: keep the repository elsewhere and write notes about it.

# Your first week

Five short sessions that take a new vault from empty to useful. Each takes 15 to 30 minutes.
Prerequisites and the folder: the README's "Install" and "Quick start".

## Day 1: scaffold and one source

1. Open the vault folder in Obsidian (**Open folder as vault**) and in a terminal
   (`cd <vault>`, `claude`).
2. Type `/wiki`. Answer "what is this vault for?" in one sentence. Accept PARA unless you
   have a reason not to. Answer the git question (no, if the folder is in OneDrive or
   another synced folder).
3. Put one source you know well into `raw/articles/`: an article, notes from a meeting, a
   page of documentation, saved as Markdown or text.
4. Say `ingest raw/articles/<file>`.
5. In Obsidian, open the new source page under `wiki/3. Resources/sources/` and the pages it
   links to. Check one claim against the source.

## Day 2: ask

1. Ask three questions you know the answer to: `what do you know about <topic>?`. Check that
   the answer cites notes, and that the notes say what the answer claims.
2. Ask one question the vault cannot answer yet. Claude should say it has nothing, rather
   than answer from general knowledge as if it came from the vault.
3. Say `save this` after the most useful answer.

## Day 3: a batch and a web page

1. Put three to five more sources into `raw/`. Say `ingest all new files in raw/articles`.
2. Ingest one URL: `ingest https://...`. It is cleaned first (`defuddle`); only `https` URLs
   are accepted.
3. Look at `wiki/index.md` and `wiki/log.md` to see what happened, newest entry first.

## Day 4: a project

1. Tell Claude about something you are working on: `create a project note for <project>`.
   It lands in `wiki/1. Projects/`.
2. Ingest a source about that project and check that the project note links to it.
3. End the session and start a new one. Ask `what was I working on?`: the answer should come
   from `wiki/hot.md`.

## Day 5: maintenance

1. Say `lint the wiki`. Fix or accept what it reports.
2. Search by hand once: `python3 <plugin>/bin/vault-search "<a question>"` (or
   `bin/vault-search` in a vendored vault). Notice the `related via [[wikilinks]]` hits.
3. Decide how you will keep the vault safe: git with a remote, or the sync service's version
   history. If you will use it from cloud sessions, read [vendoring.md](vendoring.md).

## After the first week

- Keep [cheatsheet.md](cheatsheet.md) open.
- Read [ways-of-working.md](ways-of-working.md) once.
- When the log nears 16 unfolded entries, the Stop hook says so: say `fold the log`.

---
name: wiki-mode
description: "Methodology modes for the vault: PARA (the default), Generic, LYT and Zettelkasten. Decides where every new page is filed: `scripts/wiki-mode.py route <type> \"<name>\" --tags ...` prints the path from `.vault-meta/mode.json` plus built-in PARA defaults, and refuses an unknown type with exit 2. wiki-ingest, save and autoresearch call it before filing. Triggers on: set vault mode, switch to PARA, use LYT, what's my vault mode, zettelkasten setup, wiki mode, methodology mode, change mode, configure mode, where does this note go, add a folder rule, route a note."
allowed-tools: Read, Write, Bash
---

# wiki-mode: where new notes go

A vault declares a mode in `.vault-meta/mode.json`. Every skill that creates a page asks the
router for the path instead of hardcoding a folder. **PARA is the default**: a vault with no
`mode.json` routes PARA, except an older vault already laid out the Generic way
(`wiki/concepts/` or `wiki/entities/` and no PARA folder), which keeps Generic.

The vault's conventions are configuration, not code: folder names, the destination of each
note type and tag-driven subfolders all live in `mode.json`. Anything it leaves out falls back
to the built-in defaults.

## The router

```bash
WM="${CLAUDE_PLUGIN_ROOT:-.}/scripts/wiki-mode.py"   # see "Helper scripts" in skills/wiki
python3 "$WM" route <key> "<name>" --tags domain/example,topic/other
```

- Prints one vault-relative path and exits 0.
- An unknown key exits **2** with nothing on stdout and the known keys on stderr. Do not
  write around it. Decide where that kind of note belongs and add a route to `mode.json`.
- When a route has subfolder rules and none matched, it uses the route's fallback and says
  so on stderr. Read the answer; add a tag or a rule when the note belongs elsewhere.
- When a `subfolder_from` rule matched but found no folder to use (`missing: parent`), it
  answers the rule's folder and warns on stderr that the note still needs a subfolder:
  pick an existing one, create a new one, or add the tag that names it.

Other commands: `keys` (routing keys of the mode), `folders` (folders a new vault starts
with), `raw` (the raw source folder), `get`, `set <mode>`, `config` (effective config as
JSON), `id` (Zettelkasten ID), `templates`. `route --mode <m>` previews another mode without
writing anything. All of them take `--vault <path>` or `$WIKI_VAULT`; by default the vault is
the nearest folder at or above the current one that has `.vault-meta/` or `wiki/`.

A **routing key** is a destination selector. It is usually the note's `type:` (`project`,
`concept`, `synthesis` ...), but `session` and `research` are keys without a frontmatter
type of that name: `research` files a `type: synthesis` hub, `session` a `type: source`.

## PARA defaults

| Key | Path |
|---|---|
| `project` | `wiki/1. Projects/<Name>.md` |
| `area`, `domain`, `goal`, `decision` | `wiki/2. Areas/<Name>.md` (flat) |
| `concept` | `wiki/3. Resources/concepts/<Name>.md` |
| `entity` | `wiki/3. Resources/people/` for `person`/`people`/`contact` tags, `software/` for `tool`/`software`/`app`/`library`/`framework`/`service`/`product`, else `incoming/` |
| `resource` | `wiki/3. Resources/<Name>.md` (a procedure, guide or checklist) |
| `source`, `session` | `wiki/3. Resources/sources/<slug>.md` |
| `synthesis`, `comparison` | `wiki/3. Resources/synthesis/<Name>.md` |
| `research` | `wiki/3. Resources/synthesis/Research - <Name>.md` |
| `question` | `wiki/3. Resources/questions/Research - <Name>.md` |
| `archive` | `wiki/4. Archives/<Name>.md` |
| `task` | `wiki/tasks/<Name>.md` |

Names keep case and spaces; characters that a filename on Windows or in Obsidian cannot hold
(`/ \ : * ? " < > |`) are removed, so `Research: X` becomes `Research X`. Use a hyphen:
`Research - X`.

### Research notes

`Research - <topic>` lives in one of two places, and the difference is the point:

- `questions/`: the question is still open (`type: question`).
- `synthesis/`: the write-up is finished (`type: synthesis`). It is a hub: the reasoning,
  the contradictions and the conclusion, linking out to the pages it spawned. Every page it
  spawned lists `"[[Research - <topic>]]"` in its `related:`.

An answered question moves from the first folder to the second.

## Configuring (`.vault-meta/mode.json`)

Every field is optional; only what differs from the defaults needs to be there.

```json
{
  "schema_version": 2,
  "mode": "para",
  "raw_folder": "raw",
  "config": {
    "para": {
      "folders": {"projects": "wiki/1. Projects", "resources": "wiki/3. Resources"},
      "routes": {
        "project": {"subfolders": [
          {"folder": "work", "tags": ["domain/work"]},
          {"folder": "home", "tags": ["domain/home", "domain/family"]}
        ]},
        "concept": {"subfolders": [
          {"folder": "failure-patterns", "tags": ["pattern/failure"]}
        ]},
        "recipe": {"folder": "{resources}/recipes"},
        "goal": null
      }
    }
  }
}
```

- `folders` names the top-level folders; a route's `folder` uses them as `{projects}`,
  `{areas}`, `{resources}`, `{archives}`, `{tasks}` (Generic: `{wiki}`; LYT: `{notes}`,
  `{mocs}`; Zettelkasten: `{root}`).
- A route is `folder`, `name` (`title` keeps case and spaces, the default; `slug`
  hyphenates and keeps case; `slug-lower` hyphenates and lowercases), `prefix` (added
  unless present), `subfolders`, `fallback`.
- `subfolders` is an ordered list; the **first rule** that matches wins. A rule tag
  matches a note tag that equals it or sits beneath it: `domain/home` matches
  `domain/home/garden`, not `domain/homework`. Written `=client`, it matches the tag
  `client` only, not `client/acme`. Put the more specific rule first.
- A rule's `tags` needs **any** one of them; its `all` needs **every** one
  (`{"folder": "work", "all": ["domain/work", "client"]}`). With both, both must hold.
- `subfolder_from` takes the subfolder from a tag namespace: with
  `{"folder": "work", "tags": ["domain/work"], "subfolder_from": "client"}` a note tagged
  `client/acme` goes to `work/acme/`. `aliases` maps a tag value to a folder name
  (`{"acme-holding": "acme"}`). The router never creates folders, so `missing` says what
  happens when the derived folder does not exist yet: `parent` (the default) files the
  note in the rule's folder and warns on stderr (exit 0) that the folder is meant to
  hold subfolders; `skip` lets the next rule try; `use` answers the absent folder anyway.
  With several namespace tags, the first in sorted order that can be used wins.
- A route in `mode.json` updates the built-in one field by field; `null` removes a key.
- `raw_folder` names the raw source folder. Without it the router answers `raw` if that
  folder exists, else `.raw` if that exists, else `raw`.
- The v1.8 keys (`projects_folder`, `concepts_folder` ...) are still read.

`set` rewrites `mode` and keeps everything else in the file.

## Other modes

- **Generic**: the v1.7 layout, `wiki/sources/`, `entities/`, `concepts/`, `sessions/`,
  `questions/`, `comparisons/`. The vault-type presets A to F in
  `skills/wiki/references/modes.md` are Generic plus routes.
- **LYT** (Linking Your Thinking): atomic notes flat in `wiki/notes/`, maps of content in
  `wiki/mocs/` (key `moc`). Add each new note to at least one MOC.
- **Zettelkasten**: flat under `wiki/`, each file prefixed with a 20-digit UTC timestamp ID.

## Setting the mode

```bash
bash "${CLAUDE_PLUGIN_ROOT:-.}/bin/setup-mode.sh"            # interactive, PARA first
bash "${CLAUDE_PLUGIN_ROOT:-.}/bin/setup-mode.sh" --mode para --no-seed
```

Run from the vault root (or set `WIKI_VAULT`). It writes `mode.json` and can create the
mode's folders from `wiki-mode.py folders`.

Switching modes does not move existing files; only new pages follow the new mode. Move old
pages by hand (or `git mv`) when it is worth it; wikilinks are name-only, so moves do not
break links.

## Templates

`_templates/` holds one template per note type (concept, entity, source, question,
comparison, project, resource, synthesis, decision, task). Mode-specific variants live in
`skills/wiki-mode/templates/` (`lyt/`, `para/`, `zettel/`); `wiki-mode.py templates` lists
them, and also finds them under `.claude/skills/wiki-mode/templates/` when the skills are
vendored into a vault instead of installed as a plugin. Templates seed structure; the
skill's content logic decides what goes in. Templates leave `tags: []`: tags are namespaced
(`domain/...`) and never repeat `type:`.

## How to think (10-principle mapping)

See [`skills/think/SKILL.md`](../think/SKILL.md) for the framework.

| # | Principle | Application here |
|---|-----------|-------------------|
| 1 | OBSERVE (ext) | Run `wiki-mode.py config` before changing routing; know what the vault already does. |
| 2 | OBSERVE (int) | Do not assume the folder; the router answers, the skill does not guess. |
| 3 | LISTEN | The mode and its rules are the user's organisation, not yours. |
| 4 | THINK | Is this note a project, a concept, a procedure? The type picks the folder. |
| 5 | CONNECT (lat) | Ingest, save and autoresearch all route through the same script. |
| 6 | CONNECT (sys) | A rule added to `mode.json` changes every consumer at once; check `folders` after. |
| 7 | FEEL | A note in the wrong folder is found by nobody. Read the router's answer. |
| 8 | ACCEPT | When the router refuses, the vocabulary needs a decision; do not route around it. |
| 9 | CREATE | Return one path; create the note from the matching template. |
| 10 | GROW | Add subfolder rules as clusters appear; switching modes never auto-migrates. |

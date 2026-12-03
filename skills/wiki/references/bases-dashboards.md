# Dashboards as Bases

Obsidian's core **Bases** plugin (Obsidian 1.9.10 or later) shows notes as tables filtered and
grouped by their properties, from a `.base` file. It needs no community plugin, so it works in
every vault the scaffold creates. It replaces the Dataview dashboard that `wiki-lint` writes
to `wiki/meta/dashboard.md`; Dataview stays the documented alternative below.

## Install

Enable **Bases** under Settings, Core plugins (on by default in new vaults). Then copy the
templates in once per vault, never over a file the person has edited:

```bash
REF="${CLAUDE_PLUGIN_ROOT}/skills/wiki/references"; [ -d "$REF" ] || REF=".claude/skills/wiki/references"
mkdir -p wiki/meta wiki/tasks
[ -f wiki/meta/dashboard.base ] || cp "$REF/dashboard.base" wiki/meta/dashboard.base
[ -f "wiki/tasks/Open Tasks.base" ] || cp "$REF/../../task/references/Open Tasks.base" wiki/tasks/
```

Open `wiki/meta/dashboard.base` in Obsidian; the views are tabs at its top. To show one inside
a note, embed it: `![[dashboard.base#Recent activity]]`.

## Views in `dashboard.base`

All notes under `wiki/`, except fold pages:

| View | What it shows | Dataview it replaces |
|---|---|---|
| Recent activity | 25 most recently `updated` notes | `TABLE type, status, updated FROM "wiki" SORT updated DESC LIMIT 15` |
| By type | Every note grouped by `type` | |
| By status | Every note grouped by `status` | |
| Seed pages | `status: seed`, oldest first | `LIST FROM "wiki" WHERE status = "seed"` |
| Open questions | `type: question` not `resolved` | `LIST FROM "wiki" WHERE type = "question" AND status != "resolved"` |
| Orphans | Notes nothing links to, minus `meta` and `task` notes and `wiki/meta/` | none (Dataview needs a script for this) |

`Open Tasks.base` (from the `task` skill) shows the session-end task notes: open by project,
due soon, recently closed.

The Orphans view reads `file.backlinks`, which Obsidian computes per note; on a vault of many
thousands of notes it can be slow to open. A note linked only from `index.md` is not an
orphan here; `wiki-lint` (and `vault-doctor` where installed) does the stricter check.

## Editing

The files are YAML. Filters use `file.inFolder()`, `file.hasTag()` and property comparisons
such as `status == "seed"`; `not:` excludes. The `obsidian-bases` skill has the full syntax. If
`.vault-meta/mode.json` moves the wiki or the tasks folder, change the `file.inFolder(...)`
lines to match.

## Dataview, the alternative

Keep Dataview when the vault runs an Obsidian older than 1.9.10, or when a dashboard needs
something Bases cannot express (a query over list items or tasks inside notes). Install the
Dataview community plugin and let `wiki-lint` write `wiki/meta/dashboard.md` as before. The two
can live side by side; they read the same frontmatter.

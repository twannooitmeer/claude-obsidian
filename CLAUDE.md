@AGENTS.md

# Claude Code only

This folder is the `obsidian-claude-wiki` plugin and an Obsidian vault at once. The rules for
any agent are in `AGENTS.md`, imported above; this file adds only what is specific to Claude
Code.

- The plugin's skills are in `skills/`. When this repository is open as a project and the
  plugin is also installed, each skill exists twice (`wiki` from the folder and
  `obsidian-claude-wiki:wiki` from the plugin); while developing, test with the folder's copy
  and disable the installed plugin for this project.
- Hooks are in `hooks/hooks.json`, documented in `hooks/README.md`. They use
  `${CLAUDE_PLUGIN_ROOT}` only to find `scripts/wiki-lock.sh`.
- Before committing a change to a manifest, a skill's frontmatter or a hook, run
  `claude plugin validate .` and `make test`.
- To try an install without touching your own setup, run `claude plugin marketplace add` and
  `claude plugin install` with `CLAUDE_CONFIG_DIR` pointing at an empty folder.

## Using another vault from a project

To let a session in another project read a vault, add to that project's `CLAUDE.md`:

```markdown
## Wiki
Vault: /path/to/vault
For context not in this project: read wiki/hot.md, then search with
`python3 /path/to/vault/bin/vault-search "<question>" --root /path/to/vault`
(or the plugin's bin/vault-search) and read the passages it returns.
Do not read the wiki for general coding questions.
```

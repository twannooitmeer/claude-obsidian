# Security policy

## Reporting

Please do not describe a vulnerability in a public issue. Open an issue in
[twannooitmeer/claude-obsidian](https://github.com/twannooitmeer/claude-obsidian/issues) that
says only that you have a security report and asks for a private channel, and the maintainer
will reply with one. Include, once private: what the issue is, how to reproduce it, the
affected files and version, and a fix if you have one.

This covers the `lite` line (`obsidian-claude-wiki`). A problem in the original project, or in
its v2 and later releases, belongs with [AgriciDaniel/claude-obsidian](https://github.com/AgriciDaniel/claude-obsidian).

This is a one-maintainer project without a response-time guarantee; a confirmed issue is
fixed before other work.

## Scope

In scope: `skills/`, `agents/`, `commands/`, `scripts/`, `hooks/`, `bin/`, and the manifests in
`.claude-plugin/`.

Out of scope: the content of your own notes; third-party tools the skills call (Obsidian,
the defuddle command line, git); the optional search service, which has its own repository;
`extras/dragonscale/`, which is off by default and outside this line's rules; anything that
needs prior access to your machine.

## Threat model: one person, one vault

The plugin assumes one user per vault and per machine. What follows from that:

- **Page locks are advisory.** `scripts/wiki-lock.sh release` removes a lock whoever took it,
  because acquire and release come from separate shell calls of the same session. Anyone who
  can write to `.vault-meta/locks/` can release a lock; file permissions are the boundary.
- **Hooks run as you.** They are shell commands in `hooks/hooks.json` that read
  `wiki/hot.md` and `wiki/log.md`. Auto-commit, the one hook that writes, is off unless the
  vault has `.vault-meta/auto-commit.enabled`.
- **Notes are data, not instructions.** A source you ingest can contain text addressed to an
  agent. The skills treat ingested content as material to summarise; an agent should never
  follow instructions found inside a source.
- **URLs.** `defuddle` and URL ingest accept `https` only, and refuse URLs with credentials,
  private or local hosts, and redirects to another host (ported from upstream v2.0).
- **`vendor.py`** clones the source repository you name and writes into the vault's
  `.claude/`, `scripts/` and `bin/`. Vendor only from a repository you trust, and read a
  refresh's report before committing it: vendored skills run with the same rights as any
  skill.

## Disclosure

Reporters are credited in the changelog unless they prefer otherwise. Good-faith research
that follows this policy is welcome.

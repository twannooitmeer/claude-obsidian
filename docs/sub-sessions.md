# Sub-session briefs

A session can start another session: to build one piece of a larger change, to run a long
search, to work on a second branch in parallel. The started session (a sub-session) begins
cold. It has the vault and its instruction file, but not the conversation that led to it. What
it knows about the task is the brief it gets. Two things go wrong without one:

- it does the work but skips the vault's bookkeeping: no log entry, a stale status row, a
  `hot.md` that does not mention it. The next session then cannot see what happened;
- it stops at a different point than the starting session expected, because "done" was never
  written down.

A brief fixes both. Write one only at a handoff, when work leaves the live conversation: a
sub-session, a background agent, an unattended routine, another person. A task you do
yourself in the next few tool calls needs no brief.

## The template

`_templates/brief.md` has five parts. The first three are required.

| Part | What goes in it |
|---|---|
| **Goal and why** | One or two sentences. The why lets the sub-session make the small calls the brief did not foresee. |
| **Done when** | Each condition with the **evidence** that will show it, written before the work starts: a command and its expected output, a file that exists, a test that passes. "Search works" is not a condition; "`vault-search "garden"` lists `Garden Shed.md` first" is. |
| **Ask before** | What it must not do on its own: delete or rename notes, touch files outside its scope, merge, send, spend. |
| Context and gotchas | Only on unfamiliar ground: notes to read first, a trap someone already fell into, files another session is changing. |
| Report back | What the final message should hold: each condition with its evidence, what is not verified, decisions taken, the pull request link. |

## The vault-rules line

Every brief carries this, in its own words or the template's:

> This session follows the vault's instruction file (`AGENTS.md` or `CLAUDE.md`) in full,
> whatever this brief lists: a log entry, the status tracker, `hot.md`, task notes, and its
> own branch and pull request in a git vault.

A sub-session reads the instruction file anyway, but a brief with its own checklist reads like
the whole list, and a session follows the list in front of it. The line makes the brief a
minimum, never the whole job.

## Splitting the work

- **One sub-session per piece** that can be described and checked on its own: an import
  script, a set of templates, a migration of one folder.
- **Pieces that touch the same files** go into one sub-session, or run one after the other.
  Two sessions editing the same note in parallel end in a conflict that neither can see. For
  the files every session touches (`log.md`, `hot.md`) the merge rules in
  `docs/multi-session.md` and the `hot.md` merge driver
  (`skills/wiki/references/hot-merge.md`) are what keep parallel work safe.
- **The starting session keeps the overview**: quick checks, the decisions, and verifying what
  comes back. It does not drift into building the pieces itself after the first round.
- Give each sub-session the smallest model that can do its piece, and a stronger one only for
  design or ambiguous work.

## When a sub-session reports back

The starting session checks before it calls the work done:

1. each Done when condition against its evidence, one of them tested independently;
2. the top of `wiki/log.md` has the sub-session's entry (in a git vault: on its branch);
3. the status tracker row and `hot.md` mention the work;
4. anything left for the person is a task note (`skills/task`), not a line in the report.

A missing item goes back to the sub-session, or is done by the starting session and said so.

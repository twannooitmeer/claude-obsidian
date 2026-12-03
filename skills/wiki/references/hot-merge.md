# hot.md merge driver

`wiki/hot.md` is rewritten whole by every session, so two branches that both touched it
conflict in git even when they changed different threads, and `merge=union` would splice two
versions of the same line together. `scripts/hot-merge.py` (Python 3.8+, standard library) is
a git merge driver that merges the file thread by thread instead.

## What it does

The file is read as sections (`## Heading`) of bullets keyed on their bold name:
`- **Garden shed**: waiting for wood`. Each thread is merged on its own:

| Case | Result |
|---|---|
| Thread changed, added or removed on one side | That side's version |
| Same change on both sides | Kept once |
| Changed differently on both sides (or removed on one, changed on the other) | Both lines kept between `<<<<<<< ours` and `>>>>>>> theirs`; the merge stops (exit 1) |
| `## Last Updated` section, and date-valued frontmatter keys such as `updated:` | The newer date; two different lines with the same newest date are both kept |
| Text before the first section, a paragraph, a bullet without a bold name | Merged as one unit by the same rules |

Indented lines under a bullet travel with it. A conflict is resolved by hand like any other:
keep one line per thread, remove the markers, `git add wiki/hot.md`.

## Set-up

Add this line to the vault's `.gitattributes` (next to `wiki/log.md merge=union`):

```gitattributes
wiki/hot.md merge=hot
```

Then, in every clone (git never copies config with a repository):

```bash
git config merge.hot.name "hot.md merge by thread"
git config merge.hot.driver "python3 <plugin>/scripts/hot-merge.py %O %A %B %L"
```

`<plugin>` is the folder Claude Code installed this plugin into, or your clone of it. A vault
used from cloud sessions can commit a copy as `scripts/hot-merge.py` and point the driver at
that relative path, since git runs drivers from the repository root. On Windows, use
`python` or `py -3` where `python3` is not on the path; Git Bash runs the command.

## Limits

- **Without the `git config` lines** git ignores `merge=hot` and uses its normal line merge,
  so the attribute is safe to commit before every clone has the driver.
- **GitHub's merge button never runs a custom driver**, as it ignores `merge=union`. Merge the
  base branch into your branch locally before the pull request merges; that local merge runs
  the driver.
- It merges by name, so renaming a thread on one side while the other side edits it gives two
  threads, the renamed one and the edited one.
- Only `## Last Updated` is treated as "newest wins"; other sections keep every thread.

Tests: `tests/test_hot_merge.py` (real merges in throwaway repositories).

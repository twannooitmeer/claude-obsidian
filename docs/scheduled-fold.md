# Scheduled fold

`wiki/log.md` only grows. `scripts/wiki-fold.py` rolls its oldest entries up into
`wiki/folds/`, 2^k at a time (16 by default), and is built to run without a person: it picks
the batch, renders the page, the index line and the log entry itself, and asks a model only
for the prose, which it checks (every number and every wiki link must occur in the entries it
cites) and refuses otherwise. Once a day is plenty; a day with fewer than 16 new entries
folds nothing and costs nothing.

- **Git vault**: the run ends in a pull request with the folds, never a push to the default
  branch. Review and merge it like any other; merge the base branch into it first if GitHub
  reports a conflict in `wiki/log.md` (see `docs/multi-session.md`).
- **No git** (a synced folder): the run writes the fold pages, `wiki/index.md` and
  `wiki/log.md` in place.

The Stop hook already tells a session when the backlog nears a batch; scheduling makes that
message rare.

## Where the script is

Use the plugin's copy, `<plugin>/scripts/wiki-fold.py`, where `<plugin>` is the folder Claude
Code installed this plugin into (or your clone of it). A cloud session sees only the vault's
repository, so for a cloud routine copy the script into the vault as `scripts/wiki-fold.py`
and commit it; it is one file, standard library only, Python 3.8 or later. Keep that copy
byte for byte the plugin's, and put what your vault does differently in
`.vault-meta/fold.json` (below) rather than in the script. A copy at `<vault>/scripts/`
finds its vault even when started from another folder.

## The vault's defaults: `.vault-meta/fold.json`

Optional. When it exists, `run` takes its defaults from it, so the scheduled command line stays
`python3 scripts/wiki-fold.py run --publish` while the vault decides what that means.

| Key | Type | Effect |
|---|---|---|
| `base` | string | The pull request's base branch. Default: origin's default branch. |
| `merge` | true/false | Merge the pull request after opening it (as `--merge`). Default false. |
| `check_cmd` | string | The check run before and after folding (as `--check-cmd`). `{python}` in it becomes the Python running the fold, quoted, so one line works on every platform. |
| `fail_pattern` | string | How to read one failing test from the check's output (as `--fail-pattern`). |
| `check_only_with_publish` | true/false | Run the check only on `run --publish`, not on a plain `run` that writes in place. Default false. |
| `related` | object | Extra notes every fold page links under `related:` and `## Related`, before `[[log]]` and `[[index]]`: `{"Note name": "what it is"}`. |

A key starting with `_` (such as `_comment`) is ignored. Any other unknown key, a wrong type or
a pattern that does not compile stops the run before anything is written, so a typo cannot turn
the check off quietly. Order of precedence: a flag on the command line, then
`WIKI_FOLD_MERGE` (`1` or `0`, for `merge` only), then `fold.json`, then the built-in default.
`--no-merge` and `--check-cmd ""` turn a configured merge or check off for one run.

An example for a vault whose own structure test must not get worse, merged unattended:

```json
{
  "base": "main",
  "merge": true,
  "check_cmd": "{python} -I tests/test_structure.py",
  "fail_pattern": "^(?:FAIL|ERROR): (\\S+ \\([^)]+\\))",
  "check_only_with_publish": true,
  "related": {"Fold Spec": "fold-operator spec"}
}
```

## Option 1: a Claude Code routine or scheduled task

Here the session itself writes the prose, so no separate model login is needed. Create a
daily routine (cloud) or scheduled task (desktop) on the vault's repository with this prompt:

```text
Fold the oldest unfolded entries of wiki/log.md. Work in the vault root.

1. Run: python3 scripts/wiki-fold.py status
   If it reports 0 full batches, say "nothing to fold" and stop.
2. Run: python3 scripts/wiki-fold.py prompt --out /tmp/fold -n 4
   It prints one fold id per batch and writes /tmp/fold/<id>.prompt.md for each.
3. For each id: read /tmp/fold/<id>.prompt.md and follow it exactly. Write only the JSON
   object it asks for to /tmp/fold/<id>.json. Then run
   python3 scripts/wiki-fold.py check /tmp/fold/<id>.json
   and fix the JSON until it prints "ok". Extractive only: no fact, number or wiki link
   that is not in the entries you cite.
4. Run: python3 scripts/wiki-fold.py run --answers /tmp/fold --max-folds 4 --model "<this model>"
5. If the vault is a git repository: create a branch fold/<today>, commit wiki/folds,
   wiki/index.md and wiki/log.md with the message "Fold the log", push it and open a pull
   request against the default branch. Do not merge it. Without git, stop here.
6. Report the fold ids and the pull request link in two lines.
```

Change `scripts/wiki-fold.py` to the plugin's path where the routine runs on a machine that
has the plugin installed. Do not let the routine edit any other file.

## Option 2: cron or Task Scheduler

Here `wiki-fold.py run` asks `claude -p` for the prose (safe mode, no tools, the model from
`--model`, default `sonnet`), so the machine needs a logged-in Claude Code. Set
`WIKI_FOLD_MODEL_CMD` to use any other command that reads the prompt on stdin and prints the
JSON. `--publish` additionally needs a clean checkout, an `origin` remote and the `gh` CLI.

### macOS and Linux: cron

```cron
# Daily at 04:30. Git vault: update, fold, open a pull request.
30 4 * * * cd "$HOME/vault" && git switch -q main && git pull -q --ff-only && python3 "$HOME/plugins/obsidian-claude-wiki/scripts/wiki-fold.py" run --publish --max-folds 4 >> "$HOME/.wiki-fold.log" 2>&1

# Or, a vault without git: fold in place.
30 4 * * * cd "$HOME/vault" && python3 "$HOME/plugins/obsidian-claude-wiki/scripts/wiki-fold.py" run --max-folds 4 >> "$HOME/.wiki-fold.log" 2>&1
```

cron runs with a short `PATH`; if `claude`, `git` or `gh` is not found, put
`PATH=/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin` above the line.

### Windows: Task Scheduler

```bat
schtasks /Create /SC DAILY /ST 04:30 /TN "wiki-fold" /TR "cmd /c cd /d %USERPROFILE%\vault && py -3 %USERPROFILE%\plugins\obsidian-claude-wiki\scripts\wiki-fold.py run --max-folds 4 >> %USERPROFILE%\wiki-fold.log 2>&1"
```

Add `--publish` for a git vault. Leave the task set to "Run only when user is logged on" so
it uses your Claude Code login.

## Flags worth knowing

| Flag | Effect |
|---|---|
| `-k N` (before `run`) | Batch exponent: 2^N entries per fold, 1 to 6. Default 4. |
| `--max-folds N` | At most N folds per run. Default 4. |
| `--root DIR` | The vault. Default: the working directory, or the vault a copy at `<vault>/scripts/` sits in. |
| `--base BRANCH` | The pull request's base. Default: `fold.json`'s `base`, else origin's default branch. |
| `--merge` | Also merge the pull request, pinned to the pushed commit; with required checks pending it asks GitHub to merge once they pass. Off by default; set `"merge": true` in `fold.json` or `WIKI_FOLD_MERGE=1` in the scheduler's environment to make it the default for an unattended run, and pass `--no-merge` to override that once. |
| `--check-cmd CMD` | A command run in the vault before and after folding. The two runs are compared by which tests fail, so a suite that is already red for an unrelated reason does not block a fold; only a failure the folds add does. A command that fails without naming any test counts as one failure of its own (so a check that passed before and fails after still blocks). Default: `fold.json`'s `check_cmd`; `""` runs none. |
| `--fail-pattern REGEX` | How to find one failing test in the check's output (multiline; group 1 is the id). Default: `fold.json`'s `fail_pattern`, else unittest `FAIL:`/`ERROR:` lines and pytest `FAILED` lines (not unittest's closing `FAILED (failures=N)` count). |

Exit codes: 0 folded or nothing to fold; 1 a model answer was refused twice, the model or git
failed, or the check got worse; 2 bad arguments. Folds written before a failure in the same
run are kept (and, with `--publish`, still published).

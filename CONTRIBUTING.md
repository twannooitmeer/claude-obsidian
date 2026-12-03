# Contributing

This is the `lite` line of claude-obsidian, published as the `obsidian-claude-wiki` plugin.
Read [FORK.md](FORK.md) first: its six rules decide most questions about a change. The working
rules for any agent or person are in [AGENTS.md](AGENTS.md), "Part 2".

## Where to send changes

Pull requests go to [twannooitmeer/claude-obsidian](https://github.com/twannooitmeer/claude-obsidian),
base branch `lite`. A change that would also help the original project can be offered there
separately; this line does not merge upstream wholesale (FORK.md, "Taking changes from
upstream").

For anything larger than a fix or a doc correction, open an issue first with the problem,
the proposed change and what it could break.

## The constraints

- Skills are Markdown. A skill never needs a package installed to run.
- Helpers are standard library only: Python 3.8 or later, or bash that runs in Git Bash. No
  `pip install`, no model, no index, no local service, no `flock`, no GNU-only flags.
- It must work on native Windows, macOS, Linux and in a cloud clone, with and without git.
- Folder names and routing come from `.vault-meta/mode.json`, not from paths in code.
- Nothing private: no client or employer names, hostnames, personal paths or credentials, in
  code, docs, tests or commit messages.
- No em-dashes.

## Working

```bash
git clone https://github.com/twannooitmeer/claude-obsidian.git
cd claude-obsidian
git checkout lite
git checkout -b fix/short-name
```

Read the files you change, their tests and their callers. Prefer the smallest change that
works, and delete what it supersedes.

A new helper, hook or behaviour comes with a test in `tests/test_<name>.py` (or `.sh`). Tests
are hermetic: they build throwaway folders and repositories, never touch the network, and
finish in seconds.

## Before the pull request

```bash
make test                     # every tests/test_*.py and tests/test_*.sh
claude plugin validate .      # the manifests
```

CI runs the same suite on Ubuntu, macOS and Windows (Git Bash), and on Python 3.8.

Add a line to the top section of [CHANGELOG.md](CHANGELOG.md). If you change the version,
change it in both `.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json`.

In the pull request, say what changed, why, and how it was tested, and what you could not
test (for example a PowerShell script without a Windows machine).

## Security

Do not open a public issue for a vulnerability; see [SECURITY.md](SECURITY.md).

## Licence

By contributing you agree that your contribution is licensed under the [MIT licence](LICENSE).
Participation follows the [Code of Conduct](CODE_OF_CONDUCT.md).

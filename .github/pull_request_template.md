# Pull request

Target branch: `lite`. Never open a pull request against the `upstream` remote.

## Summary
What this changes and why, in a few lines.

## Changes
The files and surfaces touched (a skill, a helper under `scripts/`, a doc).

## Rules of this line
- [ ] Skills stay Markdown; helpers are standard library only, Python 3.8+ or shell that runs in Git Bash
- [ ] Works without git, on Windows, macOS and Linux
- [ ] Nothing private: no client names, hostnames or personal paths
- [ ] No em-dashes
- [ ] A new helper or behaviour has a hermetic test (no network)

## Testing
`make test` output, tail or summary:

```
All tests passed.
```

## CHANGELOG
- [ ] Entry under `## [Unreleased]` in `CHANGELOG.md`

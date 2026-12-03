# DragonScale (optional, off by default)

Three helpers from upstream claude-obsidian v1.6 to v1.9, kept here for anyone who wants them:

| Mechanism | Script | Needs |
|---|---|---|
| 2. Deterministic page addresses (`address: c-NNNNNN`) | `scripts/allocate-address.sh` | bash, `flock` (Linux, or `util-linux` on macOS) |
| 3. Semantic tiling lint (near-duplicate pages) | `scripts/tiling-check.py` | Python 3.7+, a local **Ollama** with `nomic-embed-text` |
| 4. Boundary-first autoresearch topics | `scripts/boundary-score.py` | Python 3.7+ |

Mechanism 1, the log fold, is not here: it is part of the plugin (`skills/wiki-fold/`,
`scripts/wiki-fold.py`).

**Not covered by this fork's portability rules** (`FORK.md`): these helpers are not tested on
Windows or macOS, `allocate-address.sh` needs `flock`, and tiling needs Ollama running. CI runs
their tests on Linux only (`make test-extras`).

## Turning it on

From the vault root:

```bash
bash <plugin>/extras/dragonscale/bin/setup-dragonscale.sh
```

It copies the three scripts into the vault's `scripts/` folder and provisions `.vault-meta/`.
The `wiki-ingest`, `wiki-lint` and `autoresearch` skills look for `./scripts/allocate-address.sh`,
`./scripts/tiling-check.py` and `./scripts/boundary-score.py` and skip those steps when the files
are absent, which is the default.

## Turning it off

Delete the three files from the vault's `scripts/` folder. Existing `address:` fields stay as
plain frontmatter.

Full guide: `docs/dragonscale-guide.md`.

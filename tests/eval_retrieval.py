#!/usr/bin/env python3
"""Retrieval quality benchmark for bin/vault-search.

Not a unit test. The unit suite (`tests/test_vault_search.py`) pins behaviour;
this measures ranking quality. Run it before and after any change to scoring,
and compare.

    python3 tests/eval_retrieval.py                      # synthetic vault
    python3 tests/eval_retrieval.py --root ~/my-vault    # your own vault
    python3 tests/eval_retrieval.py --against <path>     # compare two copies

With no --root it builds a synthetic vault in a temporary folder: notes on
made-up subjects, each with its own vocabulary plus shared filler, some with
aliases, a few raw sources and a hub that links to everything. The numbers on
it are stable and say whether a change helped or hurt; the numbers on a real
vault say how much.

To compare against the version on the base branch:

    git show lite:bin/vault-search > /tmp/before && \\
      python3 tests/eval_retrieval.py --against /tmp/before

Three protocols, because no single one is honest on its own:

  passage  Query built from a note's own body with every title and alias word
           stripped out, so the note cannot be found by name. Ground truth is
           the source note. Measures whether ordinary retrieval still works.
           It scores the source note as the only correct answer, so a query
           that surfaces a better-named note instead counts as a loss.

  title    Query is a note's title. Ground truth is that note.
  alias    Query is a declared alias that differs from the title.
           These two measure that a note is findable by the names its author
           gave it, which the passage protocol cannot see.

Link expansion is off for all three: it is a separate stage with its own
tests, and leaving it out keeps these numbers about scoring.

Deterministic: a fixed seed means two runs on an unchanged vault agree.
Standard library only, Python 3.8 or later.
"""

import argparse
import importlib.machinery
import importlib.util
import os
import random
import shutil
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_TOOL = os.path.join(REPO, "bin", "vault-search")
SEED = 20261203


def load(path, name):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Args(object):
    def __init__(self, **kw):
        self.limit = 10
        self.scope = self.tag = self.type = self.status = None
        self.path = self.since = None
        self.no_links = True
        self.no_snippets = True
        self.paths = self.json = False
        for k, v in kw.items():
            setattr(self, k, v)


# ─────────────────────────────────────────────────────────────────────────────
# Synthetic vault
# ─────────────────────────────────────────────────────────────────────────────

SUBJECTS = {
    "harbour": "berth mooring quay pilot tug tide ferry dredging bollard ballast",
    "orchard": "apple pear grafting rootstock pruning blossom cider frost pollinator mulch",
    "bakery": "sourdough levain proofing crumb hydration oven scoring flour starter crust",
    "railway": "signal timetable sleeper ballast gauge junction platform freight coupling diesel",
    "observatory": "telescope aperture eyepiece nebula parallax mount seeing dome spectrum focal",
    "beekeeping": "hive queen brood comb nectar smoker swarm varroa honey frame",
    "cycling": "cadence derailleur chainring saddle peloton gradient tyre sprocket climb descent",
    "choir": "soprano tenor rehearsal harmony diction anthem conductor tuning octave chorus",
    "pottery": "glaze kiln wheel slip bisque stoneware throwing trimming porcelain firing",
    "sailing": "jib mainsail tack gybe halyard keel rudder spinnaker reef windward",
    "archive": "ledger catalogue provenance accession folio vellum binding inventory shelfmark curator",
    "brewing": "wort hops mash yeast fermentation lager barley gravity malt keg",
}
FILLER = ("plan review note budget meeting team schedule result issue change "
          "decision summary week month update follow draft check list idea").split()
KINDS = ("overview", "checklist", "lessons", "costs", "questions")


def synthetic_vault(root, rng):
    """Write the synthetic vault under root. Returns the number of notes."""
    count = 0
    titles = []

    def write(rel, text):
        path = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)

    for subject, words in sorted(SUBJECTS.items()):
        vocab = words.split()
        for kind in KINDS:
            title = "%s %s" % (subject.capitalize(), kind.capitalize())
            titles.append(title)
            alias = "%s %s" % (vocab[0].capitalize(), kind) if rng.random() < 0.4 else None
            lines = ["---", "type: concept", 'title: "%s"' % title]
            if alias:
                lines += ["aliases:", "  - %s" % alias]
            lines += ["tags:", "  - domain/%s" % subject, "---", "", "# %s" % title, ""]
            for h in range(3):
                lines.append("## %s %d" % (rng.choice(vocab).capitalize(), h + 1))
                lines.append("")
                body = [rng.choice(vocab if rng.random() < 0.45 else FILLER)
                        for _ in range(rng.randint(40, 90))]
                lines.append(" ".join(body) + ".")
                lines.append("")
            other = rng.choice(titles)
            if other != title:
                lines.append("See [[%s]]." % other)
            write("wiki/%s/%s.md" % (subject, title), "\n".join(lines) + "\n")
            count += 1
        raw = " ".join(rng.choice(vocab) for _ in range(150))
        write("raw/%s-source.md" % subject, "# %s source\n\n%s\n" % (subject, raw))
        count += 1
    write("wiki/index.md", "# Index\n\n" + "\n".join("- [[%s]]" % t for t in titles) + "\n")
    return count + 1


# ─────────────────────────────────────────────────────────────────────────────
# Cases and scoring
# ─────────────────────────────────────────────────────────────────────────────

def passage_cases(index, terms=10, min_tokens=40):
    rng = random.Random(SEED)
    cases = []
    for note in index.notes:
        prose = [s for s in note.sections
                 if not s.synthetic and s.length >= min_tokens]
        if not prose:
            continue
        section = max(prose, key=lambda s: s.length)
        banned = set(note.name_tokens)
        seen, pool = set(), []
        for token in section.tokens:
            if token not in banned and token not in seen:
                seen.add(token)
                pool.append(token)
        if len(pool) >= terms:
            cases.append((" ".join(rng.sample(pool, terms)), note.rel))
    return cases


def name_cases(index, kind):
    cases = []
    for note in index.notes:
        if kind == "title":
            cases.append((note.title, note.rel))
        else:
            for alias in note.aliases:
                if alias.strip().lower() != note.title.strip().lower():
                    cases.append((alias, note.rel))
    return cases


def measure(module, index, cases):
    ranks = []
    for query, target in cases:
        results, _ = module.search(index, query, Args())
        rank = None
        for i, r in enumerate(results):
            if r["note"].rel == target:
                rank = i + 1
                break
        ranks.append(rank)
    return ranks


def report(label, ranks):
    n = len(ranks) or 1
    top1 = sum(1 for r in ranks if r == 1)
    top5 = sum(1 for r in ranks if r and r <= 5)
    mrr = sum(1.0 / r for r in ranks if r) / n
    print("  %-10s n=%-4d top1=%5.1f%%  top5=%5.1f%%  MRR=%.3f  notfound=%d"
          % (label, n, 100.0 * top1 / n, 100.0 * top5 / n, mrr,
             sum(1 for r in ranks if r is None)))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tool", default=DEFAULT_TOOL, help="tool under test")
    ap.add_argument("--against", help="a second copy to compare against")
    ap.add_argument("--root", help="vault root (default: a synthetic vault)")
    ap.add_argument("--only", action="append", choices=["passage", "title", "alias"],
                    help="run only this protocol (repeatable)")
    args = ap.parse_args(argv)

    started = time.time()
    tmp = None
    root = args.root
    if root is None:
        tmp = tempfile.mkdtemp(prefix="vault-search-eval-")
        root = tmp
        print("synthetic vault: %d notes" % synthetic_vault(root, random.Random(SEED)))
    try:
        new = load(args.tool, "tool_new")
        new_index = new.Index(root)
        old = old_index = None
        if args.against:
            old = load(args.against, "tool_old")
            old_index = old.Index(root)

        suites = [
            ("passage", lambda: passage_cases(new_index)),
            ("title", lambda: name_cases(new_index, "title")),
            ("alias", lambda: name_cases(new_index, "alias")),
        ]
        for name, build in suites:
            if args.only and name not in args.only:
                continue
            cases = build()
            print("\n%s (%d cases)" % (name, len(cases)))
            new_ranks = measure(new, new_index, cases)
            if old is None:
                report("current", new_ranks)
                continue
            old_ranks = measure(old, old_index, cases)
            report("before", old_ranks)
            report("after", new_ranks)
            pairs = list(zip(old_ranks, new_ranks))
            better = sum(1 for o, n in pairs if n is not None and (o is None or n < o))
            worse = sum(1 for o, n in pairs if o is not None and (n is None or n > o))
            print("  %-10s better=%d  worse=%d  unchanged=%d"
                  % ("delta", better, worse, len(pairs) - better - worse))
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)

    print("\ndone in %.1fs" % (time.time() - started))
    return 0


if __name__ == "__main__":
    sys.exit(main())

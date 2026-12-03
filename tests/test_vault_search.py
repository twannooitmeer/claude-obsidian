#!/usr/bin/env python3
"""Tests for bin/vault-search.

Stdlib unittest only, same portability contract as the tool itself:
    python3 tests/test_vault_search.py

Everything runs against synthetic fixture vaults built in a temp directory
(a PARA vault, a generic wiki/ vault with a hidden .raw/ folder), so the suite
needs no real notes and passes identically on any machine.
"""

import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(REPO, "bin", "vault-search")


def load_tool():
    loader = importlib.machinery.SourceFileLoader("vault_search", TOOL)
    spec = importlib.util.spec_from_loader("vault_search", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


vs = load_tool()

# The CLI tests are about the local search; a VAULT_SEARCH_URL in the caller's
# environment would otherwise send them to a service.
LOCAL_ENV = {k: v for k, v in os.environ.items() if not k.startswith("VAULT_SEARCH_")}


class Args(object):
    """Stand-in for the argparse namespace search() expects."""

    def __init__(self, **kw):
        self.limit = 10
        self.scope = None
        self.tag = None
        self.type = None
        self.status = None
        self.path = None
        self.since = None
        self.no_links = False
        self.no_snippets = False
        self.paths = False
        self.json = False
        for k, v in kw.items():
            setattr(self, k, v)


NOTES = {
    "wiki/1. Projects/Harbour Migration.md": """---
type: project
title: Harbour Migration
aliases:
  - Harbour Cutover
tags:
  - client/acme
  - domain/infrastructure
status: active
created: 2026-01-02
updated: 2026-05-20
---

# Harbour Migration

Moving the berth allocation service off the legacy host.

## Numbering scheme

Berth identifiers are gapless and must never be reissued. The cutover
reserves a block before the first write.

## Rollback

If the cutover fails we restore from the nightly dump. See [[Nightly Dump]].
""",
    "wiki/3. Resources/Nightly Dump.md": """---
type: concept
title: Nightly Dump
tags:
  - domain/infrastructure
status: mature
updated: 2026-04-01
---

# Nightly Dump

A pg_dump written at 03:00 and verified unattended. Nothing here mentions
the word that the migration note uses, on purpose: this note exists to prove
the wikilink expansion stage can reach it.
""",
    "wiki/2. Areas/Quiet Area.md": """---
type: area
title: Quiet Area
tags: []
status: active
updated: 2026-02-02
---

# Quiet Area

Completely unrelated prose about gardening and compost.
""",
    "raw/articles/harbour-source.md": """---
ingested: true
title: Harbour Source Article
---

# Harbour Source Article

A raw source that also discusses berth numbering at some length, numbering
and berths and numbering again, so that lexical weight alone would beat the
synthesised wiki note if scope weighting were not applied.
""",
    "wiki/3. Resources/Berth Ledger.md": """---
type: ledger
title: Berth Ledger
aliases:
  - Kadeboek
tags:
  - domain/harbourmaster
status: active
updated: 2026-03-03
---

# Berth Ledger

The record of who occupies which mooring. Deliberately written without ever
using the Dutch alias or the tag word, so a search for either can only succeed
if identity metadata is retrievable rather than merely a score multiplier.
""",
    "_templates/project.md": """---
type: template
title: Project Template
---

# Project Template

Numbering numbering numbering berth berth berth harbour harbour harbour.
""",
}


class FixtureVault(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp(prefix="vault-search-test-")
        for rel, body in NOTES.items():
            path = os.path.join(cls.root, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(body)
        cls.index = vs.Index(cls.root)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    def rels(self, results):
        return [r["note"].rel for r in results]


class TestTokenizer(unittest.TestCase):
    def test_plural_folding_is_symmetric(self):
        self.assertEqual(vs.normalize("invoices"), vs.normalize("invoice"))
        self.assertEqual(vs.normalize("berths"), vs.normalize("berth"))

    def test_short_words_and_double_s_are_left_alone(self):
        self.assertEqual(vs.normalize("gas"), "gas")
        self.assertEqual(vs.normalize("business"), "business")

    def test_folding_is_lossy_but_symmetric(self):
        # "status" folds to "statu", which is not a word. That is deliberate:
        # the contract is that a document and a query fold identically, not
        # that the fold produces real words. Assert the contract itself.
        for word in ("status", "invoices", "berth", "Cloudflare", "n8n"):
            self.assertEqual(vs.tokenize("prose about %s here" % word)[-1],
                             vs.tokenize(word)[0])

    def test_stopwords_dropped_in_both_languages(self):
        self.assertEqual(vs.tokenize("the invoice and de factuur"),
                         ["invoice", "factuur"])

    def test_curly_apostrophe_folds_to_straight(self):
        self.assertEqual(vs.tokenize("skipper’s"), vs.tokenize("skipper's"))


class TestFrontmatter(unittest.TestCase):
    def test_block_list_and_scalars(self):
        meta, start = vs.parse_frontmatter(
            "---\ntype: project\ntags:\n  - a/b\n  - c\nstatus: active\n---\nbody"
            .split("\n"))
        self.assertEqual(meta["type"], "project")
        self.assertEqual(meta["tags"], ["a/b", "c"])
        self.assertEqual(meta["status"], "active")
        self.assertEqual(start, 7)

    def test_inline_list_and_quotes(self):
        meta, _ = vs.parse_frontmatter(
            '---\ntags: [x, y]\ntitle: "Quoted Title"\n---'.split("\n"))
        self.assertEqual(meta["tags"], ["x", "y"])
        self.assertEqual(meta["title"], "Quoted Title")

    def test_frontmatter_longer_than_200_lines_is_still_read(self):
        lines = ["---", "type: project", "related:"] + ['  - "[[Note %d]]"' % n for n in range(300)] + ["---", "body"]
        meta, start = vs.parse_frontmatter(lines)
        self.assertEqual(meta.get("type"), "project")
        self.assertEqual(start, 304)

    def test_absent_frontmatter_is_not_an_error(self):
        meta, start = vs.parse_frontmatter(["# Heading", "body"])
        self.assertEqual(meta, {})
        self.assertEqual(start, 0)

    def test_unterminated_frontmatter_does_not_swallow_the_note(self):
        meta, start = vs.parse_frontmatter(["---", "type: project", "# body"])
        self.assertEqual(meta, {})
        self.assertEqual(start, 0)


class TestIndexing(FixtureVault):
    def test_every_note_is_indexed_and_no_templates_are_skipped(self):
        self.assertEqual(len(self.index.notes), len(NOTES))

    def test_sections_split_on_headings_and_carry_line_numbers(self):
        note = self.index.resolve("Harbour Migration")
        headings = [s.heading for s in note.sections if s.heading]
        self.assertIn("Numbering scheme", headings)
        self.assertIn("Rollback", headings)
        for section in note.sections:
            self.assertGreaterEqual(section.line, 1)

    def test_reported_line_number_points_at_the_real_heading(self):
        note = self.index.resolve("Harbour Migration")
        section = next(s for s in note.sections if s.heading == "Rollback")
        with open(note.path, encoding="utf-8") as fh:
            lines = fh.read().split("\n")
        self.assertIn("Rollback", lines[section.line - 1])

    def test_aliases_resolve_to_the_note(self):
        self.assertIs(self.index.resolve("Harbour Cutover"),
                      self.index.resolve("Harbour Migration"))

    def test_backlinks_are_built(self):
        dump = self.index.resolve("Nightly Dump")
        self.assertIn("wiki/1. Projects/Harbour Migration.md",
                      self.index.backlinks[dump.rel])

    def test_scope_weights_applied(self):
        self.assertEqual(self.index.resolve("Harbour Migration").weight, 1.00)
        self.assertEqual(self.index.resolve("Harbour Source Article").weight, 0.55)


class TestRanking(FixtureVault):
    def test_synthesis_outranks_raw_source_and_templates(self):
        results, _ = vs.search(self.index, "berth numbering", Args())
        top = self.rels(results)[0]
        self.assertEqual(top, "wiki/1. Projects/Harbour Migration.md")

    def test_template_never_wins_on_keyword_stuffing(self):
        results, _ = vs.search(self.index, "numbering berth harbour", Args())
        rels = self.rels(results)
        self.assertLess(rels.index("wiki/1. Projects/Harbour Migration.md"),
                        rels.index("_templates/project.md"))

    def test_hit_points_at_the_section_that_matched(self):
        results, _ = vs.search(self.index, "gapless reissued", Args())
        self.assertEqual(results[0]["section"].heading, "Numbering scheme")

    def test_unrelated_note_is_not_returned_as_a_keyword_match(self):
        results, _ = vs.search(self.index, "berth numbering",
                               Args(no_links=True))
        self.assertNotIn("wiki/2. Areas/Quiet Area.md", self.rels(results))

    def test_unknown_terms_are_reported_not_silently_fuzzed(self):
        diag = {}
        vs.search(self.index, "bratwurst", Args(), diag)
        self.assertEqual(diag["unknown_terms"], ["bratwurst"])

    def test_a_query_of_only_unknown_terms_returns_no_keyword_hits(self):
        results, _ = vs.search(self.index, "bratwurst chromodynamics",
                               Args(no_links=True))
        self.assertEqual(results, [])

    def test_short_coincidental_roots_do_not_match(self):
        # "quantum" must not reach an indexed "quant"-style short root.
        self.assertEqual(self.index.expand("zzzzzzzz"), [])


class TestIdentityRetrieval(FixtureVault):
    """A note must be findable by its own title, alias and tags.

    Regression: these tokens used to only multiply the score of a note that had
    already matched on body text, so a note whose body never used its own alias
    was unreachable by it: a search for that alias returned nothing at all.
    """

    def test_alias_absent_from_body_still_retrieves(self):
        results, _ = vs.search(self.index, "Kadeboek", Args(no_links=True))
        self.assertEqual(self.rels(results)[0],
                         "wiki/3. Resources/Berth Ledger.md")

    def test_tag_word_absent_from_body_still_retrieves(self):
        results, _ = vs.search(self.index, "harbourmaster", Args(no_links=True))
        self.assertIn("wiki/3. Resources/Berth Ledger.md", self.rels(results))

    def test_identity_section_is_never_shown_as_the_matched_passage(self):
        results, _ = vs.search(self.index, "Kadeboek", Args(no_links=True))
        for r in results:
            self.assertFalse(r["section"].synthetic)
            self.assertGreaterEqual(r["section"].line, 1)

    def test_identity_hits_still_respect_scope_weight(self):
        # Both the wiki note and the raw source have "harbour" in the title.
        # Making titles retrievable must not flatten the wiki-over-raw ordering.
        results, _ = vs.search(self.index, "harbour", Args(no_links=True))
        rels = self.rels(results)
        self.assertLess(rels.index("wiki/1. Projects/Harbour Migration.md"),
                        rels.index("raw/articles/harbour-source.md"))


class TestFeedbackExpansion(FixtureVault):
    def test_low_df_and_digit_heavy_terms_are_rejected(self):
        # Commit SHAs and datestamps have maximal idf and can only re-match
        # their own seed section, so they must never become feedback terms.
        self.assertFalse(vs.useful_feedback_term("35ab6d3", self.index))
        self.assertFalse(vs.useful_feedback_term("2026-09-05", self.index))

    def test_expansion_is_gated_on_the_query_having_landed(self):
        # Nothing matched, so nothing may be expanded: otherwise feedback
        # manufactures confident-looking scores out of noise.
        diag = {}
        vs.search(self.index, "bratwurst chromodynamics", Args(), diag)
        self.assertEqual(diag.get("expanded_with", []), [])

    def test_expansion_reports_what_it_added(self):
        diag = {}
        vs.search(self.index, "berth numbering", Args(), diag)
        for term in diag.get("expanded_with", []):
            self.assertNotIn(term, {"berth", "numbering"})


class TestLinkExpansion(FixtureVault):
    def test_expansion_reaches_a_note_with_no_keyword_match(self):
        results, _ = vs.search(self.index, "gapless reissued", Args())
        rels = self.rels(results)
        self.assertIn("wiki/3. Resources/Nightly Dump.md", rels)
        linked = next(r for r in results
                      if r["note"].rel == "wiki/3. Resources/Nightly Dump.md")
        self.assertEqual(linked["via"], "Harbour Migration")

    def test_expansion_is_suppressed_by_no_links(self):
        results, _ = vs.search(self.index, "gapless reissued",
                               Args(no_links=True))
        self.assertNotIn("wiki/3. Resources/Nightly Dump.md", self.rels(results))

    def test_linked_hits_survive_a_full_keyword_result_set(self):
        # Regression: linked hits used to be appended and then truncated away
        # whenever keyword hits already filled --limit.
        results, _ = vs.search(self.index, "gapless reissued", Args(limit=4))
        self.assertIsNone(results[0]["via"], "keyword hit must still lead")
        self.assertTrue(any(r["via"] for r in results),
                        "a graph neighbour must still get a slot")

    def test_a_tiny_limit_never_spends_its_slots_on_link_neighbours(self):
        # Regression: at --limit 1 the reserved graph slot displaced the single
        # best keyword hit, so the top answer vanished from a narrow search.
        for limit in (1, 2, 3):
            results, _ = vs.search(self.index, "gapless reissued",
                                   Args(limit=limit))
            self.assertTrue(results)
            self.assertIsNone(results[0]["via"], "limit=%d" % limit)
            self.assertEqual(results[0]["note"].rel,
                             "wiki/1. Projects/Harbour Migration.md")

    def test_hubs_are_not_used_as_expansion_seeds(self):
        # A note that links to everything is not a topical neighbour of
        # anything. Build one and confirm it does not drag the vault in.
        root = tempfile.mkdtemp(prefix="vault-search-hub-")
        try:
            targets = ["Alpha", "Beta", "Gamma"]
            for i in range(60):
                targets.append("Filler %d" % i)
            os.makedirs(os.path.join(root, "wiki"))
            for name in targets:
                with open(os.path.join(root, "wiki", name + ".md"), "w",
                          encoding="utf-8") as fh:
                    fh.write("---\ntitle: %s\n---\n\n# %s\n\nfiller prose.\n"
                             % (name, name))
            with open(os.path.join(root, "wiki", "Hub.md"), "w",
                      encoding="utf-8") as fh:
                fh.write("---\ntitle: Hub\n---\n\n# Hub\n\nsalamander sighting.\n"
                         + "\n".join("[[%s]]" % t for t in targets))
            index = vs.Index(root)
            results, _ = vs.search(index, "salamander", Args())
            rels = [r["note"].rel for r in results]
            self.assertEqual(rels, ["wiki/Hub.md"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_limit_is_never_exceeded(self):
        for limit in (1, 2, 3, 5, 10):
            results, _ = vs.search(self.index, "berth numbering harbour",
                                   Args(limit=limit))
            self.assertLessEqual(len(results), limit)


class TestFilters(FixtureVault):
    def test_tag_filter(self):
        results, _ = vs.search(self.index, "", Args(tag=["client/acme"]))
        self.assertEqual(self.rels(results),
                         ["wiki/1. Projects/Harbour Migration.md"])

    def test_type_filter(self):
        results, _ = vs.search(self.index, "", Args(type="concept"))
        self.assertEqual(self.rels(results), ["wiki/3. Resources/Nightly Dump.md"])

    def test_scope_filter_excludes_raw(self):
        results, _ = vs.search(self.index, "berth numbering",
                               Args(scope="wiki", no_links=True))
        self.assertTrue(all(r.startswith("wiki/") for r in self.rels(results)))

    def test_since_filter_uses_frontmatter_updated(self):
        results, _ = vs.search(self.index, "", Args(since="2026-05-01"))
        self.assertEqual(self.rels(results),
                         ["wiki/1. Projects/Harbour Migration.md"])

    def test_filters_apply_to_link_expansion_too(self):
        results, _ = vs.search(self.index, "gapless reissued",
                               Args(type="project"))
        for r in results:
            self.assertEqual(r["note"].meta.get("type"), "project")


class FakeService(object):
    """A vault-search service on 127.0.0.1:0 that answers with a canned payload."""

    def __init__(self, payload=None, status=200, delay=0.0):
        import http.server
        import threading

        outer = self
        self.payload, self.status, self.delay = payload, status, delay
        self.requests = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                import time as _t
                length = int(self.headers.get("Content-Length", 0))
                outer.requests.append({"path": self.path,
                                       "token": self.headers.get("X-Search-Token"),
                                       "body": json.loads(self.rfile.read(length) or b"{}")})
                if outer.delay:
                    _t.sleep(outer.delay)
                data = json.dumps(outer.payload).encode()
                try:
                    self.send_response(outer.status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass  # the client timed out first, which is the point of that case

            def log_message(self, *a):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def service_payload(*rows):
    return {"engine": "service", "commit": "abc1234def5678", "vector": "ok",
            "unknown_terms": [], "expanded_with": [], "count": len(rows),
            "results": [dict({"rank": i + 1, "score": 1.0 - i * 0.1, "heading": "",
                              "line": 1, "terms_matched": 0, "via_link_from": None,
                              "matched_by": ["meaning"]}, **row)
                        for i, row in enumerate(rows)]}


class TestServiceClient(FixtureVault):
    """bin/vault-search asking a remote search service, and falling back."""

    def config(self, svc, timeout=2.0, token="t0ken"):
        return {"url": svc.url, "token": token, "timeout": timeout}

    def test_service_answer_is_rendered_with_local_notes_and_sections(self):
        svc = FakeService(service_payload(
            {"path": "wiki/3. Resources/Nightly Dump.md", "heading": "Nightly Dump", "line": 9},
            {"path": "wiki/1. Projects/Harbour Migration.md", "heading": "Rollback", "line": 99,
             "matched_by": ["words", "meaning"]}))
        try:
            diag = {}
            results, _ = vs.client_search(self.index, "restore backup", Args(), diag,
                                          self.config(svc), changes=set())
        finally:
            svc.close()
        self.assertEqual(diag["engine"], "service")
        self.assertEqual(diag["service_commit"], "abc1234def56")
        self.assertEqual(self.rels(results), ["wiki/3. Resources/Nightly Dump.md",
                                              "wiki/1. Projects/Harbour Migration.md"])
        # The service's line was stale (99); the heading finds the local section.
        self.assertEqual(results[1]["section"].heading, "Rollback")
        self.assertEqual(svc.requests[0]["token"], "t0ken")
        self.assertEqual(svc.requests[0]["body"]["query"], "restore backup")

    def test_filters_travel_to_the_service(self):
        svc = FakeService(service_payload())
        try:
            vs.client_search(self.index, "x y", Args(type="project", tag=["client/acme"], limit=4),
                             {}, self.config(svc), changes=set())
        finally:
            svc.close()
        body = svc.requests[0]["body"]
        self.assertEqual((body["type"], body["tag"], body["limit"]), ("project", ["client/acme"], 4))

    def test_a_note_deleted_locally_is_dropped(self):
        svc = FakeService(service_payload({"path": "wiki/Gone.md"},
                                          {"path": "wiki/2. Areas/Quiet Area.md"}))
        try:
            results, _ = vs.client_search(self.index, "q", Args(), {}, self.config(svc), changes=set())
        finally:
            svc.close()
        self.assertEqual(self.rels(results), ["wiki/2. Areas/Quiet Area.md"])

    def test_worktree_changes_that_rank_are_listed_after_the_service_hits(self):
        svc = FakeService(service_payload({"path": "wiki/2. Areas/Quiet Area.md"}))
        try:
            results, _ = vs.client_search(
                self.index, "berth numbering", Args(), {}, self.config(svc),
                changes={"wiki/1. Projects/Harbour Migration.md", "wiki/2. Areas/Quiet Area.md"})
        finally:
            svc.close()
        self.assertEqual(self.rels(results), ["wiki/2. Areas/Quiet Area.md",
                                              "wiki/1. Projects/Harbour Migration.md"])
        self.assertTrue(results[1].get("worktree"))
        self.assertFalse(results[0].get("worktree"))

    def test_fallbacks_say_why(self):
        cases = [(FakeService(service_payload(), status=401), {}, "HTTP 401"),
                 (FakeService(service_payload(), status=503), {}, "HTTP 503"),
                 (FakeService({"not": "results"}), {}, "bad answer"),
                 (FakeService(service_payload(), delay=1.5), {"timeout": 0.3}, "timeout")]
        for svc, over, reason in cases:
            try:
                diag = {}
                cfg = dict(self.config(svc), **over)
                results, _ = vs.client_search(self.index, "berth numbering", Args(), diag, cfg)
            finally:
                svc.close()
            self.assertEqual((diag["engine"], diag["fallback"]), ("local", reason))
            # ...and the answer is exactly the local search's.
            self.assertEqual(self.rels(results), self.rels(vs.search(self.index, "berth numbering", Args())[0]))

    def test_unreachable_service(self):
        diag = {}
        cfg = {"url": "http://127.0.0.1:9", "token": "", "timeout": 1.0}
        vs.client_search(self.index, "berth", Args(), diag, cfg)
        # Windows retries a refused connect for about two seconds, so the 1 s timeout fires first.
        self.assertIn(diag["fallback"], ("unreachable", "timeout") if os.name == "nt" else ("unreachable",))

    def test_no_url_means_local_without_a_word(self):
        diag = {}
        old = os.environ.pop("VAULT_SEARCH_URL", None)
        try:
            vs.client_search(self.index, "berth", Args(), diag)
        finally:
            if old is not None:
                os.environ["VAULT_SEARCH_URL"] = old
        self.assertEqual(diag, dict(diag, engine="local"))
        self.assertNotIn("fallback", diag)

    def test_config_reads_a_token_file_only_when_named(self):
        tmp = tempfile.mkdtemp()
        try:
            path = os.path.join(tmp, "token")
            with open(path, "w") as fh:
                fh.write("from-file\n")
            env = {"VAULT_SEARCH_URL": "http://h:1/", "VAULT_SEARCH_TOKEN_FILE": path,
                   "VAULT_SEARCH_TIMEOUT": "nonsense"}
            saved = {k: os.environ.get(k) for k in list(env) + ["VAULT_SEARCH_TOKEN"]}
            os.environ.pop("VAULT_SEARCH_TOKEN", None)
            os.environ.update(env)
            try:
                cfg = vs.service_config()
            finally:
                for k, v in saved.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v
        finally:
            shutil.rmtree(tmp)
        self.assertEqual(cfg, {"url": "http://h:1", "token": "from-file",
                               "timeout": vs.SERVICE_TIMEOUT, "connect_timeout": vs.SERVICE_CONNECT_TIMEOUT})
        saved = {k: os.environ.get(k) for k in ("VAULT_SEARCH_URL", "VAULT_SEARCH_TOKEN",
                                                 "VAULT_SEARCH_TOKEN_FILE")}
        for k in saved:
            os.environ.pop(k, None)
        os.environ["VAULT_SEARCH_URL"] = "http://h:1"
        try:
            cfg = vs.service_config()
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        self.assertEqual(cfg["token"], "")

    def test_a_slow_answer_gets_the_answer_wait_not_the_connect_wait(self):
        # The service loading its model after an idle spell: connected at once,
        # answering after longer than the connect timeout allows.
        svc = FakeService(service_payload({"path": "wiki/2. Areas/Quiet Area.md"}), delay=0.6)
        try:
            diag = {}
            cfg = dict(self.config(svc, timeout=2.0), connect_timeout=0.2)
            results, _ = vs.client_search(self.index, "q", Args(), diag, cfg, changes=set())
        finally:
            svc.close()
        self.assertEqual(diag["engine"], "service")
        self.assertEqual(self.rels(results), ["wiki/2. Areas/Quiet Area.md"])

    def test_the_answer_waits_cover_a_model_load_and_reaching_it_does_not(self):
        # A cold model load on a small server takes a second or two.
        self.assertGreaterEqual(vs.SERVICE_TIMEOUT, 5.0)
        self.assertLessEqual(vs.SERVICE_CONNECT_TIMEOUT, 2.0)

    def test_worktree_changes_reads_git(self):
        tmp = tempfile.mkdtemp()
        try:
            env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e",
                       GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@e")
            run = lambda *a: subprocess.run(["git"] + list(a), cwd=tmp, env=env, check=True,
                                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            run("init", "-q", "-b", "main")
            for name in ("a.md", "b.md"):
                with open(os.path.join(tmp, name), "w") as fh:
                    fh.write(name)
            run("add", "-A")
            run("commit", "-qm", "x")
            run("update-ref", "refs/remotes/origin/main", "HEAD")
            with open(os.path.join(tmp, "b.md"), "a") as fh:
                fh.write("changed")
            with open(os.path.join(tmp, "new.md"), "w") as fh:
                fh.write("new")
            with open(os.path.join(tmp, "x.txt"), "w") as fh:
                fh.write("not a note")
            self.assertEqual(vs.worktree_changes(tmp), {"b.md", "new.md"})
        finally:
            # git object files are read-only, which Windows refuses to delete
            shutil.rmtree(tmp, onerror=lambda fn, p, _e: (os.chmod(p, 0o700), fn(p)))
        self.assertIsNone(vs.worktree_changes(tempfile.gettempdir()))

    def test_cli_through_a_fake_service(self):
        svc = FakeService(service_payload({"path": "wiki/3. Resources/Nightly Dump.md"}))
        env = dict(LOCAL_ENV, VAULT_SEARCH_URL=svc.url, VAULT_SEARCH_TOKEN="x")
        try:
            text = subprocess.run([sys.executable, TOOL, "--root", self.root, "a question"],
                                  stdout=subprocess.PIPE, env=env).stdout.decode()
            data = json.loads(subprocess.run(
                [sys.executable, TOOL, "--root", self.root, "a question", "--json"],
                stdout=subprocess.PIPE, env=env).stdout.decode())
            local = subprocess.run([sys.executable, TOOL, "--root", self.root, "berth", "--local"],
                                   stdout=subprocess.PIPE, env=env).stdout.decode()
        finally:
            svc.close()
        self.assertIn("@   service: words + meaning, vault at abc1234def56", text)
        self.assertIn("≈ matched by meaning", text)
        self.assertEqual((data["engine"], data["results"][0]["matched_by"]), ("service", ["meaning"]))
        self.assertIn("@   local search: service --local", local)
        self.assertEqual(len(svc.requests), 2)

    def test_subcommands_never_call_the_service(self):
        svc = FakeService(service_payload())
        env = dict(LOCAL_ENV, VAULT_SEARCH_URL=svc.url)
        try:
            for argv in (["stats"], ["tags"], ["outline", "Harbour Migration"], ["--type", "project"]):
                subprocess.run([sys.executable, TOOL, "--root", self.root] + argv,
                               stdout=subprocess.PIPE, env=env, check=True)
        finally:
            svc.close()
        self.assertEqual(svc.requests, [])

    def test_worktree_base_ref_is_configurable(self):
        tmp = tempfile.mkdtemp()
        old = os.environ.get("VAULT_SEARCH_BASE")
        try:
            env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e",
                       GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@e")
            run = lambda *a: subprocess.run(["git"] + list(a), cwd=tmp, env=env, check=True,
                                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            run("init", "-q")
            with open(os.path.join(tmp, "a.md"), "w") as fh:
                fh.write("a")
            run("add", "-A")
            run("commit", "-qm", "x")
            run("update-ref", "refs/remotes/upstream/trunk", "HEAD")
            with open(os.path.join(tmp, "a.md"), "a") as fh:
                fh.write("changed")
            os.environ["VAULT_SEARCH_BASE"] = "upstream/trunk"
            self.assertEqual(vs.worktree_changes(tmp), {"a.md"})
        finally:
            if old is None:
                os.environ.pop("VAULT_SEARCH_BASE", None)
            else:
                os.environ["VAULT_SEARCH_BASE"] = old
            shutil.rmtree(tmp, onerror=lambda fn, p, _e: (os.chmod(p, 0o700), fn(p)))


class TestCli(FixtureVault):
    """End-to-end through the real binary against the fixture vault."""

    def run_tool(self, *argv, **kw):
        proc = subprocess.run(
            [sys.executable, TOOL, "--root", self.root] + list(argv),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=kw.get("cwd", self.root),
            env=LOCAL_ENV,
        )
        return proc

    def test_stats_json_is_wellformed(self):
        proc = self.run_tool("stats", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr.decode())
        payload = json.loads(proc.stdout.decode())
        self.assertGreater(payload["notes"], 0)
        self.assertGreater(payload["sections"], payload["notes"])

    def test_json_reports_expansion_terms(self):
        proc = self.run_tool("berth numbering", "--json", "--limit", "3")
        payload = json.loads(proc.stdout.decode())
        self.assertIn("expanded_with", payload)

    def test_search_json_carries_path_and_line_for_every_hit(self):
        proc = self.run_tool("berth", "--json", "--limit", "5")
        self.assertEqual(proc.returncode, 0, proc.stderr.decode())
        payload = json.loads(proc.stdout.decode())
        self.assertTrue(payload["results"])
        for row in payload["results"]:
            self.assertTrue(row["path"].endswith(".md"))
            self.assertGreaterEqual(row["line"], 1)
            self.assertTrue(os.path.isfile(os.path.join(self.root, row["path"])))

    def test_paths_mode_emits_only_paths(self):
        proc = self.run_tool("berth", "--paths", "--limit", "3")
        # splitlines(), not split("\n"): on Windows the tool's text-mode
        # stdout ends lines with \r\n.
        lines = [l for l in proc.stdout.decode().splitlines() if l.strip()]
        self.assertTrue(lines)
        for line in lines:
            self.assertTrue(line.endswith(".md"), line)

    def test_missing_note_exits_3(self):
        proc = self.run_tool("links", "definitely-not-a-note-xyzzy")
        self.assertEqual(proc.returncode, 3)

    def test_bare_invocation_is_a_usage_error(self):
        proc = subprocess.run([sys.executable, TOOL], cwd=self.root, env=LOCAL_ENV,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(proc.returncode, 2)

    def test_flags_may_precede_the_query(self):
        # Regression: a leading flag used to be parsed as the subcommand,
        # which made `vault-search --limit 5 "query"` exit 2.
        proc = self.run_tool("--limit", "3", "--paths", "berth")
        self.assertEqual(proc.returncode, 0, proc.stderr.decode())
        self.assertTrue(proc.stdout.decode().strip())

    def test_explicit_search_finds_a_subcommand_name(self):
        proc = self.run_tool("search", "tags", "--paths", "--limit", "2")
        self.assertEqual(proc.returncode, 0, proc.stderr.decode())

    def test_no_third_party_imports(self):
        """The portability contract, enforced rather than documented."""
        with open(TOOL, encoding="utf-8") as fh:
            source = fh.read()
        allowed = {"argparse", "json", "math", "os", "re", "sys", "time",
                   "collections", "subprocess", "threading", "urllib", "http", "socket"}
        for line in source.split("\n"):
            line = line.strip()
            if line.startswith("import "):
                self.assertIn(line.split()[1].split(".")[0], allowed, line)
            elif line.startswith("from ") and " import " in line:
                self.assertIn(line.split()[1].split(".")[0], allowed, line)


def write_vault(root, notes, crlf=False):
    for rel, body in notes.items():
        path = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        data = body.replace("\n", "\r\n") if crlf else body
        # newline="" so the bytes on disk are exactly what the test meant,
        # whatever platform writes them.
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(data)


GENERIC_NOTES = {
    "wiki/concepts/Tide Tables.md": """---
type: concept
title: Tide Tables
tags: [domain/harbour]
---

# Tide Tables

## Spring tides

Spring tides peak two days after the full moon in this harbour.
""",
    ".raw/tide-article.md": """---
title: Tide Article
---

# Tide Article

Spring tides, spring tides and more spring tides, repeated so that lexical
weight alone would beat the wiki page without scope weighting.
""",
    "Daily Notes/2026-01-05.md": """# 2026-01-05

Checked the spring tides table before launching the dinghy.
""",
    "Private/Diary.md": """# Diary

Spring tides made me late for dinner.
""",
}


class TestOtherVaultLayouts(unittest.TestCase):
    """The tool must not assume one vault's folder names."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="vault-search-layout-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_generic_vault_with_hidden_raw_folder(self):
        write_vault(self.root, GENERIC_NOTES)
        index = vs.Index(self.root)
        scopes = {n.rel: n.scope for n in index.notes}
        self.assertEqual(scopes["wiki/concepts/Tide Tables.md"], "wiki")
        self.assertEqual(scopes[".raw/tide-article.md"], "raw")
        self.assertEqual(scopes["Daily Notes/2026-01-05.md"], "periodic")
        self.assertEqual(scopes["Private/Diary.md"], "other")
        results, _ = vs.search(index, "spring tides", Args(no_links=True))
        self.assertEqual(results[0]["note"].rel, "wiki/concepts/Tide Tables.md")

    def test_visible_raw_folder_and_para_periodic_folder(self):
        write_vault(self.root, {"raw/a.md": "# A\n\ntext\n",
                                "0. PeriodicNotes/2026/d.md": "# D\n\ntext\n",
                                "templates/t.md": "# T\n\ntext\n",
                                "top.md": "# Top\n\ntext\n"})
        scopes = {n.rel: n.scope for n in vs.Index(self.root).notes}
        self.assertEqual(scopes, {"raw/a.md": "raw", "0. PeriodicNotes/2026/d.md": "periodic",
                                  "templates/t.md": "templates", "top.md": "other"})

    def test_config_maps_folders_and_excludes_prefixes(self):
        notes = dict(GENERIC_NOTES)
        notes["Sources/clip.md"] = "# Clip\n\nspring tides clipping\n"
        write_vault(self.root, notes)
        os.makedirs(os.path.join(self.root, ".vault-meta"))
        with open(os.path.join(self.root, ".vault-meta", "vault-search.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"scopes": {"Sources": "raw", "Nonsense": "not-a-scope"},
                       "exclude": ["Private/", "./.raw\\"]}, fh)
        index = vs.Index(self.root)
        rels = {n.rel: n.scope for n in index.notes}
        self.assertEqual(rels["Sources/clip.md"], "raw")
        self.assertNotIn("Private/Diary.md", rels)
        self.assertNotIn(".raw/tide-article.md", rels)
        self.assertEqual(index.excluded, 2)
        proc = subprocess.run([sys.executable, TOOL, "--root", self.root, "spring tides"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=LOCAL_ENV)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode())
        out = proc.stdout.decode("utf-8")
        self.assertIn("2 notes left out by .vault-meta/vault-search.json", out)
        self.assertNotIn("Diary", out)

    def test_broken_config_is_ignored(self):
        write_vault(self.root, GENERIC_NOTES)
        os.makedirs(os.path.join(self.root, ".vault-meta"))
        with open(os.path.join(self.root, ".vault-meta", "vault-search.json"), "w") as fh:
            fh.write("{not json")
        self.assertEqual(len(vs.Index(self.root).notes), len(GENERIC_NOTES))

    def test_crlf_notes_parse_like_lf_notes(self):
        write_vault(self.root, NOTES, crlf=True)
        index = vs.Index(self.root)
        note = index.by_rel["wiki/1. Projects/Harbour Migration.md"]
        self.assertEqual(note.meta.get("type"), "project")
        self.assertEqual(note.aliases, ["Harbour Cutover"])
        self.assertIn("Numbering scheme", [sec.heading for sec in note.sections])
        results, _ = vs.search(index, "gapless reissued", Args(no_links=True))
        self.assertEqual(results[0]["note"].rel, "wiki/1. Projects/Harbour Migration.md")

    def test_root_is_found_from_a_subfolder(self):
        write_vault(self.root, GENERIC_NOTES)
        sub = os.path.join(self.root, "wiki", "concepts")
        self.assertEqual(os.path.realpath(vs.find_vault_root(sub)), os.path.realpath(self.root))
        proc = subprocess.run([sys.executable, TOOL, "spring tides", "--paths"], cwd=sub,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=LOCAL_ENV)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode())
        self.assertIn("wiki/concepts/Tide Tables.md", proc.stdout.decode("utf-8").splitlines())

    def test_obsidian_folder_marks_a_vault_without_wiki(self):
        write_vault(self.root, {"notes/a.md": "# A\n"})
        os.makedirs(os.path.join(self.root, ".obsidian"))
        sub = os.path.join(self.root, "notes")
        self.assertEqual(os.path.realpath(vs.find_vault_root(sub)), os.path.realpath(self.root))

    def test_non_ascii_content_round_trips_through_the_cli(self):
        write_vault(self.root, {"wiki/Café Notes.md": "# Café Notes\n\nCrème brûlée recipe.\n"})
        proc = subprocess.run([sys.executable, TOOL, "--root", self.root, "crème brûlée", "--json"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=LOCAL_ENV)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        payload = json.loads(proc.stdout.decode("utf-8"))
        self.assertEqual(payload["results"][0]["path"], "wiki/Café Notes.md")


class TestDeviceProfile(unittest.TestCase):
    """A device listed in .vault-meta/device-profiles.json leaves notes out."""

    NOTES = {
        "wiki/projects/Dock Repairs.md": "---\ntype: project\ntags:\n  - domain/work\n---\n\n# Dock Repairs\n\nPlank replacement schedule.\n\n## Costs\n\nSee [[Family Budget]] for amounts.\n",
        "wiki/projects/Family Budget.md": "---\ntype: project\ntags:\n  - domain/personal/finance\n---\n\n# Family Budget\n\nPlank money for the holiday.\n",
        "wiki/people/Aunt Marie.md": "---\ntype: entity\n---\n\n# Aunt Marie\n\nPlank collector.\n",
        "wiki/hot.md": "# Hot\n\n## Work Threads\n\nPlank order open.\n\n## Personal Threads\n\nPlank pension question.\n",
        "wiki/log.md": "# Log\n\n## [2026-01-01] note | Family Budget updated\n\nPlank amounts changed in [[Family Budget]].\n\n## [2026-01-02] note | Dock\n\nPlank order placed.\n",
    }
    CONFIG = {
        "machines": {"work-laptop": "work"},
        "profiles": {"work": {"hide_tags": ["domain/personal"],
                              "hide_folders": ["wiki/people/"],
                              "hide_hot_sections": ["Personal Threads"]}},
    }

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="vault-search-profile-")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        write_vault(self.root, self.NOTES)
        self.config(self.CONFIG)

    def config(self, data):
        write_vault(self.root, {".vault-meta/device-profiles.json": json.dumps(data)})

    def tool(self, device, *argv):
        env = dict(LOCAL_ENV, VAULT_DEVICE_NAME=device)
        return subprocess.run([sys.executable, TOOL, "--root", self.root] + list(argv),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)

    def search_json(self, device, query="plank"):
        proc = self.tool(device, query, "--json", "--limit", "20")
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        return json.loads(proc.stdout.decode("utf-8"))

    def test_a_listed_device_does_not_find_hidden_notes(self):
        payload = self.search_json("work-laptop")
        paths = {r["path"] for r in payload["results"]}
        self.assertIn("wiki/projects/Dock Repairs.md", paths)
        self.assertNotIn("wiki/projects/Family Budget.md", paths)
        self.assertNotIn("wiki/people/Aunt Marie.md", paths)
        self.assertEqual(payload["hidden_by_profile"], 2)

    def test_hot_section_and_passages_linking_to_hidden_notes_are_left_out(self):
        payload = self.search_json("work-laptop")
        self.assertGreaterEqual(payload["hidden_passages_by_profile"], 3)
        self.assertNotIn("Costs", json.dumps(payload["results"]))
        text = json.dumps(payload["results"])
        self.assertNotIn("pension", text)
        self.assertNotIn("Amounts changed", text)
        self.assertIn("Work Threads", text)

    def test_an_unlisted_device_finds_everything(self):
        payload = self.search_json("other-machine")
        paths = {r["path"] for r in payload["results"]}
        self.assertIn("wiki/projects/Family Budget.md", paths)
        self.assertIn("wiki/people/Aunt Marie.md", paths)
        self.assertEqual(payload["hidden_by_profile"], 0)

    def test_hostname_match_ignores_case(self):
        self.assertEqual(self.search_json("Work-Laptop")["hidden_by_profile"], 2)

    def test_text_output_says_how_many_were_left_out(self):
        proc = self.tool("work-laptop", "plank")
        out = proc.stdout.decode("utf-8")
        self.assertIn("2 notes", out)
        self.assertIn("device profile work on work-laptop", out)

    def test_subcommands_cannot_reach_hidden_notes(self):
        self.assertEqual(self.tool("work-laptop", "outline", "Family Budget").returncode, 3)
        self.assertEqual(self.tool("other-machine", "outline", "Family Budget").returncode, 0)
        tags = self.tool("work-laptop", "tags").stdout.decode("utf-8")
        self.assertNotIn("domain/personal", tags)

    def test_tag_prefix_hides_the_tag_and_everything_below_it(self):
        self.config({"machines": {"work-laptop": "work"},
                     "profiles": {"work": {"hide_tags": ["domain/personal/finance"]}}})
        self.assertEqual(self.search_json("work-laptop")["hidden_by_profile"], 1)
        self.config({"machines": {"work-laptop": "work"},
                     "profiles": {"work": {"hide_tags": ["domain/pers"]}}})
        self.assertEqual(self.search_json("work-laptop")["hidden_by_profile"], 0)

    def test_a_broken_profile_file_refuses_to_search(self):
        write_vault(self.root, {".vault-meta/device-profiles.json": "{not json"})
        proc = self.tool("work-laptop", "plank")
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, b"")
        self.config({"machines": {"work-laptop": "gone"}, "profiles": {}})
        self.assertEqual(self.tool("work-laptop", "plank").returncode, 2)

    def test_hide_paths_is_a_prefix_from_the_vault_root(self):
        # Case sensitivity is checked on strings in tests/test_device_profile.py,
        # since macOS and Windows file systems fold case.
        write_vault(self.root, {
            "Journal/2026/Day.md": "Plank diary.\n",
            "wiki/Journal/Note.md": "Plank nested.\n",
        })
        self.config({"machines": {"work-laptop": "work"},
                     "profiles": {"work": {"hide_paths": ["Journal/"]}}})
        payload = self.search_json("work-laptop")
        paths = {r["path"] for r in payload["results"]}
        self.assertNotIn("Journal/2026/Day.md", paths)
        self.assertIn("wiki/Journal/Note.md", paths)
        self.assertEqual(payload["hidden_by_profile"], 1)

    def test_hidden_label_names_the_notes_left_out(self):
        write_vault(self.root, {"Journal/Day.md": "Plank diary.\n",
                                "wiki/Note.md": "Plank note.\n"})
        profile = {"hide_paths": ["Journal/"]}
        self.config({"machines": {"work-laptop": "work"}, "profiles": {"work": profile}})
        out = self.tool("work-laptop", "plank").stdout.decode("utf-8")
        self.assertIn("1 notes and 0 passages", out)
        profile["hidden_label"] = "Private notes"
        self.config({"machines": {"work-laptop": "work"}, "profiles": {"work": profile}})
        out = self.tool("work-laptop", "plank").stdout.decode("utf-8")
        self.assertIn("1 private notes and 0 passages", out)

    def test_hide_paths_is_case_sensitive_in_the_tool(self):
        p = vs.DeviceProfile("m", "work", {"hide_paths": ["Journal/"],
                                           "hide_folders": ["Wiki/People/"]})

        class N(object):
            def __init__(self, rel):
                self.rel, self.tags, self.meta = rel, [], {}
        self.assertTrue(p.hides(N("Journal/a.md")))
        self.assertTrue(p.hides(N("Journal\\a.md")))
        self.assertFalse(p.hides(N("journal/a.md")))
        self.assertFalse(p.hides(N("/Journal/a.md")))
        self.assertTrue(p.hides(N("wiki/people/x.md")))

    def test_hide_paths_and_hide_folders_both_apply(self):
        write_vault(self.root, {"Journal/Day.md": "Plank diary.\n"})
        self.config({"machines": {"work-laptop": "work"},
                     "profiles": {"work": {"hide_paths": ["Journal/"],
                                           "hide_folders": ["WIKI/People/"]}}})
        paths = {r["path"] for r in self.search_json("work-laptop")["results"]}
        self.assertNotIn("Journal/Day.md", paths)
        self.assertNotIn("wiki/people/Aunt Marie.md", paths)
        self.assertIn("wiki/projects/Family Budget.md", paths)

    def test_a_note_follows_its_hidden_project_one_step(self):
        write_vault(self.root, {
            "wiki/tasks/Pay the plank bill.md":
                "---\ntype: task\nproject: \"[[Family Budget]]\"\n---\n\nPlank invoice.\n",
            "wiki/tasks/Order planks.md":
                "---\ntype: task\nproject: \"[[Dock Repairs]]\"\n---\n\nPlank order.\n",
            "wiki/tasks/Follow up.md":
                "---\ntype: task\nproject: \"[[Pay the plank bill]]\"\n---\n\nPlank follow up.\n",
            "wiki/projects/Weekend.md":
                "---\nproject:\n  - \"[[Family Budget|budget]]\"\n---\n\nPlank weekend.\n",
        })
        payload = self.search_json("work-laptop")
        paths = {r["path"] for r in payload["results"]}
        self.assertNotIn("wiki/tasks/Pay the plank bill.md", paths)
        self.assertNotIn("wiki/projects/Weekend.md", paths)
        self.assertIn("wiki/tasks/Order planks.md", paths)
        # Inheritance is one step: a task whose project is a hidden task stays.
        self.assertIn("wiki/tasks/Follow up.md", paths)
        self.assertEqual(payload["hidden_by_profile"], 4)

    def test_passages_linking_to_an_inherited_note_are_left_out(self):
        write_vault(self.root, {
            "wiki/tasks/Pay the plank bill.md":
                "---\ntype: task\nproject: \"[[Family Budget]]\"\n---\n\nPlank invoice.\n",
            "wiki/projects/Dock Repairs.md":
                "# Dock Repairs\n\nPlank replacement schedule.\n\n"
                "## Errands\n\nPlank errand: [[Pay the plank bill]].\n",
        })
        text = json.dumps(self.search_json("work-laptop")["results"])
        self.assertNotIn("Errands", text)
        self.assertIn("Dock Repairs", text)

    def test_no_profile_file_changes_nothing(self):
        os.remove(os.path.join(self.root, ".vault-meta", "device-profiles.json"))
        payload = self.search_json("work-laptop")
        self.assertEqual(payload["hidden_by_profile"], 0)
        self.assertNotIn("device profile", self.tool("work-laptop", "plank").stdout.decode())


if __name__ == "__main__":
    unittest.main(verbosity=2)

#!/usr/bin/env python3
"""Checks on `scripts/vault-doctor.py`, run against a synthetic vault.

Each test builds a clean PARA vault in a temp folder, breaks one thing and
expects exactly that finding. Python 3.8 or later, standard library only.

  python3 tests/test_vault_doctor.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), "scripts", "vault-doctor.py")


def note(typ="concept", status="active", tags=("domain/test",), extra="", body="Body text.\n"):
    return ("---\ntype: {}\ntitle: T\ncreated: 2026-01-01\nupdated: 2026-01-01\n"
            "tags: [{}]\nstatus: {}\n{}---\n\n{}").format(typ, ", ".join(tags), status, extra, body)


HTML_OK = ('<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
           '<meta name="viewport" content="width=device-width"></head><body></body></html>')

CLEAN = {
    "wiki/index.md": note("meta", "active", ("domain/meta",), body="[[Alpha]] [[Beta]] [[Gamma]]\n"),
    "wiki/log.md": note("meta", "active", ("domain/meta",), body="## entry\n[[Gone Long Ago]]\n"),
    "wiki/hot.md": note("meta", "active", ("domain/meta",), body="Recent context.\n"),
    "wiki/3. Resources/concepts/Alpha.md": note("concept", body="See [[Beta]] and [[Beta#Heading|b]].\n"),
    "wiki/3. Resources/concepts/Beta.md": note("concept", body="Back to [[Alpha]]. [doc](../sources/gamma-src.md)\n"),
    "wiki/3. Resources/sources/gamma-src.md": note("source", body="Source for [[Alpha]].\n"),
    "wiki/1. Projects/Gamma.md": note("project", "planning"),
    "wiki/4. Archives/Old.md": note("project", "archived", body="[[Alpha]]\n"),
    "_attachments/page.html": HTML_OK,
}
CLEAN["wiki/index.md"] = CLEAN["wiki/index.md"].replace("[[Gamma]]", "[[Gamma]] [[Old]]")


class Vault:
    def __init__(self, files=None):
        self.root = tempfile.mkdtemp(prefix="doctor-")
        for p, c in (files if files is not None else CLEAN).items():
            self.write(p, c)

    def write(self, rel, content):
        full = os.path.join(self.root, *rel.split("/"))
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)

    def remove(self, rel):
        os.remove(os.path.join(self.root, *rel.split("/")))

    def run(self, *args):
        p = subprocess.run([sys.executable, SCRIPT, "--vault", self.root, "--json"] + list(args),
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", errors="replace")
        data = json.loads(p.stdout) if p.stdout.strip() else {}
        return p.returncode, data

    def findings(self, *args):
        code, data = self.run(*args)
        return code, [(f["check"], f["path"]) for f in data.get("findings", [])], data

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)


class DoctorCase(unittest.TestCase):
    def setUp(self):
        self.v = Vault()
        self.addCleanup(self.v.close)

    def checks(self, *args):
        return [c for c, _ in self.v.findings(*args)[1]]

    def assertFinding(self, check, path=None):
        code, found, _ = self.v.findings()
        self.assertEqual(code, 1, found)
        self.assertIn(check, [c for c, _ in found], found)
        if path:
            self.assertIn((check, path), found)
        return found


class TestClean(DoctorCase):
    def test_clean_vault_passes(self):
        code, found, data = self.v.findings()
        self.assertEqual((code, found), (0, []))
        self.assertEqual(data["mode"], "para")
        self.assertGreaterEqual(data["notes"], 8)

    def test_text_output_and_exit_code(self):
        self.v.write("wiki/3. Resources/concepts/Alpha.md", note(status="bogus"))
        p = subprocess.run([sys.executable, SCRIPT, "--vault", self.v.root],
                           stdout=subprocess.PIPE, encoding="utf-8", errors="replace")
        self.assertEqual(p.returncode, 1)
        self.assertIn("[status]", p.stdout)
        self.assertIn("Alpha.md", p.stdout)

    def test_list_checks_and_unknown_check(self):
        p = subprocess.run([sys.executable, SCRIPT, "--list-checks"], stdout=subprocess.PIPE,
                           encoding="utf-8", errors="replace")
        self.assertEqual(p.returncode, 0)
        self.assertIn("orphan", p.stdout)
        p = subprocess.run([sys.executable, SCRIPT, "--vault", self.v.root, "--check", "nope"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", errors="replace")
        self.assertEqual(p.returncode, 2)

    def test_crlf_notes_parse(self):
        crlf = note().replace("\n", "\r\n")
        full = os.path.join(self.v.root, "wiki", "3. Resources", "concepts", "Alpha.md")
        with open(full, "w", encoding="utf-8", newline="") as f:
            f.write(crlf.replace("Body text.", "See [[Beta]]."))
        self.assertEqual(self.v.run()[0], 0)


class TestFrontmatter(DoctorCase):
    def test_missing_field(self):
        self.v.write("wiki/3. Resources/concepts/Alpha.md",
                     "---\ntype: concept\ntags: [domain/x]\n---\n[[Beta]]\n")
        self.assertFinding("frontmatter", "wiki/3. Resources/concepts/Alpha.md")

    def test_no_frontmatter(self):
        self.v.write("wiki/3. Resources/concepts/Alpha.md", "[[Beta]]\n")
        self.assertFinding("frontmatter", "wiki/3. Resources/concepts/Alpha.md")

    def test_unclosed_frontmatter(self):
        self.v.write("wiki/3. Resources/concepts/Alpha.md", "---\ntype: concept\nstatus: active\n[[Beta]]\n")
        self.assertFinding("frontmatter", "wiki/3. Resources/concepts/Alpha.md")

    def test_required_fields_are_configurable(self):
        self.v.write("wiki/3. Resources/concepts/Alpha.md", "---\ntype: concept\nstatus: active\ntags: [a/b]\n---\n[[Beta]]\n")
        self.v.write(".vault-meta/doctor.json", json.dumps({"required_frontmatter": ["type"]}))
        self.assertEqual(self.v.run()[0], 0)


class TestStatus(DoctorCase):
    def test_non_canonical_status(self):
        self.v.write("wiki/3. Resources/concepts/Alpha.md", note(status="wip", body="[[Beta]]\n"))
        self.assertFinding("status", "wiki/3. Resources/concepts/Alpha.md")

    def test_statuses_are_configurable(self):
        self.v.write("wiki/3. Resources/concepts/Alpha.md", note(status="wip", body="[[Beta]]\n"))
        self.v.write(".vault-meta/doctor.json", json.dumps({"statuses": ["wip", "active", "planning", "archived"]}))
        self.assertEqual(self.v.run()[0], 0)


class TestTags(DoctorCase):
    def test_flat_tag(self):
        self.v.write("wiki/3. Resources/concepts/Alpha.md", note(tags=("flat",), body="[[Beta]]\n"))
        self.assertFinding("tags")

    def test_tag_echoes_type(self):
        self.v.write("wiki/3. Resources/concepts/Alpha.md", note(tags=("concept", "domain/x"), body="[[Beta]]\n"))
        self.assertFinding("tags")

    def test_flat_tag_allowed_by_config(self):
        self.v.write("wiki/3. Resources/concepts/Alpha.md", note(tags=("netherlands",), body="[[Beta]]\n"))
        self.v.write(".vault-meta/doctor.json", json.dumps({"flat_tags_allowed": ["netherlands"]}))
        self.assertEqual(self.v.run()[0], 0)

    def test_namespace_list(self):
        self.v.write(".vault-meta/doctor.json", json.dumps({"tag_namespaces": ["client"]}))
        self.assertFinding("tags")

    def test_block_list_tags_are_read(self):
        self.v.write("wiki/3. Resources/concepts/Alpha.md",
                     "---\ntype: concept\nstatus: active\ncreated: 1\nupdated: 1\ntags:\n  - flat\n---\n[[Beta]]\n")
        self.assertFinding("tags", "wiki/3. Resources/concepts/Alpha.md")


class TestTypeFolder(DoctorCase):
    def test_concept_in_synthesis_folder(self):
        self.v.write("wiki/3. Resources/synthesis/Delta.md", note("concept", body="[[Alpha]]\n"))
        self.v.write("wiki/index.md", CLEAN["wiki/index.md"].replace("[[Old]]", "[[Old]] [[Delta]]"))
        self.assertFinding("type-folder", "wiki/3. Resources/synthesis/Delta.md")

    def test_project_outside_projects(self):
        self.v.write("wiki/3. Resources/concepts/Alpha.md", note("project", "planning", body="[[Beta]]\n"))
        self.assertFinding("type-folder", "wiki/3. Resources/concepts/Alpha.md")

    def test_unknown_type(self):
        self.v.write("wiki/3. Resources/concepts/Alpha.md", note("zork", body="[[Beta]]\n"))
        self.assertFinding("type-folder", "wiki/3. Resources/concepts/Alpha.md")

    def test_archive_keeps_the_original_type(self):
        self.assertNotIn("type-folder", self.checks())  # Old.md is a project in 4. Archives

    def test_routing_subfolder_is_fine(self):
        self.v.write("wiki/3. Resources/people/Pat.md", note("entity", tags=("person",), body="[[Alpha]]\n"))
        self.v.write("wiki/index.md", CLEAN["wiki/index.md"].replace("[[Old]]", "[[Old]] [[Pat]]"))
        self.assertNotIn("type-folder", self.checks())

    def test_follows_mode_json(self):
        self.v.write(".vault-meta/mode.json", json.dumps({"config": {"para": {"routes": {
            "concept": {"folder": "{projects}"}}}}}))
        # Alpha and Beta are concepts under Resources/concepts; the mode now says Projects.
        self.assertIn("type-folder", self.checks())

    def test_generic_mode(self):
        v = Vault({
            "wiki/index.md": note("meta", body="[[Alpha]]\n"),
            "wiki/concepts/Alpha.md": note("concept", body="[[Alpha]]\n"),
            "wiki/entities/Bad.md": note("concept", body="[[Alpha]]\n"),
        })
        self.addCleanup(v.close)
        v.write(".vault-meta/mode.json", json.dumps({"mode": "generic"}))
        code, found, data = v.findings()
        self.assertEqual(data["mode"], "generic")
        self.assertIn(("type-folder", "wiki/entities/Bad.md"), found)
        self.assertNotIn(("type-folder", "wiki/concepts/Alpha.md"), found)


class TestNames(DoctorCase):
    @unittest.skipIf(os.name == "nt", "colons cannot be created on Windows")
    def test_colon_in_filename(self):
        self.v.write("wiki/3. Resources/concepts/Bad: Name.md", note(body="[[Alpha]]\n"))
        self.assertFinding("filename")

    def test_duplicate_basename(self):
        self.v.write("wiki/3. Resources/entities/Alpha.md", note("entity", body="[[Beta]]\n"))
        found = self.assertFinding("unique-name")
        self.assertEqual(sum(1 for c, _ in found if c == "unique-name"), 2)


class TestLinks(DoctorCase):
    def test_dead_wikilink(self):
        self.v.write("wiki/3. Resources/concepts/Alpha.md", note(body="[[Nowhere]] [[Beta]]\n"))
        self.assertFinding("dead-link", "wiki/3. Resources/concepts/Alpha.md")

    def test_link_in_code_is_an_example(self):
        self.v.write("wiki/3. Resources/concepts/Alpha.md",
                     note(body="`[[Nowhere]]`\n```\n[[Nowhere]]\n```\n[[Beta]]\n"))
        self.assertEqual(self.v.run()[0], 0)

    def test_embed_of_an_attachment(self):
        self.v.write("_attachments/pic.png", "x")
        self.v.write("wiki/3. Resources/concepts/Alpha.md", note(body="![[pic.png]] ![[missing.png]] [[Beta]]\n"))
        found = self.v.findings()[1]
        self.assertEqual([c for c, _ in found], ["dead-link"])

    def test_path_style_wikilink(self):
        self.v.write("wiki/3. Resources/concepts/Alpha.md", note(body="[[concepts/Beta]] [[concepts/Nope]]\n"))
        found = self.v.findings()[1]
        self.assertEqual([c for c, _ in found], ["dead-link"])

    def test_dotted_note_name_is_not_an_extension(self):
        self.v.write("wiki/3. Resources/concepts/Move to example.com 2026.md", note(body="[[Alpha]]\n"))
        self.v.write("wiki/3. Resources/concepts/Alpha.md",
                     note(body="[[Move to example.com 2026]] [[Beta]]\n"))
        self.assertEqual([c for c, _ in self.v.findings()[1] if c == "dead-link"], [])

    def test_dotted_name_that_is_no_note_is_still_dead(self):
        self.v.write("wiki/3. Resources/concepts/Alpha.md", note(body="[[nothing.here 2026]] [[Beta]]\n"))
        self.assertIn("dead-link", [c for c, _ in self.v.findings()[1]])

    def test_escaped_pipe_in_a_table_link(self):
        self.v.write("wiki/3. Resources/concepts/Alpha.md", note(body="| [[Beta\\|b]] |\n"))
        self.assertEqual([c for c, _ in self.v.findings()[1] if c == "dead-link"], [])
        self.v.write("wiki/3. Resources/concepts/Alpha.md", note(body="| [[Nope\\|n]] [[Beta]] |\n"))
        self.assertIn("dead-link", [c for c, _ in self.v.findings()[1]])

    def test_markdown_link_resolves_relative_to_the_note(self):
        self.v.write("wiki/3. Resources/concepts/Beta.md", note(body="[x](../sources/missing.md) [y](https://example.com) [z](#h) [[Alpha]]\n"))
        self.assertFinding("md-link", "wiki/3. Resources/concepts/Beta.md")

    def test_encoded_markdown_link(self):
        self.v.write("wiki/3. Resources/sources/a b.md", note("source", body="[[Alpha]]\n"))
        self.v.write("wiki/3. Resources/concepts/Beta.md", note(body="[x](../sources/a%20b.md) [[Alpha]] [g](../sources/gamma-src.md)\n"))
        self.assertEqual(self.v.run()[0], 0)

    def test_log_and_folds_are_historical(self):
        self.v.write("wiki/folds/fold-1.md", note("fold", body="[[Deleted Page]]\n"))
        self.assertEqual(self.v.run()[0], 0)  # log.md already links a missing page

    def test_allowlist(self):
        self.v.write("wiki/3. Resources/concepts/Alpha.md", note(body="[[Nowhere]] [[Beta]]\n"))
        self.v.write(".vault-meta/doctor-allow.txt", "# old\ndead-link wiki/3. Resources/concepts/Alpha.md\n")
        self.assertEqual(self.v.run()[0], 0)

    def test_stale_allowlist_entry_is_a_finding(self):
        self.v.write(".vault-meta/doctor-allow.txt", "dead-link wiki/Never There.md\n")
        self.assertFinding("stale-allow")

    def test_wildcard_allow_check(self):
        self.v.write("wiki/3. Resources/concepts/Alpha.md", note(status="bogus", body="[[Nowhere]] [[Beta]]\n"))
        self.v.write(".vault-meta/doctor-allow.txt", "* wiki/3. Resources/concepts/*\n")
        self.assertEqual(self.v.run()[0], 0)


class TestAliases(DoctorCase):
    def test_alias_names_another_note(self):
        self.v.write("wiki/3. Resources/concepts/Alpha.md", note(extra="aliases: [Beta]\n", body="[[Beta]]\n"))
        self.assertFinding("alias", "wiki/3. Resources/concepts/Alpha.md")

    def test_alias_shared_by_two_notes(self):
        self.v.write("wiki/3. Resources/concepts/Alpha.md", note(extra="aliases:\n  - Shared\n", body="[[Beta]]\n"))
        self.v.write("wiki/3. Resources/concepts/Beta.md", note(extra="aliases: [shared]\n", body="[[Alpha]]\n"))
        found = self.assertFinding("alias")
        self.assertEqual(sum(1 for c, _ in found if c == "alias"), 2)

    def test_unique_alias_is_fine(self):
        self.v.write("wiki/3. Resources/concepts/Alpha.md", note(extra="aliases: [Alef]\n", body="[[Beta]]\n"))
        self.assertEqual(self.v.run()[0], 0)


class TestOrphans(DoctorCase):
    def test_orphan(self):
        self.v.write("wiki/3. Resources/concepts/Lonely.md", note(body="Nobody links here.\n"))
        self.assertFinding("orphan", "wiki/3. Resources/concepts/Lonely.md")

    def test_orphan_exempt_glob(self):
        self.v.write("wiki/3. Resources/concepts/Lonely.md", note(body="Nobody links here.\n"))
        self.v.write(".vault-meta/doctor.json", json.dumps({"orphan_exempt": ["wiki/3. Resources/concepts/Lonely.md"]}))
        self.assertEqual(self.v.run()[0], 0)

    def test_markdown_link_counts_as_inbound(self):
        self.v.write("wiki/3. Resources/concepts/Lonely.md", note(body="x\n"))
        self.v.write("wiki/3. Resources/concepts/Alpha.md", note(body="[[Beta]] [l](Lonely.md)\n"))
        self.assertEqual(self.v.run()[0], 0)

    def test_a_self_link_is_not_inbound(self):
        self.v.write("wiki/3. Resources/concepts/Lonely.md", note(body="[[Lonely]]\n"))
        self.assertFinding("orphan", "wiki/3. Resources/concepts/Lonely.md")


class TestHotAndHtml(DoctorCase):
    def test_hot_cache_over_budget(self):
        self.v.write("wiki/hot.md", note("meta", body="word " * 600))
        self.assertFinding("hot-budget", "wiki/hot.md")

    def test_hot_budget_is_configurable(self):
        self.v.write("wiki/hot.md", note("meta", body="word " * 600))
        self.v.write(".vault-meta/doctor.json", json.dumps({"hot_budget_words": 900}))
        self.assertEqual(self.v.run()[0], 0)

    def test_html_fragment(self):
        self.v.write("_attachments/frag.html", "<div>just a body</div>")
        self.assertFinding("html", "_attachments/frag.html")

    def test_html_missing_charset(self):
        self.v.write("_attachments/nocharset.html", HTML_OK.replace('<meta charset="utf-8">', ""))
        found = self.assertFinding("html")
        self.assertIn("charset", json.dumps(self.v.run()[1]))


class TestSelection(DoctorCase):
    def test_check_and_skip(self):
        self.v.write("wiki/3. Resources/concepts/Alpha.md", note(status="bogus", body="[[Nowhere]] [[Beta]]\n"))
        self.assertEqual(set(self.checks("--check", "status")), {"status"})
        self.assertNotIn("status", self.checks("--skip", "status"))


if __name__ == "__main__":
    unittest.main(verbosity=1)

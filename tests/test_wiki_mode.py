#!/usr/bin/env python3
"""test_wiki_mode.py: hermetic tests for scripts/wiki-mode.py.

Every test builds its own throwaway vault, so the result never depends on the
checkout it runs in. Standard library only; Python 3.8+.

Usage:
  python3 tests/test_wiki_mode.py
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HELPER = ROOT / "scripts" / "wiki-mode.py"

spec = importlib.util.spec_from_file_location("wiki_mode", HELPER)
wm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wm)

PASSED = [0]


class Fail(SystemExit):
    pass


def assert_eq(label, expected, actual):
    if expected != actual:
        raise Fail("FAIL {}: expected {!r}, got {!r}".format(label, expected, actual))
    PASSED[0] += 1
    print("OK   " + label)


def assert_true(label, cond, hint=""):
    if not cond:
        raise Fail("FAIL {}{}".format(label, (": " + hint) if hint else ""))
    PASSED[0] += 1
    print("OK   " + label)


def vault(mode_json=None, dirs=()):
    """A temporary vault; returns the TemporaryDirectory (use .name)."""
    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name)
    for d in dirs:
        (root / d).mkdir(parents=True, exist_ok=True)
    if mode_json is not None:
        (root / ".vault-meta").mkdir()
        (root / ".vault-meta" / "mode.json").write_text(
            mode_json if isinstance(mode_json, str) else json.dumps(mode_json),
            encoding="utf-8")
    return tmp


def cli(root, *args):
    return subprocess.run([sys.executable, str(HELPER), "--vault", root] + list(args),
                          capture_output=True, text=True, timeout=10)


# ── defaults ────────────────────────────────────────────────────────────────

def test_default_mode_is_para():
    with vault() as t:
        assert_eq("no mode.json -> para", "para", wm.load_config(Path(t))["mode"])
    with vault(dirs=["wiki/3. Resources", "wiki/concepts"]) as t:
        assert_eq("PARA folders present -> para", "para", wm.load_config(Path(t))["mode"])


def test_legacy_generic_vault_detected():
    with vault(dirs=["wiki/concepts", "wiki/entities"]) as t:
        assert_eq("old generic layout, no mode.json -> generic",
                  "generic", wm.load_config(Path(t))["mode"])


def test_corrupted_config_falls_back():
    with vault("{ not json") as t:
        cfg = wm.load_config(Path(t))
        assert_eq("corrupted mode.json -> para", "para", cfg["mode"])
    with vault({"mode": "bogus"}) as t:
        assert_eq("unknown mode in file -> para", "para", wm.load_config(Path(t))["mode"])


def test_all_modes_present_in_effective_config():
    with vault() as t:
        cfg = wm.load_config(Path(t))
        assert_eq("four modes", {"para", "generic", "lyt", "zettelkasten"}, set(cfg["config"]))


# ── PARA default routing ────────────────────────────────────────────────────

PARA_EXPECT = [
    ("project", "Kitchen Rebuild", [], "wiki/1. Projects/Kitchen Rebuild.md"),
    ("area", "Health", [], "wiki/2. Areas/Health.md"),
    ("decision", "Use Postgres", [], "wiki/2. Areas/Use Postgres.md"),
    ("goal", "Run a Marathon", [], "wiki/2. Areas/Run a Marathon.md"),
    ("domain", "Finance", [], "wiki/2. Areas/Finance.md"),
    ("concept", "Compounding Notes", [], "wiki/3. Resources/concepts/Compounding Notes.md"),
    ("source", "An Essay on Notes", [], "wiki/3. Resources/sources/An-Essay-on-Notes.md"),
    ("session", "v1.8 launch prep", [], "wiki/3. Resources/sources/v1-8-launch-prep.md"),
    ("research", "Vector Clocks", [], "wiki/3. Resources/synthesis/Research - Vector Clocks.md"),
    ("research", "Research - Vector Clocks", [],
     "wiki/3. Resources/synthesis/Research - Vector Clocks.md"),
    ("synthesis", "Why Notes Compound", [], "wiki/3. Resources/synthesis/Why Notes Compound.md"),
    ("question", "Vector Clocks", [], "wiki/3. Resources/questions/Research - Vector Clocks.md"),
    ("comparison", "A vs B", [], "wiki/3. Resources/synthesis/A vs B.md"),
    ("resource", "Sourdough Starter", [], "wiki/3. Resources/Sourdough Starter.md"),
    ("entity", "Ada Example", ["person"], "wiki/3. Resources/people/Ada Example.md"),
    ("entity", "Ada Example", ["people/family"], "wiki/3. Resources/people/Ada Example.md"),
    ("entity", "Notekeeper", ["tool", "domain/pkm"], "wiki/3. Resources/software/Notekeeper.md"),
    ("entity", "Mystery Thing", ["domain/misc"], "wiki/3. Resources/incoming/Mystery Thing.md"),
    ("archive", "Old Plan", [], "wiki/4. Archives/Old Plan.md"),
    ("task", "Review the draft", [], "wiki/tasks/Review the draft.md"),
]


def test_para_default_routes():
    with vault() as t:
        p = wm.load_config(Path(t))["config"]["para"]
        for key, name, tags, want in PARA_EXPECT:
            assert_eq("para {} {!r} {}".format(key, name, tags), want,
                      wm.route(p, key, name, tags))


def test_para_unknown_key_refused():
    with vault() as t:
        p = wm.load_config(Path(t))["config"]["para"]
        try:
            wm.route(p, "recipe", "Bread")
            raise Fail("FAIL expected UnknownKey for recipe")
        except wm.UnknownKey:
            assert_true("para unknown key raises UnknownKey", True)
        r = cli(t, "route", "recipe", "Bread")
        assert_eq("cli unknown key exit 2", 2, r.returncode)
        assert_true("cli unknown key: nothing on stdout", r.stdout == "", hint=r.stdout)
        assert_true("cli unknown key names the known keys", "Known keys" in r.stderr)


def test_research_colon_stripped():
    with vault() as t:
        p = wm.load_config(Path(t))["config"]["para"]
        assert_eq("research prefix uses a hyphen",
                  "wiki/3. Resources/synthesis/Research - Topic X.md",
                  wm.route(p, "research", "Topic X"))
        assert_eq("colon in a name removed",
                  "wiki/3. Resources/concepts/Part one two.md",
                  wm.route(p, "concept", "Part one: two"))


# ── config-driven routing ───────────────────────────────────────────────────

CUSTOM = {
    "mode": "para",
    "raw_folder": "sources-in",
    "config": {"para": {
        "folders": {"projects": "notes/Projects", "resources": "notes/Library/"},
        "routes": {
            "project": {"subfolders": [
                {"folder": "work", "tags": ["domain/work"]},
                {"folder": "home", "tags": ["domain/home", "domain/family"]},
            ]},
            "concept": {"subfolders": [
                {"folder": "failure-patterns", "tags": ["pattern/failure"]},
                {"folder": "cooking", "tags": ["domain/food"]},
            ]},
            "recipe": {"folder": "{resources}/recipes"},
            "goal": None,
            "source": {"name": "title"},
        },
    }},
}


def test_config_folders_override():
    with vault(CUSTOM) as t:
        p = wm.load_config(Path(t))["config"]["para"]
        assert_eq("projects folder from config",
                  "notes/Projects/Plan.md", wm.route(p, "project", "Plan"))
        assert_eq("trailing slash in folder tolerated",
                  "notes/Library/concepts/Idea.md", wm.route(p, "concept", "Idea"))
        assert_eq("unchanged folder keeps default",
                  "wiki/2. Areas/Health.md", wm.route(p, "area", "Health"))


def test_config_subfolder_rules():
    with vault(CUSTOM) as t:
        p = wm.load_config(Path(t))["config"]["para"]
        assert_eq("project first rule", "notes/Projects/work/Plan.md",
                  wm.route(p, "project", "Plan", ["domain/work"]))
        assert_eq("project namespace child matches", "notes/Projects/home/Plan.md",
                  wm.route(p, "project", "Plan", ["domain/home/garden"]))
        assert_eq("project second tag of a rule", "notes/Projects/home/Plan.md",
                  wm.route(p, "project", "Plan", ["domain/family"]))
        assert_eq("first matching rule wins over tag order", "notes/Projects/work/Plan.md",
                  wm.route(p, "project", "Plan", ["domain/home", "domain/work"]))
        assert_eq("prefix is not a namespace match", "notes/Projects/Plan.md",
                  wm.route(p, "project", "Plan", ["domain/workshop"]))
        assert_eq("unmatched project lands at root", "notes/Projects/Plan.md",
                  wm.route(p, "project", "Plan", ["domain/other"]))
        assert_eq("tags are case-insensitive and # tolerant",
                  "notes/Library/concepts/failure-patterns/Silent Retry.md",
                  wm.route(p, "concept", "Silent Retry", ["#Pattern/Failure"]))
        assert_eq("concept domain rule", "notes/Library/concepts/cooking/Maillard.md",
                  wm.route(p, "concept", "Maillard", ["domain/food"]))


def test_config_added_and_removed_keys():
    with vault(CUSTOM) as t:
        p = wm.load_config(Path(t))["config"]["para"]
        assert_eq("added key routes", "notes/Library/recipes/Bread.md",
                  wm.route(p, "recipe", "Bread"))
        try:
            wm.route(p, "goal", "X")
            raise Fail("FAIL goal should be removed")
        except wm.UnknownKey:
            assert_true("null removes a key", True)
        r = cli(t, "route", "goal", "X")
        assert_eq("cli removed key exit 2", 2, r.returncode)


def test_config_partial_route_update():
    with vault(CUSTOM) as t:
        p = wm.load_config(Path(t))["config"]["para"]
        assert_eq("route field override keeps folder",
                  "notes/Library/sources/An Essay.md", wm.route(p, "source", "An Essay"))


def test_fallback_and_hint():
    with vault() as t:
        r = cli(t, "route", "entity", "Mystery", "--tags", "domain/misc")
        assert_eq("cli entity fallback rc 0", 0, r.returncode)
        assert_eq("cli entity fallback path", "wiki/3. Resources/incoming/Mystery.md",
                  r.stdout.strip())
        assert_true("cli fallback warns on stderr", "no subfolder rule" in r.stderr)
        r = cli(t, "route", "concept", "Plain")
        assert_eq("no rules -> no warning", "", r.stderr)


def test_legacy_v1_mode_json():
    legacy = {"mode": "para", "config": {"para": {
        "projects_folder": "wiki/projects/", "resources_folder": "wiki/resources/"}}}
    with vault(legacy) as t:
        p = wm.load_config(Path(t))["config"]["para"]
        assert_eq("v1 projects_folder honoured", "wiki/projects/X.md",
                  wm.route(p, "project", "X"))
        assert_eq("v1 resources_folder honoured", "wiki/resources/concepts/Y.md",
                  wm.route(p, "concept", "Y"))
    legacy_g = {"mode": "generic", "config": {"generic": {"concepts_folder": "kb/ideas/"}}}
    with vault(legacy_g) as t:
        g = wm.load_config(Path(t))["config"]["generic"]
        assert_eq("v1 generic concepts_folder honoured", "kb/ideas/Y.md",
                  wm.route(g, "concept", "Y"))


# ── other modes keep working ────────────────────────────────────────────────

def test_generic_routing():
    with vault() as t:
        g = wm.load_config(Path(t))["config"]["generic"]
        assert_eq("generic source", "wiki/sources/An-essay-2025.md",
                  wm.route(g, "source", "An essay 2025"))
        assert_eq("generic entity keeps case", "wiki/entities/Ada Example.md",
                  wm.route(g, "entity", "Ada Example"))
        assert_eq("generic concept", "wiki/concepts/Compounding Notes.md",
                  wm.route(g, "concept", "Compounding Notes"))
        assert_eq("generic session", "wiki/sessions/v1-8-launch-prep.md",
                  wm.route(g, "session", "v1.8 launch prep"))
        assert_eq("generic question", "wiki/questions/Why.md", wm.route(g, "question", "Why"))
        try:
            wm.route(g, "project", "X")
            raise Fail("FAIL generic has no project key")
        except wm.UnknownKey:
            assert_true("generic unknown key refused", True)


def test_lyt_routing():
    with vault() as t:
        lyt = wm.load_config(Path(t))["config"]["lyt"]
        for k in ("source", "entity", "concept"):
            p = wm.route(lyt, k, "Some Note")
            assert_eq("lyt {} -> notes".format(k), "wiki/notes/Some-Note.md", p)
        assert_eq("lyt moc", "wiki/mocs/Home MOC.md", wm.route(lyt, "moc", "Home MOC"))


def test_zettelkasten_routing():
    with vault() as t:
        z = wm.load_config(Path(t))["config"]["zettelkasten"]
        p = wm.route(z, "source", "An essay")
        assert_true("zettel flat under wiki/", p.startswith("wiki/") and p.count("/") == 1, p)
        zid = p.rsplit("/", 1)[1].split("-", 1)[0]
        assert_true("zettel ID is 20 digits", zid.isdigit() and len(zid) == 20, p)


def test_cli_mode_preview_does_not_write():
    with vault() as t:
        r = cli(t, "route", "--mode", "lyt", "source", "Preview")
        assert_eq("preview rc 0", 0, r.returncode)
        assert_eq("preview path", "wiki/notes/Preview.md", r.stdout.strip())
        assert_true("preview wrote nothing",
                    not (Path(t) / ".vault-meta").exists())
        r = cli(t, "route", "--mode", "bogus", "source", "X")
        assert_eq("bogus preview mode exit 3", 3, r.returncode)


# ── names ───────────────────────────────────────────────────────────────────

def test_slugify():
    assert_eq("ascii slug", "An-essay-2025", wm.slugify("An essay 2025"))
    assert_eq("unicode kept", "café-résumé", wm.slugify("café résumé"))
    assert_eq("dots become hyphens", "v1-7-launch-prep", wm.slugify("v1.7 launch! prep?"))
    assert_eq("empty -> untitled", "untitled", wm.slugify(""))
    assert_eq("CJK kept", "日本語の文書", wm.slugify("日本語の文書"))
    assert_eq("emoji dropped", "Test-emoji", wm.slugify("Test 🎉 emoji"))


def test_safe_name():
    assert_eq("traversal stripped", "etcpasswd", wm.safe_name("../../../etc/passwd"))
    assert_eq("backslash stripped", "etcpasswd", wm.safe_name("..\\..\\etc\\passwd"))
    assert_eq("NUL stripped", "foobar", wm.safe_name("foo\x00bar"))
    assert_eq("leading dot stripped", "hidden", wm.safe_name(".hidden"))
    assert_eq("leading hyphen stripped", "flag", wm.safe_name("-flag"))
    assert_eq("Windows-illegal chars stripped", "ab c", wm.safe_name('a<b>:"| c?*'))
    assert_eq("spaces and case kept", "Ada Example", wm.safe_name("Ada Example"))
    assert_eq("empty -> untitled", "untitled", wm.safe_name("/"))


def test_route_stays_inside_vault():
    evil_cfg = {"mode": "para", "config": {"para": {
        "folders": {"resources": "../../outside"}}}}
    for mj in (None, evil_cfg):
        with vault(mj) as t:
            cfg = wm.load_config(Path(t))
            base = os.path.abspath(t)
            for mode in ("para", "generic"):
                for key, name in (("entity", "../../../etc/passwd"),
                                  ("concept", "/etc/shadow"),
                                  ("research", "..\\..\\escape")):
                    p = wm.route(cfg["config"][mode], key, name)
                    full = os.path.abspath(os.path.join(base, p))
                    assert_true("{} {} {!r} stays in vault".format(mode, key, name),
                                full.startswith(base + os.sep), hint=full)


def test_mint_zettel_id():
    ids = {wm.mint_zettel_id() for _ in range(10)}
    assert_eq("10 rapid IDs distinct", 10, len(ids))


# ── raw folder ──────────────────────────────────────────────────────────────

def test_raw_folder():
    with vault() as t:
        assert_eq("new vault -> raw", "raw", cli(t, "raw").stdout.strip())
    with vault(dirs=[".raw"]) as t:
        assert_eq("existing .raw recognised", ".raw", cli(t, "raw").stdout.strip())
    with vault(dirs=["raw", ".raw"]) as t:
        assert_eq("raw wins over .raw", "raw", cli(t, "raw").stdout.strip())
    with vault(CUSTOM, dirs=[".raw"]) as t:
        assert_eq("mode.json raw_folder wins", "sources-in", cli(t, "raw").stdout.strip())


# ── CLI ─────────────────────────────────────────────────────────────────────

def test_cli_set_get_keeps_user_config():
    with vault(CUSTOM) as t:
        r = cli(t, "set", "lyt")
        assert_eq("set rc 0", 0, r.returncode)
        assert_eq("get after set", "lyt", cli(t, "get").stdout.strip())
        data = json.loads((Path(t) / ".vault-meta" / "mode.json").read_text("utf-8"))
        assert_eq("set keeps raw_folder", "sources-in", data.get("raw_folder"))
        assert_true("set keeps routes", "recipe" in data["config"]["para"]["routes"])
        assert_eq("set rejects bogus mode", 3, cli(t, "set", "bogus").returncode)


def test_cli_vault_from_env_and_cwd():
    with vault(CUSTOM) as t:
        env = dict(os.environ, WIKI_VAULT=t)
        r = subprocess.run([sys.executable, str(HELPER), "route", "recipe", "Bread"],
                           capture_output=True, text=True, timeout=10, env=env)
        assert_eq("WIKI_VAULT honoured", "notes/Library/recipes/Bread.md", r.stdout.strip())
        sub = Path(t) / ".vault-meta"
        env.pop("WIKI_VAULT")
        r = subprocess.run([sys.executable, str(HELPER), "route", "recipe", "Bread"],
                           capture_output=True, text=True, timeout=10, env=env, cwd=str(sub))
        assert_eq("vault found from a subfolder", "notes/Library/recipes/Bread.md",
                  r.stdout.strip())


def test_cli_keys_and_misc():
    with vault() as t:
        keys = cli(t, "keys").stdout.split()
        assert_true("keys lists project and research", {"project", "research"} <= set(keys))
        r = cli(t, "id")
        assert_true("id is 20 digits", len(r.stdout.strip()) == 20)
        r = cli(t, "templates")
        assert_eq("templates rc 0", 0, r.returncode)
        assert_true("templates lists para templates", "templates/para/" in r.stdout)
        r = cli(t, "config")
        assert_eq("config is JSON with mode para", "para", json.loads(r.stdout)["mode"])
        r = cli(t)
        assert_eq("no command exit 2", 2, r.returncode)


def test_scaffold_folders():
    with vault() as t:
        got = cli(t, "folders").stdout.split("\n")
        for want in ("wiki/1. Projects", "wiki/2. Areas", "wiki/4. Archives",
                     "wiki/3. Resources/concepts", "wiki/3. Resources/software",
                     "wiki/3. Resources/sources", "wiki/3. Resources/synthesis",
                     "wiki/3. Resources/questions", "wiki/3. Resources/people"):
            assert_true("para scaffolds " + want, want in got)
        assert_true("fallback not scaffolded", "wiki/3. Resources/incoming" not in got)
    with vault(CUSTOM) as t:
        got = cli(t, "folders").stdout.split("\n")
        assert_true("config rule folder scaffolded", "notes/Projects/work" in got)
        got = cli(t, "folders", "--mode", "generic").stdout.split("\n")
        assert_true("generic scaffolds wiki/concepts", "wiki/concepts" in got)


def main():
    print("=== test_wiki_mode.py ===")
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in tests:
        fn()
    print("\nAll wiki-mode tests passed: {} checks in {} tests.".format(PASSED[0], len(tests)))


if __name__ == "__main__":
    main()

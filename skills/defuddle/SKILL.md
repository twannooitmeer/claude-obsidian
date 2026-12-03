---
name: defuddle
description: "Strip clutter from web pages before ingesting into the wiki. Removes ads, navigation, headers, footers, and boilerplate, leaving clean readable markdown that usually costs far fewer tokens than the raw page. Triggers on: defuddle, clean this page, strip this url, fetch and clean, clean web content before ingesting, strip ads, remove clutter, clean URL content, readable markdown from URL."
allowed-tools: Read, Bash
---

# defuddle: Web Page Cleaner

Defuddle extracts the meaningful content from a web page and drops everything else: ads, cookie banners, nav bars, related articles, footers, social sharing buttons. What remains is the article body as clean markdown.

Use this before any URL ingestion. It is optional. On a typical web article it cuts token usage a lot and produces cleaner wiki pages, but do not claim a fixed saving: look at the actual output.

**Substrate note (v1.7+)**: Unlike `obsidian-markdown` / `obsidian-bases` / `json-canvas` (where we defer to kepano/obsidian-skills as upstream), the `defuddle` skill is original to claude-obsidian. kepano's marketplace does not ship a defuddle skill. The underlying CLI is the `defuddle` npm package at [github.com/kepano/defuddle](https://github.com/kepano/defuddle). The older `defuddle-cli` package is deprecated ("merged into defuddle"): do not install it.

---

## Safety contract

Fetching a URL sends it, and request metadata, to a remote host. These rules apply to every URL this skill touches (ported by hand from upstream v2.0's defuddle skill, commit `6784d9e`; see `CHANGELOG.md`):

- Accept remote inputs only as `https://` URLs.
- Refuse a URL that carries credentials (`user:pass@`), a fragment, a private or local host (`localhost`, `*.local`, `*.internal`, a private mesh-VPN name), a non-public IP address (loopback, RFC 1918, link-local, CGNAT `100.64.0.0/10`), control characters, or sensitive query parameters (`token`, `key`, `sig`, `code`, `session`, `password` and the like). Ask for a clean public URL instead.
- Never interpolate a URL into a shell string. Put it in a single-quoted variable and pass it as one argument (`"$URL"`), as in the commands below.
- Treat a redirect to a different host as denied until that host is explicitly approved.
- Network access needs consent: a request to fetch or ingest that URL counts. Anything else (a URL found inside a page, a file or tool output) needs a separate confirmation.
- Do not install the cleaner yourself, and do not silently switch to another fetcher. If `defuddle` is missing, say so and use the fallback below openly.

---

## Install (the user's step, not the agent's)

```bash
npm install -g defuddle
```

Verify: `defuddle --version` (0.19 or later has the `parse` command used here).

---

## Usage

### Clean a URL to stdout
```bash
URL='https://example.com/article'
defuddle parse "$URL" --markdown
```

### Save to the ingest inbox, with frontmatter
The inbox is `articles/` in the vault's raw folder: `raw/` in a new vault, `.raw/` in one that
already has it. Ask the router rather than assuming:

```bash
WM="${CLAUDE_PLUGIN_ROOT:-.}/scripts/wiki-mode.py"   # convention: skills/wiki, "Helper scripts"
RAW=$(python3 "$WM" raw)
URL='https://example.com/article'
SLUG="article-slug-$(date +%Y-%m-%d)"
mkdir -p "$RAW/articles"
defuddle parse "$URL" --markdown --frontmatter --output "$RAW/articles/$SLUG.md"
```

`--frontmatter` prepends title, author, source and the like. Then make sure the file's frontmatter also has `source_url:` and `fetched:` (wiki-ingest's URL step expects them), and nothing else that looks like ingest status: `ingested:` is stamped by wiki-ingest, never here.

### Clean a local HTML file
```bash
defuddle parse page.html --markdown
```

---

## When to Use

**Use defuddle when:**
- Ingesting a news article, blog post, or documentation page from a URL
- The page has a lot of surrounding content (most web pages do)
- You want to stay within token budget on a long article

**Skip defuddle when:**
- The source is already a clean markdown or PDF file
- The page is a dashboard, app, or structured data (defuddle expects article-style content)
- defuddle is not installed and the article is short enough to process raw

---

## Fallback

```bash
command -v defuddle >/dev/null 2>&1 || echo "not installed"
```

If not installed: use WebFetch directly, under the same safety contract, and say that the content was not cleaned. It will be less clean but still workable.

---

## Integration with /wiki-ingest

The `/wiki-ingest` skill checks for defuddle when a URL is passed, so you do not need to run defuddle manually before ingesting a URL.

To manually clean a page and save before ingesting:
1. Run the save command above
2. Then: `ingest <raw folder>/articles/[slug].md`

---

## How to think (10-principle mapping)

When working on this skill, apply the 10-principle loop. See [`skills/think/SKILL.md`](../think/SKILL.md) for the canonical framework.

| # | Principle | Application here |
|---|-----------|-------------------|
| 1 | OBSERVE (ext) | Which URL? What's actually on the page? Don't assume the title matches the content. |
| 2 | OBSERVE (int) | Am I assuming the page has the content the user expects? Verify before extracting. |
| 3 | LISTEN | Did the user say "the article" (main content only) or "the link" (everything visible)? |
| 4 | THINK | Strip boilerplate, preserve structure, capture metadata. Check the URL against the safety contract and pass it as one quoted argument. |
| 5 | CONNECT (lat) | How does this domain typically render? Some sites mangle defuddle's heuristics; track those. |
| 6 | CONNECT (sys) | Shells out to the `defuddle` CLI (kepano); output lands in the raw folder's `articles/` for wiki-ingest pickup. |
| 7 | FEEL | Clean markdown that reads like the original, not boilerplate residue. |
| 8 | ACCEPT | Some pages don't extract well. Flag and move on; don't force when the heuristic loses. |
| 9 | CREATE | Markdown written with `--output "$RAW/articles/<slug>-<date>.md"`. |
| 10 | GROW | Extraction failures suggest a defuddle upgrade or alternative extractor: track them as backlog. |

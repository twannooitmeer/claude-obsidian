# Attributions

claude-obsidian is an original work. The following third-party patterns, tools, and creators informed its design.

---

## LLM Wiki Pattern

**Author:** Andrej Karpathy
**Source:** https://github.com/karpathy
**Use:** The core architecture of claude-obsidian — using an LLM to build and maintain a structured wiki from raw sources — is based on the LLM Wiki pattern Karpathy described publicly. claude-obsidian is an independent implementation; no code or content from Karpathy's repositories was copied.

---

## ITS CSS Snippets

**Author:** SlRvb
**Source:** https://github.com/SlRvb/Obsidian--ITS-Theme
**License:** GPL-2.0
**Files:**
- `.obsidian/snippets/ITS-Dataview-Cards.css`
- `.obsidian/snippets/ITS-Image-Adjustments.css`

These snippets are distributed under the GPL-2.0 license. Per GPL-2.0 terms, any modifications to these files must also be released under GPL-2.0.

---

## Obsidian community plugins

Upstream v1.9.2 shipped Calendar, Thino, Excalidraw and Banners pre-installed. This line no
longer bundles any community plugin; `skills/wiki/references/plugins.md` recommends some, to
be installed from Obsidian's own plugin browser under their authors' licences.

---

## claude-obsidian

**Author:** AgriciDaniel / AI Marketing Hub
**License:** MIT (see [LICENSE](LICENSE))
**Repository:** https://github.com/AgriciDaniel/claude-obsidian

The `lite` line (`obsidian-claude-wiki`, https://github.com/twannooitmeer/claude-obsidian) is a
fork of claude-obsidian v1.9.2, maintained by Twan Nooitmeer under the same MIT licence. The
skills, templates, hooks and most of the documented patterns originate in AgriciDaniel's
work; what this line changed is listed in `CHANGELOG.md` from 1.10.0.

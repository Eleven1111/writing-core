# writing-core

Zero-dependency four-layer Writing OS for AI writing agents: genre profiles, positive golden exemplars, a structured taste ledger, a high-precision deterministic linter, and a deterministic WeChat Official Account HTML compiler.

Runs entirely on Python 3.12+ standard library under `python3 -I` with zero third-party packages.

---

## Feature Overview

1. **Genre Routing & Per-Genre Rule Cards (`profiles/*.json` → `compiled/rules_<genre>.md`)**
   - Supports 9 distinct genres: `nonfiction-compile`, `commentary`, `news-report`, `new-yorker-profile`, `xhs-note`, `commercial-copy`, `viral-essay`, `essay`, and `podcast-dialogue`.
   - `essay` and `xhs-note` default to the original C method. Select one card from `exemplars/<profile>.md` and distill its mood into about 90 Chinese characters for this draft.
   - `podcast-dialogue` and the other six genres default to the optimized C method. Select one prewritten line from `cues/<profile>.txt`. Use only one method per draft unless the user explicitly requests otherwise.
   - Routes verification cleanly between **Mode B1** (fact & logic audit) and **Mode B2** (goldfish cold-read, voice/emotion warmth, and verb/metaphor precision audit), so casual notes are never crushed by newsroom rigor and profiles never leak analytical jargon.
2. **Curated Positive Golden Exemplars (`exemplars/*.md`)**
   - Raises the writing ceiling by showing concrete structural moves, authentic voice, and minimal anti-example calibrations instead of flooding the prompt with negative prose rules.
3. **Structured Taste Ledger (`taste.jsonl` + `scripts/compile_taste.py`)**
   - Single Source of Truth (SSOT) append-only JSONL ledger organized by failure layer (`goal`, `structure`, `visual`, `acceptance`), severity (`hard`, `candidate`), rule type (`invariant` hard floors vs. `craft_gate` rhetorical quality gates), and genre scope.
   - Automatically detects overlapping candidate rules (3-gram Jaccard similarity >= 0.45) and compiles compact, per-genre rule cards (`compiled/rules_<genre>.md`) together with the 4-dimension precision protocol (`references/precision-protocol.md`).
4. **High-Precision Deterministic Linter (`scripts/lint_draft.py`)**
   - Checks only verifiable invariants with ultra-low false positives:
     - 6-shingle verbatim quote provenance & `@handle` verification against source files
     - Calendar date vs. Chinese weekday consistency (`WRONG_WEEKDAY` / `INVALID_DATE`)
     - Forbidden-return phrase guard (`禁回清单.md`)
     - Profile-scoped jargon & placeholder checks (New Yorker analytical terms, XHS engineering jargon, commercial placeholders / ad-law absolutes, cheap internet slang)
     - Attribution-opener ratio and binary contrast limits (`nonfiction-compile` / `commentary`)
5. **Deterministic WeChat HTML Compiler (`scripts/render_wechat.py` + `assets/wechat_design_tokens.json`)**
   - Renders Markdown directly into WeChat Official Account inline-styled HTML in ~0.05s across **9 themes × 10 styles + `paper-songti × paper` (91 combinations)** or any custom `--brand-color` `#RRGGBB`.
   - Automatically handles innermost `<span leaf="">` wrapping, first-H1 `<title>` extraction (`--keep-h1` optional), quote/card/stat/compare/callout blocks, `_135editor` wrapper footer, and built-in structural + text-retention (>= 90%) auditing.

---

## Design Philosophy

- **Positive Exemplars Lift the Ceiling**: LLMs write flatter prose when buried in 20+ KB of "don't do X" lists. Pair the genre rules with the single drafting prompt selected by [genre routing](SKILL.md).
- **Deterministic Code Holds the Floor**: Provenance, weekdays, forbidden-return phrases, inline HTML tags, and WeChat `<span leaf="">` rules live in pure Python CLI scripts (`python3 -I`), eliminating LLM formatting hallucinations and wasted review turns.
- **Emotion & Precision Together**: For conversational genres (`xhs-note`, `commercial-copy`), pre-draft contracts lock an explicit emotional arc + reader state per section, while independent cold-read review audits *both* human warmth and verb-object physical precision before light trimming. For XHS, meet the length range first. Only then consider an optional trim of up to 10% within range.

---

## Installation & Agent Skill Setup

### Standalone CLI
```bash
git clone https://github.com/Eleven1111/writing-core.git
cd writing-core
python3 -m pytest -v tests/
```
Requires Python 3.12+ (only `pytest` is needed for running tests; all `scripts/*.py` use the Python standard library exclusively).

### Agent Skill Integration (`SKILL.md`)
Link `writing-core` into your local skills directory so AI coding/writing agents can invoke `SKILL.md`:

```bash
# Example: symlink into your agent's local skills folder
ln -s /path/to/writing-core ~/.claude/skills/writing-core
```

---

See the [three-task writing comparison](evaluations/pr2.md) and [podcast blind comparison](evaluations/pr3.md) for drafts, editorial preferences and limitations.

## CLI & API Reference

### 1. `scripts/lint_draft.py` — Deterministic Draft Linter
```bash
python3 -I scripts/lint_draft.py <draft.md|draft.html> \
  [--profile nonfiction-compile] [--target-chars N] \
  [--sources source1.txt source2.md] \
  [--forbid 禁回清单.md] \
  [--json]
```
- **Profiles**: `nonfiction-compile`, `commentary`, `news-report`, `new-yorker-profile`, `xhs-note`, `commercial-copy`, `viral-essay`, `essay`, `podcast-dialogue`
- **XHS length**: `--profile xhs-note` blocks outside 340–460 characters by default. Use `--target-chars 200` for 170–230. Only XHS accepts this positive integer. The count matches `stats.chars` (parsed body without whitespace, including punctuation, excluding title and parsed headings).
- **Exit codes**: `0` = pass (no blockers), `1` = blocker(s) found, `2` = invalid arguments or missing files.

### 2. `scripts/render_wechat.py` — WeChat Inline-HTML Compiler
```bash
python3 -I scripts/render_wechat.py article.md \
  --out article.html \
  --theme fresh-green \
  --style soft-card \
  [--brand-color "#2E7D32"] \
  [--meta "Author | Date"] \
  [--source-box sources.md] \
  [--keep-h1] \
  [--no-audit]
```
- **Themes (9)**: `fresh-green`, `tech-blue`, `business-gold`, `vivid-orange`, `elegant-purple`, `china-red`, `blush-pink`, `minimal-mono`, `paper-songti`
- **Styles (11)**: `soft-card`, `neo-brutalism`, `vaporwave`, `swiss`, `guofeng`, `y2k`, `landing`, `editorial`, `cyberpunk`, `handdrawn`, `paper`
- **Programmatic API**: `render_wechat.render_markdown(md_text, theme_id=..., style_id=..., brand_color=None, meta="", source_md="", keep_h1=False)` and `render_wechat.audit_rendered_html(html_text, source_md)`.

### 3. `scripts/compile_taste.py` — Taste Ledger Compiler
```bash
# Rebuild compiled/rules_<genre>.md and print ledger stats
python3 -I scripts/compile_taste.py --build --stats

# Append a new lesson and recompile affected genre views
python3 -I scripts/compile_taste.py --add \
  --layer visual \
  --genres xhs-note \
  --rule "One testable criterion..." \
  --trigger "Editorial context that triggered the revision" \
  --build
```

---

## Directory Tree

```text
writing-core/
├── SKILL.md                        # Agent Skill entrypoint & genre routing table
├── README.md
├── LICENSE                         # MIT
├── taste.jsonl                     # Structured SSOT taste ledger (JSONL)
├── assets/
│   └── wechat_design_tokens.json   # 9 themes x 11 visual style design tokens
├── profiles/                       # 9 genre configs (hard_rules, gate_b_modes, linter_flags)
├── references/
│   └── precision-protocol.md       # 4-dimension self-evidence & lexical precision standard
├── compiled/                       # Auto-generated compact rule cards per genre
├── cues/                           # One short pre-draft cue per line
├── evaluations/                    # Writing comparisons and limitations
├── exemplars/                      # Positive golden samples & anti-example calibrations
├── scripts/
│   ├── compile_taste.py            # Taste ledger manager & Markdown compiler
│   ├── lint_draft.py               # Provenance, weekday, forbid-return & slop linter
│   └── render_wechat.py            # Deterministic WeChat HTML compiler + self-auditor
└── tests/
    ├── test_compile_taste.py
    ├── test_lint_draft.py
    └── test_render_wechat.py
```

---

## Testing

Run the self-contained test suite (clean fixtures + 9 mutation checks + all 91 WeChat theme/style combinations):
```bash
python3 -m pytest -v tests/
```

Optional local hooks (when running inside an environment with external corpora or legacy HTML checkers):
```bash
WRITING_CORE_CORPUS_DIR=/path/to/articles \
WECHAT_CHECKER_PATH=/path/to/check_wechat_html.py \
  python3 -m pytest -v tests/
```

## License

[MIT](LICENSE)

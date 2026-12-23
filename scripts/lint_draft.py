#!/usr/bin/env python3
"""Unified high-precision deterministic linter for writing-core.

Replaces noisy regexes from legacy selfcheck.py / draft_probe.py with
profile-scoped, low-false-positive (<5%) factual & slop gates.

Zero third-party dependencies; runs under `python3 -I`.

Usage:
  python3 -I lint_draft.py <draft.md|.html> [--profile nonfiction-compile]
      [--sources f1 f2 ...] [--forbid 禁回清单.md] [--json]
"""
from __future__ import annotations

import argparse
import datetime as dt
import html as html_lib
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parent.parent
PROFILES_DIR = ROOT / "profiles"

DEFAULT_SOURCE_NAMES = (
    "信源原文.txt",
    "thread_fulltext.txt",
    "THREAD_归档.md",
    "扩写_信源.md",
    "视频/yt_metadata.json",
)

# --- Provenance constants (ported from public-figure-profiler/verify.py & prep_tuiqiao.py) ---
_QUOTED_PAIR_RES = (
    re.compile(r"「([^」\n]{6,500})」"),
    re.compile(r"“([^”\n]{6,500})”"),
    re.compile(r'"([^"\n]{6,500})"'),
)
_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_DATE_WD_RE = re.compile(
    r"(?:(\d{4})\s*年\s*)?(\d{1,2})\s*月\s*(\d{1,2})\s*日[^。！？\n]{0,12}?(?:周|星期)([一二三四五六日天])"
)
_WEEKDAY_MAP = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}
_WEEKDAY_CN = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
_NUM_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9:])(\d{1,2}:\d{2}|\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?![A-Za-z0-9:])"
)

_MIN_QUOTE_NORM_LEN = 12
_SHINGLE_K = 6
_PARTIAL_THRESHOLD = 0.40

# --- High-precision slop & profile patterns ---
_COUNTEREXAMPLE_LINE_RE = re.compile(
    r"(?:AI\s*偷懒写的是|错误写法|反例|坏例子|错句|别写|禁写|❌|✗|不写[“\"「]|改写|不如写成|套路（|文字黑名单|关键词列表)"
)

AI_SLOP_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"命运的齿轮"), "AI 模板高频隐喻「命运的齿轮」"),
    (re.compile(r"不仅仅?是[^。！？\n]{1,20}[，,]\s*更是"), "AI 套式递进「不仅仅…更是」"),
    (re.compile(r"值得一提的是"), "空转填充语「值得一提的是」"),
    (re.compile(r"值得注意的是"), "空转填充语「值得注意的是」"),
    (re.compile(r"综上所述"), "官僚总结腔「综上所述」"),
    (re.compile(r"在当今[这个]*[^，。\n]{0,8}(?:时代|社会|世界|市场)"), "空洞开场「在当今…时代」"),
    (re.compile(r"随着[^，。\n]{0,12}的不断(?:发展|提升|进步|普及)"), "教科书开场「随着…不断发展」"),
    (re.compile(r"众所周知"), "填充语「众所周知」"),
    (re.compile(r"内心十分愤怒|心里盘算着"), "抽象心理描写词（改具体动作）"),
    (re.compile(r"一切归于平静|终于学会了原谅"), "强行洗白包饺子收尾套话"),
    (re.compile(r"(?<![a-zA-Z])(?:赋能|颗粒度|底层逻辑|抓手|闭环)(?![a-zA-Z])"), "抽象行业黑话（改具体动作/机制）"),
    (re.compile(r"脚趾抠地|家人们谁懂|绝绝子|破大防|DNA\s*动了", re.I), "廉价过时网梗（改具体真实体感）"),
)

TASK_LEAK_RE = re.compile(r"抓取时点|本次编译|字段为空|经核验[，,]原帖")

# Attribution opener & contrast (nonfiction-compile / commentary)
_ATTR_HEAD_RE = re.compile(r"^(他|她|他们|[A-Z][A-Za-z.\-]+|据|公司|该公司)")
_ATTR_VERB_RE = re.compile(r"说|认为|称|承认|表示|指出|坦言|强调|回应|觉得")
_COUNT_HEAD_RE = re.compile(
    r"^(前|后|头)?[一二三四五六七八九十几两]+(件|条|项|点)|^有几(件|条|项)|^第[一二三四五六七八九十]+(件|条|项)"
)
_CONTRAST_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"不是[^。！？]{1,30}而是"), "不是…而是"),
    (re.compile(r"并非[^。！？]{1,30}而是"), "并非…而是"),
    (re.compile(r"不怕[^。！？]{1,30}怕的是"), "不怕…怕的是"),
    (re.compile(r"与其[^。！？]{1,30}不如"), "与其…不如"),
)

_TIME_CONFLICT_RE = re.compile(
    r"(刚在|刚刚|刚才)[^，。！？\n]{0,10}(\d{1,2}月|\d{4}年|周[一二三四五六日]|星期)"
)
_WEAK_ENDING_RE = re.compile(
    r"没证明|没论证|没有论证|另当别论|仅供参考|不代表本文|尚未证实|未经证实|不得而知"
)

# New Yorker profile forbidden analytical jargon (from public-figure-profiler/verify.py)
FORBIDDEN_NARRATIVE_JARGON: tuple[str, ...] = (
    "大五人格", "Big Five", "Big5", "开放性维度", "尽责性维度",
    "控制点", "Locus of Control", "内控型", "外控型",
    "nPow", "nAch", "nAff", "BACE", "认知复杂度",
    "操作码", "Operational Code", "ACH 矩阵", "ACH矩阵",
    "竞争假设矩阵", "行动归因", "生成机制", "归因方式",
    "证据分级", "A 级语料", "A级语料", "B 级语料", "B级语料",
    "心理特征卡", "思想源流卡", "条件预测卡", "验证状态",
    "一阶证据", "二阶推断", "三阶假说",
)

# XHS dining-table engineering jargon & textbook listicle
DINING_TABLE_JARGON: tuple[str, ...] = (
    "尺度污染", "哑铃型工作流", "负控回归", "确定性剥离",
    "四道硬闸", "Kix SVG", "状态机",
)
_TEXTBOOK_LISTICLE_RE = re.compile(r"第一种.{0,200}第二种.{0,200}第三种", re.S)
_LIGHT_VERB_RE = re.compile(r"(?:进行|予以)[\u4e00-\u9fff]{2,4}")

# Commercial copy placeholders & ad-law absolutes
_PLACEHOLDER_RE = re.compile(r"\{待补[^}\n]*\}|\b(?:TODO|TBD)\b")
_AD_LAW_RE = re.compile(r"国家级|全网第一|绝对有效|百分百治愈|根治")


@dataclass
class Issue:
    severity: str  # "blocker" | "warning" | "info"
    code: str
    location: str
    message: str


@dataclass
class DocParts:
    title: str
    headings: list[str]
    paragraphs: list[str]
    sentences: list[str]
    raw_body: str
    is_html: bool

    @property
    def body_chars(self) -> int:
        return len(re.sub(r"\s+", "", self.raw_body))


def load_profile(profile_id: str) -> dict[str, Any]:
    path = PROFILES_DIR / f"{profile_id}.json"
    if not path.is_file():
        avail = [p.stem for p in sorted(PROFILES_DIR.glob("*.json"))]
        raise RuntimeError(f"Unknown profile {profile_id!r}. Available: {avail}")
    return json.loads(path.read_text(encoding="utf-8"))


def _strip_html(fragment: str) -> str:
    no_small = re.sub(r"<small[^>]*>.*?</small>", "", fragment, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", "", no_small)
    return re.sub(r"\s+", " ", html_lib.unescape(text)).strip()


def _split_sentences(para: str) -> list[str]:
    cleaned = re.sub(r"\s+", " ", para.strip("* ").strip())
    if not cleaned:
        return []
    parts = [s.strip("* ").strip() for s in re.split(r"(?<=[。！？!?])(?=[”’」』）)\]]*\s*|$)", cleaned)]
    return [p for p in parts if p]


def parse_draft(path: Path) -> DocParts:
    raw = path.read_text(encoding="utf-8")
    is_html = path.suffix.lower() in (".html", ".htm") or "<p style=" in raw or "<html" in raw.lower()
    title = ""
    headings: list[str] = []
    paragraphs: list[str] = []

    if is_html:
        cleaned = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", raw, flags=re.S | re.I)
        h1 = re.search(r"<h1[^>]*>(.*?)</h1>", cleaned, flags=re.S | re.I)
        title = _strip_html(h1.group(1)) if h1 else path.stem
        blocks = re.findall(r"<(h2|p)([^>]*)>(.*?)</\1>", cleaned, flags=re.S | re.I)
        styled = any("font-size:16px" in attrs for tag, attrs, _ in blocks if tag.lower() == "p")
        for tag, attrs, inner in blocks:
            if tag.lower() == "h2":
                ht = _strip_html(inner)
                if ht:
                    headings.append(ht)
            else:
                if styled and not re.search(r"font-size:1[678]px", attrs):
                    continue
                pt = _strip_html(inner)
                if pt:
                    paragraphs.append(pt)
    else:
        body_raw = re.sub(r"\A---\n.*?\n---\n", "", raw, flags=re.S)
        # Strip trailing meta sections & source boxes from prose checks
        body_for_prose = re.split(
            r"^(?:#{1,3}\s*(?:关于这篇文章|配图说明|标签)\b|\*\*信源框?\*\*\s*$)",
            body_raw,
            maxsplit=1,
            flags=re.M,
        )[0]
        body_for_prose = re.sub(r"\n---\s*\n+\*\*信源框?\*\*.*\Z", "", body_for_prose, flags=re.S)
        in_fence = False
        for line in body_for_prose.splitlines():
            s = line.strip()
            if s.startswith(("```", "~~~")):
                in_fence = not in_fence
                continue
            if in_fence or not s or s.startswith((">", "<small>", "---")):
                continue
            if s.startswith("# ") and not title:
                title = s[2:].strip()
            elif s.startswith("## "):
                headings.append(s[3:].strip())
            elif s.startswith("#"):
                continue
            else:
                paragraphs.append(s)

    sentences: list[str] = []
    for p in paragraphs:
        sentences.extend(_split_sentences(p))
    return DocParts(
        title=title or path.stem,
        headings=headings,
        paragraphs=paragraphs,
        sentences=sentences,
        raw_body="\n".join(paragraphs),
        is_html=is_html,
    )


def _normalize(text: str) -> str:
    return re.sub(r"[^\w\u4e00-\u9fff]+", "", text).lower()


def _cjk_ratio(text: str) -> float:
    norm = _normalize(text)
    return (len(_CJK_RE.findall(norm)) / len(norm)) if norm else 0.0


def _shingles(text: str, k: int = _SHINGLE_K) -> set[str]:
    if len(text) < k:
        return {text} if text else set()
    return {text[i : i + k] for i in range(len(text) - k + 1)}


def _quote_coverage(quote: str, source_norm: str, source_shingles: set[str]) -> float:
    qn = _normalize(quote)
    if len(qn) < _MIN_QUOTE_NORM_LEN:
        return 1.0
    if qn in source_norm:
        return 1.0
    q_sh = _shingles(qn)
    if not q_sh:
        return 0.0
    return sum(1 for sh in q_sh if sh in source_shingles) / len(q_sh)


def discover_sources(draft_path: Path, explicit: Sequence[str]) -> list[Path]:
    if explicit:
        out: list[Path] = []
        for s in explicit:
            p = Path(s).expanduser().resolve()
            if not p.is_file():
                raise RuntimeError(f"Source file not found: {p}")
            out.append(p)
        return out
    base = draft_path.parent
    return [base / name for name in DEFAULT_SOURCE_NAMES if (base / name).is_file()]


def _extract_quoted_segments(text: str) -> list[str]:
    out: list[str] = []
    for pat in _QUOTED_PAIR_RES:
        out.extend(m.group(1) for m in pat.finditer(text))
    return out


def _extract_forbidden_phrases(forbid_path: Path) -> list[str]:
    text = forbid_path.read_text(encoding="utf-8")
    phrases: list[str] = []
    for raw_ln in text.splitlines():
        ln = raw_ln.strip()
        if not ln or ln.startswith("#"):
            continue
        # Only inspect the rejected side before arrows/revision markers
        rejected_part = re.split(r"→|改定为|已改|改为", ln, maxsplit=1)[0]
        # Strip parenthetical notes (often original English phrases or dates)
        rejected_part = re.sub(r"（[^）]*）|\([^)]*\)", "", rejected_part)
        for pat in (re.compile(r"「([^」\n]{2,60})」"), re.compile(r"“([^”\n]{2,60})”"), re.compile(r'"([^"\n]{2,60})"'), re.compile(r"`([^`\n]{2,60})`")):
            for m in pat.finditer(rejected_part):
                cand = m.group(1).strip()
                if cand and cand not in phrases:
                    phrases.append(cand)
    return phrases


def _strip_quoted_examples(line: str) -> str:
    """Remove quoted/backticked snippets on lines discussing counterexamples."""
    if _COUNTEREXAMPLE_LINE_RE.search(line):
        return ""
    scrubbed = re.sub(r"`[^`\n]+`", "", line)
    for pat in _QUOTED_PAIR_RES:
        scrubbed = pat.sub("", scrubbed)
    return scrubbed


def lint_document(
    draft_path: Path,
    profile: dict[str, Any],
    sources: Sequence[Path] = (),
    forbid_path: Path | None = None,
) -> tuple[DocParts, list[Issue]]:
    doc = parse_draft(draft_path)
    flags = profile.get("linter_flags", {})
    issues: list[Issue] = []

    if target := flags.get("target_chars"):
        lower, upper = (85 * target + 99) // 100, 115 * target // 100
        if not lower <= doc.body_chars <= upper:
            issues.append(Issue("blocker", "BODY_LENGTH", "body",
                                f"正文 {doc.body_chars} 字，目标 {target} 字，需在 {lower}–{upper} 字内"))

    # 1. Provenance (quotes, @handles, date-weekdays)
    if flags.get("check_provenance") and sources:
        src_entries = [(p.name, p.read_text(encoding="utf-8", errors="ignore")) for p in sources]
        merged_src = "\n\n".join(txt for _, txt in src_entries)
        src_norm = _normalize(merged_src)
        src_shingles = _shingles(src_norm)
        merged_low = re.sub(r"\s+", " ", merged_src).lower()

        # Determine whether any primary source is foreign-language or references foreign originals
        has_foreign_primary = False
        for sname, stxt in src_entries:
            if sname in ("THREAD_归档.md", "扩写_信源.md"):
                if re.search(r"(?:被摘要的原文|外文|英文|原视频|\.pdf|https?://(?!x\.com))", stxt, re.I):
                    has_foreign_primary = True
                continue
            if _cjk_ratio(stxt[:8000]) <= 0.20:
                has_foreign_primary = True

        # Author whitelist from manifest.json or directory slug
        allowed_handles: set[str] = set()
        mf = draft_path.parent / "manifest.json"
        if mf.is_file():
            try:
                author = json.loads(mf.read_text(encoding="utf-8")).get("author", "")
                if author:
                    allowed_handles.add("@" + author.lstrip("@").lower())
            except Exception:
                pass
        slug0 = draft_path.parent.name.split("_")[0].lower()
        if slug0:
            allowed_handles.update({f"@{slug0}", f"@{slug0}_"})

        for h in sorted(set(re.findall(r"@[A-Za-z0-9_]{2,}", doc.raw_body))):
            hl = h.lower()
            if hl in allowed_handles or hl in merged_low:
                continue
            issues.append(Issue("blocker", "UNVERIFIED_HANDLE", "body", f"@handle 未在信源出现: {h}"))

        # Verbatim quote verification:
        # - Non-CJK quotes (>=20 chars and >=4 words, avoiding short program/title proper nouns) must match sources
        # - CJK quotes (>=12 chars) must match sources when sources are purely same-language Chinese
        for p_idx, para in enumerate(doc.paragraphs, 1):
            for q in _extract_quoted_segments(para):
                q_cjk = _cjk_ratio(q)
                if q_cjk <= 0.15:
                    if len(q.strip()) < 20 or len(q.split()) < 4:
                        continue
                    cov = _quote_coverage(q, src_norm, src_shingles)
                    if cov < _PARTIAL_THRESHOLD:
                        issues.append(
                            Issue(
                                "blocker",
                                "UNVERIFIED_QUOTE",
                                f"P{p_idx}",
                                f"外文直引未在信源核中 (覆盖率 {cov:.0%}): 「{q[:48]}」",
                            )
                        )
                elif not has_foreign_primary:
                    qn = _normalize(q)
                    if len(qn) < _MIN_QUOTE_NORM_LEN:
                        continue
                    cov = _quote_coverage(q, src_norm, src_shingles)
                    if cov < _PARTIAL_THRESHOLD:
                        issues.append(
                            Issue(
                                "blocker",
                                "UNVERIFIED_QUOTE",
                                f"P{p_idx}",
                                f"同语种直引未在信源核中 (覆盖率 {cov:.0%}): 「{q[:48]}」",
                            )
                        )

    # 2. Date-weekday check
    if flags.get("check_weekday"):
        years = [int(y) for y in re.findall(r"\b(20\d{2})\b", doc.raw_body)]
        default_yr = years[0] if len(set(years)) == 1 else None
        for y_s, m_s, d_s, wd_cn in _DATE_WD_RE.findall(doc.raw_body):
            yr = int(y_s) if y_s else default_yr
            if yr is None:
                continue
            try:
                actual = dt.date(yr, int(m_s), int(d_s)).weekday()
                if actual != _WEEKDAY_MAP[wd_cn]:
                    issues.append(
                        Issue(
                            "blocker",
                            "WRONG_WEEKDAY",
                            f"{yr}-{int(m_s):02d}-{int(d_s):02d}",
                            f"文写「周{wd_cn}」，实为{_WEEKDAY_CN[actual]}",
                        )
                    )
            except ValueError:
                issues.append(Issue("blocker", "INVALID_DATE", f"{yr}-{m_s}-{d_s}", "非法日历日期"))

    # 3. Forbidden-Return Guard (A1)
    if flags.get("check_forbid_return"):
        cand_forbid = forbid_path or (draft_path.parent / "禁回清单.md")
        if cand_forbid.is_file():
            for phrase in _extract_forbidden_phrases(cand_forbid):
                if phrase in doc.raw_body:
                    issues.append(
                        Issue("blocker", "FORBIDDEN_RETURN", "body", f"出现禁回清单内容: 「{phrase}」")
                    )

    # 4. High-precision AI Slop (ignoring counterexample lines / quoted illustrations)
    if flags.get("check_ai_slop"):
        for p_idx, para in enumerate(doc.paragraphs, 1):
            scrubbed = _strip_quoted_examples(para)
            if not scrubbed:
                continue
            for pat, msg in AI_SLOP_RULES:
                m = pat.search(scrubbed)
                if m:
                    issues.append(Issue("blocker", "AI_SLOP", f"P{p_idx}", f"{msg}: 「{m.group(0)}」"))

    # 5. Task leaks
    if flags.get("check_task_leaks"):
        for p_idx, para in enumerate(doc.paragraphs, 1):
            m = TASK_LEAK_RE.search(para)
            if m:
                issues.append(Issue("blocker", "TASK_LEAK", f"P{p_idx}", f"正文泄漏作业痕迹: 「{m.group(0)}」"))

    # 6. Attribution-opener ratio (commentary / nonfiction-compile)
    if flags.get("check_attribution_opener") and doc.sentences:
        hits = [
            s
            for s in doc.sentences
            if (_ATTR_HEAD_RE.match(s) and _ATTR_VERB_RE.search(s[:20])) or _COUNT_HEAD_RE.match(s)
        ]
        ratio = len(hits) / len(doc.sentences)
        limit = float(flags.get("max_attr_ratio", 0.30))
        if ratio > limit:
            issues.append(
                Issue(
                    "blocker",
                    "HIGH_ATTR_RATIO",
                    "body",
                    f"归属/数量词起句占比 {ratio:.0%} ({len(hits)}/{len(doc.sentences)}) > 上限 {limit:.0%}",
                )
            )

    # 7. Binary contrast count (warning only; guards against repetitive templates)
    if flags.get("check_contrast"):
        max_c = int(flags.get("max_contrast", 3))
        contrast_hits: list[str] = []
        for para in doc.paragraphs:
            scrubbed = _strip_quoted_examples(para)
            if not scrubbed:
                continue
            for pat, label in _CONTRAST_RULES:
                for m in pat.finditer(scrubbed):
                    contrast_hits.append(f"{label}: {m.group(0)[:24]}")
        if len(contrast_hits) > max_c:
            issues.append(
                Issue(
                    "warning",
                    "TOO_MANY_CONTRASTS",
                    "body",
                    f"对举转折句较多（{len(contrast_hits)} 处 > 建议上限 {max_c}），请复查是否存在句式同构/模板化: {contrast_hits[:3]}",
                )
            )

    # 8. New Yorker profile analytical jargon leak
    if flags.get("check_narrative_jargon"):
        body_low = doc.raw_body.lower()
        for term in FORBIDDEN_NARRATIVE_JARGON:
            if term.lower() in body_low:
                issues.append(Issue("blocker", "NARRATIVE_JARGON", "body", f"特稿正文泄漏分析术语: 「{term}」"))

    # 9. XHS dining-table engineering jargon & textbook listicle
    if flags.get("check_dining_table_jargon"):
        for p_idx, para in enumerate(doc.paragraphs, 1):
            scrubbed = _strip_quoted_examples(para)
            if not scrubbed:
                continue
            for term in DINING_TABLE_JARGON:
                if term in scrubbed:
                    issues.append(Issue("blocker", "DINING_TABLE_JARGON", f"P{p_idx}", f"出现自造工程黑话: 「{term}」"))

    if flags.get("check_textbook_listicle"):
        if _TEXTBOOK_LISTICLE_RE.search(doc.raw_body):
            issues.append(Issue("warning", "TEXTBOOK_LISTICLE", "body", "疑似“第一种/第二种/第三种”教材清单体"))

    max_mobile = int(flags.get("max_mobile_para_chars", 0))
    if max_mobile > 0:
        for p_idx, para in enumerate(doc.paragraphs, 1):
            if len(re.sub(r"\s+", "", para)) > max_mobile:
                issues.append(Issue("warning", "LONG_MOBILE_PARA", f"P{p_idx}", f"段落超 {max_mobile} 字，手机小屏建议拆段"))

    # 10. Commercial copy placeholders & ad-law checks
    if flags.get("check_placeholders"):
        for p_idx, para in enumerate(doc.paragraphs, 1):
            m = _PLACEHOLDER_RE.search(para)
            if m:
                issues.append(Issue("blocker", "UNRESOLVED_PLACEHOLDER", f"P{p_idx}", f"残留未填占位符: 「{m.group(0)}」"))

    if flags.get("check_ad_law"):
        for p_idx, para in enumerate(doc.paragraphs, 1):
            m = _AD_LAW_RE.search(para)
            if m:
                issues.append(Issue("warning", "AD_LAW_RISK", f"P{p_idx}", f"疑似广告法绝对化风险词: 「{m.group(0)}」"))

    # 11. Time conflict & weak ending (warnings)
    if flags.get("check_time_conflict"):
        m = _TIME_CONFLICT_RE.search(doc.raw_body)
        if m:
            issues.append(Issue("warning", "TIME_CONFLICT", "body", f"即时副词与日历时间混用: 「{m.group(0)}」"))

    if flags.get("check_weak_ending") and doc.paragraphs:
        last_p = doc.paragraphs[-1]
        m = _WEAK_ENDING_RE.search(last_p)
        if m:
            issues.append(Issue("warning", "WEAK_ENDING", f"P{len(doc.paragraphs)}", f"末段含收力词: 「{m.group(0)}」"))

    if flags.get("check_headings_ai_repeat") and doc.headings:
        all_h = [doc.title, *doc.headings]
        for kw in ("AI", "人工智能"):
            cnt = sum(kw in h for h in all_h)
            if cnt >= 4:
                issues.append(Issue("warning", "HEADING_TOPIC_REPEAT", "headings", f"「{kw}」出现在 {cnt} 个标题中"))

    # 12. Bureaucratic light-verb density (warning when >= 3 hits across body)
    if flags.get("check_light_verbs", True):
        lv_hits: list[str] = []
        for para in doc.paragraphs:
            scrubbed = _strip_quoted_examples(para)
            if not scrubbed:
                continue
            lv_hits.extend(_LIGHT_VERB_RE.findall(scrubbed))
        if len(lv_hits) >= 3:
            issues.append(
                Issue(
                    "warning",
                    "WEAK_LIGHT_VERB",
                    "body",
                    f"万能轻动词偏多（{len(lv_hits)} 处），建议压成实义动词: {lv_hits[:4]}",
                )
            )

    return doc, issues


def format_report(doc: DocParts, issues: list[Issue], profile_id: str) -> str:
    blockers = [i for i in issues if i.severity == "blocker"]
    warnings = [i for i in issues if i.severity == "warning"]
    chars = doc.body_chars
    lines = [
        f"[STATS] profile={profile_id} | {chars} chars | {len(doc.headings)} sections | "
        f"{len(doc.paragraphs)} paras | {len(doc.sentences)} sents | blockers={len(blockers)} warnings={len(warnings)}"
    ]
    for i in blockers:
        lines.append(f"[BLOCK] {i.code} ({i.location}): {i.message}")
    for i in warnings:
        lines.append(f"[WARN]  {i.code} ({i.location}): {i.message}")
    if not blockers and not warnings:
        lines.append("[PASS] Clean — 0 blockers, 0 warnings.")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="High-precision deterministic writing linter")
    parser.add_argument("draft", help="Path to draft .md or .html")
    parser.add_argument("--profile", default="nonfiction-compile", help="Genre profile id (default: nonfiction-compile)")
    parser.add_argument("--target-chars", type=int, help="XHS body character target (default 400, ±15%%)")
    parser.add_argument("--sources", nargs="*", default=[], help="Source files (auto-discovers in draft dir if omitted)")
    parser.add_argument("--forbid", default="", help="Optional 禁回清单.md path")
    parser.add_argument("--json", action="store_true", help="Output JSON instead of text")
    args = parser.parse_args(argv)

    try:
        draft_path = Path(args.draft).expanduser().resolve()
        if not draft_path.is_file():
            raise RuntimeError(f"Draft not found: {draft_path}")
        profile = load_profile(args.profile)
        if args.target_chars is not None:
            if args.target_chars <= 0 or "target_chars" not in profile.get("linter_flags", {}):
                parser.error("--target-chars requires xhs-note and a positive integer")
            profile["linter_flags"]["target_chars"] = args.target_chars
        sources = discover_sources(draft_path, args.sources)
        forbid_path = Path(args.forbid).expanduser().resolve() if args.forbid else None
        doc, issues = lint_document(draft_path, profile, sources=sources, forbid_path=forbid_path)
    except RuntimeError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    blockers = [i for i in issues if i.severity == "blocker"]
    if args.json:
        payload = {
            "profile": args.profile,
            "stats": {
                "chars": doc.body_chars,
                "sections": len(doc.headings),
                "paragraphs": len(doc.paragraphs),
                "sentences": len(doc.sentences),
                "blockers": len(blockers),
                "warnings": len([i for i in issues if i.severity == "warning"]),
            },
            "issues": [i.__dict__ for i in issues],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(format_report(doc, issues, args.profile))

    return 1 if blockers else 0


if __name__ == "__main__":
    raise SystemExit(main())

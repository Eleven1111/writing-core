#!/usr/bin/env python3
"""Structured Taste Ledger compiler and manager for writing-core.

Zero third-party dependencies; runs under `python3 -I`.

Subcommands:
  --build                         Compile taste.jsonl -> compiled/rules_<genre>.md
  --add --layer ... --genres ...  Append a new rejection rule to taste.jsonl
  --stats                         Print summary counts by genre/layer/severity
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
TASTE_PATH = ROOT / "taste.jsonl"
PROFILES_DIR = ROOT / "profiles"
COMPILED_DIR = ROOT / "compiled"

VALID_LAYERS = ("goal", "structure", "visual", "acceptance")
VALID_SEVERITIES = ("hard", "candidate")
VALID_RULE_TYPES = ("invariant", "craft_gate")


def load_profiles() -> dict[str, dict[str, Any]]:
    profiles: dict[str, dict[str, Any]] = {}
    for p in sorted(PROFILES_DIR.glob("*.json")):
        data = json.loads(p.read_text(encoding="utf-8"))
        profiles[data["id"]] = data
    return profiles


def load_taste_entries(path: Path = TASTE_PATH) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    entries: list[dict[str, Any]] = []
    for idx, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        s = line.strip()
        if not s:
            continue
        try:
            entries.append(json.loads(s))
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"Invalid JSON at {path}:{idx}: {exc}") from exc
    return entries


def _similarity_tokens(text: str) -> set[str]:
    clean = re.sub(r"[^\w\u4e00-\u9fff]+", "", text).lower()
    if len(clean) < 4:
        return {clean} if clean else set()
    return {clean[i : i + 3] for i in range(len(clean) - 2)}


def find_similar_candidates(new_rule: str, new_genres: list[str], existing: list[dict[str, Any]]) -> list[dict[str, Any]]:
    new_tok = _similarity_tokens(new_rule)
    if not new_tok:
        return []
    matches: list[dict[str, Any]] = []
    gset = set(new_genres)
    for item in existing:
        if not item.get("active", True):
            continue
        if not (gset & set(item.get("genres", []))):
            continue
        old_tok = _similarity_tokens(item.get("rule", ""))
        if not old_tok:
            continue
        overlap = len(new_tok & old_tok) / min(len(new_tok), len(old_tok))
        if overlap >= 0.45:
            matches.append(item)
    return matches


_STATUS_NOISE_RE = re.compile(r"（(?:unconfirmed|单次，未确认)[^）]*）")


def _clean_summary(text: str, max_len: int, keep_check: bool) -> str:
    """Compact rule text for compiled genre cards while stripping status boilerplate."""
    cleaned = re.sub(r"\s+", " ", text).strip()
    cleaned = _STATUS_NOISE_RE.sub("", cleaned).strip()
    if not keep_check:
        cleaned = cleaned.split("检验：")[0].strip()
    if len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 3] + "..."
    return cleaned


def build_compiled_views(
    entries: list[dict[str, Any]],
    profiles: dict[str, dict[str, Any]],
    out_dir: Path = COMPILED_DIR,
) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}
    for gid, prof in sorted(profiles.items()):
        active = [
            e
            for e in entries
            if e.get("active", True) and (gid in e.get("genres", []) or "all" in e.get("genres", []))
        ]
        hard_inv = [
            e
            for e in active
            if e.get("rule_type", "invariant") == "invariant" and e.get("severity") == "hard"
        ]
        craft_gates = sorted(
            (e for e in active if e.get("rule_type") == "craft_gate"),
            key=lambda e: (0 if e.get("severity") == "hard" else 1, e["id"]),
        )
        cand_inv = [
            e
            for e in active
            if e.get("rule_type", "invariant") == "invariant" and e.get("severity") != "hard"
        ]

        lines: list[str] = [
            f"# {prof['name']}（`{gid}`）品味精简规则卡",
            "",
            f"> 由 `taste.jsonl` 自动编译；Gate B 模式：`{', '.join(prof.get('gate_b_modes', []))}`；正向样本见 `{prof.get('exemplar', '')}`。",
            "",
            "## 底座硬门禁（Profile Hard Rules）",
        ]
        lines.extend(f"- {r}" for r in prof.get("hard_rules", []))
        for key, title in (("preferences", "写作偏好"), ("techniques", "可选技法（可不用）")):
            if prof.get(key):
                lines.extend(["", f"## {title}"])
                lines.extend(f"- {r}" for r in prof[key])

        lines.extend(
            [
                "",
                "## 自明与精准四维标尺（详参 `references/precision-protocol.md`）",
                "- **零悬空解码**：术语、引号词、隐喻与用典须在当前语境下 1 秒一步解码出所指与判断；解码卡壳即补前置事实跳板或落回实指。",
                "- **高判低落（L4→L1）**：L4 空洞大词禁裸奔；任何 L3 抽象判断须在同段/紧邻句内落到 L2 可观测行为或 L1 物理物件与数字。",
                "- **动词中心与断言边界**：消灭万能轻动词（进行/予以+抽象名词），压成实义动词；动词力度与证据边界严丝合缝（读取≠泄露、绕过≠攻破），跨界意象保持单一物理同源。",
                "- **修辞双层增益**：成语、用典、隐喻、对举不搞一刀切禁用，但须比白话多赚「压缩力 / 画面温度 / 结构呼应」中至少两项；换白话零损失即删。",
            ]
        )

        lines.extend(["", f"## 【底线】跨任务已确认硬规（{len(hard_inv)} 条，违反即阻断）"])
        if hard_inv:
            for e in hard_inv:
                summary = _clean_summary(e["rule"], 190, keep_check=True)
                lines.append(f"- **[{e['id']}｜{e['layer']}｜{e['date']}]** {summary}")
        else:
            lines.append("- （暂无新增条目，守住底座硬门禁即可）")

        lines.extend(["", f"## 【修辞准入门槛】禁滥用、不禁善用（{len(craft_gates)} 条；达标即亮点）"])
        if craft_gates:
            for e in craft_gates:
                summary = _clean_summary(e["rule"], 190, keep_check=True)
                sev_tag = "【硬门槛】" if e.get("severity") == "hard" else ""
                lines.append(f"- {sev_tag}[{e['id']}｜{e['layer']}｜{e['date']}] {summary}")
        else:
            lines.append("- （无）")

        lines.extend(["", f"## 【单次/候选】速查（{len(cand_inv)} 条；完整原文见 `taste.jsonl`）"])
        if cand_inv:
            for e in cand_inv:
                summary = _clean_summary(e["rule"], 110, keep_check=False)
                lines.append(f"- [{e['id']}｜{e['layer']}｜{e['date']}] {summary}")
        else:
            lines.append("- （无）")

        out_path = out_dir / f"rules_{gid}.md"
        out_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
        written[gid] = out_path
    return written


def add_entry(
    *,
    layer: str,
    genres: list[str],
    rule: str,
    trigger: str,
    scope: str = "",
    severity: str = "candidate",
    rule_type: str = "invariant",
    date_str: str | None = None,
    path: Path = TASTE_PATH,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if layer not in VALID_LAYERS:
        raise ValueError(f"layer must be one of {VALID_LAYERS}, got {layer!r}")
    if severity not in VALID_SEVERITIES:
        raise ValueError(f"severity must be one of {VALID_SEVERITIES}, got {severity!r}")
    if rule_type not in VALID_RULE_TYPES:
        raise ValueError(f"rule_type must be one of {VALID_RULE_TYPES}, got {rule_type!r}")
    existing = load_taste_entries(path)
    next_num = len(existing) + 1
    entry_id = f"T{next_num:03d}"
    similar = find_similar_candidates(rule, genres, existing)
    entry = {
        "id": entry_id,
        "date": date_str or dt.date.today().isoformat(),
        "layer": layer,
        "scope": scope or f"doc·{','.join(genres)}",
        "genres": genres,
        "severity": severity,
        "rule_type": rule_type,
        "rule": rule.strip(),
        "trigger": trigger.strip(),
        "active": True,
    }
    with path.open("a", encoding="utf-8") as fp:
        fp.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry, similar


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compile and manage writing-core taste.jsonl")
    parser.add_argument("--build", action="store_true", help="Compile taste.jsonl into compiled/rules_<genre>.md")
    parser.add_argument("--stats", action="store_true", help="Show taste.jsonl summary statistics")
    parser.add_argument("--add", action="store_true", help="Append a new rule entry to taste.jsonl")
    parser.add_argument("--layer", choices=VALID_LAYERS, help="Rejection layer")
    parser.add_argument("--genres", default="", help="Comma-separated profile IDs or 'all'")
    parser.add_argument("--scope", default="", help="Human-readable scope tag")
    parser.add_argument("--severity", choices=VALID_SEVERITIES, default="candidate")
    parser.add_argument("--rule-type", choices=VALID_RULE_TYPES, default="invariant")
    parser.add_argument("--rule", default="", help="Testable rule statement")
    parser.add_argument("--trigger", default="", help="User feedback trigger")
    parser.add_argument("--date", default=None, help="YYYY-MM-DD (default: today)")
    args = parser.parse_args(argv)

    profiles = load_profiles()

    if args.add:
        if not args.layer or not args.genres or not args.rule:
            print("[ERROR] --add requires --layer, --genres, and --rule", file=sys.stderr)
            return 2
        genres = [g.strip() for g in args.genres.split(",") if g.strip()]
        invalid = [g for g in genres if g != "all" and g not in profiles]
        if invalid:
            print(f"[ERROR] Unknown genre(s): {invalid}", file=sys.stderr)
            return 2
        entry, similar = add_entry(
            layer=args.layer,
            genres=genres,
            rule=args.rule,
            trigger=args.trigger or "user feedback",
            scope=args.scope,
            severity=args.severity,
            rule_type=args.rule_type,
            date_str=args.date,
        )
        print(f"[OK] Appended {entry['id']} to {TASTE_PATH}")
        if similar:
            ids = ", ".join(s["id"] for s in similar)
            print(f"[HINT] Similar active rule(s) found ({ids}) — consider promoting to 'hard' if triggered across a 2nd task.")
        if args.build:
            written = build_compiled_views(load_taste_entries(), profiles)
            print(f"[OK] Rebuilt {len(written)} compiled views.")
        return 0

    entries = load_taste_entries()
    if args.build:
        written = build_compiled_views(entries, profiles)
        for gid, p in sorted(written.items()):
            print(f"[OK] {gid:22s} -> {p.name} ({p.stat().st_size}B)")

    if args.stats or not (args.build or args.add):
        active = [e for e in entries if e.get("active", True)]
        inactive = [e for e in entries if not e.get("active", True)]
        by_layer = Counter(e["layer"] for e in entries)
        by_sev = Counter(e["severity"] for e in active)
        by_type = Counter(e.get("rule_type", "invariant") for e in active)
        print(
            f"[STATS] total={len(entries)} active={len(active)} inactive={len(inactive)} "
            f"layers={dict(by_layer)} severity={dict(by_sev)} rule_types={dict(by_type)}"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

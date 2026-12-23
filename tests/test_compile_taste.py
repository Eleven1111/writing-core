"""Tests for taste.jsonl migration and compiled rule views."""
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "compile_taste.py"


def test_taste_jsonl_has_at_least_63_entries_including_nov_and_dec():
    taste_file = ROOT / "taste.jsonl"
    lines = [l for l in taste_file.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lines) >= 63
    entries = [json.loads(l) for l in lines]
    for e in entries:
        assert e.get("rule_type") in {"invariant", "craft_gate"}, f"{e.get('id')} missing valid rule_type"
    by_id = {e["id"]: e for e in entries}
    assert by_id["T022"]["active"] is False
    assert by_id["T022"].get("superseded_by") == "T040"
    assert by_id["T040"]["rule_type"] == "craft_gate"

    joined = "\n".join(lines)
    assert "2026-11-04" in joined
    assert "2026-12-06" in joined
    assert "2026-12-10" in joined
    assert "T062" in joined
    assert "T063" in joined


def test_compile_taste_build_and_stats():
    res = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), "--build", "--stats"],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr
    assert "total=" in res.stdout
    assert "rule_types=" in res.stdout
    for prof in (
        "nonfiction-compile",
        "commentary",
        "news-report",
        "new-yorker-profile",
        "xhs-note",
        "commercial-copy",
        "viral-essay",
    ):
        compiled = ROOT / "compiled" / f"rules_{prof}.md"
        assert compiled.is_file()
        size = compiled.stat().st_size
        assert 200 < size <= 16000, f"{compiled.name} unexpected size {size}B"
        txt = compiled.read_text(encoding="utf-8")
        assert "自明与精准四维标尺" in txt

    nonfiction_rules = (ROOT / "compiled" / "rules_nonfiction-compile.md").read_text(encoding="utf-8")
    assert "修辞准入门槛" in nonfiction_rules
    xhs_rules = (ROOT / "compiled" / "rules_xhs-note.md").read_text(encoding="utf-8")
    assert "修辞准入门槛" in xhs_rules
    assert "情绪在场" in xhs_rules
    assert "语言精度" in xhs_rules
    assert "T028" in xhs_rules
    assert "T041" not in xhs_rules
    assert "T042" not in xhs_rules
    assert "T043" not in xhs_rules


def test_cues_and_essay_rule_levels():
    for name in [p.stem for p in (ROOT / "profiles").glob("*.json")] + ["craft-classics"]:
        rows = (ROOT / "cues" / f"{name}.txt").read_text(encoding="utf-8").splitlines()
        assert rows
        for row in rows:
            label, cue = row.split("｜", 1)
            assert label and 0 < len(cue) <= 90
    essay = (ROOT / "compiled" / "rules_essay.md").read_text(encoding="utf-8")
    hard, rest = essay.split("## 写作偏好")
    assert "不补造" in hard and "意象复现" not in hard
    assert "意象复现" in rest.split("## 可选技法")[1]


def test_podcast_evidence_is_required_but_delivery_is_optional():
    profile = json.loads((ROOT / "profiles/podcast-dialogue.json").read_text(encoding="utf-8"))
    rules = (ROOT / "compiled/rules_podcast-dialogue.md").read_text(encoding="utf-8")
    hard, rest = rules.split("## 写作偏好")
    preferred, rest = rest.split("## 可选技法")
    optional = rest.split("## 自明与精准")[0]
    for section, key in ((hard, "hard_rules"), (preferred, "preferences"), (optional, "techniques")):
        assert [line[2:] for line in section.splitlines() if line.startswith("- ")] == profile[key]
    assert "禁止虚构" in hard and "共同记忆" in hard
    assert "初步判断" in preferred and "初步判断" not in hard
    assert "改口" in optional and "分工" in optional

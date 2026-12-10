"""Tests for taste.jsonl migration and compiled rule views."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "compile_taste.py"


def test_taste_jsonl_has_at_least_63_entries_including_nov_and_dec():
    taste_file = ROOT / "taste.jsonl"
    lines = [l for l in taste_file.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lines) >= 63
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
        assert compiled.stat().st_size > 200
    xhs_rules = (ROOT / "compiled" / "rules_xhs-note.md").read_text(encoding="utf-8")
    assert "情绪在场" in xhs_rules
    assert "语言精度" in xhs_rules
    assert "T028" in xhs_rules
    assert "T041" not in xhs_rules
    assert "T042" not in xhs_rules
    assert "T043" not in xhs_rules

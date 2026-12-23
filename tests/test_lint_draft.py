"""Self-contained profile, mutation, and optional local-corpus tests for lint_draft.py."""
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
LINTER = ROOT / "scripts" / "lint_draft.py"


def _run_lint(draft: Path, profile: str, *extra: str) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, "-I", str(LINTER), str(draft), "--profile", profile, *extra]
    return subprocess.run(cmd, capture_output=True, text=True)


def test_clean_samples_across_profiles_pass_with_zero_warnings(tmp_path: Path):
    src = tmp_path / "信源原文.txt"
    src.write_text(
        'OpenAI published a research post on Thursday stating: '
        '"Our evaluation framework measures agent reliability across real codebases."',
        encoding="utf-8",
    )

    samples = {
        "nonfiction-compile": (
            "# AI 进办公室，先卡住的是管理层\n\n"
            "2026年12月10日周四，OpenAI 在新文章里公布了一组内部评测结果。\n\n"
            "文章原话写道：「Our evaluation framework measures agent reliability across real codebases.」\n\n"
            "## 写报告的人先被替代\n\n"
            "工程团队发现，日常进度汇总和跨组对齐消耗了最多管理时间。\n",
            ["--sources", str(src)],
        ),
        "new-yorker-profile": (
            "# 晚到的那通电话\n\n"
            "二十岁那年他在实验室走廊把实验本合上，决定转去做底层编译器。\n\n"
            "朋友后来回忆，那晚楼道灯坏了一半，两人站在楼梯口聊到凌晨两点。\n",
            [],
        ),
        "xhs-note": (
            "# 别再让 AI 硬凑 15 字短句了\n\n"
            "前两天盯完一版短片剧本，我看着台词差点笑出声——两个同事在工位碰头，开口却像念会议纪要。\n\n"
            "## 先撤字数限制，再摆物件\n\n"
            "把桌上空纸箱和旧电脑写清楚，人物自然会把不需要的背景省掉。\n",
            ["--target-chars", "70"],
        ),
        "commercial-copy": (
            "# 桌面无线充电底座\n\n"
            "连续工作八小时后，机身表面温度维持在三十六度左右，金属底座稳稳贴合桌面。\n\n"
            "如果你的桌面经常同时放两台设备，双线圈独立供电能省掉一半拔插次数。\n",
            [],
        ),
    }

    for profile, (content, extra) in samples.items():
        draft = tmp_path / f"{profile}.md"
        draft.write_text(content, encoding="utf-8")
        res = _run_lint(draft, profile, *extra)
        assert res.returncode == 0, f"{profile} failed:\n{res.stdout}\n{res.stderr}"
        assert "[PASS]" in res.stdout


def test_optional_local_corpus_regression():
    corpus_env = os.environ.get("WRITING_CORE_CORPUS_DIR", "").strip()
    if not corpus_env:
        pytest.skip("Set WRITING_CORE_CORPUS_DIR to run external corpus regression")
    corpus_dir = Path(corpus_env).expanduser()
    drafts = sorted(corpus_dir.glob("*/稿3_润色.md"))
    assert drafts, f"No */稿3_润色.md found under {corpus_dir}"
    total_warnings = 0
    for d in drafts:
        res = _run_lint(d, "nonfiction-compile")
        assert res.returncode == 0, f"{d.parent.name} failed:\n{res.stdout}\n{res.stderr}"
        total_warnings += sum(1 for ln in res.stdout.splitlines() if ln.startswith("[WARN]"))
    assert total_warnings / len(drafts) <= 1.5


def test_mutation_1_fabricated_quote_blocked(tmp_path: Path):
    src = tmp_path / "信源原文.txt"
    src.write_text("他说：「我们的测试结果显示模型十分安全。」", encoding="utf-8")
    draft = tmp_path / "draft.md"
    draft.write_text("# 标题\n\n他说：「公司承认所有安全测试全部彻底失效了。」\n", encoding="utf-8")
    res = _run_lint(draft, "nonfiction-compile", "--sources", str(src))
    assert res.returncode == 1
    assert "UNVERIFIED_QUOTE" in res.stdout


def test_mutation_2_wrong_weekday_blocked(tmp_path: Path):
    draft = tmp_path / "draft.md"
    # 2026-12-10 is Thursday (周四), not 周一
    draft.write_text("# 标题\n\n2026年12月10日周一，发布会正式开始。\n", encoding="utf-8")
    res = _run_lint(draft, "nonfiction-compile")
    assert res.returncode == 1
    assert "WRONG_WEEKDAY" in res.stdout


def test_mutation_3_forbid_return_blocked(tmp_path: Path):
    forbid = tmp_path / "禁回清单.md"
    forbid.write_text('- "不介意的东西" → 已改"它不嫌烦"\n', encoding="utf-8")
    draft = tmp_path / "draft.md"
    draft.write_text("# 标题\n\n这是一个不介意的东西，会一直工作。\n", encoding="utf-8")
    res = _run_lint(draft, "nonfiction-compile", "--forbid", str(forbid))
    assert res.returncode == 1
    assert "FORBIDDEN_RETURN" in res.stdout


def test_mutation_4_new_yorker_jargon_blocked(tmp_path: Path):
    draft = tmp_path / "profile.md"
    draft.write_text("# 人物\n\n他的核心生成机制体现了极强的大五人格特征。\n", encoding="utf-8")
    res = _run_lint(draft, "new-yorker-profile")
    assert res.returncode == 1
    assert "NARRATIVE_JARGON" in res.stdout


def test_mutation_5_ai_slop_blocked(tmp_path: Path):
    draft = tmp_path / "draft.md"
    draft.write_text("# 标题\n\n这不仅是一次技术升级，更是命运的齿轮开始全面赋能生态。\n", encoding="utf-8")
    res = _run_lint(draft, "nonfiction-compile")
    assert res.returncode == 1
    assert "AI_SLOP" in res.stdout


def test_mutation_6_high_attribution_ratio_blocked(tmp_path: Path):
    draft = tmp_path / "draft.md"
    sents = "\n\n".join(
        [
            "他说这个方案可行。",
            "他说团队需要更多时间。",
            "公司表示预算充足。",
            "他认为明年会更好。",
            "今天天气不错。",
        ]
    )
    draft.write_text("# 标题\n\n" + sents + "\n", encoding="utf-8")
    res = _run_lint(draft, "commentary")
    assert res.returncode == 1
    assert "HIGH_ATTR_RATIO" in res.stdout


def test_mutation_7_xhs_dining_table_jargon_blocked(tmp_path: Path):
    draft = tmp_path / "xhs.md"
    draft.write_text("# 标题\n\n今天我们用哑铃型工作流解决尺度污染问题。\n", encoding="utf-8")
    res = _run_lint(draft, "xhs-note")
    assert res.returncode == 1
    assert "DINING_TABLE_JARGON" in res.stdout


def test_mutation_8_commercial_placeholder_blocked(tmp_path: Path):
    draft = tmp_path / "copy.md"
    draft.write_text("# 主打文案\n\n连续弯折 {待补：实测次数} 后依然完好。\n", encoding="utf-8")
    res = _run_lint(draft, "commercial-copy")
    assert res.returncode == 1
    assert "UNRESOLVED_PLACEHOLDER" in res.stdout


def test_mutation_9_cheap_internet_slang_blocked(tmp_path: Path):
    draft = tmp_path / "xhs.md"
    draft.write_text("# 标题\n\n看到那句回复我差点替自己脚趾抠地。\n", encoding="utf-8")
    res = _run_lint(draft, "xhs-note")
    assert res.returncode == 1
    assert "AI_SLOP" in res.stdout


def test_benign_control_passes_cleanly(tmp_path: Path):
    draft = tmp_path / "clean.md"
    draft.write_text(
        "# 为什么软件不会消失\n\n"
        "2026年12月10日周四，工程师在办公室与同事讨论了被误解的需求。\n\n"
        "比如写文案时，有人喜欢用反例「命运的齿轮」来提醒自己别偷懒。\n",
        encoding="utf-8",
    )
    res = _run_lint(draft, "new-yorker-profile")
    assert res.returncode == 0, res.stdout


def test_contrasts_above_limit_warn_not_block(tmp_path: Path):
    draft = tmp_path / "contrasts.md"
    draft.write_text(
        "# 标题\n\n"
        "这不是工具问题而是流程问题。\n\n"
        "并非技术不行而是组织太慢。\n\n"
        "与其空喊口号不如先跑一轮。\n\n"
        "不怕模型犯错怕的是无人验收。\n",
        encoding="utf-8",
    )
    res = _run_lint(draft, "nonfiction-compile")
    assert res.returncode == 0, res.stdout
    assert "[WARN]  TOO_MANY_CONTRASTS" in res.stdout


def test_everyday_word_paibanbiao_not_blocked_in_xhs(tmp_path: Path):
    draft = tmp_path / "xhs_ok.md"
    draft.write_text(
        "# 周末值班再也不混乱\n\n"
        "以前每次群里发排班表，大家都要来回翻半天聊天记录。\n",
        encoding="utf-8",
    )
    res = _run_lint(draft, "xhs-note", "--target-chars", "24")
    assert res.returncode == 0, res.stdout
    assert "[PASS]" in res.stdout


def test_light_verb_threshold_warn_only_at_three_or_more(tmp_path: Path):
    quiet = tmp_path / "lv_quiet.md"
    quiet.write_text(
        "# 标题\n\n"
        "团队先对系统进行优化，再由值班人员予以回复。\n",
        encoding="utf-8",
    )
    res_q = _run_lint(quiet, "nonfiction-compile")
    assert res_q.returncode == 0, res_q.stdout
    assert "WEAK_LIGHT_VERB" not in res_q.stdout

    noisy = tmp_path / "lv_noisy.md"
    noisy.write_text(
        "# 标题\n\n"
        "团队先对系统进行优化，接着对结果进行评估，最后予以回复。\n",
        encoding="utf-8",
    )
    res_n = _run_lint(noisy, "nonfiction-compile")
    assert res_n.returncode == 0, res_n.stdout
    assert "[WARN]  WEAK_LIGHT_VERB" in res_n.stdout


@pytest.mark.parametrize("size,expected", [(339, 1), (340, 0), (460, 0), (461, 1), (560, 1)])
def test_xhs_body_range(tmp_path, size, expected):
    draft = tmp_path / "note.md"
    draft.write_text("# 标题\n## 小节\n" + "字 " * (size - 1) + "。", encoding="utf-8")
    result = _run_lint(draft, "xhs-note")
    assert result.returncode == expected
    assert ("BODY_LENGTH" in result.stdout) == bool(expected)


def test_xhs_custom_target(tmp_path):
    draft = tmp_path / "note.html"
    draft.write_text("<h1>标题</h1><p>" + "字" * 100 + "</p>", encoding="utf-8")
    for target, code in [(87, 0), (86, 1), (117, 0), (118, 1), (0, 2), (-1, 2)]:
        result = _run_lint(draft, "xhs-note", "--target-chars", str(target), "--json")
        assert result.returncode == code, result.stdout
    assert _run_lint(draft, "essay").returncode == 0
    assert _run_lint(draft, "essay", "--target-chars", "400").returncode == 2


def test_help_shows_xhs_tolerance_without_a_draft():
    result = subprocess.run(
        [sys.executable, "-I", str(LINTER), "--help"], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    assert "--target-chars" in result.stdout
    assert "±15%" in result.stdout and "±15%%" not in result.stdout

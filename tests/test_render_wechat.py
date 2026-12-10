"""Full 9x10 + paper matrix verification for render_wechat.py."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
RENDERER = ROOT / "scripts" / "render_wechat.py"
TOKENS = json.loads((ROOT / "assets" / "wechat_design_tokens.json").read_text(encoding="utf-8"))

sys.path.insert(0, str(ROOT / "scripts"))
import render_wechat  # noqa: E402


def _load_optional_external_checker():
    checker_env = os.environ.get("WECHAT_CHECKER_PATH", "").strip()
    if not checker_env:
        return None
    checker_path = Path(checker_env).expanduser()
    if not checker_path.is_file():
        return None
    spec = importlib.util.spec_from_file_location("check_wechat_html", checker_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


EXTERNAL_CHECKER = _load_optional_external_checker()


SAMPLE_MD = """# 测试主标题：为什么确定性排版更稳

这是一段包含==重点高亮==、**粗体关键词**、`inline_code` 与 *斜体* 的正常正文。在真实的微信公众号写作里，正文通常由多段完整清晰的现代白话组成，每一段都在推进一个具体的事实或判断，而不是靠大模型手动抄写几百个内联样式标签来碰运气。

## 01 第一节标题

> 这里是一段引用内容，用来验证块级引用兼容性。只要模板和配色令牌结构化沉淀下来，渲染过程就应该是零成本、零幻觉的确定性编译，把所有推理预算留给前面的选题、结构与文字质感本身。

- 列表项一：要点说明与实际场景对照，确保列表组件在微信编辑器粘贴后仍然保持清晰缩进与间距。
- 列表项二：补充说明与边界约束，所有最内层文字节点均由编译器自动补齐属性，不靠人工逐行检查。

:::card 核心结论
这是一张信息卡片，里面也有**加粗强调**。把确定性工作全部剥离给脚本以后，排版耗时从几十秒降到零点零五秒，而且彻底消除标签不平衡或样式丢失的问题。
:::

:::stat
91 | 矩阵组合
0 | 报错数量
:::

:::compare
L: 旧方案靠模型手拼
R: 新方案靠编译器直出
:::

![配图说明](https://example.com/a.png)

```python
print("hello wechat")
```

**最后一句是短促有力的豹尾。**
"""


def test_all_91_theme_style_combinations_pass_audit():
    themes = list(TOKENS["themes"].keys())
    styles = [s for s in TOKENS["styles"].keys() if s != "paper"]
    combos = [(t, s) for t in themes for s in styles] + [("paper-songti", "paper")]
    assert len(combos) == 91

    for theme_id, style_id in combos:
        html_out = render_wechat.render_markdown(
            SAMPLE_MD,
            theme_id=theme_id,
            style_id=style_id,
            meta="编译｜测试作者",
            source_md="> 信源：本地回归集",
        )
        errs = render_wechat.audit_rendered_html(html_out, SAMPLE_MD)
        assert errs == [], f"Built-in audit failed for {theme_id} x {style_id}: {errs}"
        if EXTERNAL_CHECKER is not None:
            ext_errs = EXTERNAL_CHECKER.audit_html(html_out, source_text=SAMPLE_MD)
            assert ext_errs == [], f"External audit failed for {theme_id} x {style_id}: {ext_errs}"
        assert "<h1" not in html_out, f"Default should suppress H1 in body ({theme_id} x {style_id})"
        assert "<title>测试主标题：为什么确定性排版更稳</title>" in html_out


def test_keep_h1_and_brand_color_and_mutation_no_leaf(tmp_path: Path):
    in_md = tmp_path / "doc.md"
    out_html = tmp_path / "out.html"
    in_md.write_text(SAMPLE_MD, encoding="utf-8")

    res = subprocess.run(
        [
            sys.executable, "-I", str(RENDERER), str(in_md),
            "--out", str(out_html),
            "--brand-color", "#3b82f6",
            "--style", "soft-card",
            "--keep-h1",
        ],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr
    rendered = out_html.read_text(encoding="utf-8")
    assert "<h1 " in rendered
    assert render_wechat.audit_rendered_html(rendered, SAMPLE_MD) == []
    if EXTERNAL_CHECKER is not None:
        assert EXTERNAL_CHECKER.audit_html(rendered, source_text=SAMPLE_MD) == []

    # Mutation check: strip leaf="" -> built-in (and external) auditor MUST fail
    mutated = rendered.replace(' leaf=""', "")
    mut_errs = render_wechat.audit_rendered_html(mutated, SAMPLE_MD)
    assert any("leaf" in e for e in mut_errs)
    if EXTERNAL_CHECKER is not None:
        ext_mut_errs = EXTERNAL_CHECKER.audit_html(mutated, source_text=SAMPLE_MD)
        assert any("leaf" in e for e in ext_mut_errs)

---
name: writing-core
description: "统一写作内核（Writing OS）：按文体按需加载精简规则与正向金样本，提供高精确定性自检 lint_draft.py、结构化品味账本 compile_taste.py 与确定性公众号 HTML 编译器 render_wechat.py。"
license: MIT
---

# Writing Core（四层写作操作系统底座）

> 目标：**正向金样本拉高上限，确定性脚本守住底线，双闸单轮快速收敛。**

## 1. 文体路由与按需加载（长文件按 ≤5 KB 分段读取）

动笔前只加载所选 `compiled/rules_<profile>.md`。C 法先查看提示标签（示例见下），选最贴题的一行，流畅优先，不逐项打卡。不合适可跳过。完整 `exemplars/` 仅在明确要求或写后复查最弱一处时读取，不照抄原句。用户指定原版 C 法时，改从完整样本自选一张并转述约 90 字，跳过短提示。两种方式的[小样本对照](evaluations/pr2.md)未显示短提示普遍占优。

```sh
# 以随笔为例。只列标签，再按行取一条提示
awk -F '｜' '{print NR, $1}' cues/essay.txt
sed -n '4p' cues/essay.txt
```

| `profile` | 适用场景 | Gate B 模式 | 领域前端 |
|---|---|---|---|
| `nonfiction-compile` | X 推文/外文研究观点白描编译 | B1 事实逻辑 + B2 冷读 | `miaobishenghua` |
| `commentary` | 公司/CEO 声明、报告、论战评论体 | B1 事实逻辑 + B2 冷读 | `miaobishenghua` |
| `news-report` | 新闻报道、事故扩写 | B1 事实逻辑 + B2 冷读 | `miaobishenghua` |
| `new-yorker-profile` | 《纽约客》人物特稿 / 故事体非虚构 | B1 事实逻辑 + B2 冷读 | `public-figure-profiler` |
| `xhs-note` | 小红书实战干货笔记（禁走 B1/老推敲） | **仅 B2 冷读，字数优先** | `xhs-note` |
| `commercial-copy` | 品牌宣言、Tagline、电商转化长短文 | **仅 B2 金鱼窗冷读** | `mc-copy` |
| `viral-essay` | 自媒体爆款评论体 B1–B10（仅用户明说） | B1 + B2 | `miaobishenghua` |
| `essay` | 散文与个人随笔 | B1 事实逻辑 + B2 冷读 | — |
| `podcast-dialogue` | 播客对谈稿 | B1 事实逻辑 + B2 冷读 | — |

## 1.5 自明与精准标尺（底线 vs 修辞准入门槛）

详参 [`references/precision-protocol.md`](references/precision-protocol.md)：
- **`invariant`（硬底线）**：事实溯源、禁止悬空解码（遮住原文仍懂）、L3 抽象判断必落 L2/L1 锚点、动词力度不越证据边界、禁物理失配动宾与混喻。
- **`craft_gate`（修辞准入门槛）**：成语、用典、隐喻、对举**禁滥用、不禁善用**——比白话多赚「压缩力 / 画面温度 / 结构呼应」中至少两项且一秒解码即放行；零增益套话直接删除。
- **经典技法**可改从 `cues/craft-classics.txt` 取一条，不叠加。小红书写后查作者语气用 `exemplars/xhs-author.md`，查平台结构用 `exemplars/xhs-note.md`。

## 2. 动笔前 1 页紧凑契约（≤2 KB）

散文允许自由结构，不强制情绪弧、分节或豹尾金句。小红书契约另记目标字数，默认 400，非默认值传给 lint 的 `--target-chars`。

1. **选题来源**：外部事件用一手抓包；原创/日更从“摩擦三元组”选题，禁写工作流水账。
2. **4 行契约**：`目标读者` / `划停理由` / `读后位移` / `红队挑刺（最可能被喷的点与对策）`。
3. **叙事引擎 + 情绪弧**：选定叙事引擎并写清 1 行情绪弧（开头情绪 → 中段转折情绪 → 结尾带走的情绪），每节同时标明 `读者状态` 与 `情绪节拍`（同批候选不得重复引擎）。
4. **3 个高杠杆位置多透镜竞优**：只对**主标题、开头前 2 句、豹尾金句**用不同中文视角（直给压缩 / 大白话 / 陌生化反差 / 前后对照 / 冷幽默机锋）各写 1 版请用户一次拍板。被否方案写入本目录 `禁回清单.md`。

## 3. 黑盒 CLI（零依赖，直接运行 `python3 -I`）

脚本均位于本仓库 `scripts/` 目录：

1. **高精确定性检查（0.1s）**：
   ```bash
   python3 -I scripts/lint_draft.py <稿件.md|.html> --profile <profile> [--sources f1 f2 ...]
   ```
   退出码 `1` 表示存在事实无源、错星期、禁回清单复活、AI slop 或文体违禁阻断项。

2. **确定性公众号 HTML 编译（0.1s，替代手写 HTML）**：
   ```bash
   python3 -I scripts/render_wechat.py <稿件.md> --out <输出.html> --theme <主题> --style <风格> [--meta "..."] [--source-box 信源框.md] [--keep-h1]
   ```
   支持 9 套主题（`fresh-green`, `tech-blue`, `business-gold`, `vivid-orange`, `elegant-purple`, `china-red`, `blush-pink`, `minimal-mono`, `paper-songti`）× 11 种风格（含 `soft-card`, `swiss`, `editorial`, `landing`, `paper` 等），自动补齐 `<span leaf="">` 与内联样式并内置自检。

3. **品味账本维护（`/wrap` 时调用）**：
   ```bash
   python3 -I scripts/compile_taste.py --add --layer <layer> --genres <g1,g2> --rule "..." --trigger "..." --build
   ```

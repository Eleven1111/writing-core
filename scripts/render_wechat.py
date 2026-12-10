#!/usr/bin/env python3
"""Deterministic WeChat Official Account inline-HTML compiler for writing-core.

Unifies:
  - 9 themes + custom --brand-color HSL derivation
  - 11 visual styles (soft-card, neo-brutalism, vaporwave, swiss, guofeng,
    retro-terminal, memphis, editorial, soft-gradient, landing, paper)
  - WeChat editor paste-safety (inline styles on every element, <span leaf=""> on
    all innermost text spans, no <style>/id=/forbidden CSS, H1 in <title> by default)
  - Built-in strict HTML self-audit (zero external dependencies; runs under python3 -I)

Usage:
  python3 -I render_wechat.py <input.md> --out <output.html>
      [--theme fresh-green] [--style soft-card] [--brand-color #HEX]
      [--meta "副标题/作者"] [--source-box 信源框.md] [--keep-h1] [--no-audit]
"""
from __future__ import annotations

import argparse
import colorsys
import html as html_lib
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parent.parent
TOKENS_PATH = ROOT / "assets" / "wechat_design_tokens.json"

ALLOWED_CLASSES = {"rich_pages", "wxw-img", "_135editor"}
FORBIDDEN_CSS_RE = re.compile(r"(?i)(?:^|;)\s*(position|transform)\s*:")
FLOAT_CSS_RE = re.compile(r"(?i)(?:^|;)\s*float\s*:")
WECHAT_FOOTER = (
    '<p style="display: none;"><br/></p>'
    '<section class="_135editor"><mp-style-type data-value="3"></mp-style-type></section>'
    '<p><br/></p>'
)


def derive_brand_theme(hex_color: str) -> dict[str, Any]:
    h_str = hex_color.lstrip("#")
    if len(h_str) != 6:
        raise RuntimeError(f"Invalid --brand-color hex: {hex_color}")
    r, g, b = (int(h_str[i : i + 2], 16) for i in (0, 2, 4))
    hue, lit, sat = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)

    def _to_hex(h: float, l: float, s: float) -> str:
        rr, gg, bb = colorsys.hls_to_rgb(h, max(0.0, min(1.0, l)), max(0.0, min(1.0, s)))
        return f"#{int(round(rr * 255)):02x}{int(round(gg * 255)):02x}{int(round(bb * 255)):02x}"

    darker = _to_hex(hue, max(0.18, lit - 0.15), sat)
    return {
        "name": f"定制({hex_color})",
        "primary": f"#{h_str.lower()}",
        "text": "#1e293b",
        "heading": "#0f172a",
        "hl_bg": _to_hex(hue, 0.90, min(1.0, sat * 0.9)),
        "hl_text": darker,
        "soft_bg": _to_hex(hue, 0.97, min(1.0, sat * 0.85)),
        "card_text": darker,
        "muted": "#475569",
        "border": "#cbd5e0",
        "shadow_rgb": f"{r},{g},{b}",
        "page_bg": "#ffffff",
    }


def resolve_palette(tokens: dict[str, Any], theme_id: str, style_id: str, brand_color: str | None) -> tuple[dict[str, Any], dict[str, Any]]:
    if style_id not in tokens["styles"]:
        raise RuntimeError(f"Unknown style {style_id!r}. Available: {list(tokens['styles'])}")
    style_cfg = tokens["styles"][style_id]
    if brand_color:
        palette = derive_brand_theme(brand_color)
    elif "exclusive_palette" in style_cfg:
        palette = dict(style_cfg["exclusive_palette"])
    else:
        if theme_id not in tokens["themes"]:
            raise RuntimeError(f"Unknown theme {theme_id!r}. Available: {list(tokens['themes'])}")
        palette = dict(tokens["themes"][theme_id])
    if "override" in style_cfg and not brand_color:
        palette.update(style_cfg["override"])
    return palette, style_cfg


def leaf(text: str, style: str = "") -> str:
    if style:
        return f'<span leaf="" style="{style}">{text}</span>'
    return f'<span leaf="">{text}</span>'


def render_inline(raw: str, palette: dict[str, Any], style_id: str, on_dark: bool = False) -> str:
    """Escape HTML and apply ==highlight==, **bold**, *italic*, `code` with leaf="" spans."""
    escaped = html_lib.escape(raw, quote=False)

    # Inline code first (placeholder tokens to protect inner syntax)
    placeholders: list[str] = []

    def _stash(html_frag: str) -> str:
        idx = len(placeholders)
        placeholders.append(html_frag)
        return f"\x00PH{idx}\x00"

    code_bg = "rgba(255,255,255,0.12)" if on_dark else palette["soft_bg"]
    code_fg = "#e6edf3" if on_dark else palette["hl_text"]
    escaped = re.sub(
        r"`([^`\n]+)`",
        lambda m: _stash(
            f'<code style="font-family:Menlo,Consolas,monospace;font-size:13px;background:{code_bg};color:{code_fg};padding:2px 6px;border-radius:4px;">{leaf(m.group(1))}</code>'
        ),
        escaped,
    )

    # ==highlight==
    if style_id == "swiss":
        hl_style = "color:#e60012;font-weight:700;"
    elif style_id == "neo-brutalism":
        hl_style = f"background:{palette['hl_bg']};padding:2px 6px;color:#000000;border:2px solid #000000;font-weight:700;"
    else:
        hl_style = f"background:{palette['hl_bg']};padding:2px 7px;color:{palette['hl_text']};border-radius:4px;font-weight:700;"

    escaped = re.sub(
        r"==(.+?)==",
        lambda m: _stash(f'<span leaf="" style="{hl_style}">{m.group(1)}</span>'),
        escaped,
    )

    # **bold**
    bold_color = "#ffffff" if on_dark else palette["hl_text"]
    if style_id == "paper":
        escaped = re.sub(
            r"\*\*(.+?)\*\*",
            lambda m: _stash(f'<span leaf="" style="font-weight:700;">{m.group(1)}</span>'),
            escaped,
        )
    else:
        escaped = re.sub(
            r"\*\*(.+?)\*\*",
            lambda m: _stash(f'<span leaf="" style="color:{bold_color};font-weight:700;">{m.group(1)}</span>'),
            escaped,
        )

    # *italic*
    escaped = re.sub(
        r"\*(.+?)\*",
        lambda m: _stash(f'<em style="font-style:italic;">{leaf(m.group(1))}</em>'),
        escaped,
    )

    # Split remaining plain text vs stashed tags so every text run sits inside <span leaf="">
    parts = re.split(r"(\x00PH\d+\x00)", escaped)
    out: list[str] = []
    for p in parts:
        if not p:
            continue
        if p.startswith("\x00PH") and p.endswith("\x00"):
            idx = int(p[3:-1])
            out.append(placeholders[idx])
        else:
            out.append(leaf(p))
    return "".join(out)


def _base_p_style(palette: dict[str, Any], style_cfg: dict[str, Any], style_id: str, on_dark: bool = False) -> str:
    ff = style_cfg["font_sans"]
    color = "rgba(255,255,255,0.82)" if on_dark else palette["text"]
    if style_id == "paper":
        return f"font-family:{ff};font-size:16px;line-height:2.0;color:{color};margin:0 0 18px;"
    if style_id == "landing":
        return f"font-family:{ff};font-size:16px;line-height:1.7;color:{color};margin:0 0 18px;letter-spacing:0;"
    mb = "24px" if style_id == "swiss" else "20px"
    return f"font-family:{ff};font-size:15px;line-height:2.05;color:{color};margin:0 0 {mb};text-align:justify;letter-spacing:0.3px;"


def _render_h2(text: str, sec_idx: int, palette: dict[str, Any], style_cfg: dict[str, Any], style_id: str) -> str:
    fh = style_cfg["font_head"]
    fs = style_cfg["font_sans"]
    inline_txt = leaf(html_lib.escape(text, quote=False))
    if style_id == "paper":
        return (
            f'<h2 style="font-family:{fh};font-size:20px;line-height:1.5;font-weight:700;'
            f'margin:36px 0 14px;padding-left:12px;border-left:4px solid {palette["primary"]};'
            f'color:{palette["heading"]};">{inline_txt}</h2>'
        )
    if style_id == "neo-brutalism":
        return (
            f'<section style="margin:44px 0 22px;padding:16px 18px;background:{palette["hl_bg"]};'
            f'border:3px solid #000000;box-shadow:5px 5px 0 #000000;box-sizing:border-box;">'
            f'<h2 style="font-family:{fh};font-size:21px;font-weight:700;color:#000000;margin:0;line-height:1.3;">{inline_txt}</h2></section>'
        )
    if style_id == "vaporwave":
        return (
            f'<section style="margin:44px 0 22px;padding:20px 18px;'
            f'background:linear-gradient(135deg,#ff71ce 0%,#b967ff 55%,#01cdfe 100%);'
            f'border-radius:12px;box-shadow:6px 6px 0 rgba(1,205,254,0.35);box-sizing:border-box;">'
            f'<h2 style="font-family:{fh};font-size:21px;font-weight:700;color:#ffffff;margin:0 0 6px;line-height:1.3;">{inline_txt}</h2>'
            f'<p style="font-family:{fs};font-size:11px;color:#ffe6f7;margin:0;letter-spacing:3px;">{leaf("SECTION " + f"{sec_idx:02d}")}</p></section>'
        )
    if style_id == "swiss":
        return (
            f'<section style="margin:48px 0 22px;box-sizing:border-box;">'
            f'<span style="display:block;width:40px;height:4px;background:#e60012;margin-bottom:12px;"></span>'
            f'<h2 style="font-family:{fh};font-size:22px;font-weight:700;color:#111827;margin:0;line-height:1.4;">{inline_txt}</h2></section>'
        )
    if style_id == "retro-terminal":
        return (
            f'<section style="margin:44px 0 20px;padding:16px 18px;background:#0d1117;border:1px solid #30363d;border-radius:6px;box-sizing:border-box;">'
            f'<h2 style="font-family:{fh};font-size:21px;font-weight:700;color:#33ff66;margin:0;line-height:1.4;">{leaf("$ " + html_lib.escape(text, quote=False))}</h2></section>'
        )
    if style_id == "editorial":
        return (
            f'<section style="margin:56px 0 24px;text-align:center;box-sizing:border-box;">'
            f'<p style="font-family:{fs};font-size:12px;color:{palette["muted"]};margin:0 0 8px;letter-spacing:4px;">{leaf(f"CHAPTER {sec_idx:02d}")}</p>'
            f'<h2 style="font-family:{fh};font-size:23px;font-weight:700;color:{palette["heading"]};margin:0;line-height:1.45;">{inline_txt}</h2>'
            f'<span style="display:inline-block;width:32px;height:1px;background:{palette["heading"]};margin-top:14px;"></span></section>'
        )
    if style_id == "soft-gradient":
        return (
            f'<section style="margin:48px 0 22px;padding:20px 18px;'
            f'background:linear-gradient(135deg,{palette["primary"]} 0%,{palette["hl_text"]} 100%);'
            f'border-radius:16px;box-shadow:0 12px 28px rgba({palette["shadow_rgb"]},0.22);box-sizing:border-box;">'
            f'<h2 style="font-family:{fh};font-size:21px;font-weight:700;color:#ffffff;margin:0;line-height:1.35;">{inline_txt}</h2></section>'
        )
    if style_id == "landing":
        return (
            f'<section style="margin:44px 0 18px;box-sizing:border-box;">'
            f'<p style="font-family:{fs};font-size:12px;font-weight:600;color:{palette["primary"]};margin:0 0 6px;letter-spacing:2px;">{leaf(f"PART {sec_idx:02d}")}</p>'
            f'<h2 style="font-family:{fh};font-size:24px;font-weight:700;color:{palette["heading"]};margin:0;line-height:1.3;letter-spacing:-0.5px;">{inline_txt}</h2></section>'
        )
    if style_id == "guofeng":
        cn_nums = ("壹", "贰", "叁", "肆", "伍", "陆", "柒", "捌", "玖", "拾")
        num_lbl = cn_nums[sec_idx - 1] if 1 <= sec_idx <= len(cn_nums) else str(sec_idx)
        return (
            f'<section style="margin:48px 0 22px;box-sizing:border-box;">'
            f'<p style="font-family:{fh};font-size:12px;color:{palette["border"]};margin:0 0 6px;letter-spacing:3px;">{leaf(f"◆ {num_lbl} ◆")}</p>'
            f'<h2 style="font-family:{fh};font-size:22px;font-weight:700;color:{palette["heading"]};margin:0;line-height:1.45;border-left:4px solid {palette["primary"]};padding-left:12px;">{inline_txt}</h2></section>'
        )
    # soft-card / memphis
    radius = "20px 4px 20px 4px" if style_id == "memphis" else style_cfg["radius"]
    border = "3px solid #1a1a1a" if style_id == "memphis" else f"border-left:5px solid {palette['primary']}"
    border_css = f"border:{border};" if style_id == "memphis" else f"{border};"
    shadow = (
        f"box-shadow:5px 5px 0 {palette['hl_bg']};"
        if style_id == "memphis"
        else f"box-shadow:0 4px 16px rgba({palette['shadow_rgb']},0.10);"
    )
    return (
        f'<section style="margin:48px 0 22px;padding:18px 18px;background:{palette["soft_bg"]};'
        f'border-radius:{radius};{border_css}{shadow}box-sizing:border-box;">'
        f'<h2 style="font-family:{fh};font-size:21px;font-weight:700;color:{palette["heading"]};margin:0;line-height:1.35;">{inline_txt}</h2></section>'
    )


def _render_h3(text: str, palette: dict[str, Any], style_cfg: dict[str, Any]) -> str:
    fh = style_cfg["font_head"]
    return (
        f'<h3 style="font-family:{fh};font-size:17px;font-weight:700;color:{palette["heading"]};'
        f'margin:36px 0 14px;line-height:1.4;border-left:4px solid {palette["primary"]};padding-left:12px;">'
        f'{leaf(html_lib.escape(text, quote=False))}</h3>'
    )


def _render_card(title: str, body_lines: list[str], kind: str, palette: dict[str, Any], style_cfg: dict[str, Any], style_id: str) -> str:
    fs = style_cfg["font_sans"]
    fh = style_cfg["font_head"]
    is_dark = style_id == "retro-terminal"
    bg = "#0d1117" if is_dark else palette["soft_bg"]
    fg = "#e6edf3" if is_dark else palette["card_text"]
    radius = style_cfg["radius"]
    if style_id == "swiss":
        box_css = f"background:#ffffff;border-top:1px solid #111827;border-bottom:1px solid {palette['border']};padding:20px 4px;margin:28px 0;"
    elif style_id == "neo-brutalism":
        box_css = "background:#ffffff;border:3px solid #000000;box-shadow:5px 5px 0 #000000;padding:20px 18px;margin:28px 0;"
    elif style_id == "soft-gradient":
        box_css = f"background:linear-gradient(135deg,{palette['soft_bg']} 0%,#ffffff 100%);border:1px solid rgba({palette['shadow_rgb']},0.25);border-radius:16px;box-shadow:0 12px 28px rgba({palette['shadow_rgb']},0.12);padding:22px 18px;margin:28px 0;"
    elif style_id == "memphis":
        box_css = f"background:#ffffff;border:3px solid #1a1a1a;border-radius:20px 4px 20px 4px;box-shadow:6px 6px 0 #ffd23f;padding:20px 18px;margin:28px 0;"
    else:
        box_css = f"background:{bg};border-radius:{radius};border:1px solid {palette['border']};padding:20px 18px;margin:28px 0;"

    inner: list[str] = []
    if kind == "quote":
        txt = " ".join(body_lines)
        q_size = "20px" if style_id == "editorial" else "18px"
        inner.append(
            f'<p style="font-family:{fh};font-size:{q_size};font-weight:700;color:{"#ffffff" if is_dark else palette["heading"]};line-height:1.8;margin:0;text-align:center;">'
            f'{render_inline(txt, palette, style_id, on_dark=is_dark)}</p>'
        )
        if title:
            inner.append(f'<p style="font-family:{fs};font-size:12px;color:{palette["muted"]};margin:8px 0 0;text-align:center;">{leaf("—— " + html_lib.escape(title))}</p>')
    elif kind == "stat":
        items = [ln.strip() for ln in body_lines if ln.strip()]
        w = max(22, int(96 / max(len(items), 1)))
        cols = []
        for it in items:
            if "|" in it:
                val, lbl = (x.strip() for x in it.split("|", 1))
            else:
                val, lbl = it, ""
            cols.append(
                f'<section style="display:inline-block;width:{w}%;vertical-align:top;text-align:center;">'
                f'<p style="font-family:{fh};font-size:28px;font-weight:700;color:{palette["primary"]};margin:0;line-height:1.2;">{leaf(html_lib.escape(val))}</p>'
                f'<p style="font-family:{fs};font-size:12px;color:{palette["muted"]};margin:6px 0 0;">{leaf(html_lib.escape(lbl))}</p></section>'
            )
        return f'<section style="{box_css}text-align:center;box-sizing:border-box;">{"".join(cols)}</section>'
    elif kind == "compare":
        left_lines = [l for l in body_lines if not l.startswith("R:")]
        right_lines = [l[2:].strip() for l in body_lines if l.startswith("R:")]
        l_txt = "<br/>".join(render_inline(l.lstrip("L:").strip(), palette, style_id, on_dark=is_dark) for l in left_lines)
        r_txt = "<br/>".join(render_inline(l, palette, style_id, on_dark=is_dark) for l in right_lines)
        return (
            f'<section style="{box_css}box-sizing:border-box;">'
            f'<section style="display:inline-block;width:48%;vertical-align:top;padding-right:2%;box-sizing:border-box;">'
            f'<p style="font-family:{fs};font-size:14px;line-height:1.8;color:{fg};margin:0;">{l_txt}</p></section>'
            f'<section style="display:inline-block;width:48%;vertical-align:top;padding-left:2%;border-left:1px solid {palette["border"]};box-sizing:border-box;">'
            f'<p style="font-family:{fs};font-size:14px;line-height:1.8;color:{fg};margin:0;">{r_txt}</p></section></section>'
        )
    else:
        if title:
            inner.append(
                f'<p style="font-family:{fs};font-size:13px;font-weight:700;color:{palette["primary"]};margin:0 0 8px;letter-spacing:1px;">'
                f'{leaf(html_lib.escape(title))}</p>'
            )
        for i, ln in enumerate(body_lines):
            mb = "0" if i == len(body_lines) - 1 else "10px"
            inner.append(
                f'<p style="font-family:{fs};font-size:15px;line-height:1.9;color:{fg};margin:0 0 {mb};text-align:justify;" align="justify">'
                f'{render_inline(ln, palette, style_id, on_dark=is_dark)}</p>'
            )
    return f'<section style="{box_css}box-sizing:border-box;">{"".join(inner)}</section>'


def _render_source_box(source_md: str, palette: dict[str, Any], style_cfg: dict[str, Any]) -> str:
    fs = style_cfg["font_sans"]
    lines = [re.sub(r"^>\s?", "", l).strip() for l in source_md.splitlines()]
    lines = [l for l in lines if l and l not in ("**信源**", "信源", "**信源框**")]
    joined = "<br/>".join(leaf(html_lib.escape(l)) for l in ["信源"] + lines)
    return (
        f'<p style="font-family:{fs};font-size:12px;line-height:1.8;color:{palette["muted"]};'
        f'margin:32px 0 0;padding-top:12px;border-top:1px solid {palette["border"]};">{joined}</p>'
    )


def render_markdown(
    md_text: str,
    *,
    theme_id: str = "fresh-green",
    style_id: str = "soft-card",
    brand_color: str | None = None,
    meta: str = "",
    source_md: str = "",
    keep_h1: bool = False,
) -> str:
    tokens = json.loads(TOKENS_PATH.read_text(encoding="utf-8"))
    palette, style_cfg = resolve_palette(tokens, theme_id, style_id, brand_color)
    fs = style_cfg["font_sans"]
    fh = style_cfg["font_head"]

    # Strip optional YAML frontmatter
    body = re.sub(r"\A---\n.*?\n---\n", "", md_text, flags=re.S)
    lines = body.splitlines()

    doc_title = "文章"
    parts: list[str] = []
    sec_idx = 0
    i = 0
    # Pre-scan first H1 and detect final paragraph index
    blocks_raw: list[tuple[str, Any]] = []
    while i < len(lines):
        ln = lines[i]
        s = ln.strip()
        if not s:
            i += 1
            continue
        if s.startswith(":::"):
            kind_title = s[3:].strip()
            k_parts = kind_title.split(None, 1)
            kind = k_parts[0] if k_parts else "card"
            b_title = k_parts[1] if len(k_parts) > 1 else ""
            buf: list[str] = []
            i += 1
            while i < len(lines) and lines[i].strip() != ":::":
                if lines[i].strip():
                    buf.append(lines[i].strip())
                i += 1
            i += 1
            blocks_raw.append(("directive", (kind, b_title, buf)))
            continue
        if s.startswith("```"):
            buf = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1
            blocks_raw.append(("code", "\n".join(buf)))
            continue
        if s.startswith("# ") and doc_title == "文章":
            doc_title = s[2:].strip()
            blocks_raw.append(("h1", doc_title))
            i += 1
            continue
        if s.startswith("## "):
            blocks_raw.append(("h2", s[3:].strip()))
            i += 1
            continue
        if s.startswith("### "):
            blocks_raw.append(("h3", s[4:].strip()))
            i += 1
            continue
        if s.startswith("> "):
            qbuf = [s[2:].strip()]
            i += 1
            while i < len(lines) and lines[i].strip().startswith(">"):
                qbuf.append(lines[i].strip().lstrip(">").strip())
                i += 1
            blocks_raw.append(("blockquote", " ".join(qbuf)))
            continue
        if re.match(r"^!\[([^\]]*)\]\(([^)]+)\)$", s):
            m = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)$", s)
            assert m
            blocks_raw.append(("img", (m.group(1), m.group(2))))
            i += 1
            continue
        if s in ("---", "***"):
            blocks_raw.append(("hr", ""))
            i += 1
            continue
        if re.match(r"^(?:[-*+]|\d+\.)\s+", s):
            lbuf = []
            while i < len(lines) and re.match(r"^(?:[-*+]|\d+\.)\s+", lines[i].strip()):
                lbuf.append(lines[i].strip())
                i += 1
            blocks_raw.append(("list", lbuf))
            continue
        # Paragraph (collect consecutive non-empty plain lines)
        pbuf = [s]
        i += 1
        while i < len(lines):
            nx = lines[i].strip()
            if not nx or nx.startswith(("#", ">", "```", ":::", "---", "***", "![")) or re.match(r"^(?:[-*+]|\d+\.)\s+", nx):
                break
            pbuf.append(nx)
            i += 1
        blocks_raw.append(("p", " ".join(pbuf)))

    # Find last paragraph block for tail styling
    last_p_idx = max((idx for idx, (bt, _) in enumerate(blocks_raw) if bt == "p"), default=-1)
    first_h1_seen = False

    for idx, (bt, val) in enumerate(blocks_raw):
        if bt == "h1":
            if not first_h1_seen:
                first_h1_seen = True
                if keep_h1:
                    parts.append(
                        f'<h1 style="font-family:{fh};font-size:24px;line-height:1.45;font-weight:700;'
                        f'margin:0 0 12px;color:{palette["heading"]};">{leaf(html_lib.escape(val))}</h1>'
                    )
                if meta:
                    parts.append(
                        f'<p style="font-family:{fs};font-size:13px;color:{palette["muted"]};margin:0 0 24px;">'
                        f'{leaf(html_lib.escape(meta))}</p>'
                    )
            else:
                sec_idx += 1
                parts.append(_render_h2(val, sec_idx, palette, style_cfg, style_id))
        elif bt == "h2":
            sec_idx += 1
            parts.append(_render_h2(val, sec_idx, palette, style_cfg, style_id))
        elif bt == "h3":
            parts.append(_render_h3(val, palette, style_cfg))
        elif bt == "hr":
            parts.append(
                f'<section style="margin:36px 0;text-align:center;">'
                f'<p style="font-family:{fs};font-size:14px;color:{palette["border"]};margin:0;letter-spacing:4px;">{leaf("• • •")}</p></section>'
            )
        elif bt == "img":
            alt, url = val
            img_r = "20px" if style_id == "landing" else style_cfg["radius"]
            parts.append(
                f'<section style="margin:24px 0;text-align:center;">'
                f'<img src="{html_lib.escape(url)}" alt="{html_lib.escape(alt)}" class="rich_pages wxw-img" '
                f'style="max-width:100% !important;height:auto;border-radius:{img_r};display:block;margin:0 auto;" />'
                + (
                    f'<p style="font-family:{fs};font-size:12px;color:{palette["muted"]};margin:8px 0 0;text-align:center;">{leaf(html_lib.escape(alt))}</p>'
                    if alt
                    else ""
                )
                + "</section>"
            )
        elif bt == "code":
            parts.append(
                f'<pre style="background:#0d1117;color:#e6edf3;padding:16px;border-radius:8px;overflow-x:auto;'
                f'font-family:Menlo,Consolas,monospace;font-size:13px;line-height:1.6;margin:24px 0;">'
                f'<code>{leaf(html_lib.escape(val))}</code></pre>'
            )
        elif bt == "blockquote":
            parts.append(
                f'<section style="margin:24px 0;padding:14px 16px;border-left:4px solid {palette["primary"]};'
                f'background:{palette["soft_bg"]};border-radius:0 8px 8px 0;box-sizing:border-box;">'
                f'<p style="font-family:{fs};font-size:15px;line-height:1.9;color:{palette["card_text"]};margin:0;">'
                f'{render_inline(val, palette, style_id)}</p></section>'
            )
        elif bt == "list":
            items_html = []
            for li_i, li in enumerate(val):
                mb = "0" if li_i == len(val) - 1 else "10px"
                items_html.append(
                    f'<li style="font-family:{fs};font-size:15px;line-height:1.9;color:{palette["text"]};margin:0 0 {mb};">'
                    f'{render_inline(li, palette, style_id)}</li>'
                )
            parts.append(f'<ul style="margin:0 0 20px;padding-left:20px;">{"".join(items_html)}</ul>')
        elif bt == "directive":
            kind, b_title, buf = val
            parts.append(_render_card(b_title, buf, kind, palette, style_cfg, style_id))
        elif bt == "p":
            is_tail = idx == last_p_idx and val.startswith("**") and val.endswith("**")
            is_quote_para = val[:1] in ('"', "“", "「") and val[-1:] in ('"', "”", "」")
            if is_tail:
                clean_tail = val.strip("*").strip()
                parts.append(
                    f'<p style="font-family:{fh};font-size:18px;line-height:1.95;font-weight:700;'
                    f'color:{palette["primary"]};margin:28px 0 18px;">{leaf(html_lib.escape(clean_tail))}</p>'
                )
            elif is_quote_para and style_id == "paper":
                parts.append(
                    f'<p style="font-family:{fs};font-size:16px;line-height:2.0;margin:8px 0 24px;'
                    f'padding:12px 16px;background:{palette["soft_bg"]};border-left:3px solid {palette["primary"]};'
                    f'color:{palette["text"]};">{render_inline(val, palette, style_id)}</p>'
                )
            else:
                p_style = _base_p_style(palette, style_cfg, style_id)
                parts.append(f'<p style="{p_style}">{render_inline(val, palette, style_id)}</p>')

    if meta and not first_h1_seen:
        parts.insert(
            0,
            f'<p style="font-family:{fs};font-size:13px;color:{palette["muted"]};margin:0 0 24px;">'
            f'{leaf(html_lib.escape(meta))}</p>',
        )

    if source_md.strip():
        parts.append(_render_source_box(source_md, palette, style_cfg))

    pad = "0" if style_id == "landing" else "32px 20px"
    wrap_style = (
        f"max-width:680px;margin:0 auto;background:{palette['page_bg']};padding:{pad};"
        f"font-family:{fs};box-sizing:border-box;"
    )
    inner_doc = "\n".join(parts)
    return (
        "<!doctype html>\n"
        '<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{html_lib.escape(doc_title)}</title>\n</head>\n"
        f'<body style="margin:0;padding:0;background:{palette["page_bg"]};">\n'
        f'<section style="{wrap_style}">\n{inner_doc}\n</section>\n'
        f"{WECHAT_FOOTER}\n</body>\n</html>\n"
    )


class _SelfAuditor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.errors: list[str] = []
        self.span_stack: list[dict[str, Any]] = []
        self.text_chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        line, _ = self.getpos()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        t = tag.lower()
        if t in {"style", "script"}:
            self.errors.append(f"L{line}: forbidden <{t}>")
        if "id" in attr_map:
            self.errors.append(f"L{line}: forbidden id= on <{t}>")
        if "class" in attr_map and attr_map["class"].strip():
            bad = [c for c in attr_map["class"].split() if c not in ALLOWED_CLASSES and not c.startswith("js_")]
            if bad:
                self.errors.append(f"L{line}: non-reserved class {bad}")
        style = attr_map.get("style", "")
        if style:
            if FORBIDDEN_CSS_RE.search(style):
                self.errors.append(f"L{line}: forbidden CSS position/transform")
            if t != "span" and FLOAT_CSS_RE.search(style):
                self.errors.append(f"L{line}: forbidden float on <{t}>")
        if t == "img":
            cls_set = set(attr_map.get("class", "").split())
            if not {"rich_pages", "wxw-img"}.issubset(cls_set) or "max-width" not in style.lower():
                self.errors.append(f"L{line}: <img> missing WeChat attributes")
        if t == "span":
            if self.span_stack:
                self.span_stack[-1]["has_child"] = True
            self.span_stack.append({"line": line, "has_leaf": "leaf" in attr_map, "has_child": False, "text": []})

    def handle_data(self, data: str) -> None:
        self.text_chunks.append(data)
        if self.span_stack and data.strip():
            self.span_stack[-1]["text"].append(data.strip())

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "span" and self.span_stack:
            info = self.span_stack.pop()
            if info["text"] and not info["has_child"] and not info["has_leaf"]:
                self.errors.append(f"L{info['line']}: innermost text span missing leaf=\"\"")


def audit_rendered_html(html_text: str, source_md: str) -> list[str]:
    auditor = _SelfAuditor()
    auditor.feed(html_text)
    errors = list(auditor.errors)
    src_clean = re.sub(r"```.*?```|:::\w*[^\n]*|==|[#>*_`~\[\]()\-|]", "", source_md, flags=re.S)
    src_len = len(re.sub(r"\s+", "", src_clean))
    out_len = len(re.sub(r"\s+", "", "".join(auditor.text_chunks)))
    if src_len > 0 and out_len / src_len < 0.90:
        errors.append(f"Retention {out_len}/{src_len} < 90%")
    for tag in ("p", "h2", "section"):
        open_cnt = len(re.findall(rf"<{tag}(?=[\s>])", html_text))
        close_cnt = len(re.findall(rf"</{tag}>", html_text))
        if open_cnt != close_cnt:
            errors.append(f"Unbalanced <{tag}> tags ({open_cnt} vs {close_cnt})")
    return errors


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic WeChat inline-HTML compiler")
    parser.add_argument("input", help="Input Markdown file")
    parser.add_argument("--out", required=True, help="Output HTML file")
    parser.add_argument("--theme", default="fresh-green", help="Theme id (default: fresh-green)")
    parser.add_argument("--style", default="soft-card", help="Style id (default: soft-card)")
    parser.add_argument("--brand-color", default=None, help="Optional #RRGGBB custom brand color")
    parser.add_argument("--meta", default="", help="Optional subtitle/byline below H1")
    parser.add_argument("--source-box", default="", help="Optional 信源框.md file")
    parser.add_argument("--keep-h1", action="store_true", help="Render first H1 inside body (default: title only)")
    parser.add_argument("--no-audit", action="store_true", help="Skip built-in HTML self-audit")
    args = parser.parse_args(argv)

    try:
        in_path = Path(args.input).expanduser().resolve()
        if not in_path.is_file():
            raise RuntimeError(f"Input file not found: {in_path}")
        md_text = in_path.read_text(encoding="utf-8")
        source_md = ""
        if args.source_box:
            sb = Path(args.source_box).expanduser().resolve()
            if not sb.is_file():
                raise RuntimeError(f"Source box file not found: {sb}")
            source_md = sb.read_text(encoding="utf-8")
        html_out = render_markdown(
            md_text,
            theme_id=args.theme,
            style_id=args.style,
            brand_color=args.brand_color,
            meta=args.meta,
            source_md=source_md,
            keep_h1=args.keep_h1,
        )
        out_path = Path(args.out).expanduser().resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(html_out, encoding="utf-8")
        if not args.no_audit:
            errs = audit_rendered_html(html_out, md_text)
            if errs:
                print(f"[FAIL] HTML self-audit failed: {errs}", file=sys.stderr)
                return 1
        print(f"[PASS] Rendered {out_path} (theme={args.theme}, style={args.style}, {len(html_out)}B)")
        return 0
    except RuntimeError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

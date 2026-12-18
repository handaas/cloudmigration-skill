#!/usr/bin/env python3
"""Institutional Word (.docx) Report Generator for `cloudmigration-skill`.

Features:
  - Dedicated Page-1 Institutional Executive Cover (Deep-Navy `#0F2744` Hero Banner,
    Gold Tag, Subtitle, Metadata Bar, and Core KPI Summary Table).
  - Embedded 2x Retina PNG Charts rasterized strictly in-memory from
    `deliver_cloud_topology.render_cloud_topology_html()` SVGs (ZERO `.html` on disk).
  - Rich, actionable sections: Cloud/IDC Spend & Architecture Layers, Live-Mined Public IP
    & CNAME Routing Attribution, ICP Domains / Website Tech Stack / SSL Certificate Health,
    IT Bidding (Buy vs Win Separation) & Planned Compute/R&D Projects, Mobile APP Portfolio
    Matrix & Risk/BD Action Plan, plus clean `附录一：口径与边界` & `附录二：指标口径与专业术语注释`
    (ZERO `数据问题发现以及处理方式`, ZERO raw `**` markdown markers, ZERO MCP/Skill meta leaks).
  - Designed to work seamlessly with `report_layout_flow.apply_institutional_docx_flow()`
    which injects colored one-sentence 「数据洞察」 right before Chapter 1.
"""
from __future__ import annotations

import html as _html
import io
import pathlib
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import docx
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor

from cloud_asset_model import build_cloud_asset_model
from deliver_cloud_topology import render_cloud_topology_html
from v2_visual_kit import DOMAIN_GLOSSARY, _extract_caliber, sanitize_scope_copy

# Institutional Color Palette
_COVER_BG = "0F2744"
_COVER_GOLD = "D4AF6A"
_NAVY = "0B3768"
_ACCENT = "0369A1"
_INK = "0F172A"
_SLATE = "334155"
_MUTED = "64748B"
_RISK = "B91C1C"
_WARN = "B45309"
_UP = "047857"

_LIGHT_BG = "E8F1FA"
_ZEBRA_BG = "F8FBFF"
_AMBER_BG = "FEF3C7"
_RED_BG = "FEE2E2"
_GREEN_BG = "ECFDF5"
_PANEL_BG = "F8FAFC"

_TONE_STYLE: Dict[str, Tuple[str, str]] = {
    "navy": (_NAVY, _LIGHT_BG),
    "accent": (_ACCENT, _LIGHT_BG),
    "warn": (_WARN, _AMBER_BG),
    "risk": (_RISK, _RED_BG),
    "ok": (_UP, _GREEN_BG),
}

# Single-pass semantic highlighter (7-class taxonomy, mirrors v2_visual_kit & bidding_docx)
_HL_TOKEN_RE = re.compile(
    r"(?P<tag>【[^】]{1,42}】)"
    r"|(?P<risk>已过期\s*\d[\d,]*\s*天|临期预警(?:（[^）]{1,18}）)?|单云集中|单云锁定|高关注|高风险|过期失效|拦截率\s*100(?:\.0)?%|异常值|HTTPS\s*中断|未测得)"
    r"|(?P<warn>中关注|近期关注|海外节点|混合云迁移窗口|公开性边界|统计口径分层|需人工复核|审慎核查|未具名归类)"
    r"|(?P<up>在期有效(?:（[^）]{1,18}）)?|当前活跃解析|高置信(?:（[^）]{1,18}）)?|招标（自采）|甲方自采招标|研发/算力相关|全量拉取|已核验)"
    r"|(?P<act>提前续证|备选二供|混合云弹性扩容|技术标前置对接|灾备架构对接|CDN\s*节点证书同步|精准破冰|重点跟进)"
    r"|(?P<kw>「[^」]{1,42}」)"
    r"|(?P<num>(?:CR[1-5]\s*约?\s*|约\s*)?\d[\d,]*(?:\.\d+)?(?:\s*(?:亿元|万元|亿|万|%|项|条|家|个|款|城|处|次|年|天|个月|台|MB|GB))|P[012](?:/P[12])?|\b20\d{2}-\d{2}-\d{2}\b|\bAS\d{3,7}\b)"
)

_HL_STYLE_MAP: Dict[str, Tuple[str, bool]] = {
    "tag": (_NAVY, True),
    "risk": (_RISK, True),
    "warn": (_WARN, True),
    "up": (_UP, True),
    "act": (_ACCENT, True),
    "kw": (_NAVY, True),
    "num": (_ACCENT, True),
}


def _clean_text(val: Any, default: str = "-") -> str:
    if val in (None, "", [], {}):
        return default
    if isinstance(val, (list, tuple)):
        parts = [str(x).strip() for x in val if x not in (None, "", [], {})]
        txt = "、".join(parts)
    else:
        txt = str(val)
    txt = sanitize_scope_copy(txt)
    # Strip any raw markdown bold/code markers so Word never leaks `**`
    txt = txt.replace("**", "").replace("`", "")
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt or default


def _set_east_asia_font(run, font_name: str = "PingFang SC") -> None:
    run.font.name = font_name
    r_pr = run._r.get_or_add_rPr()
    r_fonts = r_pr.find(qn("w:rFonts"))
    if r_fonts is None:
        r_fonts = OxmlElement("w:rFonts")
        r_pr.insert(0, r_fonts)
    r_fonts.set(qn("w:ascii"), font_name)
    r_fonts.set(qn("w:hAnsi"), font_name)
    r_fonts.set(qn("w:eastAsia"), font_name)


def _style_run(run, *, size: float = 9.0, bold: bool = False, color: str = _INK) -> None:
    _set_east_asia_font(run, "PingFang SC")
    run.font.size = Pt(size)
    run.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)


def _add_highlighted_runs(
    paragraph,
    text: Any,
    *,
    base_size: float = 9.0,
    base_color: str = _INK,
    base_bold: bool = False,
) -> None:
    clean = _clean_text(text, default="-")
    if clean == "-":
        _style_run(paragraph.add_run("-"), size=base_size, bold=base_bold, color=_MUTED)
        return
    pos = 0
    for m in _HL_TOKEN_RE.finditer(clean):
        if m.start() > pos:
            _style_run(
                paragraph.add_run(clean[pos : m.start()]),
                size=base_size,
                bold=base_bold,
                color=base_color,
            )
        grp = m.lastgroup or "num"
        hl_color, hl_bold = _HL_STYLE_MAP.get(grp, (_ACCENT, True))
        _style_run(
            paragraph.add_run(m.group(0)),
            size=base_size,
            bold=hl_bold,
            color=hl_color,
        )
        pos = m.end()
    if pos < len(clean):
        _style_run(
            paragraph.add_run(clean[pos:]),
            size=base_size,
            bold=base_bold,
            color=base_color,
        )


def _set_shading(cell, fill_hex: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    for old in tc_pr.findall(qn("w:shd")):
        tc_pr.remove(old)
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="{fill_hex}"/>')
    after_shd = {qn("w:noWrap"), qn("w:tcMar"), qn("w:textDirection"), qn("w:tcFitText"), qn("w:vAlign"), qn("w:hideMark")}
    for idx, child in enumerate(list(tc_pr)):
        if child.tag in after_shd:
            tc_pr.insert(idx, shd)
            return
    tc_pr.append(shd)


def _set_margins(cell, *, top: int = 70, bottom: int = 70, left: int = 95, right: int = 95) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    for old in tc_pr.findall(qn("w:tcMar")):
        tc_pr.remove(old)
    tc_mar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    after_mar = {qn("w:textDirection"), qn("w:tcFitText"), qn("w:vAlign"), qn("w:hideMark")}
    for idx, child in enumerate(list(tc_pr)):
        if child.tag in after_mar:
            tc_pr.insert(idx, tc_mar)
            return
    tc_pr.append(tc_mar)


def _insert_tbl_borders(tbl_pr, xml_str: str) -> None:
    for old in tbl_pr.findall(qn("w:tblBorders")):
        tbl_pr.remove(old)
    borders = parse_xml(xml_str)
    for idx, child in enumerate(list(tbl_pr)):
        if child.tag in (qn("w:shd"), qn("w:tblLayout"), qn("w:tblCellMar"), qn("w:tblLook")):
            tbl_pr.insert(idx, borders)
            return
    tbl_pr.append(borders)


def _set_table_borders(table, inner_color: str = "CBD5E1") -> None:
    _insert_tbl_borders(
        table._tbl.tblPr,
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="6" w:space="0" w:color="{_NAVY}"/>'
        '<w:left w:val="none"/>'
        f'<w:bottom w:val="single" w:sz="6" w:space="0" w:color="{_NAVY}"/>'
        '<w:right w:val="none"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{inner_color}"/>'
        f'<w:insideV w:val="single" w:sz="4" w:space="0" w:color="{inner_color}"/>'
        "</w:tblBorders>",
    )


def _set_box_borders(table, border_color: str = "CBD5E1", sz: int = 6) -> None:
    _insert_tbl_borders(
        table._tbl.tblPr,
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="{sz}" w:space="0" w:color="{border_color}"/>'
        f'<w:left w:val="single" w:sz="{sz}" w:space="0" w:color="{border_color}"/>'
        f'<w:bottom w:val="single" w:sz="{sz}" w:space="0" w:color="{border_color}"/>'
        f'<w:right w:val="single" w:sz="{sz}" w:space="0" w:color="{border_color}"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{border_color}"/>'
        f'<w:insideV w:val="single" w:sz="4" w:space="0" w:color="{border_color}"/>'
        "</w:tblBorders>",
    )


def _add_section_heading(doc: docx.Document, title: str, subtitle: str = "") -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    _style_run(p.add_run(title), size=12.0, bold=True, color=_NAVY)

    p_pr = p._p.get_or_add_pPr()
    p_bdr = parse_xml(
        f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="8" w:space="3" w:color="{_NAVY}"/></w:pBdr>'
    )
    p_pr.append(p_bdr)

    if subtitle:
        sp = doc.add_paragraph()
        sp.paragraph_format.space_before = Pt(0)
        sp.paragraph_format.space_after = Pt(5)
        sp.paragraph_format.keep_with_next = True
        _style_run(sp.add_run(_clean_text(subtitle, "")), size=8.5, color=_MUTED)


def _add_sub_heading(doc: docx.Document, title: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    _style_run(p.add_run(_clean_text(title, "")), size=10.0, bold=True, color=_ACCENT)


def _add_callout(doc: docx.Document, title: str, body: str, tone: str = "navy") -> None:
    bd_hex, bg_hex = _TONE_STYLE.get(tone, _TONE_STYLE["navy"])
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    _insert_tbl_borders(
        tbl._tbl.tblPr,
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="none"/><w:bottom w:val="none"/><w:right w:val="none"/>'
        f'<w:left w:val="single" w:sz="24" w:space="0" w:color="{bd_hex}"/>'
        "</w:tblBorders>",
    )
    row = tbl.rows[0]
    row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    c = row.cells[0]
    c.width = Cm(17.0)
    _set_shading(c, bg_hex)
    _set_margins(c, top=80, bottom=80, left=130, right=115)
    p0 = c.paragraphs[0]
    p0.paragraph_format.space_before = Pt(0)
    p0.paragraph_format.space_after = Pt(3)
    _style_run(p0.add_run(_clean_text(title)), size=9.5, bold=True, color=bd_hex)
    p1 = c.add_paragraph()
    p1.paragraph_format.space_before = Pt(0)
    p1.paragraph_format.space_after = Pt(0)
    p1.paragraph_format.line_spacing = 1.25
    _add_highlighted_runs(p1, body, base_size=8.8, base_color=_SLATE)
    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(4)


def _status_cell_style(txt: str) -> Optional[Tuple[str, str]]:
    if any(k in txt for k in ("高关注", "已过期", "临期预警", "红线", "阻断")):
        return (_RISK, _RED_BG)
    if any(k in txt for k in ("中关注", "近期关注", "异常", "海外")):
        return (_WARN, _AMBER_BG)
    if any(k in txt for k in ("在期有效", "当前活跃解析", "招标（自采）", "研发/算力相关")):
        return (_UP, _GREEN_BG)
    return None


def _add_table(
    doc: docx.Document,
    headers: Sequence[str],
    rows: Sequence[Sequence[Any]],
    widths_cm: Sequence[float],
    *,
    highlight_cols: Optional[set[int]] = None,
    status_cols: Optional[set[int]] = None,
) -> None:
    if not rows:
        return
    highlight_cols = highlight_cols or set()
    status_cols = status_cols or set()
    tbl = doc.add_table(rows=1 + len(rows), cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    _set_table_borders(tbl)

    hdr_row = tbl.rows[0]
    hdr_row._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    hdr_row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    for i, h in enumerate(headers):
        c = hdr_row.cells[i]
        c.width = Cm(widths_cm[i])
        _set_shading(c, _NAVY)
        _set_margins(c, top=70, bottom=70, left=80, right=80)
        c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        p = c.paragraphs[0]
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        _style_run(p.add_run(_clean_text(h)), size=8.5, bold=True, color="FFFFFF")

    for r_i, rv in enumerate(rows):
        row = tbl.rows[r_i + 1]
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        row_bg = _ZEBRA_BG if r_i % 2 == 1 else "FFFFFF"
        for c_i, val in enumerate(rv):
            c = row.cells[c_i]
            c.width = Cm(widths_cm[c_i])
            txt = _clean_text(val)
            st = _status_cell_style(txt) if c_i in status_cols else None
            _set_shading(c, st[1] if st else row_bg)
            _set_margins(c, top=55, bottom=55, left=80, right=80)
            c.vertical_alignment = WD_ALIGN_VERTICAL.TOP
            p = c.paragraphs[0]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.18
            if st:
                _style_run(p.add_run(txt), size=8.2, bold=True, color=st[0])
            elif c_i in highlight_cols:
                _add_highlighted_runs(p, txt, base_size=8.2, base_color=_INK, base_bold=(c_i == 0))
            else:
                _style_run(p.add_run(txt), size=8.2, bold=(c_i == 0), color=_INK if txt != "-" else _MUTED)

    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(4)


def _add_figure(doc: docx.Document, caption: str, png_bytes: bytes, subtitle: str = "") -> None:
    tbl = doc.add_table(rows=2, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    _set_box_borders(tbl, border_color="CBD5E1", sz=6)
    r0, r1 = tbl.rows[0], tbl.rows[1]
    r0._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    r1._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    c0, c1 = r0.cells[0], r1.cells[0]
    c0.width = c1.width = Cm(17.0)
    _set_shading(c0, _PANEL_BG)
    _set_margins(c0, top=60, bottom=60, left=105, right=105)
    p0 = c0.paragraphs[0]
    p0.paragraph_format.space_after = Pt(1 if subtitle else 0)
    p0.paragraph_format.keep_with_next = True
    _style_run(p0.add_run(_clean_text(caption)), size=9.0, bold=True, color=_NAVY)
    if subtitle:
        ps = c0.add_paragraph()
        ps.paragraph_format.space_before = Pt(0)
        ps.paragraph_format.space_after = Pt(0)
        ps.paragraph_format.keep_with_next = True
        _style_run(ps.add_run(_clean_text(subtitle, "")), size=7.8, color=_MUTED)

    _set_shading(c1, "FFFFFF")
    _set_margins(c1, top=75, bottom=75, left=75, right=75)
    p1 = c1.paragraphs[0]
    p1.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p1.paragraph_format.space_after = Pt(0)
    p1.add_run().add_picture(io.BytesIO(png_bytes), width=Cm(15.8))

    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(5)


def _add_cover_page(
    doc: docx.Document,
    *,
    subject: str,
    subtitle: str,
    gen_date: str,
    kpis: Sequence[Mapping[str, Any]],
) -> None:
    """Institutional Page-1 Cover: Deep-Navy `#0F2744` Hero Banner + Core KPI Strip."""
    tbl = doc.add_table(rows=2, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    _set_box_borders(tbl, border_color=_COVER_BG, sz=8)

    c0 = tbl.rows[0].cells[0]
    c0.width = Cm(17.0)
    _set_shading(c0, _COVER_BG)
    _set_margins(c0, top=420, bottom=360, left=260, right=260)

    p_tag = c0.paragraphs[0]
    p_tag.paragraph_format.space_after = Pt(14)
    _style_run(p_tag.add_run("企业上云消费与 IT 技术栈 · 专项决策报告"), size=10.0, bold=True, color=_COVER_GOLD)

    p_sub = c0.add_paragraph()
    p_sub.paragraph_format.space_after = Pt(10)
    _style_run(p_sub.add_run(_clean_text(subject)), size=20.0, bold=True, color="FFFFFF")

    p_t = c0.add_paragraph()
    p_t.paragraph_format.space_after = Pt(14)
    _style_run(p_t.add_run("云资产拓扑与 IT 技术栈深度分析专报"), size=14.0, bold=True, color="93C5FD")

    p_d = c0.add_paragraph()
    p_d.paragraph_format.space_after = Pt(0)
    p_d.paragraph_format.line_spacing = 1.3
    _style_run(p_d.add_run(_clean_text(subtitle)), size=9.5, color="CBD5E1")

    c1 = tbl.rows[1].cells[0]
    c1.width = Cm(17.0)
    _set_shading(c1, _PANEL_BG)
    _set_margins(c1, top=140, bottom=140, left=260, right=260)
    pm = c1.paragraphs[0]
    pm.paragraph_format.space_after = Pt(0)
    _style_run(
        pm.add_run(f"生成日期：{gen_date}   ｜   云架构分层 · 实时 IP 归属 · SSL 效期 · IT 招采核验   ｜   口径与边界详见文末附录"),
        size=8.6,
        color=_MUTED,
    )

    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(8)
    sp.paragraph_format.space_after = Pt(4)
    _style_run(sp.add_run("核心云资产与技术栈指标总览"), size=10.5, bold=True, color=_NAVY)

    if kpis:
        _add_table(
            doc,
            ["核心评估维度", "当前量化指标", "业务口径与资产覆盖说明"],
            [[k.get("label", "-"), k.get("value", "-"), k.get("hint", "-")] for k in kpis],
            [4.0, 4.4, 8.6],
            highlight_cols={1, 2},
        )

    doc.add_page_break()


def _extract_topology_svgs(topology_html: str) -> List[Tuple[str, str, str, str, int]]:
    """Extract (chart_id, title, subtitle, svg_markup, width_px) from in-memory topology HTML."""
    out: List[Tuple[str, str, str, str, int]] = []
    if not topology_html or "<svg" not in topology_html:
        return out
    for idx, m in enumerate(
        re.finditer(r'<div class="chart-card">([\s\S]*?)(<svg[\s\S]*?</svg>)', topology_html),
        start=1,
    ):
        head, svg = m.group(1), m.group(2)
        mt = re.search(r'<div class="panel-title"[^>]*>(?:<span>)?([^<]+)', head)
        msub = re.search(r'<div class="chart-sub"[^>]*>([^<]+)', head)
        title = _html.unescape(mt.group(1)).strip() if mt else f"云资产核心图表 {idx}"
        subtitle = _html.unescape(msub.group(1)).strip() if msub else ""
        out.append((f"cloud_fig_{idx}", title, subtitle, svg, 960))
    return out


from chart_evidence import bind_chart_sources, launch_chart_browser


@bind_chart_sources
def _rasterize_svgs_in_memory(items: Sequence[Tuple[str, str, int]]) -> Dict[str, bytes]:
    """Rasterize ECharts SVGs to 2x Retina PNG bytes strictly in memory via Playwright Chromium."""
    if not items:
        return {}
    blocks = [
        f'<div class="svg-wrap" id="svg_{i}" style="display:inline-block;background:#ffffff;padding:10px 12px;width:{int(w)}px;box-sizing:border-box;">{svg}</div>'
        for i, (_k, svg, w) in enumerate(items)
    ]
    doc_html = (
        "<!doctype html><html><head><meta charset='utf-8'><style>"
        "body{margin:0;padding:12px;background:#ffffff;font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei','Noto Sans CJK SC','Noto Sans SC','Source Han Sans SC','WenQuanYi Micro Hei',sans-serif;}"
        ".svg-wrap{margin-bottom:14px;}.svg-wrap svg{display:block;width:100%;height:auto;}"
        "</style></head><body>" + "".join(blocks) + "</body></html>"
    )
    png_map: Dict[str, bytes] = {}
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = launch_chart_browser(p)
        try:
            ctx = browser.new_context(viewport={"width": 1120, "height": 1400}, device_scale_factor=2)
            page = ctx.new_page()
            page.set_content(doc_html, wait_until="load")
            page.wait_for_timeout(120)
            for i, (k, _svg, _w) in enumerate(items):
                b = page.locator(f"#svg_{i}").screenshot(type="png")
                if b:
                    png_map[k] = b
        finally:
            browser.close()
    return png_map


def _tone_from_severity(sev: str) -> str:
    s = str(sev or "")
    if any(k in s for k in ("高风险", "阻断", "红线", "已过期")):
        return "risk"
    if any(k in s for k in ("高关注", "临期", "预警", "中关注")):
        return "warn"
    if any(k in s for k in ("优势", "在期有效", "活跃")):
        return "ok"
    return "accent"


def build_cloud_docx(
    payload: Mapping[str, Any],
    output_path: str | pathlib.Path,
    *,
    cockpit_html: str = "",
) -> pathlib.Path:
    """Build self-contained institutional Word report (.docx) for `cloudmigration-skill`."""
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    enabled_modules = ds.get("enabled_modules")
    enabled = enabled_modules if isinstance(enabled_modules, Mapping) else {}
    ext_on = bool(enabled.get("extended_enabled", True))
    deep_on = bool(enabled.get("deep_probe_enabled", False))
    forensics_data = core.get("cloud_forensics")
    forensics = forensics_data if isinstance(forensics_data, Mapping) else {}
    model = core.get("cloud_asset") or build_cloud_asset_model(payload, dry_run=bool(ds.get("dry_run")))

    subject = str(model.get("subject_name") or (payload.get("subject") or {}).get("enterprise") or "目标企业")
    gen_date = str(ds.get("generated_at") or model.get("generated_at") or "")[:10] or "-"

    # Render topology SVGs strictly in memory (ZERO .html files written to disk)
    in_mem_html = cockpit_html or render_cloud_topology_html(payload)
    svgs = _extract_topology_svgs(in_mem_html)
    png_map = _rasterize_svgs_in_memory([(cid, svg, w) for cid, _t, _sub, svg, w in svgs])

    # Map extracted charts by title keywords for inline chapter placement
    fig_by_slot: Dict[str, Tuple[str, str, str, bytes]] = {}
    used_cids: set[str] = set()
    for cid, ctitle, csub, _svg, _w in svgs:
        png = png_map.get(cid)
        if not png:
            continue
        if ("支出占比" in ctitle or "架构分层" in ctitle) and "spend" not in fig_by_slot:
            fig_by_slot["spend"] = (cid, ctitle, csub, png)
            used_cids.add(cid)
        elif "所属云商与运营商" in ctitle and "ip_isp" not in fig_by_slot:
            fig_by_slot["ip_isp"] = (cid, ctitle, csub, png)
            used_cids.add(cid)
        elif "部署城市" in ctitle and "ip_city" not in fig_by_slot:
            fig_by_slot["ip_city"] = (cid, ctitle, csub, png)
            used_cids.add(cid)
        elif "备案域名" in ctitle and "domain_trend" not in fig_by_slot:
            fig_by_slot["domain_trend"] = (cid, ctitle, csub, png)
            used_cids.add(cid)
    extra_figs = [
        (cid, ctitle, csub, png_map[cid])
        for cid, ctitle, csub, _svg, _w in svgs
        if cid not in used_cids and png_map.get(cid)
    ]

    doc = docx.Document()
    sec0 = doc.sections[0]
    sec0.page_width = Cm(21.0)
    sec0.page_height = Cm(29.7)
    sec0.top_margin = Cm(1.8)
    sec0.bottom_margin = Cm(1.8)
    sec0.left_margin = Cm(2.0)
    sec0.right_margin = Cm(2.0)
    sec0.different_first_page_header_footer = True

    p_hd = sec0.header.paragraphs[0]
    _style_run(p_hd.add_run(f"{subject} · 云资产拓扑与 IT 技术栈深度分析专报"), size=8.0, color=_MUTED)
    p_ft = sec0.footer.paragraphs[0]
    p_ft.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    _style_run(p_ft.add_run(f"企业上云消费与 IT 技术栈专项分析   ｜   {gen_date}"), size=8.0, color=_MUTED)

    # Cover Page
    arch_layers = list(model.get("architecture_layers") or [])
    spend_rows = list(model.get("spend_rows") or [])
    ip_unique = list(model.get("ip_unique_rows") or [])
    ip_isp_dist = list(model.get("ip_isp_dist") or [])
    ip_region_dist = list(model.get("ip_region_dist") or [])
    live_ip_sum = model.get("live_ip_summary")
    if not isinstance(live_ip_sum, Mapping):
        live_ip_sum = {}
    dom_rows = list(model.get("domain_rows") or [])
    ssl_rows = list(model.get("ssl_rows") or [])
    ssl_sum = model.get("ssl_summary")
    if not isinstance(ssl_sum, Mapping):
        ssl_sum = {}
    app_rows = list(model.get("app_rows") or [])
    tech_kv = list(model.get("tech_kv") or [])
    bid_summary = forensics.get("bid_summary")
    bid_sum = bid_summary if isinstance(bid_summary, Mapping) else {}

    cov_bits = [
        f"具名服务商 {model.get('named_vendor_count', 0)} 家",
        f"备案域名 {len(dom_rows)} 条",
    ]
    if ext_on:
        cov_bits.append(f"唯一公网 IP {len(ip_unique)} 个（{len(ip_region_dist)} 城）")
        cov_bits.append(f"移动 APP {len(app_rows)} 款")
    if deep_on and bid_sum and bid_sum.get("bid_known", True):
        cov_bits.append(f"IT 招采线索 {bid_sum.get('it_bid_count', 0)} 条（甲方自采 {bid_sum.get('it_buy_count', 0)} 条）")
    _add_cover_page(
        doc,
        subject=subject,
        subtitle=" · ".join(cov_bits),
        gen_date=gen_date,
        kpis=list(model.get("kpis") or []),
    )

    fig_no = 1

    # ------------------------------------------------------------------ #
    # Chapter 1: 云架构分层与服务商支出结构
    # ------------------------------------------------------------------ #
    _add_section_heading(
        doc,
        "一、云架构分层与服务商支出结构",
        "拆解运营商/IDC、公有云厂商与 CDN 边缘层权重，识别单云集中度与混合云迁移窗口",
    )
    conclusions = [c for c in (forensics.get("synthesized_conclusions") or []) if isinstance(c, Mapping)]
    for c in conclusions[:3]:
        tone = _tone_from_severity(str(c.get("severity") or c.get("tone") or ""))
        ev = str(c.get("evidence") or "").strip().rstrip("。")
        act = str(c.get("action") or "").strip()
        body = f"{ev}。建议：{act}" if (ev and act) else (ev or act)
        _add_callout(
            doc,
            f"【{c.get('layer', '核心研判')}｜{c.get('severity', '关注')}】{c.get('headline', '')}",
            body,
            tone=tone,
        )

    if arch_layers:
        _add_sub_heading(doc, "1.1 云架构分层汇总（基于公开原始比例推算）")
        cdn_vendors = list(model.get("cdn_vendors") or [])
        layer_table_rows = [
            [
                ly.get("layer", "-"),
                f"{ly.get('vendor_count', 0)} 项",
                ly.get("share_display", "-"),
                ly.get("vendors_display", "-"),
            ]
            for ly in arch_layers
        ]
        if cdn_vendors:
            layer_table_rows.append(["公开 CDN 节点配置", f"{len(cdn_vendors)} 家", "边缘加速覆盖", "、".join(cdn_vendors)])
        _add_table(
            doc,
            ["架构分层", "涉及项数", "支出占比（推算）", "服务商与能力清单"],
            layer_table_rows,
            [3.6, 2.0, 3.4, 8.0],
            highlight_cols={2},
        )

    if "spend" in fig_by_slot:
        _cid, ctitle, csub, png = fig_by_slot["spend"]
        _add_figure(doc, f"图 {fig_no}：{ctitle}", png, csub)
        fig_no += 1

    if spend_rows:
        _add_sub_heading(doc, "1.2 云/运营商支出占比明细")
        _add_table(
            doc,
            ["服务商名称", "架构分层", "支出占比", "原始登记标签", "归类属性"],
            [
                [
                    s.get("clean_vendor") or s.get("vendor"),
                    s.get("layer") or "-",
                    s.get("ratio_display") or "-",
                    s.get("raw_tag") or "-",
                    "未具名归类" if s.get("is_aggregate") else "具名服务商",
                ]
                for s in spend_rows
            ],
            [3.6, 2.7, 3.8, 3.9, 3.0],
            highlight_cols={2},
        )

    # ------------------------------------------------------------------ #
    # Chapter 2: 公网 IP 实时挖掘、云商归属与 CNAME 路由拓扑
    # ------------------------------------------------------------------ #
    if ext_on and (ip_unique or ip_isp_dist or live_ip_sum):
        _add_section_heading(
            doc,
            "二、公网 IP 实时挖掘、云商归属与 CNAME 路由拓扑",
            "融合企业域名实时解析与 BGP/ASN 归属信息，还原真实多云托管分布、机房城市与海外节点线索",
        )
        if live_ip_sum.get("probed"):
            active_cnt = sum(1 for p in ip_unique if p.get("source_status") == "当前活跃解析")
            pub_ip_cnt = sum(
                int(x.get("count") or 0)
                for x in ip_isp_dist
                if ("云" in str(x.get("name") or "") or str(x.get("name") or "") in ("AWS", "Azure", "Google Cloud"))
            )
            idc_ip_cnt = max(0, len(ip_unique) - pub_ip_cnt)
            ov_clues = list(live_ip_sum.get("overseas_clues") or [])
            cname_recs = [c for c in (live_ip_sum.get("cname_records") or []) if isinstance(c, Mapping)]
            ov_desc = (
                "；海外节点线索：" + "、".join(f"{o.get('host')}({o.get('region')})" for o in ov_clues[:3])
                if ov_clues
                else ""
            )
            _add_callout(
                doc,
                "【公网资产实测】多维 DNS 实时解析与 ASN 归属核验总览",
                f"共探测企业关联域名 {live_ip_sum.get('hosts_probed', 0)} 个（活跃解析 {live_ip_sum.get('hosts_resolved', 0)} 个），"
                f"汇总唯一公网 IP {len(ip_unique)} 个（其中当前活跃解析 {active_cnt} 个、实时挖掘新增 {live_ip_sum.get('newly_mined_ips', 0)} 个、"
                f"运营商/云商归属纠偏 {live_ip_sum.get('provider_corrected_count', 0)} 处）；"
                f"托管结构呈「运营商/IDC {idc_ip_cnt} 个 + 公有云 {pub_ip_cnt} 个」分布，覆盖 {len(ip_region_dist)} 个机房城市，"
                f"捕获 CNAME 路由链 {len(cname_recs)} 条{ov_desc}。",
                tone="accent",
            )

        if "ip_isp" in fig_by_slot:
            _cid, ctitle, csub, png = fig_by_slot["ip_isp"]
            _add_figure(doc, f"图 {fig_no}：{ctitle}", png, csub)
            fig_no += 1
        if "ip_city" in fig_by_slot:
            _cid, ctitle, csub, png = fig_by_slot["ip_city"]
            _add_figure(doc, f"图 {fig_no}：{ctitle}", png, csub)
            fig_no += 1

        tot_u = max(1, len(ip_unique))
        if ip_isp_dist:
            _add_sub_heading(doc, "2.1 公网 IP 所属云商/运营商与主力部署城市分布")
            isp_rows = [
                [
                    x.get("name", "-"),
                    f"{int(x.get('count') or 0)} 个",
                    f"约 {int(x.get('count') or 0) * 100.0 / tot_u:.1f}%",
                    "公有云节点" if ("云" in str(x.get("name") or "") or x.get("name") in ("AWS", "Azure", "Google Cloud")) else "运营商/IDC 机房",
                ]
                for x in ip_isp_dist[:10]
            ]
            _add_table(
                doc,
                ["云商 / 运营商", "唯一 IP 数", "占比（推算）", "基础设施层级"],
                isp_rows,
                [4.6, 3.0, 3.2, 6.2],
                highlight_cols={1, 2},
            )

        if ip_region_dist:
            city_rows = [
                [
                    str(i),
                    x.get("name", "-"),
                    f"{int(x.get('count') or 0)} 个",
                    f"约 {int(x.get('count') or 0) * 100.0 / tot_u:.1f}%",
                ]
                for i, x in enumerate(ip_region_dist[:10], start=1)
            ]
            _add_table(
                doc,
                ["#", "部署城市 / 机房节点", "唯一 IP 数", "占比（推算）"],
                city_rows,
                [1.4, 7.6, 4.0, 4.0],
                highlight_cols={2, 3},
            )

        if ip_unique:
            # Prioritize currently active IPs and highest domain binding count
            sorted_ips = sorted(
                ip_unique,
                key=lambda x: (
                    0 if x.get("source_status") == "当前活跃解析" else 1,
                    -int(x.get("domain_count") or 0),
                    str(x.get("ip") or ""),
                ),
            )
            _add_sub_heading(doc, f"2.2 核心活跃公网 IP 与 ASN 归属明细（Top {min(len(sorted_ips), 18)} / 共 {len(ip_unique)} 个）")
            _add_table(
                doc,
                ["公网 IP", "解析状态", "云商/运营商", "ASN 与归属机构", "城市", "绑定域名与 CNAME 路由"],
                [
                    [
                        p.get("ip", "-"),
                        p.get("source_status") or "-",
                        p.get("isp") or "-",
                        f"{p.get('asn') or '-'} / {__import__('docx_report_kit')._fit_complete_clauses(str(p.get('org') or '-'), max_chars=48, end_period=False)}",
                        p.get("city") or "-",
                        (
                            f"[{p.get('domain_count', 0)}域] {__import__('docx_report_kit')._fit_complete_clauses(str(p.get('domains_display') or '-'), max_chars=72, end_period=False)}"
                            + (f" ｜ CNAME: {__import__('docx_report_kit')._fit_complete_clauses(str(p.get('cname_display')), max_chars=56, end_period=False)}" if p.get("cname_display") not in (None, "", "-") else "")
                        ),
                    ]
                    for p in sorted_ips[:18]
                ],
                [2.6, 2.0, 2.2, 3.6, 1.7, 4.9],
                status_cols={1},
            )

        cname_recs = [c for c in (live_ip_sum.get("cname_records") or []) if isinstance(c, Mapping)]
        if cname_recs:
            # Put overseas nodes first, then CDN/ALB/GTM tagged routes
            sorted_cn = sorted(
                cname_recs,
                key=lambda c: (0 if c.get("overseas_regions") else 1, -len(c.get("providers") or []), str(c.get("host") or "")),
            )
            _add_sub_heading(doc, f"2.3 公网 DNS CNAME 路由与海外节点线索（代表 {min(len(sorted_cn), 15)} / 共 {len(cname_recs)} 条）")
            _add_table(
                doc,
                ["业务域名", "CNAME 路由链", "云商与架构标签", "地域属性"],
                [
                    [
                        c.get("host") or "-",
                        __import__("docx_report_kit")._fit_complete_clauses(str(c.get("cname_display") or "-"), max_chars=80, end_period=False),
                        "、".join(list(c.get("providers") or []) + list(c.get("arch_tags") or [])) or "-",
                        ("海外：" + "、".join(c.get("overseas_regions") or [])) if c.get("overseas_regions") else "境内/常规",
                    ]
                    for c in sorted_cn[:15]
                ],
                [3.6, 6.2, 4.4, 2.8],
                status_cols={3},
            )

    # ------------------------------------------------------------------ #
    # Chapter 3: 备案域名资产、官网技术栈与 SSL/TLS 证书安全核验
    # ------------------------------------------------------------------ #
    _add_section_heading(
        doc,
        "三、备案域名资产、官网技术栈与 SSL/TLS 证书安全核验",
        "核查核心站点 HTTPS 证书链效期、官网域名健康度与 ICP 备案历史沉淀",
    )
    if ext_on and ssl_sum:
        exp_c = int(ssl_sum.get("expired_count") or 0)
        e30_c = int(ssl_sum.get("expiring_30d_count") or 0)
        e90_c = int(ssl_sum.get("expiring_90d_count") or 0)
        ssl_tone = "risk" if exp_c > 0 else ("warn" if e30_c > 0 else "ok")
        near = ssl_sum.get("nearest_expiry") if isinstance(ssl_sum.get("nearest_expiry"), Mapping) else {}
        near_txt = (
            f"；最近异常证书为「{near.get('common_name') or near.get('site_domain')}」（到期日 {near.get('valid_to')}）"
            if near
            else ""
        )
        _add_callout(
            doc,
            "【SSL/TLS 证书安全】核心站点证书链效期核查结果",
            f"本次核验 {ssl_sum.get('sites_checked', 0)} 个核心业务站点（{ssl_sum.get('leaf_total', 0)} 张终端证书）："
            f"已过期 {exp_c} 张、30 天内临期预警 {e30_c} 张、31–90 天近期关注 {e90_c} 张{near_txt}。"
            "建议立即排查过期及临期域名的自动续证与多云 CDN 边缘节点证书同步状态。",
            tone=ssl_tone,
        )

    if ext_on and ssl_rows:
        _add_sub_heading(doc, "3.1 SSL / TLS 证书链效期核验台账")
        _add_table(
            doc,
            ["查询站点", "证书层级", "CommonName", "签发机构", "有效期", "效期状态"],
            [
                [
                    s.get("site_domain") or "-",
                    s.get("cert_role") or "-",
                    s.get("domain") or "-",
                    s.get("issuer") or "-",
                    f"{s.get('valid_from', '-')} ~ {s.get('valid_to', '-')}",
                    s.get("status") or "-",
                ]
                for s in ssl_rows
            ],
            [2.4, 2.2, 3.0, 3.6, 3.0, 2.8],
            status_cols={5},
        )

    if ext_on and tech_kv:
        _add_sub_heading(doc, "3.2 官网域名健康度与前端技术指标")
        _add_table(
            doc,
            ["技术指标", "当前实测值", "业务解读与核查说明"],
            [[t.get("label", "-"), t.get("value", "-"), t.get("hint", "-")] for t in tech_kv],
            [4.2, 5.2, 7.6],
            highlight_cols={1},
        )

    if "domain_trend" in fig_by_slot:
        _cid, ctitle, csub, png = fig_by_slot["domain_trend"]
        _add_figure(doc, f"图 {fig_no}：{ctitle}", png, csub)
        fig_no += 1

    if dom_rows:
        dom_tot_up = int(model.get("domain_total_upstream") or len(dom_rows))
        # Sort homepage first, then most recent audit date
        sorted_doms = sorted(
            dom_rows,
            key=lambda d: (0 if str(d.get("is_home")) == "是" else 1, "" if d.get("audit_time") in (None, "", "-") else str(d.get("audit_time"))),
        )
        # Keep homepage first, then reverse-chronological
        homes = [d for d in dom_rows if str(d.get("is_home")) == "是"]
        non_homes = sorted(
            [d for d in dom_rows if str(d.get("is_home")) != "是"],
            key=lambda d: str(d.get("audit_time") or ""),
            reverse=True,
        )
        rep_doms = (homes + non_homes)[:18]
        _add_sub_heading(
            doc,
            f"3.3 核心备案域名代表清单（展示 {len(rep_doms)} / 共 {len(dom_rows)} 条，公开总量 {dom_tot_up} 条；全量见同目录 Excel 台账）",
        )
        _add_table(
            doc,
            ["域名网址", "网站备案号", "审核时间", "是否官网"],
            [[d.get("url"), d.get("icp"), d.get("audit_time"), d.get("is_home")] for d in rep_doms],
            [5.4, 6.0, 3.2, 2.4],
        )

    # ------------------------------------------------------------------ #
    # Chapter 4: IT 招投标角色区分与拟在建项目算力动向
    # ------------------------------------------------------------------ #
    cross_rows = [c for c in (forensics.get("cross_verifications") or []) if isinstance(c, Mapping)] if deep_on else []
    it_bid_records = [b for b in (forensics.get("it_bid_records") or []) if isinstance(b, Mapping)] if deep_on else []
    planned_records = [p for p in (forensics.get("planned_records") or []) if isinstance(p, Mapping)] if deep_on else []

    if deep_on and (cross_rows or it_bid_records or planned_records):
        _add_section_heading(
            doc,
            "四、IT 招投标角色区分与拟在建项目算力动向",
            "严格区分企业「甲方自采招标」与「对外交付中标」，同步梳理拟在建研发与算力项目立项",
        )
        if bid_sum and bid_sum.get("bid_known", True) and bid_sum.get("plan_known", True):
            _add_callout(
                doc,
                "【采购与建设项目】区分企业自行采购的预算与对外中标金额",
                f"共核查公开招投标公告 {bid_sum.get('total_bid_samples', 0)} 条，命中 IT/云/信息化/大模型相关线索 {bid_sum.get('it_bid_count', 0)} 条："
                f"其中企业作为「甲方自采招标」仅 {bid_sum.get('it_buy_count', 0)} 条，而作为供应商「对外中标/候选」达 {bid_sum.get('it_delivery_count', 0)} 条"
                f"（中标 {bid_sum.get('it_win_count', 0)} 条、中标候选 {bid_sum.get('it_cand_count', 0)} 条）；"
                f"同期检出企业拟在建项目立项 {bid_sum.get('planned_count', len(planned_records))} 条（其中研发/算力相关 {bid_sum.get('planned_it_count', 0)} 条）。"
                "售前团队应精准对接甲方自采招标与研发立项背后的信息中心/算力基建团队，避免将对外销售中标误判为自身上云采购预算。",
                tone="navy",
            )

        if cross_rows:
            _add_sub_heading(doc, "4.1 IT 招采与拟建项目核对总览")
            _add_table(
                doc,
                ["核验维度", "数据来源", "核查结果", "关注级别"],
                [
                    [
                        c.get("核验维度") or "-",
                        c.get("数据来源") or c.get("来源MCP") or "公开专项数据",
                        c.get("核查结果") or "-",
                        c.get("关注级别") or "-",
                    ]
                    for c in cross_rows
                ],
                [3.4, 3.0, 8.6, 2.0],
                highlight_cols={2},
                status_cols={3},
            )

        # Separate buy-side (self-procurement) bids first!
        buy_bids = [b for b in it_bid_records if "招标" in str(b.get("role") or "")]
        win_bids = [b for b in it_bid_records if "招标" not in str(b.get("role") or "")]
        if buy_bids:
            _add_sub_heading(doc, f"4.2 企业甲方自采 IT 招标代表明细（共 {len(buy_bids)} 条，展示前 {min(len(buy_bids), 15)} 条）")
            _add_table(
                doc,
                ["发布日期", "企业角色", "自采招标公告标题", "地区", "公告金额"],
                [
                    [b.get("date"), b.get("role"), b.get("title"), b.get("region"), b.get("amount")]
                    for b in buy_bids[:15]
                ],
                [2.2, 2.2, 8.2, 2.4, 2.0],
                status_cols={1},
            )
        if win_bids:
            _add_sub_heading(doc, f"4.3 对外信息化/AI 中标交付代表参考（展示近期前 {min(len(win_bids), 8)} 条）")
            _add_table(
                doc,
                ["发布日期", "企业角色", "项目标题与甲方对手方", "地区", "公告金额"],
                [
                    [
                        b.get("date"),
                        b.get("role"),
                        f"{b.get('title', '-')}" + (f"（对手方：{b.get('counterparty')}）" if b.get("counterparty") not in (None, "", "-") else ""),
                        b.get("region"),
                        b.get("amount"),
                    ]
                    for b in win_bids[:8]
                ],
                [2.2, 2.2, 8.2, 2.4, 2.0],
            )

        if planned_records:
            it_planned = [p for p in planned_records if p.get("is_it_related")]
            other_planned = [p for p in planned_records if not p.get("is_it_related")]
            show_planned = (it_planned + other_planned)[:15]
            _add_sub_heading(
                doc,
                f"4.4 企业拟在建研发与算力项目立项代表（共 {len(planned_records)} 条，其中研发/算力相关 {len(it_planned)} 条）",
            )
            _add_table(
                doc,
                ["审批/发布日", "拟建项目名称", "建设地点", "审批部门", "属性分类"],
                [
                    [
                        p.get("approval_time") or "-",
                        p.get("title") or "-",
                        p.get("region") or "-",
                        p.get("approval_org") or "-",
                        "研发/算力相关" if p.get("is_it_related") else "一般基建",
                    ]
                    for p in show_planned
                ],
                [2.2, 7.6, 2.2, 2.8, 2.2],
                status_cols={4},
            )

    # ------------------------------------------------------------------ #
    # Chapter 5: 移动应用 APP 资产矩阵与上云合作落地建议
    # ------------------------------------------------------------------ #
    findings = [f for f in (forensics.get("findings") or []) if isinstance(f, Mapping)]
    if (ext_on and app_rows) or findings or extra_figs:
        _add_section_heading(
            doc,
            "五、移动应用 APP 资产矩阵与迁云合作行动建议",
            "盘点主力高流量移动终端生态，并汇总全维度安全加固与云业务拓展落地清单",
        )
        for _cid, ctitle, csub, png in extra_figs:
            _add_figure(doc, f"图 {fig_no}：{ctitle}", png, csub)
            fig_no += 1

        if ext_on and app_rows:
            app_tot = model.get("app_total_upstream") or len(app_rows)
            _add_sub_heading(
                doc,
                f"5.1 企业移动应用 APP 头部矩阵（按累计下载量 Top {min(len(app_rows), 18)} / 共 {app_tot} 款，全量见 Excel）",
            )
            _add_table(
                doc,
                ["APP 名称", "平台", "累计下载量", "评分", "安装包", "主要上架商店", "最近更新"],
                [
                    [
                        a.get("app_name") or "-",
                        a.get("platform") or "-",
                        a.get("download_display") or "-",
                        a.get("rating_display") or "-",
                        a.get("app_size") or "-",
                        str(a.get("stores") or "-")[:24],
                        a.get("release_date") or "-",
                    ]
                    for a in app_rows[:18]
                ],
                [3.4, 1.5, 2.2, 1.6, 1.8, 4.3, 2.2],
                status_cols={3},
            )

        if findings:
            _add_sub_heading(doc, "5.2 云架构风险和迁移建议")
            _add_table(
                doc,
                ["分析维度", "核查事项", "关注级别", "客观事实依据", "迁云与合作落地建议"],
                [
                    [
                        f.get("layer") or "-",
                        f.get("title") or "-",
                        f.get("risk_level") or "-",
                        f.get("evidence") or "-",
                        f.get("action") or "-",
                    ]
                    for f in findings
                ],
                [2.1, 3.2, 1.7, 5.2, 4.8],
                highlight_cols={3, 4},
                status_cols={2},
            )

    # ------------------------------------------------------------------ #
    # Bottom Appendices (ZERO 数据问题发现以及处理方式!)
    # ------------------------------------------------------------------ #
    cf = _extract_caliber(payload)
    _add_section_heading(doc, "附录一：口径与边界", "明确本次云资产与技术栈分析的数据范围、参考依据与使用边界")
    _add_table(
        doc,
        ["口径项", "详细说明"],
        [
            ["数据范围", cf.get("data_scope") or "-"],
            ["参考依据", cf.get("reference_basis") or "-"],
            ["需要注意的点", cf.get("attention_text") or "-"],
        ],
        [3.2, 13.8],
        highlight_cols={1},
    )

    _add_section_heading(doc, "附录二：指标口径与专业术语注释", "统一云资产分层、实时 IP 归属与招采角色识别的专业定义")
    _add_table(
        doc,
        ["专业术语 / 指标", "口径定义与解读提示"],
        [[t, d] for t, d in DOMAIN_GLOSSARY],
        [4.2, 12.8],
    )

    out = pathlib.Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out))
    return out

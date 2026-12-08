#!/usr/bin/env python3
"""Generate 4-Sheet Cloud Assets, Raw-Ratio Spend & SSL/Tech Stack Workbook (.xlsx) for cloudmigration-skill."""
from __future__ import annotations

import math
import pathlib
import unicodedata
from typing import Any, Mapping, Sequence

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from cloud_asset_model import build_cloud_asset_model


_NAVY_FILL = PatternFill("solid", fgColor="FF0B3768")
_WHITE_FILL = PatternFill("solid", fgColor="FFFFFFFF")
_ZEBRA_FILL = PatternFill("solid", fgColor="FFF8FBFF")

_HEADER_FONT = Font(name="PingFang SC", size=10, bold=True, color="FFFFFFFF")
_TITLE_FONT = Font(name="PingFang SC", size=13, bold=True, color="FF0B3768")
_SEC_FONT = Font(name="PingFang SC", size=11, bold=True, color="FF0B3768")
_BODY_FONT = Font(name="PingFang SC", size=10, color="FF1E293B")
_BOLD_FONT = Font(name="PingFang SC", size=10, bold=True, color="FF0F172A")
_MUTED_FONT = Font(name="PingFang SC", size=9, color="FF64748B")

_THIN = Side(style="thin", color="FFCBD5E1")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


def _vw(text: str) -> float:
    return sum(2.05 if unicodedata.east_asian_width(ch) in ("W", "F") else 1.0 for ch in text)


def _lines(text: str, width: float) -> int:
    if not text:
        return 1
    usable = max(8.0, width - 2.5)
    return max(1, sum(max(1, math.ceil((_vw(ln) * 1.08) / usable)) for ln in str(text).split("\n")))


def _banner(ws, max_col: int, title: str, subtitle: str) -> int:
    ws.views.sheetView[0].showGridLines = True
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max_col)
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=max_col)
    ws.cell(1, 1, title).font = _TITLE_FONT
    ws.cell(2, 1, subtitle).font = _MUTED_FONT
    ws.row_dimensions[1].height = 28
    ws.row_dimensions[2].height = 24
    return 4


def _table(ws, start_row: int, headers: Sequence[str], rows: Sequence[Sequence[Any]], widths: Sequence[float], *, wrap_cols: set[int] | None = None, center_cols: set[int] | None = None, empty_msg: str = "当前未返回对应维度明细。") -> int:
    wrap_cols = wrap_cols or set()
    center_cols = center_cols or set()
    ws.row_dimensions[start_row].height = 26
    for idx, (h, w) in enumerate(zip(headers, widths), start=1):
        ws.column_dimensions[get_column_letter(idx)].width = w
        c = ws.cell(start_row, idx, h)
        c.fill = _NAVY_FILL
        c.font = _HEADER_FONT
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = _BORDER
    if not rows:
        ws.merge_cells(start_row=start_row + 1, start_column=1, end_row=start_row + 1, end_column=len(headers))
        c = ws.cell(start_row + 1, 1, empty_msg)
        c.fill = _ZEBRA_FILL
        c.font = _MUTED_FONT
        for idx in range(1, len(headers) + 1):
            ws.cell(start_row + 1, idx).border = _BORDER
        ws.row_dimensions[start_row + 1].height = 24
        return start_row + 3
    cur = start_row + 1
    for r_i, row in enumerate(rows):
        zebra = r_i % 2 == 1
        max_ln = 1
        for c_i, val in enumerate(row, start=1):
            cell = ws.cell(cur, c_i, val if val not in (None, "") else "-")
            cell.fill = _ZEBRA_FILL if zebra else _WHITE_FILL
            cell.font = _BOLD_FONT if c_i == 1 else _BODY_FONT
            horiz = "center" if c_i in center_cols else ("right" if isinstance(val, (int, float)) else "left")
            cell.alignment = Alignment(horizontal=horiz, vertical="top" if c_i in wrap_cols else "center", wrap_text=(c_i in wrap_cols))
            cell.border = _BORDER
            if c_i in wrap_cols:
                max_ln = max(max_ln, _lines(str(cell.value), widths[c_i - 1]))
        ws.row_dimensions[cur].height = max(22, min(110, max_ln * 15 + 8))
        cur += 1
    return cur + 1


def build_cloud_workbook(payload: Mapping[str, Any], output_path: str | pathlib.Path) -> pathlib.Path:
    """Write Cloud Assets, Technical Footprint & Forensics Workbook (.xlsx)."""
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    enabled = ds.get("enabled_modules") if isinstance(ds.get("enabled_modules"), Mapping) else {}
    ext_on = bool(enabled.get("extended_enabled", True))
    deep_on = bool(enabled.get("deep_probe_enabled", False))
    hygiene = ds.get("data_hygiene") if isinstance(ds.get("data_hygiene"), Mapping) else {}
    forensics = core.get("cloud_forensics") if isinstance(core.get("cloud_forensics"), Mapping) else {}
    model = core.get("cloud_asset") or build_cloud_asset_model(
        payload, dry_run=bool(ds.get("dry_run"))
    )
    wb = openpyxl.Workbook()

    # Sheet 1: 云资产总览
    ws1 = wb.active
    ws1.title = "云资产总览"
    hyg_txt = f" | 数据清洗：{hygiene.get('summary_text')}" if hygiene.get("summary_text") else ""
    r = _banner(ws1, 3, f"{model['subject_name']} · 上云资产与基础架构总览", f"生成时间：{model['generated_at']} | 占比严格保留原始精度{hyg_txt}")
    ws1.cell(r, 1, "核心资产指标").font = _SEC_FONT
    r = _table(ws1, r + 1, ["指标名称", "当前值", "口径说明"], [[k["label"], k["value"], k["hint"]] for k in model["kpis"]], [24, 24, 54], wrap_cols={3})
    ws1.cell(r, 1, "云资产属性概况与架构洞察").font = _SEC_FONT
    rows1 = [[kv["label"], kv["value"], "企业云资产接口原值"] for kv in model["overview_kv"]] + [
        [i.get("feature"), i.get("evidence"), i.get("interpretation")] for i in model["insights"]
    ]
    _table(ws1, r + 1, ["维度/字段", "数值/事实", "技术/FinOps 解读"], rows1, [24, 42, 52], wrap_cols={2, 3})
    ws1.freeze_panes = "A6"

    # Sheet 2: 云厂商与消费结构
    ws2 = wb.create_sheet("云厂商与消费结构")
    r2 = _banner(ws2, 3, f"{model['subject_name']} · 云服务厂商覆盖与支出占比（原始精度）", "比例按公开登记记录原值展示，不人为补零或四舍五入")
    ws2.cell(r2, 1, "云厂商支出占比").font = _SEC_FONT
    r2 = _table(ws2, r2 + 1, ["云厂商", "支出占比(原样)", "数值参考(%)"], [[s["vendor"], s["ratio_display"], s["ratio_num"]] for s in model["spend_rows"]], [26, 22, 18], empty_msg="未返回云支出占比分布。")
    ws2.cell(r2, 1, "云厂商覆盖广度与海外能力").font = _SEC_FONT
    r2 = _table(ws2, r2 + 1, ["云厂商", "覆盖服务数(展示)", "数值"], [[v["vendor"], v["display"], v["services"]] for v in model["vendor_rows"]], [26, 22, 16])
    _table(ws2, r2, ["云能力状态", "节点/标记计数", "备考"], [[c["state"], c["count"], "海外服务器与 CDN 探测标识"] for c in model["capability_rows"]], [28, 16, 36])
    ws2.freeze_panes = "A5"

    # Sheet 3: 备案域名台账（关闭 --basic-only 时彻底隐藏 SSL 证书链子表）
    ws3 = wb.create_sheet("域名ICP与SSL台账" if ext_on else "备案域名ICP台账")
    sub3 = f"域名样本 {len(model['domain_rows'])} 条 | SSL 记录 {len(model['ssl_rows'])} 条" if ext_on else f"域名样本 {len(model['domain_rows'])} 条"
    r3 = _banner(ws3, 5 if ext_on else 4, f"{model['subject_name']} · 备案域名明细" + ("与 SSL 证书链核验" if ext_on else ""), sub3)
    ws3.cell(r3, 1, "备案域名列表").font = _SEC_FONT
    r3 = _table(ws3, r3 + 1, ["域名网址", "网站备案号", "审核时间", "是否官网"], [[d["url"], d["icp"], d["audit_time"], d["is_home"]] for d in model["domain_rows"]], [32, 26, 16, 12], center_cols={3, 4}, empty_msg="未返回备案域名记录。")
    if ext_on:
        ws3.cell(r3, 1, "SSL/TLS 证书链扩展核验").font = _SEC_FONT
        _table(ws3, r3 + 1, ["站点/CommonName", "签发机构", "生效起期", "到期时间", "签名算法/协议"], [[s["domain"], s["issuer"], s["valid_from"], s["valid_to"], s["protocol"]] for s in model["ssl_rows"]], [28, 28, 18, 18, 22], wrap_cols={1, 2}, empty_msg="目标网站本次未返回 SSL 证书链记录。")
    ws3.freeze_panes = "A5"

    # Sheet 4: IP与APP技术栈清单（仅在 extended_enabled=True 时生成，--basic-only 彻底隐藏整个 Sheet）
    if ext_on:
        ws4 = wb.create_sheet("IP与APP技术栈清单")
        r4 = _banner(ws4, 5, f"{model['subject_name']} · 公网 IP、移动 APP 与官网技术指标", f"公网IP {len(model['ip_rows'])} 条 | APP {len(model['app_rows'])} 款")
        ws4.cell(r4, 1, "关联公网 IP 资产").font = _SEC_FONT
        r4 = _table(ws4, r4 + 1, ["IP 地址", "归属地", "运营商/云归属", "端口/服务备注"], [[p["ip"], p["location"], p["isp"], p["port_or_service"]] for p in model["ip_rows"]], [20, 24, 22, 34], wrap_cols={4}, empty_msg="未返回公网 IP 列表。")
        ws4.cell(r4, 1, "企业移动应用 APP 明细").font = _SEC_FONT
        r4 = _table(ws4, r4 + 1, ["APP 名称", "平台", "最新版本", "发布/更新时间", "开发者/归属主体"], [[a["app_name"], a["platform"], a["version"], a["release_date"], a["developer"]] for a in model["app_rows"]], [26, 14, 16, 18, 30], empty_msg="未返回移动 APP 明细。")
        ws4.cell(r4, 1, "官网技术指标明细").font = _SEC_FONT
        _table(ws4, r4 + 1, ["技术字段", "指标值"], [[t["label"], t["value"]] for t in model["tech_kv"]], [28, 66], wrap_cols={2}, empty_msg="未返回官网技术指标详情。")
        ws4.freeze_panes = "A5"

    # Sheet 5: 云架构深度研判与跨源核验（L4 仅在 deep_probe_enabled=True 时呈现）
    findings = [f for f in (forensics.get("findings") or []) if isinstance(f, Mapping)]
    cross_rows = [c for c in (forensics.get("cross_verifications") or []) if isinstance(c, Mapping)] if deep_on else []
    if findings or cross_rows:
        ws5 = wb.create_sheet("架构风险与关联核对" if deep_on else "云架构深度研判")
        r5 = _banner(ws5, 5, f"{model['subject_name']} · 单云锁定与IT基建穿透", "基于原始精度云支出与备案域名评估架构风险" + ("，并联动招采/技术标签核验" if deep_on else ""))
        ws5.cell(r5, 1, "核心架构与安全研判信号").font = _SEC_FONT
        r5 = _table(
            ws5, r5 + 1,
            ["层级", "研判主题", "关注级别", "客观事实依据", "架构与安全建议"],
            [[f.get("layer"), f.get("title"), f.get("risk_level"), f.get("evidence"), f.get("action")] for f in findings],
            [16, 26, 12, 46, 44],
            wrap_cols={2, 4, 5}, center_cols={1, 3},
        )
        if deep_on and cross_rows:
            ws5.cell(r5, 1, "IT/云采购与技术标签交叉印证").font = _SEC_FONT
            _table(
                ws5, r5 + 1,
                ["核验维度", "数据来源", "核查结果", "关注级别"],
                [[c.get("核验维度"), c.get("来源MCP"), c.get("核查结果"), c.get("关注级别")] for c in cross_rows],
                [28, 28, 52, 14],
                wrap_cols={1, 3}, center_cols={4},
            )
        ws5.freeze_panes = "A5"

    out = pathlib.Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out

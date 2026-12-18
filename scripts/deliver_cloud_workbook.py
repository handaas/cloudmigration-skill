#!/usr/bin/env python3
"""Generate 5-Sheet Cloud Assets, Raw-Ratio Spend, SSL/IP/App & IT Bidding Workbook (.xlsx)."""
from __future__ import annotations

import math
import pathlib
import re
import unicodedata
from typing import Any, Mapping, Sequence

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from cloud_asset_model import build_cloud_asset_model

_NAVY_FILL = PatternFill("solid", fgColor="FF0B3768")
_WHITE_FILL = PatternFill("solid", fgColor="FFFFFFFF")
_ZEBRA_FILL = PatternFill("solid", fgColor="FFF8FBFF")
_RISK_FILL = PatternFill("solid", fgColor="FFFEE2E2")
_WARN_FILL = PatternFill("solid", fgColor="FFFEF3C7")
_OK_FILL = PatternFill("solid", fgColor="FFDCFCE7")

_HEADER_FONT = Font(name="PingFang SC", size=10, bold=True, color="FFFFFFFF")
_TITLE_FONT = Font(name="PingFang SC", size=13, bold=True, color="FF0B3768")
_SEC_FONT = Font(name="PingFang SC", size=11, bold=True, color="FF0B3768")
_BODY_FONT = Font(name="PingFang SC", size=10, color="FF1E293B")
_BOLD_FONT = Font(name="PingFang SC", size=10, bold=True, color="FF0F172A")
_RISK_FONT = Font(name="PingFang SC", size=10, bold=True, color="FFB91C1C")
_WARN_FONT = Font(name="PingFang SC", size=10, bold=True, color="FF92400E")
_OK_FONT = Font(name="PingFang SC", size=10, bold=True, color="FF166534")
_MUTED_FONT = Font(name="PingFang SC", size=9, color="FF64748B")

_THIN = Side(style="thin", color="FFCBD5E1")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


_FINDING_COPY = {
    "单云锁定": "服务商集中度",
    "公网暴露面": "公网 IP 分布",
    "移动应用矩阵": "移动应用",
    "域名资产节奏": "域名备案",
    "运营商 IDC 主导叠加公有云单云集中（混合云迁移窗口）": "运营商与 IDC 占比较高，公有云支出集中",
    "核心站点 SSL/TLS 证书临期或已过期预警": "部分站点证书已过期或即将到期",
    "公网 IP 规模与多地域云商部署分布": "公网 IP 的地区及服务商分布",
    "已部署海外云节点并采用 CDN / GTM 多云路由架构": "域名解析记录显示海外节点及 CDN、GTM 服务",
    "核心 C 端/行业移动应用规模与存量版本治理": "移动应用下载量与版本更新",
    "ICP 备案域名持续扩容与活跃度观察": "历年域名备案情况",
    "检出企业作为甲方发起的招标采购记录（区分自采与对外中标）": "企业自采招标与对外中标",
    "拟在建研发与算力平台项目持续立项（基建扩容信号）": "拟建项目涉及算力及研发平台",
    "针对高占比传统 IDC/专线负载切入混合云弹性扩容方案，同时围绕公有云主力厂商开展备选二供与灾备架构对接。": "评估现有机房与专线的容量，以及公有云故障时其他服务商可接管的业务范围。",
    "建议立即启动提前续证并排查自动化签发与 CDN 节点证书同步状态，防止官网或开放接口 HTTPS 中断。": "核实受影响站点当前使用的证书，安排续签并检查 CDN 节点是否同步更新。",
    "建议按云商与地域建立公网资产清单，定期排查活跃节点与多域名复用 IP 的端口策略及 WAF 覆盖。": "按服务商、地区整理公网地址，核对在用地址的端口和防护配置。",
    "建议结合出海节点做好跨境访问安全与合规配置，并在证书及防护策略更新时同步覆盖 CDN、GTM 与边缘网关。": "更新证书和防护配置时，核对境外访问入口及 CDN、GTM 和边缘网关。",
    "围绕高并发核心 APP 对接 CDN 加速与移动安全防护，同时核查长期未更新存量应用的下架与合规备案状态。": "核查长期未更新应用的上架与备案状态，按实际访问量评估加速及防护需求。",
    "重点跟进甲方自采招标对应的信息中心/采购部门，开展技术标前置对接；同时将对外中标项目与自身云采购预算区分评估。": "评估企业自身采购需求时，以甲方发布的采购公告为依据。",
    "结合立项方向对接国产化算力、云安全合规及超融合/多云灾备方案，把握研发基建采购窗口。": "从立项备案和后续招标公告核对设备、预算与采购时间。",
    "提示参考": "一般",
}


def _finding_copy(value: Any) -> Any:
    return _FINDING_COPY.get(value, value) if isinstance(value, str) else value


def _finding_evidence(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    phrases = {
        "，头部应用包括 ": "，下载量较高的包括 ",
        "（全量拉取），命中 IT/云/信息化及相关自采 ": "，其中涉及 IT、云或信息化的公告有 ",
        "全量拟建项目 ": "公开备案的拟建项目共 ",
        "全量备案域名 ": "公开备案域名共 ",
        "中检出甲方自采招标 ": "中，甲方自采招标有 ",
        "另命中对外交付信息化/AI 中标 ": "另有信息化或 AI 对外中标公告 ",
        "（公开全量口径）": "",
        "（公开公告交叉核对）": "",
    }
    parts = re.split(r"(「[^」]*」|“[^”]*”)", value)
    for index in range(0, len(parts), 2):
        for before, after in phrases.items():
            parts[index] = parts[index].replace(before, after)
        parts[index] = re.sub(r"全量核查移动应用 (\d+) 款", r"公开记录中的 \1 款移动应用均已核对", parts[index])
    return "".join(parts)


def _insight_row(insight: Mapping[str, Any]) -> list[Any]:
    evidence = _finding_evidence(insight.get("evidence"))
    interpretation = insight.get("interpretation")
    if isinstance(interpretation, str) and interpretation:
        interpretation = "；".join(
            str(_finding_copy(part.strip())) for part in interpretation.split("；", 1)
        )
    feature = insight.get("feature")
    if isinstance(feature, str):
        feature = re.sub(r"^\[(高关注|中关注|提示参考)\]\s*", "", feature)
    return [_finding_copy(feature), evidence, interpretation]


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


def _apply_status_style(cell, val_str: str) -> None:
    if any(k in val_str for k in ("高关注", "已过期", "临期预警", "异常值")):
        cell.fill = _RISK_FILL
        cell.font = _RISK_FONT
    elif any(k in val_str for k in ("中关注", "近期关注", "云商/运营商修正", "海外")):
        cell.fill = _WARN_FILL
        cell.font = _WARN_FONT
    elif any(k in val_str for k in ("在期有效", "招标（自采）", "研发/算力相关", "当前活跃解析")):
        cell.fill = _OK_FILL
        cell.font = _OK_FONT


def _table(
    ws,
    start_row: int,
    headers: Sequence[str],
    rows: Sequence[Sequence[Any]],
    widths: Sequence[float],
    *,
    wrap_cols: set[int] | None = None,
    center_cols: set[int] | None = None,
    status_cols: set[int] | None = None,
    empty_msg: str = "本次无明细记录。",
) -> int:
    wrap_cols = wrap_cols or set()
    center_cols = center_cols or set()
    status_cols = status_cols or set()
    ws.row_dimensions[start_row].height = 26
    for idx, (h, w) in enumerate(zip(headers, widths), start=1):
        prev_w = ws.column_dimensions[get_column_letter(idx)].width or 0
        ws.column_dimensions[get_column_letter(idx)].width = max(prev_w, w)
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
            if c_i in status_cols:
                _apply_status_style(cell, str(cell.value))
            if c_i in wrap_cols:
                col_w = ws.column_dimensions[get_column_letter(c_i)].width or widths[c_i - 1]
                max_ln = max(max_ln, _lines(str(cell.value), col_w))
        ws.row_dimensions[cur].height = max(22, min(115, max_ln * 15 + 8))
        cur += 1
    return cur + 1


def build_cloud_workbook(payload: Mapping[str, Any], output_path: str | pathlib.Path) -> pathlib.Path:
    """Write Cloud Assets, Technical Footprint, SSL/IP/App & IT Bidding Workbook (.xlsx)."""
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

    # ------------------------------------------------------------------ #
    # Sheet 1: 云资产总览
    # ------------------------------------------------------------------ #
    ws1 = wb.active
    ws1.title = "云资产总览"
    hygiene_text = str(hygiene.get("summary_text") or "")
    hygiene_text = hygiene_text.replace("清洗后有效", "纳入统计").replace("合并唯一公网 IP", "去重后公网 IP").replace("去重剔除", "合并重复记录")
    hyg_txt = f" ｜ {hygiene_text}" if hygiene_text else ""
    r = _banner(ws1, 3, f"{model['subject_name']} · 云资产与基础架构", f"生成时间：{model['generated_at']}{hyg_txt}")
    ws1.cell(r, 1, "一、核心资产指标").font = _SEC_FONT
    r = _table(
        ws1, r + 1,
        ["指标名称", "当前值", "口径与说明"],
        [[k["label"], k["value"], str(k.get("hint") or "").replace("全量域名 ", "备案域名 ").replace("全量 APP ", "移动应用 ")] for k in model["kpis"]],
        [24, 24, 58],
        wrap_cols={3},
    )
    if model.get("architecture_layers"):
        ws1.cell(r, 1, "二、按服务类型汇总支出占比").font = _SEC_FONT
        r = _table(
            ws1, r + 1,
            ["架构分层", "占比汇总（推算）", "涉及服务商清单"],
            [[ly["layer"], ly["share_display"], f"{ly['vendor_count']} 项：{ly['vendors_display']}"] for ly in model["architecture_layers"]],
            [24, 24, 58],
            wrap_cols={3}, center_cols={2},
        )
    ws1.cell(r, 1, "三、云资源使用情况").font = _SEC_FONT
    final_insights = payload.get("insights") or model.get("insights") or []
    rows1 = [
        _insight_row(i)
        for i in final_insights
        if isinstance(i, Mapping)
    ] + [
        ["未列明服务商" if kv["label"] == "上游未具名归类" else kv["label"], kv["value"], "公开登记"]
        for kv in (model.get("overview_kv") or [])
    ]
    _table(ws1, r + 1, ["维度 / 字段", "数值 / 客观事实", "业务解读与口径"], rows1, [24, 46, 54], wrap_cols={2, 3})
    ws1.freeze_panes = "A6"

    # ------------------------------------------------------------------ #
    # Sheet 2: 云厂商与消费结构
    # ------------------------------------------------------------------ #
    ws2 = wb.create_sheet("云厂商与消费结构")
    r2 = _banner(
        ws2, 5,
        f"{model['subject_name']} · 云服务商支出占比与部署分布",
        "支出占比采用公开登记值。",
    )
    ws2.cell(r2, 1, "一、云/运营商支出占比明细").font = _SEC_FONT
    r2 = _table(
        ws2, r2 + 1,
        ["服务商名称", "架构分层", "支出占比", "数值（%）", "原始标签"],
        [
            [
                s.get("clean_vendor") or s.get("vendor"),
                s.get("layer") or "-",
                s["ratio_display"],
                s["ratio_num"],
                s.get("raw_tag") or "-",
            ]
            for s in model["spend_rows"]
        ],
        [22, 18, 28, 25, 18],
        center_cols={2, 3},
        empty_msg="未返回云支出占比分布。",
    )
    if ext_on and model.get("ip_isp_dist"):
        ws2.cell(r2, 1, "二、公网 IP 所属云商/运营商分布（按唯一 IP 去重）").font = _SEC_FONT
        tot_u = max(1, len(model.get("ip_unique_rows") or []))
        r2 = _table(
            ws2, r2 + 1,
            ["云商 / 运营商", "唯一 IP 数量", "占比（推算）", "说明", "备注"],
            [[x["name"], x["count"], f"约 {x['count'] / tot_u * 100:.1f}%", "按解析公网 IP 归属统计", ""] for x in model["ip_isp_dist"]],
            [22, 16, 18, 28, 16],
            center_cols={2, 3},
        )
    if ext_on and model.get("ip_region_dist"):
        ws2.cell(r2, 1, "三、公网 IP 数量最多的 15 个城市或地区").font = _SEC_FONT
        tot_u = max(1, len(model.get("ip_unique_rows") or []))
        r2 = _table(
            ws2, r2 + 1,
            ["部署城市 / 地区", "唯一 IP 数量", "占比（推算）", "统计口径", "备注"],
            [[x["name"], x["count"], f"约 {x['count'] / tot_u * 100:.1f}%", "按去重唯一公网 IP 统计", ""] for x in model["ip_region_dist"][:15]],
            [22, 16, 18, 28, 16],
            center_cols={2, 3},
        )
    cap_rows = [[c["state"], c["count"], "公开登记海外服务器标识", "", ""] for c in (model.get("capability_rows") or [])]
    if model.get("cdn_vendors"):
        cap_rows.append(["公开 CDN 服务商", len(model["cdn_vendors"]), "、".join(model["cdn_vendors"]), "", ""])
    if cap_rows:
        ws2.cell(r2, 1, "CDN 服务商与海外节点").font = _SEC_FONT
        _table(ws2, r2 + 1, ["能力项", "计数", "详情说明", "口径", "备注"], cap_rows, [22, 14, 38, 16, 12], wrap_cols={3}, center_cols={2})
    ws2.freeze_panes = "A6"

    # ------------------------------------------------------------------ #
    # Sheet 3: 域名ICP与SSL台账（--basic-only 彻底隐藏 SSL 子表）
    # ------------------------------------------------------------------ #
    ws3 = wb.create_sheet("域名ICP与SSL台账" if ext_on else "备案域名ICP台账")
    dom_tot_up = int(model.get("domain_total_upstream") or len(model["domain_rows"]))
    sub3 = (
        (f"公开备案域名共 {len(model['domain_rows'])} 条 ｜ SSL 证书链 {len(model['ssl_rows'])} 条" if len(model["domain_rows"]) >= dom_tot_up else f"公开备案共 {dom_tot_up} 条，本表列出 {len(model['domain_rows'])} 条 ｜ SSL 证书链 {len(model['ssl_rows'])} 条")
        if ext_on else (f"公开备案域名共 {len(model['domain_rows'])} 条" if len(model["domain_rows"]) >= dom_tot_up else f"公开备案共 {dom_tot_up} 条，本表列出 {len(model['domain_rows'])} 条")
    )
    r3 = _banner(ws3, 7 if ext_on else 4, f"{model['subject_name']} · 备案域名明细" + ("与 SSL 证书链核验" if ext_on else ""), sub3)
    if ext_on:
        ws3.cell(r3, 1, "一、SSL/TLS 证书及有效期").font = _SEC_FONT
        r3 = _table(
            ws3, r3 + 1,
            ["站点", "证书层级", "证书通用名称（CN）", "签发机构", "生效日期", "到期日期", "有效期状态"],
            [
                [s.get("site_domain") or "-", s.get("cert_role") or "-", s["domain"], s["issuer"], s["valid_from"], s["valid_to"], s.get("status") or "-"]
                for s in model["ssl_rows"]
            ],
            [20, 16, 22, 30, 14, 14, 22],
            wrap_cols={3, 4}, center_cols={2, 5, 6, 7}, status_cols={7},
            empty_msg="目标核心域名本次未返回公开 SSL 证书链记录。",
        )
    ws3.cell(r3, 1, ("二、" if ext_on else "一、") + "备案域名列表").font = _SEC_FONT
    _table(
        ws3, r3 + 1,
        ["域名网址", "网站备案号", "审核时间", "是否官网"],
        [[d["url"], d["icp"], d["audit_time"], d["is_home"]] for d in model["domain_rows"]],
        [30, 26, 16, 12],
        center_cols={3, 4},
        empty_msg="未返回备案域名记录。",
    )
    ws3.freeze_panes = "A6"

    # ------------------------------------------------------------------ #
    # Sheet 4: 公网 IP 与移动应用（仅在 extended_enabled=True 时生成）
    # ------------------------------------------------------------------ #
    if ext_on:
        ws4 = wb.create_sheet("公网 IP 与移动应用")
        ip_u = model.get("ip_unique_rows") or []
        live_ip = model.get("live_ip_summary") if isinstance(model.get("live_ip_summary"), Mapping) else {}
        app_tot = model.get("app_total_upstream")
        app_tag = (
            f"共 {len(model['app_rows'])} 款"
            if (app_tot and len(model["app_rows"]) >= int(app_tot))
            else (f"{app_tot} 款（展示前 {len(model['app_rows'])} 款）" if app_tot else f"{len(model['app_rows'])} 款")
        )
        ip_banner_sub = f"唯一公网 IP {len(ip_u)} 个（覆盖 {len(model.get('ip_region_dist') or [])} 城 / {len(model.get('ip_isp_dist') or [])} 类云商） ｜ 移动 APP {app_tag}"
        r4 = _banner(
            ws4, 9 if live_ip.get("probed") else 8,
            f"{model['subject_name']} · 公网 IP、移动 APP 与官网技术指标",
            ip_banner_sub,
        )
        ws4.cell(r4, 1, "一、官网域名与网站技术").font = _SEC_FONT
        r4 = _table(
            ws4, r4 + 1,
            ["技术指标", "指标值", "指标说明"],
            [[t["label"], t["value"], t.get("hint") or "-"] for t in (model.get("tech_kv") or [])],
            [24, 34, 48],
            wrap_cols={2, 3},
            empty_msg="未返回官网技术指标详情。",
        )
        ws4.cell(r4, 1, "二、移动应用明细（按下载量排序）").font = _SEC_FONT
        r4 = _table(
            ws4, r4 + 1,
            ["APP 名称", "系统平台", "应用分类", "累计下载量", "评分", "安装包大小", "上架渠道", "最近更新"],
            [
                [a["app_name"], a["platform"], a.get("category") or "-", a.get("download_display") or "-", a.get("rating_display") or "-", a.get("app_size") or "-", a.get("stores") or "-", a["release_date"]]
                for a in model["app_rows"]
            ],
            [24, 14, 12, 16, 14, 14, 24, 14],
            center_cols={2, 3, 5, 6, 8}, status_cols={5}, wrap_cols={1, 7},
            empty_msg="未返回移动 APP 明细。",
        )
        ws4.cell(r4, 1, "三、公网 IP 与网络归属（按地址去重）").font = _SEC_FONT
        if live_ip.get("probed"):
            r4 = _table(
                ws4, r4 + 1,
                ["公网 IP", "所属云商/运营商", "ASN", "归属机构 (Org)", "部署属性", "部署城市", "解析状态", "绑定域名数", "解析域名与 CNAME 路由"],
                [
                    [
                        p["ip"],
                        p["isp"],
                        p.get("asn") or "-",
                        p.get("org") or "-",
                        p.get("deploy_attr") or "-",
                        p["city"],
                        p.get("source_status") or "-",
                        p["domain_count"],
                        p["domains_display"] + (f" [CNAME: {p['cname_display']}]" if p.get("cname_display") not in (None, "", "-") else ""),
                    ]
                    for p in ip_u
                ],
                [17, 16, 12, 30, 18, 12, 14, 11, 46],
                center_cols={2, 3, 6, 7, 8}, status_cols={7}, wrap_cols={4, 9},
                empty_msg="未返回公网 IP 列表。",
            )
            cname_recs = [c for c in (live_ip.get("cname_records") or []) if isinstance(c, Mapping)]
            if cname_recs:
                ws4.cell(r4, 1, "四、公网 DNS CNAME 路由与 CDN / 海外节点清单").font = _SEC_FONT
                _table(
                    ws4, r4 + 1,
                    ["业务域名", "CNAME 路由链", "云商与架构标签", "当前解析 IP", "地域属性"],
                    [
                        [
                            c.get("host"),
                            c.get("cname_display"),
                            "、".join(list(c.get("providers") or []) + list(c.get("arch_tags") or [])) or "-",
                            "、".join(c.get("ips") or []) or "-",
                            ("海外：" + "、".join(c.get("overseas_regions") or [])) if c.get("overseas_regions") else "境内/常规",
                        ]
                        for c in cname_recs
                    ],
                    [22, 42, 26, 28, 22],
                    wrap_cols={2, 3, 4}, status_cols={5},
                )
        else:
            _table(
                ws4, r4 + 1,
                ["公网 IP", "部署城市", "详细归属地", "云商 / 运营商", "绑定域名数", "解析域名清单"],
                [[p["ip"], p["city"], p["location"], p["isp"], p["domain_count"], p["domains_display"]] for p in ip_u],
                [18, 14, 22, 18, 12, 54],
                center_cols={2, 4, 5}, wrap_cols={6},
                empty_msg="未返回公网 IP 列表。",
            )
        ws4.freeze_panes = "A6"

    # ------------------------------------------------------------------ #
    # Sheet 5: 云架构与采购核查（招采明细与拟建项目仅在 deep_probe_enabled 时呈现）
    # ------------------------------------------------------------------ #
    findings = [f for f in (forensics.get("findings") or []) if isinstance(f, Mapping)]
    cross_rows = [c for c in (forensics.get("cross_verifications") or []) if isinstance(c, Mapping)] if deep_on else []
    it_bids = [b for b in (forensics.get("it_bid_records") or []) if isinstance(b, Mapping)] if deep_on else []
    planned = [p for p in (forensics.get("planned_records") or []) if isinstance(p, Mapping)] if deep_on else []
    if findings or cross_rows or it_bids or planned:
        ws5 = wb.create_sheet("云架构与采购核查" if deep_on else "云架构与证书核查")
        r5 = _banner(
            ws5, 6,
            f"{model['subject_name']} · 云架构分析" + ("与 IT 招采/拟建项目线索" if deep_on else ""),
            "基于公开云支出比例、证书效期与公网资产评估架构特征" + ("，并区分企业招标自采与对外中标角色" if deep_on else ""),
        )
        ws5.cell(r5, 1, "一、系统架构与安全事项").font = _SEC_FONT
        r5 = _table(
            ws5, r5 + 1,
            ["事项类型", "发现", "关注级别", "记录依据", "核查建议"],
            [[_finding_copy(f.get("layer")), _finding_copy(f.get("title")), _finding_copy(f.get("risk_level")), _finding_evidence(f.get("evidence")), _finding_copy(f.get("action"))] for f in findings],
            [16, 28, 12, 48, 46],
            wrap_cols={2, 4, 5}, center_cols={1, 3}, status_cols={3},
        )
        if deep_on and cross_rows:
            ws5.cell(r5, 1, "二、IT 招采与拟建项目核对总览").font = _SEC_FONT
            r5 = _table(
                ws5, r5 + 1,
                ["核验维度", "数据来源", "核查结果", "关注级别"],
                [[c.get("核验维度"), c.get("来源MCP"), _finding_evidence(c.get("核查结果")), c.get("关注级别")] for c in cross_rows],
                [28, 24, 54, 14],
                wrap_cols={1, 3}, center_cols={4}, status_cols={4},
            )
        if deep_on and it_bids:
            ws5.cell(r5, 1, "三、IT / 信息化相关招投标线索明细（区分招标自采与中标交付）").font = _SEC_FONT
            r5 = _table(
                ws5, r5 + 1,
                ["发布日期", "企业角色", "公告标题", "对手方", "项目地区", "公告金额"],
                [[b.get("date"), b.get("role"), b.get("title"), b.get("counterparty"), b.get("region"), b.get("amount")] for b in it_bids],
                [14, 16, 46, 26, 18, 14],
                wrap_cols={3, 4}, center_cols={1, 2, 5}, status_cols={2},
            )
        if deep_on and planned:
            ws5.cell(r5, 1, "四、企业拟在建项目立项与算力研发明细").font = _SEC_FONT
            _table(
                ws5, r5 + 1,
                ["审批/发布时间", "拟建项目名称", "建设地点", "审批部门", "属性分类", "待采设备"],
                [
                    [p.get("approval_time"), p.get("title"), p.get("region"), p.get("approval_org"), "研发/算力相关" if p.get("is_it_related") else "一般基建", p.get("devices")]
                    for p in planned
                ],
                [14, 46, 16, 20, 16, 26],
                wrap_cols={2, 6}, center_cols={1, 3, 5}, status_cols={5},
            )
        ws5.freeze_panes = "A6"

    out = pathlib.Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out

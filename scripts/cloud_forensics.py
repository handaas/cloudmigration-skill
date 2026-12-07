#!/usr/bin/env python3
"""L3 domain-internal + L4 cross-MCP deep forensic analysis for cloudmigration-skill."""
from __future__ import annotations

import datetime as dt
import re
from typing import Any, Dict, List, Mapping, Optional


def _parse_num(val: Any) -> Optional[float]:
    try:
        s = str(val or "").replace("%", "").replace(",", "").strip()
        return float(s) if s and s != "-" else None
    except (TypeError, ValueError):
        return None


def _parse_date(val: Any) -> Optional[dt.date]:
    s = str(val or "").strip()
    m = re.search(r"(20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})", s)
    if not m:
        return None
    try:
        return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def analyze_cloud_forensics(
    core: Mapping[str, Any],
    *,
    cross_probe: Optional[Mapping[str, Any]] = None,
    deep_probe_enabled: bool = False,
    extended_enabled: bool = True,
) -> Dict[str, Any]:
    findings: List[Dict[str, Any]] = []
    asset_model = core.get("cloud_asset") if isinstance(core.get("cloud_asset"), Mapping) else {}
    spend_rows = [r for r in (asset_model.get("spend_rows") or []) if isinstance(r, Mapping)]
    vendor_rows = [r for r in (asset_model.get("vendor_rows") or []) if isinstance(r, Mapping)]
    domain_rows = [r for r in (core.get("domain_records") or []) if isinstance(r, Mapping)]

    # L3-1: Single-cloud vendor lock-in detection (preserving raw ratio display!)
    if spend_rows:
        top_s = max(spend_rows, key=lambda x: _parse_num(x.get("ratio_num")) or 0.0)
        top_val = _parse_num(top_s.get("ratio_num")) or 0.0
        raw_disp = str(top_s.get("ratio_display") or "-")
        if top_val >= 75.0 or len(spend_rows) == 1:
            findings.append({
                "layer": "L3-单云锁定",
                "title": "单一云厂商支出集中度偏高（多云容灾关注）",
                "risk_level": "中关注" if top_val >= 85.0 else "提示参考",
                "evidence": f"主力云厂商「{top_s.get('vendor', '-')}」上游原始支出占比 {raw_disp}（涉及披露厂商 {len(spend_rows)} 家）。",
                "action": "评估核心业务跨可用区/多云容灾与 FinOps 议价策略，降低单一云厂商故障或涨价影响。",
            })
    elif len(vendor_rows) == 1:
        findings.append({
            "layer": "L3-单云依赖",
            "title": "仅检出单一云厂商覆盖痕迹",
            "risk_level": "提示参考",
            "evidence": f"当前仅识别 1 家云服务厂商「{vendor_rows[0].get('vendor', '-')}」。",
            "action": "若为多云/混合云架构，建议核查私有云或二级域名解析是否归属子公司主体。",
        })

    # L3-2: Domain staleness / expansion rhythm
    audit_years = []
    for d in domain_rows:
        m = re.search(r"(20\d{2})", str(d.get("审核时间") or ""))
        if m:
            audit_years.append(int(m.group(1)))
    if audit_years:
        latest_y = max(audit_years)
        findings.append({
            "layer": "L3-数字触点节奏",
            "title": "备案域名更新与数字资产活跃度",
            "risk_level": "提示参考",
            "evidence": f"当前页域名样本 {len(domain_rows)} 条，最近备案审核年份为 {latest_y} 年（跨 {min(audit_years)}–{latest_y} 年）。",
            "action": "结合历史域名归档清理闲置子域名，防止子域名接管或未维护站点形成外部攻击面。",
        })

    # L3-3: Extended SSL/IP/APP exposure (ONLY when extended_enabled!)
    if extended_enabled:
        ssl_rows = [r for r in (asset_model.get("ssl_rows") or []) if isinstance(r, Mapping)]
        ip_rows = [r for r in (asset_model.get("ip_rows") or []) if isinstance(r, Mapping)]
        app_rows = [r for r in (asset_model.get("app_rows") or []) if isinstance(r, Mapping)]
        today = dt.date.today()
        exp_ssl = 0
        for s in ssl_rows:
            dt_to = _parse_date(s.get("valid_to"))
            if dt_to and (dt_to - today).days <= 30:
                exp_ssl += 1
        if exp_ssl > 0:
            findings.append({
                "layer": "L3-证书安全",
                "title": "SSL/TLS 证书已过期或 30 天内到期",
                "risk_level": "高关注",
                "evidence": f"扩展证书链核验检出 {exp_ssl}/{len(ssl_rows)} 项证书已过期或 30 天内到期。",
                "action": "立即检查自动化证书续签流程（ACME/云托管证书），防止官网或 API 业务中断。",
            })
        if len(ip_rows) >= 5 or len(app_rows) >= 3:
            findings.append({
                "layer": "L3-公网暴露面",
                "title": "公网 IP 与移动应用暴露面规模提示",
                "risk_level": "提示参考",
                "evidence": f"扩展资产共识别公网 IP {len(ip_rows)} 条、移动 APP {len(app_rows)} 款。",
                "action": "建议纳入外部攻击面管理（EASM）清单，核查高危端口暴露与移动应用合规备案。",
            })

    # L4: Cross-MCP deep verification (ONLY when deep_probe_enabled)
    cross_rows: List[Dict[str, Any]] = []
    if deep_probe_enabled and isinstance(cross_probe, Mapping) and cross_probe.get("probed"):
        it_bids = int(cross_probe.get("it_bid_count") or 0)
        tot_bids = int(cross_probe.get("total_bid_samples") or 0)
        planned = int(cross_probe.get("planned_count") or 0)
        tags = list(cross_probe.get("tech_tags") or [])
        cross_rows.append({
            "核验维度": "IT/云/算力采购与拟在建项目交叉印证",
            "来源MCP": "云迁与招采专项数据",
            "核查结果": f"招投标样本 {tot_bids} 条中命中云/IT/安全类 {it_bids} 条；拟在建项目 {planned} 条",
            "关注级别": "中关注" if it_bids >= 2 or planned >= 1 else "提示参考",
        })
        if tags:
            cross_rows.append({
                "核验维度": "企业产品技术标签与云架构匹配",
                "来源MCP": "云迁与招采专项数据",
                "核查结果": f"识别经营技术标签：{'、'.join(tags[:5])}",
                "关注级别": "提示参考",
            })
        if it_bids > 0:
            findings.append({
                "layer": "L4-跨源IT投资",
                "title": "云/信息化招采动向与现有云足迹交叉印证",
                "risk_level": "中关注" if it_bids >= 2 else "提示参考",
                "evidence": f"穿透 云迁与招采专项数据 检出云/算力/信息化相关招采记录 {it_bids} 条（占样本 {tot_bids} 条）。",
                "action": "结合现有云厂商覆盖结构，识别云迁移扩容、信创替代或安全合规采购商机。",
            })

    if not findings:
        findings.append({
            "layer": "L3-基线核查",
            "title": "云资产与备案域名基线复核",
            "risk_level": "提示参考",
            "evidence": f"当前识别备案域名样本 {len(domain_rows)} 条、云厂商维度 {len(vendor_rows)} 项，未检出显著单云锁定或过期异常。",
            "action": "持续跟踪新增备案域名与多云成本优化节奏。",
        })

    return {
        "deep_probe_enabled": bool(deep_probe_enabled),
        "extended_enabled": bool(extended_enabled),
        "findings": findings,
        "cross_verifications": cross_rows,
        "summary_kpis": [
            {"label": "云厂商覆盖数", "value": f"{len(vendor_rows)} 家", "hint": "当前口径识别的公有云服务厂商数"},
            {"label": "深度研判信号", "value": f"{len(findings)} 项", "hint": "L3单云锁定/资产活跃度" + (" + L4跨源IT招采印证" if deep_probe_enabled else "")},
        ],
    }

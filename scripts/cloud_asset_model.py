#!/usr/bin/env python3
"""Domain data model for cloudmigration-skill deliverables (4-Sheet Cloud Workbook & Topology HTML)."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping

from cloud_ratio import format_source_ratio, source_ratio_percent


def _num(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    text = str(val).replace(",", "").strip()
    m = re.search(r"-?\d+(?:\.\d+)?", text)
    if not m:
        return None
    try:
        return float(m.group(0))
    except ValueError:
        return None


def _text(val: Any, default: str = "-") -> str:
    if val is None:
        return default
    t = " ".join(str(val).split())
    return t if t else default


def _parse_ip_rows(raw: Any) -> List[Dict[str, Any]]:
    if not isinstance(raw, Mapping):
        return []
    items = []
    for k in ("resultList", "ipList", "list", "items", "data"):
        if isinstance(raw.get(k), list):
            items = raw[k]
            break
    out = []
    # Unpack nested icpList[].domainIps[] structure from cloudmigration_enterprise_ip_list
    if isinstance(raw, Mapping) and isinstance(raw.get("icpList"), list):
        for icp in raw["icpList"]:
            if not isinstance(icp, Mapping):
                continue
            dom = _text(icp.get("domain"))
            d_ips = icp.get("domainIps")
            if isinstance(d_ips, list) and d_ips:
                for dip in d_ips:
                    if isinstance(dip, Mapping):
                        out.append({
                            "ip": _text(dip.get("ip")),
                            "location": _text(dip.get("ipAddress") or dip.get("address") or dip.get("region")),
                            "isp": _text(dip.get("ipOperator") or dip.get("operator") or dip.get("isp")),
                            "port_or_service": dom,
                        })
            elif dom != "-":
                out.append({"ip": dom, "location": "-", "isp": "-", "port_or_service": dom})
        return out
    for item in items:
        if isinstance(item, Mapping):
            out.append({
                "ip": _text(item.get("ip") or item.get("ipAddress")),
                "location": _text(item.get("address") or item.get("region") or item.get("location")),
                "isp": _text(item.get("isp") or item.get("operator") or item.get("cloudVendor")),
                "port_or_service": _text(item.get("ports") or item.get("service") or item.get("domain")),
            })
        elif item:
            out.append({"ip": _text(item), "location": "-", "isp": "-", "port_or_service": "-"})
    return out


def _parse_app_rows(raw: Any) -> List[Dict[str, Any]]:
    if not isinstance(raw, Mapping):
        return []
    items = []
    for k in ("resultList", "appList", "list", "items", "data"):
        if isinstance(raw.get(k), list):
            items = raw[k]
            break
    out = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        os_list = item.get("appOSList")
        plat_txt = "、".join(_text(x, "") for x in os_list if _text(x, "")) if isinstance(os_list, list) and os_list else _text(item.get("platform") or item.get("appType") or item.get("os"))
        cls_list = item.get("appClass")
        cls_txt = "、".join(_text(x, "") for x in cls_list if _text(x, "")) if isinstance(cls_list, list) and cls_list else ""
        rate = _text(item.get("appRate"), "")
        dl = _text(item.get("appDownloadCount"), "")
        ver_or_meta = _text(item.get("version") or item.get("latestVersion"), "")
        if not ver_or_meta:
            bits = [b for b in (f"评分 {rate}" if rate else "", f"下载 {int(dl):,}" if dl.isdigit() else "", cls_txt if cls_txt and cls_txt != "其他" else "") if b]
            ver_or_meta = " / ".join(bits) or "-"
        out.append({
            "app_name": _text(item.get("appName") or item.get("name")),
            "platform": plat_txt or "-",
            "version": ver_or_meta,
            "release_date": _text(item.get("appUpgradeTime") or item.get("releaseDate") or item.get("updateTime")),
            "developer": _text(item.get("enterpriseName") or item.get("developer") or item.get("appSize") or "-"),
        })
    return out


def _parse_ssl_rows(raw: Any) -> List[Dict[str, Any]]:
    if not isinstance(raw, Mapping):
        return []
    items = []
    for k in ("certChain", "resultList", "list", "items", "data"):
        if isinstance(raw.get(k), list):
            items = raw[k]
            break
    if not items and any(k in raw for k in ("subject", "issuer", "validTo", "notAfter", "domain")):
        items = [raw]
    out = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        out.append({
            "domain": _text(item.get("domain") or item.get("commonName") or item.get("subject")),
            "issuer": _text(item.get("issuer") or item.get("caName")),
            "valid_from": _text(item.get("validFrom") or item.get("notBefore")),
            "valid_to": _text(item.get("validTo") or item.get("notAfter")),
            "protocol": _text(item.get("protocol") or item.get("sigAlg")),
        })
    return out


def build_cloud_asset_model(payload: Mapping[str, Any], *, dry_run: bool = False) -> Dict[str, Any]:
    """Build normalized Cloud Assets, Spend Ratio (raw precision), Domain/SSL & Tech Stack model."""
    subject = dict(payload.get("subject") or {})
    core = dict(payload.get("core_analysis") or {})
    ds = dict(payload.get("data_source") or {})

    subject_name = _text(subject.get("enterprise") or subject.get("match_raw"), "目标企业")
    overview = dict(core.get("cloud_assets_overview") or {}) if isinstance(core.get("cloud_assets_overview"), Mapping) else {}
    spend_raw = [dict(r) for r in (core.get("spend_dist") or []) if isinstance(r, Mapping)]
    vendor_raw = [dict(r) for r in (core.get("vendor_dist") or []) if isinstance(r, Mapping)]
    year_trend = [dict(r) for r in (core.get("domain_year_trend") or []) if isinstance(r, Mapping)]
    cap_dist = [dict(r) for r in (core.get("capability_dist") or []) if isinstance(r, Mapping)]
    domains = [dict(r) for r in (core.get("domain_records") or []) if isinstance(r, Mapping)]

    # Extended probing fields
    ip_rows = _parse_ip_rows(core.get("ip_list_ext"))
    app_rows = _parse_app_rows(core.get("app_list_ext"))
    ssl_rows = _parse_ssl_rows(core.get("ssl_chain_ext"))
    tech_kv_raw = core.get("website_tech_ext")
    tech_kv = [
        {"label": str(k), "value": _text(v)}
        for k, v in (tech_kv_raw.items() if isinstance(tech_kv_raw, Mapping) else [])
        if str(k) not in ("code", "msg", "message")
    ]

    metrics = [dict(m) for m in (payload.get("metrics") or []) if isinstance(m, Mapping)]
    insights = [dict(i) for i in (payload.get("insights") or []) if isinstance(i, Mapping)]

    spend_rows: List[Dict[str, Any]] = []
    for s in spend_raw:
        raw_val = s.get("支出占比") if s.get("支出占比") not in (None, "", "-") else s.get("支出占比数值")
        pct_num = source_ratio_percent(raw_val, already_percent=True)
        pct_str = format_source_ratio(raw_val, already_percent=True) if pct_num is not None else _text(raw_val)
        spend_rows.append({
            "vendor": _text(s.get("云厂商")),
            "ratio_display": pct_str,
            "ratio_num": float(pct_num) if pct_num is not None else 0.0,
        })

    vendor_rows = [
        {"vendor": _text(v.get("云厂商")), "services": int(_num(v.get("覆盖服务数")) or 0), "display": _text(v.get("覆盖服务数"))}
        for v in vendor_raw
    ]
    trend_rows = [
        {"year": _text(y.get("年份")), "count": int(_num(y.get("数量")) or 0)}
        for y in sorted(year_trend, key=lambda r: _text(r.get("年份")))
    ]
    domain_rows = [
        {
            "url": _text(d.get("网址")),
            "icp": _text(d.get("网站备案号")),
            "audit_time": _text(d.get("审核时间")),
            "is_home": _text(d.get("是否官网")),
        }
        for d in domains
    ]

    disclosures: List[str] = [
        "云厂商支出占比严格保留公开登记原始精度（不做四舍五入或补零）；域名明细受分页预算上限约束，超出部分已在 pagination 中披露。",
    ]
    pag = ds.get("pagination") or {}
    if isinstance(pag, Mapping):
        for k, v in pag.items():
            if isinstance(v, Mapping) and v.get("truncated"):
                disclosures.append(f"分页边界【{k}】：总计 {v.get('total', '-')} 条，本次拉取 {v.get('fetched', '-')} 条。")
    if dry_run or ds.get("dry_run"):
        disclosures.append("当前为 dry-run 样例模式，扩展 IP / SSL 证书链 / APP / 官网技术指标需在实测时探查。")

    kpis = [
        {"label": "有效域名 / 子域名", "value": f"{_text(overview.get('有效域名数量'))} / {_text(overview.get('子域名数量'))}", "hint": "域名资产覆盖广度与微服务/子站拆分粒度"},
        {"label": "上云资产规模等级", "value": _text(overview.get("上云资产等级")), "hint": f"云用量范围：{_text(overview.get('云用量范围'))}"},
        {"label": "接入云厂商", "value": _text(overview.get("云服务厂商")), "hint": _text(overview.get("云支出占比"), "各厂商占比见结构表")},
        {"label": "备案域名数(样本)", "value": str(len(domain_rows)), "hint": f"CDN 节点：{_text(overview.get('CDN 节点规模'))} | 海外服务器：{_text(overview.get('海外服务器'))}"},
        {"label": "IP / APP / SSL扩展记录", "value": f"{len(ip_rows)} / {len(app_rows)} / {len(ssl_rows)}", "hint": "公网IP、移动APP及SSL证书链扩展接口探测条数"},
    ]

    return {
        "subject_name": subject_name,
        "generated_at": _text(ds.get("generated_at")),
        "dry_run": bool(dry_run or ds.get("dry_run")),
        "kpis": kpis,
        "overview_kv": [{"label": str(k), "value": _text(v)} for k, v in overview.items()],
        "spend_rows": spend_rows,
        "vendor_rows": vendor_rows,
        "trend_rows": trend_rows,
        "capability_rows": [{"state": _text(c.get("能力状态")), "count": int(_num(c.get("数量")) or 0)} for c in cap_dist],
        "domain_rows": domain_rows,
        "ip_rows": ip_rows,
        "app_rows": app_rows,
        "ssl_rows": ssl_rows,
        "tech_kv": tech_kv,
        "metrics": metrics,
        "insights": insights,
        "disclosures": disclosures,
    }

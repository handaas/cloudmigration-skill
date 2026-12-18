#!/usr/bin/env python3
"""First-step data hygiene (dedup, domain/IP/SSL/App normalization & anomaly flags) for cloudmigration-skill."""
from __future__ import annotations

import datetime as dt
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_SENTINELS = {"", "-", "—", "--", "null", "none", "n/a", "暂无", "无", "未知"}
_IPV4_RE = re.compile(r"^(?:\d{1,3}\.){3}\d{1,3}$")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_ZERO_SIZE_RE = re.compile(r"^0+(?:\.0+)?\s*(?:kb|mb|gb|m|k|g|b)?$", re.I)


def norm_key(val: Any) -> str:
    if val in (None, ""):
        return ""
    s = str(val).strip().lower().replace("https://", "").replace("http://", "").rstrip("/")
    return "" if s in _SENTINELS else s


def _parse_iso_date(val: Any) -> Tuple[str, Optional[int]]:
    if not isinstance(val, str) or not val.strip():
        return "", None
    m = re.search(r"(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})", val)
    if not m:
        return val.strip(), None
    y, mo, da = int(m.group(1)), int(m.group(2)), int(m.group(3))
    return f"{y:04d}-{mo:02d}-{da:02d}", y


def _parse_any_date(val: Any) -> Optional[dt.date]:
    s = str(val or "").strip()
    if not s:
        return None
    m = re.search(r"(19\d{2}|20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})", s)
    if m:
        try:
            return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    for fmt in ("%b %d %H:%M:%S %Y GMT", "%b %d %H:%M:%S %Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(" ".join(s.split()), fmt).date()
        except ValueError:
            continue
    return None


def clean_cloud_payload(
    payload: Any,
    *,
    dataset: str,
    key_fields: Sequence[str],
    date_fields: Sequence[str] = (),
) -> Tuple[Any, Dict[str, Any]]:
    if not isinstance(payload, Mapping) and not isinstance(payload, list):
        return payload, {"dataset": dataset, "raw_count": 0, "dedup_removed": 0, "clean_count": 0, "anomaly_count": 0, "anomalies": []}
    list_key: str | None = None
    if isinstance(payload, list):
        rows = payload
    else:
        rows = []
        for k in ("resultList", "list", "items", "records", "data", "domainList", "ipList", "appList"):
            if isinstance(payload.get(k), list):
                list_key = k
                rows = payload[k]
                break
        if list_key is None:
            return payload, {"dataset": dataset, "raw_count": 0, "dedup_removed": 0, "clean_count": 0, "anomaly_count": 0, "anomalies": []}

    raw_count = 0
    dedup_removed = 0
    seen: set[Tuple[str, ...]] = set()
    cleaned: List[Any] = []
    anomalies: List[Dict[str, str]] = []
    now_year = dt.datetime.now().year

    for raw in rows:
        if not isinstance(raw, Mapping):
            continue
        raw_count += 1
        row = dict(raw)
        for df in date_fields:
            dv = row.get(df)
            if isinstance(dv, str) and dv.strip():
                norm_d, y = _parse_iso_date(dv)
                if y is not None:
                    row[df] = norm_d
                    if y < 1990 or y > now_year + 20:
                        anomalies.append({"dataset": dataset, "item": str(row.get(key_fields[0]) or "-")[:32], "issue": f"日期越界({dv})"})
        if dataset == "备案域名":
            u_val = norm_key(row.get("domainUrl") or row.get("网址") or row.get("domain"))
            if u_val and _IPV4_RE.match(u_val):
                anomalies.append({"dataset": dataset, "item": u_val, "issue": "备案网址字段含纯 IP 条目，已保留原记录并提示核查"})
        sig = tuple(norm_key(row.get(k)) for k in key_fields)
        if any(sig):
            if sig in seen:
                dedup_removed += 1
                continue
            seen.add(sig)
        cleaned.append(row)

    audit = {
        "dataset": dataset,
        "raw_count": raw_count,
        "dedup_removed": dedup_removed,
        "clean_count": len(cleaned),
        "anomaly_count": len(anomalies),
        "anomalies": anomalies[:8],
    }
    if isinstance(payload, list):
        return cleaned, audit
    out = dict(payload)
    out[list_key] = cleaned
    return out, audit


def clean_ip_list_payload(payload: Any, *, dataset: str = "公网IP列表") -> Tuple[Any, Dict[str, Any]]:
    """Clean & deduplicate nested icpList[].domainIps[] (or fallback to flat IP lists)."""
    if not isinstance(payload, Mapping):
        return clean_cloud_payload(payload, dataset=dataset, key_fields=("ip", "ipAddress"))
    icp_list = payload.get("icpList")
    if not isinstance(icp_list, list):
        return clean_cloud_payload(payload, dataset=dataset, key_fields=("ip", "ipAddress"))

    raw_count = 0
    dedup_removed = 0
    seen_pairs: set[Tuple[str, str]] = set()
    unique_ips: set[str] = set()
    anomalies: List[Dict[str, str]] = []
    cleaned_icp: List[Dict[str, Any]] = []

    for icp in icp_list:
        if not isinstance(icp, Mapping):
            continue
        icp_copy = dict(icp)
        dom = norm_key(icp.get("domain"))
        d_ips = icp.get("domainIps")
        if isinstance(d_ips, list):
            new_dips: List[Dict[str, Any]] = []
            for dip in d_ips:
                if not isinstance(dip, Mapping):
                    continue
                raw_count += 1
                ip_val = str(dip.get("ip") or "").strip()
                pair = (dom, ip_val)
                if ip_val and pair in seen_pairs:
                    dedup_removed += 1
                    continue
                if ip_val:
                    seen_pairs.add(pair)
                    unique_ips.add(ip_val)
                else:
                    anomalies.append({"dataset": dataset, "item": dom or "-", "issue": "公网 IP 字段为空"})
                row_clean = dict(dip)
                row_clean["ip"] = ip_val
                if isinstance(row_clean.get("ipAddress"), str):
                    row_clean["ipAddress"] = " ".join(row_clean["ipAddress"].split())
                if isinstance(row_clean.get("ipOperator"), str):
                    row_clean["ipOperator"] = " ".join(row_clean["ipOperator"].split())
                new_dips.append(row_clean)
            icp_copy["domainIps"] = new_dips
        cleaned_icp.append(icp_copy)

    clean_count = max(0, raw_count - dedup_removed)
    shared_bindings = max(0, clean_count - len(unique_ips))
    out = dict(payload)
    out["icpList"] = cleaned_icp
    audit = {
        "dataset": dataset,
        "raw_count": raw_count,
        "dedup_removed": dedup_removed,
        "clean_count": clean_count,
        "unique_ip_count": len(unique_ips),
        "shared_ip_bindings": shared_bindings,
        "anomaly_count": len(anomalies),
        "anomalies": anomalies[:8],
    }
    return out, audit


def clean_app_list_payload(payload: Any, *, dataset: str = "移动APP明细") -> Tuple[Any, Dict[str, Any]]:
    """Clean mobile app records: deduplicate, trim bloated related-app fields, flag abnormal ratings."""
    if not isinstance(payload, Mapping):
        return clean_cloud_payload(payload, dataset=dataset, key_fields=("appName", "name", "platform"), date_fields=("appUpgradeTime", "releaseDate", "updateTime"))
    list_key = None
    rows: List[Any] = []
    for k in ("resultList", "appList", "list", "items", "data"):
        if isinstance(payload.get(k), list):
            list_key = k
            rows = payload[k]
            break
    if list_key is None:
        return payload, {"dataset": dataset, "raw_count": 0, "dedup_removed": 0, "clean_count": 0, "anomaly_count": 0, "anomalies": []}

    raw_count = 0
    dedup_removed = 0
    stripped_related = 0
    seen: set[Tuple[str, str]] = set()
    cleaned: List[Dict[str, Any]] = []
    anomalies: List[Dict[str, str]] = []
    now_year = dt.datetime.now().year

    for raw in rows:
        if not isinstance(raw, Mapping):
            continue
        raw_count += 1
        row = dict(raw)
        name = " ".join(str(row.get("appName") or row.get("name") or "").split())
        os_list = row.get("appOSList")
        os_key = ",".join(sorted(str(x).strip().lower() for x in os_list if str(x).strip())) if isinstance(os_list, list) else norm_key(row.get("platform") or row.get("os"))
        sig = (name.lower(), os_key)
        if name and sig in seen:
            dedup_removed += 1
            continue
        if name:
            seen.add(sig)

        # Remove bloated third-party recommended app arrays & verbose HTML descriptions
        if "appRelatedApps" in row:
            row.pop("appRelatedApps", None)
            stripped_related += 1
        raw_desc = row.pop("appDesc", None)
        if isinstance(raw_desc, str) and raw_desc.strip():
            plain_desc = " ".join(_HTML_TAG_RE.sub(" ", raw_desc).split())
            row["appSummary"] = plain_desc[:100] + ("…" if len(plain_desc) > 100 else "")
        row.pop("appIcon", None)

        # Normalize placeholder 0MB package sizes
        sz = str(row.get("appSize") or "").strip()
        if sz and _ZERO_SIZE_RE.match(sz):
            row["appSize"] = ""

        # Validate appUpgradeTime / releaseDate
        for df in ("appUpgradeTime", "releaseDate", "updateTime"):
            dv = row.get(df)
            if isinstance(dv, str) and dv.strip():
                norm_d, y = _parse_iso_date(dv)
                if y is not None:
                    row[df] = norm_d
                    if y < 2005 or y > now_year + 2:
                        anomalies.append({"dataset": dataset, "item": name[:28] or "-", "issue": f"应用更新日期异常({dv})"})

        # Validate rating range (0 ~ 5.0); isolate anomalous values like 22.25
        rate_val = row.get("appRate")
        if rate_val not in (None, "", "-"):
            try:
                rf = float(str(rate_val).strip())
                if rf > 5.0 or rf < 0.0:
                    row["appRateRaw"] = rate_val
                    row["appRateAnomaly"] = True
                    anomalies.append({"dataset": dataset, "item": name[:28] or "-", "issue": f"应用评分越界({rate_val})，已标注为异常值"})
            except ValueError:
                pass

        # Deduplicate appStores by store name
        stores = row.get("appStores")
        if isinstance(stores, list):
            seen_st: set[str] = set()
            slim_stores: List[Dict[str, str]] = []
            for st in stores:
                if isinstance(st, Mapping):
                    sn = str(st.get("appStore") or "").strip()
                    if sn and sn.lower() not in seen_st:
                        seen_st.add(sn.lower())
                        slim_stores.append({"appStore": sn})
            row["appStores"] = slim_stores

        cleaned.append(row)

    out = dict(payload)
    out[list_key] = cleaned
    audit = {
        "dataset": dataset,
        "raw_count": raw_count,
        "dedup_removed": dedup_removed,
        "clean_count": len(cleaned),
        "stripped_related": stripped_related,
        "anomaly_count": len(anomalies),
        "anomalies": anomalies[:8],
    }
    return out, audit


def clean_ssl_chain_payload(payload: Any, *, dataset: str = "SSL证书链") -> Tuple[Any, Dict[str, Any]]:
    """Deduplicate duplicate intermediate CA entries & flag expiring/expired leaf certificates."""
    if not isinstance(payload, Mapping):
        return payload, {"dataset": dataset, "raw_count": 0, "dedup_removed": 0, "clean_count": 0, "anomaly_count": 0, "anomalies": []}

    raw_count = 0
    dedup_removed = 0
    anomalies: List[Dict[str, str]] = []
    today = dt.date.today()

    def _clean_site(site: Mapping[str, Any]) -> Dict[str, Any]:
        nonlocal raw_count, dedup_removed
        site_copy = dict(site)
        chain = site.get("certificateChain")
        if not isinstance(chain, list):
            return site_copy
        seen_fp: set[Tuple[str, str]] = set()
        cleaned_chain: List[Dict[str, Any]] = []
        site_dom = str(site.get("domain") or "").strip()
        for idx, cert in enumerate(chain):
            if not isinstance(cert, Mapping):
                continue
            raw_count += 1
            cn = str(cert.get("commonName") or cert.get("subject") or "").strip()
            fp = str(cert.get("fingerprint") or "").strip()
            c_idx = cert.get("index", idx)
            sig = (cn.lower(), fp.lower())
            if c_idx != 0 and fp and sig in seen_fp:
                dedup_removed += 1
                continue
            if fp:
                seen_fp.add(sig)
            cleaned_chain.append(dict(cert))
            if c_idx == 0:
                dt_to = _parse_any_date(cert.get("notAfter") or cert.get("validTo"))
                if dt_to is not None:
                    days_left = (dt_to - today).days
                    if days_left < 0:
                        anomalies.append({"dataset": dataset, "item": cn or site_dom or "-", "issue": f"终端证书已过期 {abs(days_left)} 天（{dt_to.isoformat()}）"})
                    elif days_left <= 30:
                        anomalies.append({"dataset": dataset, "item": cn or site_dom or "-", "issue": f"终端证书将于 {days_left} 天后到期（{dt_to.isoformat()}）"})
        site_copy["certificateChain"] = cleaned_chain
        return site_copy

    if isinstance(payload.get("sites"), list):
        out = dict(payload)
        out["sites"] = [_clean_site(s) for s in payload["sites"] if isinstance(s, Mapping)]
    elif isinstance(payload.get("certificateChain"), list):
        out = _clean_site(payload)
    else:
        return payload, {"dataset": dataset, "raw_count": 0, "dedup_removed": 0, "clean_count": 0, "anomaly_count": 0, "anomalies": []}

    clean_count = max(0, raw_count - dedup_removed)
    audit = {
        "dataset": dataset,
        "raw_count": raw_count,
        "dedup_removed": dedup_removed,
        "clean_count": clean_count,
        "anomaly_count": len(anomalies),
        "anomalies": anomalies[:8],
    }
    return out, audit


def audit_live_ip_mining(live_ip_ext: Any) -> Dict[str, Any]:
    """Build hygiene audit record for real-time DoH IP mining & BGP/ASN enrichment."""
    if not isinstance(live_ip_ext, Mapping) or not live_ip_ext.get("probed"):
        return {"dataset": "公网IP解析与ASN核验", "raw_count": 0, "dedup_removed": 0, "clean_count": 0, "anomaly_count": 0, "anomalies": []}
    newly = int(live_ip_ext.get("newly_mined_ips") or 0)
    merged_u = int(live_ip_ext.get("merged_unique_ips") or 0)
    prov_corr = int(live_ip_ext.get("provider_corrected_count") or 0)
    geo_corr = int(live_ip_ext.get("geo_corrected_count") or 0)
    enriched = int(live_ip_ext.get("enriched_asn_ips") or 0)
    hosts_p = int(live_ip_ext.get("hosts_probed") or 0)
    hosts_r = int(live_ip_ext.get("hosts_resolved") or 0)
    return {
        "dataset": "公网IP解析与ASN核验",
        "raw_count": newly,
        "dedup_removed": 0,
        "clean_count": newly,
        "live_hosts_probed": hosts_p,
        "live_hosts_resolved": hosts_r,
        "live_merged_unique_ips": merged_u,
        "live_enriched_asn": enriched,
        "live_newly_mined": newly,
        "live_provider_corrected": prov_corr,
        "live_geo_corrected": geo_corr,
        "anomaly_count": 0,
        "anomalies": [],
    }


def summarize_hygiene(audits: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    raw_total = sum(int(a.get("raw_count") or 0) for a in audits)
    dedup_total = sum(int(a.get("dedup_removed") or 0) for a in audits)
    clean_total = sum(int(a.get("clean_count") or 0) for a in audits)
    anoms: List[Dict[str, str]] = []
    anomaly_total = 0
    findings_and_actions: List[Dict[str, str]] = []

    ip_unique = 0
    ip_shared = 0
    stripped_rel = 0
    live_info: Optional[Mapping[str, Any]] = None
    for a in audits:
        a_list = list(a.get("anomalies") or [])
        anoms.extend(a_list)
        anomaly_total += int(a.get("anomaly_count") if a.get("anomaly_count") is not None else len(a_list))
        if a.get("dataset") == "公网IP列表":
            ip_unique = int(a.get("unique_ip_count") or 0)
            ip_shared = int(a.get("shared_ip_bindings") or 0)
        if a.get("dataset") == "移动APP明细":
            stripped_rel = int(a.get("stripped_related") or 0)
        if a.get("dataset") in ("公网IP解析与ASN核验", "公网IP实时挖掘与修正") and int(a.get("live_enriched_asn") or 0) > 0:
            live_info = a

    # Always use the authoritative merged unique IP count when live mining ran!
    final_unique_ips = int(live_info.get("live_merged_unique_ips") or 0) if live_info else 0
    if final_unique_ips <= 0:
        final_unique_ips = ip_unique

    if live_info:
        hp = int(live_info.get("live_hosts_probed") or 0)
        hr = int(live_info.get("live_hosts_resolved") or 0)
        newly = int(live_info.get("live_newly_mined") or 0)
        enr = int(live_info.get("live_enriched_asn") or 0)
        pc = int(live_info.get("live_provider_corrected") or 0)
        findings_and_actions.append({
            "问题类型": "公网 IP 解析补充与 ASN 归属核验",
            "发现情况": f"核验 {hp} 个企业域名解析（有效解析 {hr} 个），补充活跃公网 IP {newly} 个，最终合并唯一公网 IP {final_unique_ips} 个并完成 {enr} 个 IP 的 ASN 与归属机构识别（细化模糊云商标注 {pc} 处）。",
            "处理方式": f"全报告公网 IP 总量（{final_unique_ips} 个）、云商归属、部署属性与海外节点结论均以最新实时核验结果为准统一口径输出。",
        })

    if dedup_total > 0:
        ds_bits = [f"{a.get('dataset')}去重 {a.get('dedup_removed')} 条" for a in audits if int(a.get("dedup_removed") or 0) > 0]
        findings_and_actions.append({
            "问题类型": "重复记录与冗余证书链去重",
            "发现情况": f"在原始 {raw_total} 条资产明细中检出 {dedup_total} 条重复项（{'、'.join(ds_bits)}）。",
            "处理方式": f"已按主键及证书指纹自动去重，保留 {clean_total} 条唯一有效明细进入统计与展示。",
        })
    if final_unique_ips > 0 and ip_shared > 0:
        findings_and_actions.append({
            "问题类型": "多域名共用公网 IP 归并聚合",
            "发现情况": f"公网域名解析明细中存在 {ip_shared} 条多域名复用同一公网 IP 的重叠绑定记录。",
            "处理方式": f"已在台账与图表中统一按 {final_unique_ips} 个唯一公网 IP 聚合归并，并完整保留每个 IP 对应的全部解析域名清单，避免重复计数。",
        })
    if stripped_rel > 0:
        findings_and_actions.append({
            "问题类型": "移动应用冗余推荐字段清理",
            "发现情况": f"接口返回的 {stripped_rel} 款移动应用明细附带第三方关联推荐应用列表及富文本 HTML 简介，存在噪声干扰。",
            "处理方式": "已剥离第三方推荐应用字段并清理 HTML 标签与 0MB 占位安装包容量，仅保留目标企业自有应用核心指标。",
        })
    if anomaly_total > 0:
        # Prioritize distinct anomaly categories (SSL expiry, APP rating, pure-IP domain) in preview
        ordered_anoms = sorted(
            anoms,
            key=lambda x: (0 if x.get("dataset") == "SSL证书链" else (1 if x.get("dataset") == "移动APP明细" else 2)),
        )
        seen_ds: set[str] = set()
        diverse_samples: List[Dict[str, str]] = []
        for x in ordered_anoms:
            ds_k = str(x.get("dataset") or "")
            if ds_k not in seen_ds:
                seen_ds.add(ds_k)
                diverse_samples.append(x)
        for x in ordered_anoms:
            if len(diverse_samples) >= 3:
                break
            if x not in diverse_samples:
                diverse_samples.append(x)
        sample_txt = "；".join(f"{x.get('item', '-')}: {x.get('issue', '')}" for x in diverse_samples[:3])
        findings_and_actions.append({
            "问题类型": "异常值识别与效期校验",
            "发现情况": f"共检出 {anomaly_total} 处字段异常或效期告警（代表项：{sample_txt}）。",
            "处理方式": "对越界评分、非标准纯 IP 备案条目及临期/过期证书均已保留原始记录并单独标注警示，不静默篡改源数据。",
        })

    parts = [f"核查云资产、域名、IP、移动应用与证书明细共 {raw_total} 条，清洗后有效 {clean_total} 条"]
    if final_unique_ips > 0:
        parts.append(f"合并唯一公网 IP {final_unique_ips} 个")
    if dedup_total:
        parts.append(f"去重剔除 {dedup_total} 条")
    if anomaly_total:
        parts.append(f"标注异常/效期提醒 {anomaly_total} 处")
    return {
        "raw_records": raw_total,
        "dedup_removed": dedup_total,
        "clean_records": clean_total,
        "unique_ip_count": final_unique_ips,
        "anomaly_count": anomaly_total,
        "anomalies": anoms[:15],
        "findings_and_actions": findings_and_actions,
        "datasets": [dict(a) for a in audits],
        "summary_text": "；".join(parts) + "。",
    }

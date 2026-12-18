#!/usr/bin/env python3
"""Executive Conclusion Synthesis Engine for cloudmigration-skill (Severity x Confidence ranked, sample-gated)."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_SEV_WEIGHT = {
    "P0红线": 100.0,
    "P0阻断": 100.0,
    "高关注": 90.0,
    "合规核查(控股/管理)": 82.0,
    "合规核查(集团关联)": 74.0,
    "合规核查": 74.0,
    "中关注": 70.0,
    "核心发现": 60.0,
    "样本观察": 48.0,
    "提示参考": 42.0,
}

_PROTECTED_PHRASES = (
    "未提供当事人角色",
    "未按事件去重",
    "跨产品数量不可相加",
    "不代表独立案件数",
    "负面舆情提示",
    "主体未确认",
    "未返回下游行业",
    "不作违法定性",
    "采购侧统计为空，不能据此宣称该企业存在采购需求",
)

_PROTECTED_FEATURES = (
    "司法记录核验",
    "关联投资与司法暴露",
    "扩张活动与司法暴露",
    "扩张活动交叉线索",
    "采购与中标角色区分",
    "负面舆情提示",
)

_GAP_PREFIXES = ("主体解析受阻", "数据缺口", "数据状态", "输入未唯一")

_HEDGE_ONLY_RE = re.compile(
    r"(仅描述|仅表示|仅为|仅说明|仅按|不能据此|不代表|不等同|不直接|不作|不推断|不足以)"
)
_ACTION_RE = re.compile(r"(建议|优先|应当|核查|核验|跟进|重点|立即|纳入|锁定|预警|排查|切入|拓展)")


def _s(v: Any, default: str = "-") -> str:
    if v in (None, "", [], {}):
        return default
    return " ".join(str(v).split()) or default


def _is_blocked_or_empty(report: Mapping[str, Any]) -> bool:
    subj = report.get("subject") or {}
    ds = report.get("data_source") or {}
    qr = ds.get("quality_report") or {}
    if subj.get("blocked_reason") or subj.get("requires_confirmation") or ds.get("blocked_reason"):
        return True
    if subj.get("resolved") is False:
        return True
    if "populated_sections" in qr and int(qr.get("populated_sections") or 0) == 0:
        return True
    return False


def _pagination_gate(report: Mapping[str, Any]) -> Dict[str, Any]:
    """Compute sample-size gate and truncation status from pagination + data_hygiene."""
    ds = report.get("data_source") or {}
    pag = ds.get("pagination") or {}
    hyg = ds.get("data_hygiene") or {}
    truncated: List[Tuple[str, int, int]] = []
    max_total = 0
    total_fetched = 0
    items = pag.items() if isinstance(pag, Mapping) else []
    for lbl, info in items:
        if not isinstance(info, Mapping):
            continue
        f = int(info.get("fetched") or info.get("count") or 0)
        t = int(info.get("total") or 0)
        total_fetched += f
        max_total = max(max_total, t)
        if t > f and f > 0:
            truncated.append((str(lbl), f, t))
    clean_n = int(hyg.get("clean_records") or hyg.get("clean_rows") or hyg.get("raw_records") or hyg.get("raw_total") or total_fetched or 0)
    small_truncated = any(f < 30 and t > f for _, f, t in truncated)
    return {
        "clean_n": clean_n,
        "max_total": max_total,
        "truncated": truncated,
        "small_truncated": small_truncated,
    }


def _detail_conf(sample_n: int, gate: Mapping[str, Any], *, is_stats: bool = False, is_l4: bool = False) -> Tuple[str, float]:
    if is_l4:
        return "高置信（公开公告交叉核对）", 0.96
    if is_stats:
        return "高置信（公开全量口径）", 0.95
    trunc = gate.get("truncated") or []
    if sample_n >= 30:
        return f"中置信（样本 {sample_n} 条）", 0.85
    if trunc and sample_n > 0:
        lbl, f, t = trunc[0]
        return f"样本观察（{f}/{t} 条）", 0.68
    if sample_n > 0:
        return f"样本观察（{sample_n} 条）", 0.72
    return "线索观察", 0.60


def _mk(
    severity: str,
    confidence: str,
    conf_score: float,
    layer: str,
    headline: str,
    evidence: str,
    action: str,
    *,
    tone: str = "navy",
) -> Dict[str, Any]:
    sev = severity.strip() or "核心发现"
    w = _SEV_WEIGHT.get(sev, 52.0) * max(0.5, min(1.0, conf_score))
    act = action.strip().rstrip("。；; ")
    if not act.startswith(("建议", "切勿", "重点", "针对", "结合", "围绕")):
        act = "建议" + act
    hl = headline.strip().rstrip("。；; ")
    ev = evidence.strip().rstrip("。；; ")
    return {
        "severity": sev,
        "confidence": confidence,
        "score": round(w, 1),
        "layer": layer.strip(),
        "tone": tone,
        "headline": hl,
        "evidence": ev,
        "action": act + "。",
        "summary_line": f"【{sev}｜{confidence}】{hl}；{act}。",
    }


def _tone_for_sev(sev: str) -> str:
    if sev in ("P0红线", "P0阻断", "高关注"):
        return "warn"
    if sev in ("中关注",):
        return "accent"
    return "navy"


def _apply_conclusions(
    report: Dict[str, Any],
    forensics_key: str,
    findings: List[Dict[str, Any]],
    *,
    consolidated_limit_note: str = "",
) -> Dict[str, Any]:
    if not findings:
        return report

    # Deduplicate by layer & headline prefix, then rank by severity * confidence
    seen_layers: set[str] = set()
    seen_heads: set[str] = set()
    uniq: List[Dict[str, Any]] = []
    for item in sorted(findings, key=lambda x: (-float(x.get("score") or 0), x.get("layer", ""))):
        l_key = re.sub(r"\s+", "", item.get("layer", ""))
        h_key = re.sub(r"\s+", "", item.get("headline", ""))[:22]
        if not h_key or h_key in seen_heads or (l_key and l_key in seen_layers):
            continue
        seen_heads.add(h_key)
        if l_key:
            seen_layers.add(l_key)
        uniq.append(item)

    top = uniq[:6]
    for idx, item in enumerate(top, 1):
        item["rank"] = idx

    core = report.setdefault("core_analysis", {})
    fobj = core.get(forensics_key)
    if isinstance(fobj, dict):
        fobj["synthesized_conclusions"] = top
    else:
        report["synthesized_conclusions"] = top

    # 1. Wire executive_highlights (4 crisp, non-overlapping cards for HTML & MD brief)
    report["executive_highlights"] = [
        {
            "tone": c.get("tone") or _tone_for_sev(c["severity"]),
            "tag": f"{c['severity']}｜{c['confidence']}",
            "title": c["layer"],
            "body": f"{c['evidence']}。{c['action']}",
        }
        for c in top[:4]
    ]

    # 2. Wire executive_summary
    existing_exec = list(report.get("executive_summary") or [])
    gap_lines = [str(x) for x in existing_exec if any(str(x).startswith(p) for p in _GAP_PREFIXES)]
    new_exec = gap_lines + [c["summary_line"] for c in top[:5]]
    report["executive_summary"] = list(dict.fromkeys(new_exec))

    # 3. Wire insights (replace hedge-only boilerplate with crisp actionable insights)
    old_insights = [x for x in (report.get("insights") or []) if isinstance(x, Mapping)]
    protected: List[Dict[str, Any]] = []
    for ins in old_insights:
        feat = str(ins.get("feature") or "")
        blob = f"{feat} {ins.get('evidence', '')} {ins.get('interpretation', '')}"
        if feat in _PROTECTED_FEATURES or any(p in blob for p in _PROTECTED_PHRASES):
            protected.append(dict(ins))

    synth_insights: List[Dict[str, Any]] = [
        {
            "feature": f"[{c['severity']}] {c['layer']}",
            "evidence": f"{c['evidence']}（{c['confidence']}）。",
            "interpretation": f"{c['headline']}；{c['action']}",
        }
        for c in top[:6]
    ]
    report["insights"] = synth_insights + protected
    if isinstance(core.get("cloud_asset"), dict):
        core["cloud_asset"]["insights"] = list(report["insights"])

    # 4. Consolidate boundary note once in caliber.limit
    caliber = report.get("caliber")
    if isinstance(caliber, dict):
        gate = _pagination_gate(report)
        extra_bits: List[str] = []
        if consolidated_limit_note and consolidated_limit_note not in str(caliber.get("limit") or ""):
            extra_bits.append(consolidated_limit_note)
        if gate["small_truncated"]:
            lbl, f, t = gate["truncated"][0]
            gate_txt = f"采样边界提示：{lbl}当前采集 {f}/{t} 条，明细级规律标注为「样本观察」，如需扩展明细深度可扩大分页采样范围复核。"
            if "采样边界提示" not in str(caliber.get("limit") or ""):
                extra_bits.append(gate_txt)
        if extra_bits:
            caliber["limit"] = (str(caliber.get("limit") or "").rstrip("；。") + "；" + "；".join(extra_bits)).lstrip("；")

    return report


def _extract_findings(report: Mapping[str, Any]) -> List[Dict[str, Any]]:
    core = report.get("core_analysis") or {}
    f = core.get("cloud_forensics") or {}
    ca = core.get("cloud_asset") or {}
    gate = _pagination_gate(report)
    out: List[Dict[str, Any]] = []

    # 1. Surface high-priority forensic findings directly (SSL expiry, architecture layer / IDC-cloud split, planned projects, bid role distinction)
    for fd in (f.get("findings") or []):
        if not isinstance(fd, Mapping):
            continue
        layer = str(fd.get("layer") or "云架构分析").strip()
        sev = str(fd.get("risk_level") or "核心发现").strip()
        is_cross = layer in ("IT自采动向", "招投标角色区分", "拟建项目投入")
        conf, cs = _detail_conf(len(ca.get("domain_rows") or []), gate, is_stats=not is_cross, is_l4=is_cross)
        out.append(_mk(
            sev,
            conf,
            cs,
            layer,
            str(fd.get("title") or "-"),
            str(fd.get("evidence") or "-"),
            str(fd.get("action") or "结合现有公网云足迹推进架构评估与安全加固"),
            tone=_tone_for_sev(sev),
        ))

    # 2. Core cloud & digital footprint summary (only if distinct from forensics layers)
    mmap = {str(m.get("label") or ""): str(m.get("value") or "-") for m in (report.get("metrics") or []) if isinstance(m, Mapping)}
    dom_cnt = mmap.get("有效域名数") or "-"
    sub_cnt = mmap.get("子域名数") or "-"
    tier_v = mmap.get("上云资产等级") or "-"
    named_cnt = int(ca.get("named_vendor_count") or 0)
    agg_cnt = len(ca.get("aggregate_buckets") or [])
    if dom_cnt != "-" or tier_v != "-":
        conf, cs = _detail_conf(len(ca.get("domain_rows") or []), gate, is_stats=True)
        ip_u = len(ca.get("ip_unique_rows") or [])
        app_tot = ca.get("app_total_upstream")
        app_txt = f"{app_tot} 款（采样 {len(ca.get('app_rows') or [])} 款）" if app_tot else f"{len(ca.get('app_rows') or [])} 款"
        vendor_txt = f"具名服务商 {named_cnt} 家" + (f"（另含 {agg_cnt} 项未具名归类）" if agg_cnt else "")
        dom_tot = ca.get("domain_total_upstream") or mmap.get("备案域名数", "-")
        ev_bits = [f"上云资产等级「{tier_v}」，识别{vendor_txt}，有效域名 {dom_cnt} 个、子域名 {sub_cnt} 个、公开备案域名 {dom_tot} 条"]
        if ip_u > 0 or ca.get("app_rows"):
            ev_bits.append(f"唯一公网 IP {ip_u} 个、移动应用 {app_txt}")
        out.append(_mk(
            "核心发现",
            conf,
            cs,
            "云资产与公网底座规模",
            f"企业上云资产等级「{tier_v}」，识别{vendor_txt}与大规模域名/应用底座",
            "；".join(ev_bits),
            "结合多域公网资产规模评估年度云资源、CDN 与安全运维服务需求",
            tone="navy",
        ))

    return out


def synthesize_cloud_conclusions(report: Dict[str, Any]) -> Dict[str, Any]:
    """Synthesize top ranked, non-overlapping, confidence-tagged conclusions."""
    if not isinstance(report, dict) or _is_blocked_or_empty(report):
        return report
    findings = _extract_findings(report)
    if not findings:
        return report
    return _apply_conclusions(
        report,
        "cloud_forensics",
        findings,
        consolidated_limit_note="所有口径边界与样本范围已统一收口至口径说明，结论严格基于已返回客观数据与标注置信度。",
    )

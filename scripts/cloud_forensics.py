#!/usr/bin/env python3
"""Cloud architecture, certificate security & IT-project alignment analysis for cloudmigration-skill."""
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
    if not s or s == "-":
        return None
    m = re.search(r"(19\d{2}|20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})", s)
    if m:
        try:
            return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    for fmt in ("%b %d %H:%M:%S %Y GMT", "%b %d %H:%M:%S %Y"):
        try:
            return dt.datetime.strptime(" ".join(s.split()), fmt).date()
        except ValueError:
            continue
    return None


def _probe_scope(label: str, count: int, total: Any, info: Mapping[str, Any]) -> tuple[str, bool]:
    """A confirmed zero and a first page with no usable response have different meanings."""
    reason = info.get("stop_reason")
    pending = reason == "billing_unconfirmed"
    if not count and (pending or reason == "error" or total is None):
        return f"{label}记录待确认", False
    complete = str(count) == str(total) and info.get("source_exhausted", True)
    if complete:
        return f"已核查{label} {count} 条（全量拉取）", True
    note = f"公开总量 {total} 条" if total is not None else "公开总量未披露"
    if pending or reason == "error":
        note += "，后续记录待确认"
    return f"已核查{label}样本 {count} 条（{note}）", True


def analyze_cloud_forensics(
    core: Mapping[str, Any],
    *,
    cross_probe: Optional[Mapping[str, Any]] = None,
    deep_probe_enabled: bool = False,
    extended_enabled: bool = True,
) -> Dict[str, Any]:
    findings: List[Dict[str, Any]] = []
    asset_data = core.get("cloud_asset")
    asset_model = asset_data if isinstance(asset_data, Mapping) else {}
    spend_rows = [r for r in (asset_model.get("spend_rows") or []) if isinstance(r, Mapping)]
    named_spend = [r for r in spend_rows if not r.get("is_aggregate") and r.get("ratio_num") is not None]
    vendor_rows = [r for r in (asset_model.get("vendor_rows") or []) if isinstance(r, Mapping)]
    arch_layers = [r for r in (asset_model.get("architecture_layers") or []) if isinstance(r, Mapping)]
    domain_rows = [r for r in (core.get("domain_records") or []) if isinstance(r, Mapping)]
    named_vendor_cnt = int(asset_model.get("named_vendor_count") or len(named_spend) or len(vendor_rows))

    # 1. Architectural Layer & Single-Cloud Concentration Analysis
    layer_map = {str(x.get("layer")): x for x in arch_layers}
    idc_layer = layer_map.get("运营商/IDC")
    pub_layer = layer_map.get("公有云厂商")
    cdn_layer = layer_map.get("CDN与边缘安全")
    pub_rows = [r for r in named_spend if r.get("layer") == "公有云厂商"]

    if named_spend:
        top_s = max(named_spend, key=lambda x: _parse_num(x.get("ratio_num")) or 0.0)
        top_val = _parse_num(top_s.get("ratio_num")) or 0.0
        top_name = str(top_s.get("clean_vendor") or top_s.get("vendor") or "-")
        raw_disp = str(top_s.get("ratio_display") or "-")

        if top_val >= 75.0:
            findings.append({
                "layer": "单云锁定",
                "title": "单一服务商支出高度集中（多云容灾关注）",
                "risk_level": "高关注" if top_val >= 85.0 else "中关注",
                "evidence": f"主力服务商「{top_name}」公开登记支出占比 {raw_disp}（共识别具名服务商 {named_vendor_cnt} 家）。",
                "action": "评估核心业务跨可用区/多云容灾与成本对标方案，降低单一服务商故障或涨价影响。",
            })
        elif idc_layer and float(idc_layer.get("share_num") or 0.0) >= 50.0:
            idc_pct = float(idc_layer.get("share_num") or 0.0)
            pub_pct = float(pub_layer.get("share_num") or 0.0) if pub_layer else 0.0
            top_idc = [r for r in named_spend if r.get("layer") == "运营商/IDC"][:2]
            idc_ev = "、".join(f"{r.get('clean_vendor', r.get('vendor'))}({r.get('ratio_display')})" for r in top_idc)
            pub_detail = ""
            if pub_rows:
                p0 = pub_rows[0]
                p0_share_in_pub = (float(p0.get("ratio_num") or 0.0) / pub_pct) * 100.0 if pub_pct > 0 else 0.0
                pub_detail = f"；公有云侧合计约 {pub_pct:.2f}%（推算），其中「{p0.get('clean_vendor', p0.get('vendor'))}」单家占比 {p0.get('ratio_display')}（占公有云份额约 {p0_share_in_pub:.2f}%）"
            findings.append({
                "layer": "架构分层",
                "title": "运营商 IDC 主导叠加公有云单云集中（混合云迁移窗口）",
                "risk_level": "中关注",
                "evidence": f"运营商/IDC 层合计约 {idc_pct:.2f}%（推算，主力：{idc_ev}）{pub_detail}。",
                "action": "针对高占比传统 IDC/专线负载切入混合云弹性扩容方案，同时围绕公有云主力厂商开展备选二供与灾备架构对接。",
            })
        elif pub_rows and pub_layer and float(pub_layer.get("share_num") or 0.0) > 0:
            p0 = pub_rows[0]
            pub_pct = float(pub_layer.get("share_num") or 0.0)
            p0_in_pub = (float(p0.get("ratio_num") or 0.0) / pub_pct) * 100.0
            if p0_in_pub >= 70.0 and len(pub_rows) >= 2:
                findings.append({
                    "layer": "多云结构",
                    "title": "公有云资源集中于单一主力云商",
                    "risk_level": "提示参考",
                    "evidence": f"公有云合计约 {pub_pct:.2f}%（推算），其中「{p0.get('clean_vendor')}」占比 {p0.get('ratio_display')}（占公有云侧约 {p0_in_pub:.2f}%）。",
                    "action": "结合业务峰值弹性与多活容灾需求，评估次主力云商资源承接能力与跨云成本优化空间。",
                })
    elif len(vendor_rows) == 1:
        findings.append({
            "layer": "单云依赖",
            "title": "仅检出单一云服务商记录",
            "risk_level": "提示参考",
            "evidence": f"当前仅识别 1 家云服务商「{vendor_rows[0].get('clean_vendor') or vendor_rows[0].get('vendor', '-')}」。",
            "action": "若为混合云架构，建议核查私有云或二级业务域名是否归属子公司主体。",
        })

    # 2. SSL Certificate Chain Security & Expiry Check (extended_enabled only)
    if extended_enabled:
        ssl_rows = [r for r in (asset_model.get("ssl_rows") or []) if isinstance(r, Mapping)]
        leaf_certs = [s for s in ssl_rows if s.get("is_leaf")] or ssl_rows
        today = dt.date.today()
        expired_items: List[str] = []
        exp30_items: List[str] = []
        exp90_items: List[str] = []
        for s in leaf_certs:
            dt_to = _parse_date(s.get("valid_to"))
            if dt_to is None:
                continue
            days = (dt_to - today).days
            lbl = f"{s.get('domain') or s.get('site_domain')}（{dt_to.isoformat()}）"
            if days < 0:
                expired_items.append(f"{lbl}已过期{abs(days)}天")
            elif days <= 30:
                exp30_items.append(f"{lbl}余{days}天")
            elif days <= 90:
                exp90_items.append(f"{lbl}余{days}天")
        if expired_items or exp30_items:
            alert_txt = "；".join(expired_items + exp30_items)
            findings.append({
                "layer": "证书安全",
                "title": "核心站点 SSL/TLS 证书临期或已过期预警",
                "risk_level": "高关注",
                "evidence": f"已核验 {len(leaf_certs)} 个核心站点终端证书，发现临期/过期风险：{alert_txt}。",
                "action": "建议立即启动提前续证并排查自动化签发与 CDN 节点证书同步状态，防止官网或开放接口 HTTPS 中断。",
            })
        elif exp90_items:
            findings.append({
                "layer": "证书安全",
                "title": "站点 SSL 证书将在 90 天内到期",
                "risk_level": "中关注",
                "evidence": f"终端证书近期到期清单：{'；'.join(exp90_items)}。",
                "action": "建议纳入未来季度证书轮换计划，确认泛域名通配符证书在各边缘节点的自动下发机制。",
            })
        elif leaf_certs:
            near = (asset_model.get("ssl_summary") or {}).get("nearest_expiry")
            near_txt = f"，最近到期为 {near['common_name']}（{near['valid_to']}，余 {near['days_left']} 天）" if near else ""
            findings.append({
                "layer": "证书安全",
                "title": "已检核心站点 SSL/TLS 证书均在有效期内",
                "risk_level": "提示参考",
                "evidence": f"共核验 {len(leaf_certs)} 个核心站点终端证书，均处于有效状态{near_txt}。",
                "action": "建议持续监控泛域名证书续签周期，确保主站与子业务域名同步更新。",
            })

    # 3. Public IP Geo & Cloud Exposure + Mobile APP Footprint (extended_enabled only)
    if extended_enabled:
        ip_unique = [r for r in (asset_model.get("ip_unique_rows") or []) if isinstance(r, Mapping)]
        ip_raw_cnt = len(asset_model.get("ip_rows") or [])
        isp_dist = [r for r in (asset_model.get("ip_isp_dist") or []) if isinstance(r, Mapping)]
        reg_dist = [r for r in (asset_model.get("ip_region_dist") or []) if isinstance(r, Mapping)]
        live_ip_data = asset_model.get("live_ip_summary")
        live_ip = live_ip_data if isinstance(live_ip_data, Mapping) else {}
        if ip_unique:
            isp_txt = "、".join(f"{x['name']} {x['count']} 个" for x in isp_dist[:6])
            city_txt = "、".join(f"{x['name']}({x['count']})" for x in reg_dist[:5])
            ev_ip = (
                f"共识别唯一公网 IP {len(ip_unique)} 个，分布于 {len(reg_dist)} 个城市（主力：{city_txt}），"
                f"归属为{isp_txt}。"
            )
            findings.append({
                "layer": "公网暴露面",
                "title": "公网 IP 规模与多地域云商部署分布",
                "risk_level": "提示参考",
                "evidence": ev_ip,
                "action": "建议按云商与地域建立公网资产清单，定期排查活跃节点与多域名复用 IP 的端口策略及 WAF 覆盖。",
            })

        # 3B. Overseas Cloud & Multi-Cloud Routing Conclusions (based directly on verified DNS/CNAME evidence)
        if live_ip.get("probed"):
            ov_clues = [x for x in (live_ip.get("overseas_clues") or []) if isinstance(x, Mapping)]
            cn_recs = [x for x in (live_ip.get("cname_records") or []) if isinstance(x, Mapping)]
            arch_tags_all: List[str] = []
            cn_provs_all: List[str] = []
            for cr in cn_recs:
                for t in (cr.get("arch_tags") or []):
                    if t not in arch_tags_all:
                        arch_tags_all.append(t)
                for p in (cr.get("providers") or []):
                    if p not in cn_provs_all:
                        cn_provs_all.append(p)
            if ov_clues or (len(cn_recs) >= 3 and (cn_provs_all or arch_tags_all)):
                bits: List[str] = []
                if ov_clues:
                    ov0 = ov_clues[0]
                    bits.append(f"已在{ov0.get('region')}部署海外云业务入口（{ov0.get('host')} → {ov0.get('cname')}）")
                if cn_provs_all or arch_tags_all:
                    prov_str = "、".join(cn_provs_all[:4]) if cn_provs_all else "多云路由"
                    tag_str = f"及{'、'.join(arch_tags_all[:4])}" if arch_tags_all else ""
                    bits.append(f"公网业务识别 {len(cn_recs)} 条 CNAME 路由链，涵盖{prov_str}{tag_str}")
                findings.append({
                    "layer": "海外节点与公网路由",
                    "title": "已部署海外云节点并采用 CDN / GTM 多云路由架构" if ov_clues else "公网业务采用 CDN / GTM 与多网关流量调度架构",
                    "risk_level": "中关注" if ov_clues else "提示参考",
                    "evidence": "；".join(bits) + "。",
                    "action": "建议结合出海节点做好跨境访问安全与合规配置，并在证书及防护策略更新时同步覆盖 CDN、GTM 与边缘网关。",
                })

        app_rows = [r for r in (asset_model.get("app_rows") or []) if isinstance(r, Mapping)]
        app_tot = asset_model.get("app_total_upstream")
        if app_rows:
            top_apps = "、".join(
                f"{a['app_name']}({a['download_display']})" if a.get("download_display") not in (None, "", "-") else str(a["app_name"])
                for a in app_rows[:3]
            )
            stale_cut = dt.date.today().year - 3
            stale_cnt = 0
            for a in app_rows:
                d_up = _parse_date(a.get("release_date"))
                if d_up and d_up.year <= stale_cut:
                    stale_cnt += 1
            tot_label = (
                f"全量核查移动应用 {len(app_rows)} 款"
                if (app_tot is not None and len(app_rows) >= int(app_tot))
                else (f"公开登记共 {app_tot} 款（本次核查高下载量样本 {len(app_rows)} 款）" if app_tot else f"本次核查 {len(app_rows)} 款")
            )
            stale_txt = f"；其中 {stale_cnt} 款应用超过 3 年未见版本更新记录" if stale_cnt else ""
            findings.append({
                "layer": "移动应用矩阵",
                "title": "核心 C 端/行业移动应用规模与存量版本治理",
                "risk_level": "中关注" if stale_cnt >= 5 else "提示参考",
                "evidence": f"{tot_label}，头部应用包括 {top_apps}{stale_txt}。",
                "action": "围绕高并发核心 APP 对接 CDN 加速与移动安全防护，同时核查长期未更新存量应用的下架与合规备案状态。",
            })

    # 4. ICP Domain Filing Rhythm
    audit_years = []
    for d in domain_rows:
        m = re.search(r"(20\d{2})", str(d.get("审核时间") or ""))
        if m:
            audit_years.append(int(m.group(1)))
    if audit_years:
        latest_y = max(audit_years)
        dom_tot = int(asset_model.get("domain_total_upstream") or len(domain_rows))
        year_counts: Dict[int, int] = {}
        for y in audit_years:
            year_counts[y] = year_counts.get(y, 0) + 1
        peak_y, peak_n = max(year_counts.items(), key=lambda kv: (kv[1], kv[0]))
        dom_scope = (
            f"全量备案域名 {len(domain_rows)} 条"
            if len(domain_rows) >= dom_tot
            else f"公开备案总量 {dom_tot} 条（本次采样 {len(domain_rows)} 条）"
        )
        findings.append({
            "layer": "域名资产节奏",
            "title": "ICP 备案域名持续扩容与活跃度观察",
            "risk_level": "提示参考",
            "evidence": f"{dom_scope}，跨 {min(audit_years)}–{latest_y} 年，{peak_y} 年审核最密集（{peak_n} 条）。",
            "action": "定期核对新旧业务域名生命周期，及时回收停用子域名及解析记录，降低闲置域名被接管风险。",
        })

    # 5. IT/Cloud Bidding (Buy vs Win separated!) & Planned Projects Alignment
    cross_rows: List[Dict[str, Any]] = []
    it_bid_records: List[Dict[str, Any]] = []
    planned_records: List[Dict[str, Any]] = []
    bid_summary: Dict[str, Any] = {}
    if deep_probe_enabled and isinstance(cross_probe, Mapping) and cross_probe.get("probed"):
        it_bids = int(cross_probe.get("it_bid_count") or 0)
        it_buy = int(cross_probe.get("it_buy_count") or 0)
        it_win = int(cross_probe.get("it_win_count") or 0)
        it_cand = int(cross_probe.get("it_cand_count") or 0)
        it_other = int(cross_probe.get("it_other_count") or 0)
        it_delivery = int(cross_probe.get("it_delivery_count") or (it_win + it_cand))
        tot_bids = int(cross_probe.get("total_bid_samples") or 0)
        tot_bids_up = cross_probe.get("total_bid_upstream")
        planned_cnt = int(cross_probe.get("planned_count") or 0)
        planned_it = int(cross_probe.get("planned_it_count") or 0)
        planned_up = cross_probe.get("planned_total_upstream")
        it_bid_records = [dict(x) for x in (cross_probe.get("it_bid_records") or []) if isinstance(x, Mapping)]
        planned_records = [dict(x) for x in (cross_probe.get("planned_records") or []) if isinstance(x, Mapping)]
        tags = list(cross_probe.get("tech_tags") or [])
        bid_summary = {
            "it_bid_count": it_bids,
            "it_buy_count": it_buy,
            "it_win_count": it_win,
            "it_cand_count": it_cand,
            "it_other_count": it_other,
            "it_delivery_count": it_delivery,
            "total_bid_samples": tot_bids,
            "total_bid_upstream": tot_bids_up,
            "planned_count": planned_cnt,
            "planned_it_count": planned_it,
            "planned_total_upstream": planned_up,
        }

        pagination = cross_probe.get("pagination") or {}
        bid_scope_lbl, bid_known = _probe_scope("招投标", tot_bids, tot_bids_up, pagination.get("上云招投标", {}))
        plan_scope_lbl, plan_known = _probe_scope("拟建项目", planned_cnt, planned_up, pagination.get("拟建项目", {}))
        bid_summary.update(bid_known=bid_known, plan_known=plan_known)
        role_bits = [f"甲方自采招标 {it_buy} 条", f"对外中标 {it_win} 条"]
        if it_cand > 0:
            role_bits.append(f"中标候选 {it_cand} 条")
        if it_other > 0:
            role_bits.append(f"其他角色 {it_other} 条")
        role_split = "其中" + "、".join(role_bits)
        cross_rows.append({
            "核验维度": "IT/云/数字化招投标角色核对",
            "来源MCP": "公开招投标公告数据",
            "核查结果": f"{bid_scope_lbl}，命中 IT/云/信息化及相关自采 {it_bids} 条（{role_split}）" if bid_known else bid_scope_lbl,
            "关注级别": "中关注" if it_buy >= 1 else "提示参考",
        })
        cross_rows.append({
            "核验维度": "拟在建项目与算力研发投入核对",
            "来源MCP": "公开拟在建项目备案数据",
            "核查结果": f"{plan_scope_lbl}，其中涉及算力/大模型/软件系统研发 {planned_it} 条" if plan_known else plan_scope_lbl,
            "关注级别": "中关注" if planned_it >= 2 else "提示参考",
        })
        if tags:
            cross_rows.append({
                "核验维度": "企业技术标签与云架构匹配",
                "来源MCP": "公开经营标签数据",
                "核查结果": f"识别技术标签：{'、'.join(tags[:5])}",
                "关注级别": "提示参考",
            })

        if it_buy > 0:
            buy_list = [r["title"] for r in it_bid_records if str(r.get("role", "")).startswith("招标") and r.get("title")]
            buy_titles = "、".join(f"「{t}」" for t in buy_list[:2])
            findings.append({
                "layer": "IT自采动向",
                "title": "检出企业作为甲方发起的招标采购记录（区分自采与对外中标）",
                "risk_level": "中关注",
                "evidence": f"在 {tot_bids} 条招投标公告中检出甲方自采招标 {it_buy} 条（含{buy_titles}）；另命中对外交付信息化/AI 中标 {it_win} 条、中标候选 {it_cand} 条。",
                "action": "重点跟进甲方自采招标对应的信息中心/采购部门，开展技术标前置对接；同时将对外中标项目与自身云采购预算区分评估。",
            })
        elif it_delivery > 0:
            win_list = [r["title"] for r in it_bid_records if r.get("title")]
            win_titles = "、".join(f"「{t}」" for t in win_list[:2])
            deliv_detail = f"中标 {it_win} 条、中标候选 {it_cand} 条" if it_cand > 0 else "均为中标方对外交付"
            findings.append({
                "layer": "招投标角色区分",
                "title": "已核查样本中有对外交付记录，未见甲方云自采招标",
                "risk_level": "提示参考",
                "evidence": f"已核查的 {tot_bids} 条公告中有 {it_bids} 条 IT 相关线索，含对外交付 {it_delivery} 条（{deliv_detail}）。代表项目包括{win_titles}。",
                "action": "切勿将对外中标项目误判为企业自身云采购预算；可围绕其大型项目交付的云托管与集成生态合作切入。",
            })

        if planned_it > 0:
            p_list = [r["title"] for r in planned_records if r.get("is_it_related") and r.get("title")]
            p_titles = "、".join(f"「{t}」" for t in p_list[:2])
            suffix = f"等 {planned_it} 项" if planned_it > 2 else ""
            findings.append({
                "layer": "拟建项目投入",
                "title": "拟在建研发与算力平台项目持续立项（基建扩容信号）",
                "risk_level": "中关注" if planned_it >= 2 else "提示参考",
                "evidence": f"{plan_scope_lbl}中有 {planned_it} 条涉及国产算力/大模型/安全监测或系统平台建设，代表项目包括{p_titles}{suffix}。",
                "action": "结合立项方向对接国产化算力、云安全合规及超融合/多云灾备方案，把握研发基建采购窗口。",
            })

    if not findings:
        findings.append({
            "layer": "基线核查",
            "title": "云资产与备案域名基线复核",
            "risk_level": "提示参考",
            "evidence": f"当前识别备案域名 {len(domain_rows)} 条、具名服务商 {named_vendor_cnt} 家，未检出显著单云锁定或过期异常。",
            "action": "持续跟踪新增备案域名与多云成本优化节奏。",
        })

    return {
        "deep_probe_enabled": bool(deep_probe_enabled),
        "extended_enabled": bool(extended_enabled),
        "findings": findings,
        "cross_verifications": cross_rows,
        "bid_summary": bid_summary,
        "it_bid_records": it_bid_records,
        "planned_records": planned_records,
        "summary_kpis": [
            {"label": "具名服务商数", "value": f"{named_vendor_cnt} 家", "hint": "当前口径识别的具名云商与运营商数量"},
            {"label": "核心研判信号", "value": f"{len(findings)} 项", "hint": "架构分层/证书效期/公网暴露面" + (" + 招采拟建核对" if deep_probe_enabled else "")},
        ],
    }

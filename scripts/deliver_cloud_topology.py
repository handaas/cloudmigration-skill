#!/usr/bin/env python3
"""Offline interactive Cloud Assets & Technical Stack Topology Board HTML generator."""
from __future__ import annotations

import html
import json
import pathlib
from typing import Any, Dict, List, Mapping

from cloud_asset_model import build_cloud_asset_model
from static_charts import embed_static_charts

_LAYER_COLORS = {
    "运营商/IDC": "#0b3768",
    "公有云厂商": "#0284c7",
    "CDN与边缘安全": "#d97706",
    "其他服务商": "#0f766e",
    "未具名归类": "#94a3b8",
}

_INTERACTIVE_JS = r"""
function filterRows(inputId, bodyId, extraSelectId, extraColIdx, homeOnlyId, extraSelect2Id, extraCol2Idx){
  var q = (document.getElementById(inputId) ? document.getElementById(inputId).value : '').trim().toLowerCase();
  var sel = extraSelectId && document.getElementById(extraSelectId) ? document.getElementById(extraSelectId).value : '';
  var sel2 = extraSelect2Id && document.getElementById(extraSelect2Id) ? document.getElementById(extraSelect2Id).value : '';
  var homeOnly = homeOnlyId && document.getElementById(homeOnlyId) ? document.getElementById(homeOnlyId).checked : false;
  var tbody = document.getElementById(bodyId);
  if(!tbody) return;
  var isFiltering = !!(q || sel || sel2 || homeOnly);
  var shown = 0;
  tbody.querySelectorAll('tr').forEach(function(tr){
    if(tr.classList.contains('empty-row')) return;
    var txt = tr.textContent.toLowerCase();
    var okQ = !q || txt.indexOf(q) >= 0;
    var okSel = true;
    if(sel && typeof extraColIdx === 'number'){
      if(sel === '__CORRECTED__'){
        okSel = tr.getAttribute('data-corrected') === '1';
      }else{
        var td = tr.children[extraColIdx];
        okSel = td ? td.textContent.trim().indexOf(sel) >= 0 : false;
      }
    }
    var okSel2 = true;
    if(sel2 && typeof extraCol2Idx === 'number'){
      var td2 = tr.children[extraCol2Idx];
      var b2 = td2 ? td2.querySelector('.badge') : null;
      okSel2 = b2 ? (b2.textContent.trim() === sel2) : (td2 ? td2.textContent.trim().indexOf(sel2) >= 0 : false);
    }
    var okHome = !homeOnly || tr.getAttribute('data-home') === '1';
    var okFold = isFiltering || tr.getAttribute('data-expanded') === '1' || !tr.classList.contains('row-extra');
    var show = okQ && okSel && okSel2 && okHome && okFold;
    tr.style.display = show ? 'table-row' : 'none';
    if(show) shown++;
  });
  var cntEl = document.getElementById(bodyId + '_cnt');
  if(cntEl) cntEl.textContent = '当前显示 ' + shown + ' 条';
}

function toggleExpandRows(bodyId, btn){
  var tbody = document.getElementById(bodyId);
  if(!tbody) return;
  if(!btn.getAttribute('data-orig-label')) btn.setAttribute('data-orig-label', btn.textContent);
  var expanded = btn.getAttribute('data-open') === '1';
  var nextOpen = !expanded;
  btn.setAttribute('data-open', nextOpen ? '1' : '0');
  tbody.querySelectorAll('tr.row-extra').forEach(function(tr){
    tr.setAttribute('data-expanded', nextOpen ? '1' : '0');
    tr.style.display = nextOpen ? 'table-row' : 'none';
  });
  var total = parseInt(btn.getAttribute('data-total') || '0', 10);
  var limit = parseInt(btn.getAttribute('data-limit') || '20', 10);
  btn.textContent = nextOpen ? ('收起至前 ' + limit + ' 条') : (btn.getAttribute('data-orig-label') || ('展开全部 ' + total + ' 条'));
  var cntEl = document.getElementById(bodyId + '_cnt');
  if(cntEl){
    var vis = 0;
    tbody.querySelectorAll('tr').forEach(function(tr){ if(!tr.classList.contains('empty-row') && window.getComputedStyle(tr).display !== 'none') vis++; });
    cntEl.textContent = '当前显示 ' + vis + ' 条';
  }
}

function exportTableCsv(tableId, filename){
  var tbl = document.getElementById(tableId);
  if(!tbl) return;
  var rows = [];
  tbl.querySelectorAll('tr').forEach(function(tr){
    if(tr.parentNode && tr.parentNode.tagName === 'TBODY' && tr.style.display === 'none' && !tr.classList.contains('row-extra')) return;
    var cells = [];
    tr.querySelectorAll('th,td').forEach(function(c){
      var v = (c.textContent || '').replace(/\s+/g, ' ').trim().replace(/"/g, '""');
      cells.push('"' + v + '"');
    });
    if(cells.length) rows.push(cells.join(','));
  });
  var blob = new Blob(['\ufeff' + rows.join('\n')], {type: 'text/csv;charset=utf-8;'});
  var a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  setTimeout(function(){ URL.revokeObjectURL(a.href); a.remove(); }, 300);
}

(function(){
  if(typeof echarts === 'undefined' || typeof handaasChartOption !== 'function') return;
  var instances = [];
  document.querySelectorAll('.chart-frame').forEach(function(frame){
    var c = frame.querySelector('.chart-canvas');
    if(!c) return;
    try{
      var spec = JSON.parse(c.getAttribute('data-spec') || 'null');
      var opt = handaasChartOption(spec);
      if(!opt) return;
      var ch = echarts.init(c);
      ch.setOption(opt);
      frame.setAttribute('data-chart-state', 'ready');
      instances.push(ch);
    }catch(e){}
  });
  if(instances.length){
    window.addEventListener('resize', function(){
      instances.forEach(function(ch){ try{ ch.resize(); }catch(e){} });
    });
  }
})();
"""


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def _risk_pill(level: Any) -> str:
    txt = str(level or "提示参考").strip()
    if any(k in txt for k in ("高关注", "过期", "临期", "红线", "阻断")):
        cls = "pill-risk"
    elif any(k in txt for k in ("中关注", "近期关注", "异常", "已修正", "海外")):
        cls = "pill-warn"
    elif any(k in txt for k in ("在期有效", "自采", "是", "实时挖掘新增", "实时解析一致")):
        cls = "pill-ok"
    else:
        cls = "badge"
    return f'<span class="{cls}">{_esc(txt)}</span>'


def _chart_block(title: str, subtitle: str, chart_type: str, spec: Dict[str, Any]) -> str:
    spec_json = html.escape(json.dumps(spec, ensure_ascii=False), quote=True)
    sub_html = f'<div class="chart-sub">{_esc(subtitle)}</div>' if subtitle else ""
    return (
        '<div class="chart-card">'
        f'<div class="panel-title">{_esc(title)}{sub_html}</div>'
        f'<div class="chart-canvas" data-chart="{_esc(chart_type)}" data-spec="{spec_json}"></div>'
        '</div>'
    )


def render_cloud_topology_html(payload: Mapping[str, Any]) -> str:
    """Render standalone offline Cloud Spend, Domain/SSL & Tech Stack Topology HTML."""
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    enabled = ds.get("enabled_modules") if isinstance(ds.get("enabled_modules"), Mapping) else {}
    ext_on = bool(enabled.get("extended_enabled", True))
    deep_on = bool(enabled.get("deep_probe_enabled", False))
    forensics = core.get("cloud_forensics") if isinstance(core.get("cloud_forensics"), Mapping) else {}
    model = core.get("cloud_asset") or build_cloud_asset_model(
        payload, dry_run=bool(ds.get("dry_run"))
    )
    vendor_path = pathlib.Path(__file__).resolve().parents[1] / "assets" / "vendor" / "echarts.min.js"
    vendor_js = vendor_path.read_text(encoding="utf-8") if vendor_path.exists() else ""

    subject_name = str(model.get("subject_name") or "目标企业")
    spend_rows = list(model.get("spend_rows") or [])
    arch_layers = list(model.get("architecture_layers") or [])
    ip_unique = list(model.get("ip_unique_rows") or [])
    ip_isp_dist = list(model.get("ip_isp_dist") or [])
    ip_region_dist = list(model.get("ip_region_dist") or [])
    live_ip_sum = model.get("live_ip_summary") if isinstance(model.get("live_ip_summary"), Mapping) else {}
    trend_rows = list(model.get("trend_rows") or [])

    # 1. Build 2x2 high-signal chart grid (all charts backed by real non-zero data!)
    charts: List[str] = []
    if spend_rows:
        top_sp = [s for s in spend_rows if float(s.get("ratio_num") or 0) > 0][:10]
        if top_sp:
            charts.append(
                _chart_block(
                    "云/运营商支出占比 TOP 10",
                    "占比按公开登记原值展示，配色区分运营商/IDC、公有云与 CDN 层",
                    "bar",
                    {
                        "type": "bar",
                        "orient": "h",
                        "unit": "%",
                        "names": [s.get("clean_vendor") or s.get("vendor") for s in top_sp],
                        "values": [s["ratio_num"] for s in top_sp],
                        "valueLabels": [s["ratio_display"] for s in top_sp],
                        "labelRight": 156,
                        "colors": [_LAYER_COLORS.get(str(s.get("layer")), "#0b3768") for s in top_sp],
                        "hideLabels": False,
                    },
                )
            )
    if ext_on and ip_isp_dist:
        top_isp = ip_isp_dist[:8]
        isp_sub = f"按 {len(ip_unique)} 个唯一公网 IP 统计 ASN 归属分布"
        charts.append(
            _chart_block(
                "公网 IP 所属云商与运营商分布",
                isp_sub,
                "bar",
                {
                    "type": "bar",
                    "orient": "v",
                    "unit": "个",
                    "names": [x["name"] for x in top_isp],
                    "values": [int(x["count"]) for x in top_isp],
                    "colors": ["#0284c7" if ("云" in x["name"] or x["name"] in ("AWS", "Azure", "Google Cloud")) else "#0b3768" for x in top_isp],
                },
            )
        )
    elif arch_layers:
        charts.append(
            _chart_block(
                "云架构分层占比结构（推算）",
                "按运营商/IDC、公有云厂商、CDN与未具名归类汇总推算",
                "pie",
                {
                    "type": "pie",
                    "donut": True,
                    "unit": "%",
                    "data": [
                        {
                            "name": ly["layer"],
                            "value": round(ly["share_num"], 2),
                            "itemStyle": {"color": _LAYER_COLORS.get(ly["layer"], "#0b3768")},
                        }
                        for ly in arch_layers
                    ],
                },
            )
        )
    if ext_on and ip_region_dist:
        top_reg = ip_region_dist[:10]
        charts.append(
            _chart_block(
                "公网 IP 部署城市分布 TOP 10",
                f"覆盖 {len(ip_region_dist)} 个机房地域节点（按唯一 IP 去重计数）",
                "bar",
                {
                    "type": "bar",
                    "orient": "h",
                    "unit": "个",
                    "names": [x["name"] for x in top_reg],
                    "values": [int(x["count"]) for x in top_reg],
                    "colors": ["#0f766e" for _ in top_reg],
                },
            )
        )
    if trend_rows:
        dom_n = len(model.get("domain_rows") or [])
        dom_tot_c = int(model.get("domain_total_upstream") or dom_n)
        tr_sub = f"基于全量 {dom_n} 条备案域名按审核年份聚合" if dom_n >= dom_tot_c else f"基于已采集 {dom_n}/{dom_tot_c} 条备案域名按审核年份聚合"
        charts.append(
            _chart_block(
                "备案域名审核年度趋势",
                tr_sub,
                "line",
                {
                    "type": "line",
                    "area": True,
                    "x": [t["year"] for t in trend_rows],
                    "series": [{"name": "备案审核域名数", "data": [t["count"] for t in trend_rows]}],
                },
            )
        )
    if not charts:
        qr = (payload.get("data_source") or {}).get("quality_report") or {}
        cov = int(qr.get("coverage_pct") or 0)
        pop, tot = qr.get("populated_sections", 0), qr.get("total_sections", 0)
        charts.append(
            _chart_block(
                "上云维度证据覆盖度",
                "稀疏样本提示",
                "gauge",
                {"type": "gauge", "value": cov, "max": 100, "level": f"覆盖 {cov}%（{pop}/{tot} 节）"},
            )
        )
    charts_html = f'<div class="chart-grid">{"".join(charts)}</div>'

    # 2. Balanced 5-card KPI Row
    kpi_html = "".join(
        f'<div class="kpi"><div class="kl">{_esc(k["label"])}</div>'
        f'<div class="kv">{_esc(k["value"])}</div>'
        f'<div class="kh">{_esc(k["hint"])}</div></div>'
        for k in model.get("kpis") or []
    )
    disc_html = (
        '<div class="notice">' + "".join(f'<div>• {_esc(d)}</div>' for d in model.get("disclosures") or []) + "</div>"
        if model.get("disclosures") else ""
    )

    # 3. Cloud Architecture Layers + Verbatim Spend Ratio Table
    spend_section_html = ""
    if spend_rows or arch_layers:
        layer_cards = "".join(
            f'<div class="layer-card" style="border-top-color:{_LAYER_COLORS.get(ly["layer"], "#0b3768")};">'
            f'<div class="layer-head"><span class="layer-name">{_esc(ly["layer"])}</span>'
            f'<span class="layer-val">{_esc(ly["share_display"])}</span></div>'
            f'<div class="layer-meta">{ly["vendor_count"]} 项：{_esc(ly["vendors_display"])}</div>'
            '</div>'
            for ly in arch_layers
        )
        bar_segs = "".join(
            f'<span style="width:{max(2.0, float(ly["share_num"])):.2f}%;background:{_LAYER_COLORS.get(ly["layer"], "#0b3768")};" '
            f'title="{_esc(ly["layer"])} {_esc(ly["share_display"])}"></span>'
            for ly in arch_layers if float(ly.get("share_num") or 0) > 0
        )
        cdn_vendors = list(model.get("cdn_vendors") or [])
        cdn_strip = (
            '<div class="cdn-strip"><span class="cdn-lbl">公开 CDN 服务商：</span>'
            + "".join(f'<span class="badge">{_esc(c)}</span>' for c in cdn_vendors)
            + '</div>'
            if cdn_vendors else ""
        )
        sp_tr_parts: List[str] = []
        for s in spend_rows:
            agg_badge = ' <span class="tag-muted">未具名归类</span>' if s.get("is_aggregate") else ""
            dot_col = _LAYER_COLORS.get(str(s.get("layer")), "#64748b")
            sp_tr_parts.append(
                f'<tr>'
                f'<td><strong>{_esc(s.get("clean_vendor") or s.get("vendor"))}</strong>{agg_badge}</td>'
                f'<td><span class="layer-dot" style="background:{dot_col};"></span>{_esc(s.get("layer"))}</td>'
                f'<td><code>{_esc(s.get("ratio_display"))}</code></td>'
                f'<td style="color:var(--muted);">{_esc(s.get("raw_tag"))}</td>'
                '</tr>'
            )
        sp_tr = "".join(sp_tr_parts)
        spend_section_html = (
            '<div class="card" id="sec-spend">'
            '<div class="card-head-row">'
            '<div class="panel-title" style="margin:0;border:0;padding:0;">云架构分层与服务商支出结构</div>'
            f'<button class="btn-mini" onclick="exportTableCsv(\'spendTable\',\'云厂商支出占比_{_esc(subject_name)}.csv\')">导出 CSV</button>'
            '</div>'
            f'<div class="layer-bar">{bar_segs}</div>'
            f'<div class="layer-grid">{layer_cards}</div>'
            f'{cdn_strip}'
            '<table id="spendTable" style="margin-top:12px;"><thead><tr><th>服务商名称</th><th>架构分层</th><th>支出占比</th><th>原始标签</th></tr></thead>'
            f'<tbody>{sp_tr}</tbody></table>'
            '</div>'
        )

    # 4. Forensics + IT Bidding (Buy vs Win) + Planned Projects
    findings = [f for f in (forensics.get("findings") or []) if isinstance(f, Mapping)]
    cross_rows = [c for c in (forensics.get("cross_verifications") or []) if isinstance(c, Mapping)] if deep_on else []
    it_bid_records = [b for b in (forensics.get("it_bid_records") or []) if isinstance(b, Mapping)] if deep_on else []
    planned_records = [p for p in (forensics.get("planned_records") or []) if isinstance(p, Mapping)] if deep_on else []
    forensics_html = ""
    if findings or cross_rows or it_bid_records or planned_records:
        f_tr = "".join(
            f'<tr><td><span class="badge">{_esc(f.get("layer"))}</span></td>'
            f'<td><strong>{_esc(f.get("title"))}</strong></td>'
            f'<td>{_risk_pill(f.get("risk_level"))}</td>'
            f'<td>{_esc(f.get("evidence"))}</td>'
            f'<td>{_esc(f.get("action"))}</td></tr>'
            for f in findings
        )
        c_tbl = ""
        if deep_on and cross_rows:
            c_tr = "".join(
                f'<tr><td><strong>{_esc(c.get("核验维度"))}</strong></td>'
                f'<td>{_esc(c.get("来源MCP"))}</td>'
                f'<td>{_esc(c.get("核查结果"))}</td>'
                f'<td>{_risk_pill(c.get("关注级别"))}</td></tr>'
                for c in cross_rows
            )
            c_tbl = (
                '<div class="panel-title" style="margin-top:16px;">IT 招采与拟建项目核对总览</div>'
                f'<table><thead><tr><th>核验维度</th><th>数据来源</th><th>核查结果</th><th>关注级别</th></tr></thead><tbody>{c_tr}</tbody></table>'
            )

        bid_tbl = ""
        bid_sum = forensics.get("bid_summary") if isinstance(forensics.get("bid_summary"), Mapping) else {}
        if deep_on and it_bid_records:
            bid_limit = 20
            b_tr_parts: List[str] = []
            for idx, b in enumerate(it_bid_records):
                extra_cls = ' class="row-extra"' if idx >= bid_limit else ""
                b_tr_parts.append(
                    f'<tr{extra_cls}><td style="white-space:nowrap;">{_esc(b.get("date"))}</td>'
                    f'<td>{_risk_pill(b.get("role"))}</td>'
                    f'<td><strong>{_esc(b.get("title"))}</strong><div class="sub-line">对手方：{_esc(b.get("counterparty"))} ｜ 关键词：{_esc(b.get("matched_keywords"))}</div></td>'
                    f'<td style="white-space:nowrap;">{_esc(b.get("region"))}</td>'
                    f'<td style="white-space:nowrap;">{_esc(b.get("amount"))}</td></tr>'
                )
            b_tr = "".join(b_tr_parts)
            bid_expand_btn = (
                f'<button class="btn-mini" data-open="0" data-total="{len(it_bid_records)}" data-limit="{bid_limit}" '
                f'onclick="toggleExpandRows(\'bidBody\',this)">展开全部 {len(it_bid_records)} 条</button>'
                if len(it_bid_records) > bid_limit else ""
            )
            bid_hit_tot = int(bid_sum.get("it_bid_count") or len(it_bid_records))
            bid_head_txt = (
                f"IT / 信息化相关招投标线索明细（命中 {bid_hit_tot} 条，展示全部自采及近期 {len(it_bid_records)} 条）"
                if bid_hit_tot > len(it_bid_records)
                else f"IT / 信息化相关招投标线索明细（命中 {bid_hit_tot} 条，区分甲方自采与对外中标）"
            )
            bid_tbl = (
                '<div class="card-head-row" style="margin-top:16px;">'
                f'<div class="panel-title" style="margin:0;border:0;padding:0;">{bid_head_txt}</div>'
                '<div style="display:flex;gap:6px;flex-wrap:wrap;">'
                f'{bid_expand_btn}'
                f'<button class="btn-mini" onclick="exportTableCsv(\'bidTable\',\'IT招投标线索_{_esc(subject_name)}.csv\')">导出 CSV</button>'
                '</div></div>'
                '<div class="filter-bar">'
                '<input id="bidFilter" type="search" placeholder="筛选项目标题、对手方或地区..." oninput="filterRows(\'bidFilter\',\'bidBody\',\'bidRoleSel\',1)">'
                '<select id="bidRoleSel" onchange="filterRows(\'bidFilter\',\'bidBody\',\'bidRoleSel\',1)">'
                '<option value="">全部招投标角色</option><option value="招标">仅看招标（甲方自采）</option><option value="中标">仅看中标/候选（对外交付）</option></select>'
                f'<span class="cnt-pill" id="bidBody_cnt">当前显示 {min(len(it_bid_records), bid_limit)} 条</span>'
                '</div>'
                f'<table id="bidTable"><thead><tr><th>发布日期</th><th>企业角色</th><th>公告标题与对手方</th><th>地区</th><th>公告金额</th></tr></thead><tbody id="bidBody">{b_tr}</tbody></table>'
            )

        plan_tbl = ""
        if deep_on and planned_records:
            plan_limit = 20
            p_tr_parts: List[str] = []
            for idx, p in enumerate(planned_records):
                extra_cls = ' class="row-extra"' if idx >= plan_limit else ""
                p_badge = '<span class="pill-ok">研发/算力相关</span>' if p.get("is_it_related") else '<span class="badge">一般基建</span>'
                dev_suffix = f' · {_esc(p.get("devices"))}' if p.get("devices") not in (None, "", "-") else ""
                p_tr_parts.append(
                    f'<tr{extra_cls}><td style="white-space:nowrap;">{_esc(p.get("approval_time"))}</td>'
                    f'<td><strong>{_esc(p.get("title"))}</strong></td>'
                    f'<td style="white-space:nowrap;">{_esc(p.get("region"))}</td>'
                    f'<td>{_esc(p.get("approval_org"))}</td>'
                    f'<td>{p_badge}{dev_suffix}</td></tr>'
                )
            p_tr = "".join(p_tr_parts)
            plan_expand_btn = (
                f'<button class="btn-mini" data-open="0" data-total="{len(planned_records)}" data-limit="{plan_limit}" '
                f'onclick="toggleExpandRows(\'planBody\',this)">展开全部 {len(planned_records)} 条</button>'
                if len(planned_records) > plan_limit else ""
            )
            plan_up = bid_sum.get("planned_total_upstream")
            plan_lbl = f"全量 {len(planned_records)} 条" if (plan_up and len(planned_records) >= int(plan_up)) else f"共 {len(planned_records)} 条"
            plan_tbl = (
                '<div class="card-head-row" style="margin-top:16px;">'
                f'<div class="panel-title" style="margin:0;border:0;padding:0;">企业拟在建项目立项与算力研发动向（{plan_lbl}）</div>'
                '<div style="display:flex;gap:6px;flex-wrap:wrap;">'
                f'{plan_expand_btn}'
                f'<button class="btn-mini" onclick="exportTableCsv(\'planTable\',\'拟建项目动向_{_esc(subject_name)}.csv\')">导出 CSV</button>'
                '</div></div>'
                '<div class="filter-bar">'
                '<input id="planFilter" type="search" placeholder="筛选拟建项目名称、地区或审批部门..." oninput="filterRows(\'planFilter\',\'planBody\',\'planCatSel\',4)">'
                '<select id="planCatSel" onchange="filterRows(\'planFilter\',\'planBody\',\'planCatSel\',4)">'
                '<option value="">全部项目类型</option><option value="研发/算力相关">仅看研发/算力相关</option><option value="一般基建">仅看一般基建</option></select>'
                f'<span class="cnt-pill" id="planBody_cnt">当前显示 {min(len(planned_records), plan_limit)} 条</span>'
                '</div>'
                f'<table id="planTable"><thead><tr><th>审批/发布时间</th><th>拟建项目名称</th><th>建设地点</th><th>审批部门</th><th>属性与待采设备</th></tr></thead><tbody id="planBody">{p_tr}</tbody></table>'
            )

        forensics_html = (
            '<div class="card" id="sec-forensics">'
            '<div class="panel-title">云架构分层、安全效期与数字基建研判</div>'
            f'<table><thead><tr><th>维度</th><th>核查事项</th><th>关注级别</th><th>客观事实依据</th><th>行动建议</th></tr></thead><tbody>{f_tr}</tbody></table>'
            f'{c_tbl}{bid_tbl}{plan_tbl}</div>'
        )

    # 5. ICP Domain Ledger (filterable, homepage checkbox, CSV export, collapsible after 20 rows)
    dom_list = list(model.get("domain_rows") or [])
    dom_limit = 20
    dom_tr_parts: List[str] = []
    for idx, d in enumerate(dom_list):
        extra_cls = ' class="row-extra"' if idx >= dom_limit else ""
        is_h = "1" if str(d.get("is_home")) == "是" else "0"
        home_cell = _risk_pill(d["is_home"]) if is_h == "1" else f'<span class="badge">{_esc(d["is_home"])}</span>'
        dom_tr_parts.append(
            f'<tr{extra_cls} data-home="{is_h}">'
            f'<td><strong>{_esc(d["url"])}</strong></td>'
            f'<td><code>{_esc(d["icp"])}</code></td>'
            f'<td>{_esc(d["audit_time"])}</td>'
            f'<td>{home_cell}</td>'
            '</tr>'
        )
    dom_rows = "".join(dom_tr_parts) or '<tr class="empty-row"><td colspan="4" style="color:var(--muted);">当前未返回备案域名明细。</td></tr>'
    dom_expand_btn = (
        f'<button class="btn-mini" data-open="0" data-total="{len(dom_list)}" data-limit="{dom_limit}" '
        f'onclick="toggleExpandRows(\'domBody\',this)">展开全部 {len(dom_list)} 条</button>'
        if len(dom_list) > dom_limit else ""
    )
    dom_tot_up = int(model.get("domain_total_upstream") or len(dom_list))

    # 6. Extended Assets (ONLY when ext_on=True; completely omitted under --basic-only!)
    ext_cards_html = ""
    if ext_on:
        # 6A. Website Tech Stack & Domain Health
        tech_kv = list(model.get("tech_kv") or [])
        tech_card = ""
        if tech_kv:
            t_items = "".join(
                f'<div class="tech-item"><div class="tech-k">{_esc(t["label"])}</div>'
                f'<div class="tech-v">{_esc(t["value"])}</div>'
                f'<div class="tech-h">{_esc(t.get("hint") or "")}</div></div>'
                for t in tech_kv
            )
            tech_card = (
                '<div class="card" id="sec-tech">'
                '<div class="panel-title">官网域名健康度与前端技术栈</div>'
                f'<div class="tech-grid">{t_items}</div></div>'
            )

        # 6B. SSL / TLS Certificate Chain Verification
        ssl_list = list(model.get("ssl_rows") or [])
        ssl_tr = "".join(
            f'<tr><td><code>{_esc(s.get("site_domain") or "-")}</code></td>'
            f'<td><span class="badge">{_esc(s.get("cert_role") or "-")}</span></td>'
            f'<td><strong>{_esc(s["domain"])}</strong></td>'
            f'<td>{_esc(s["issuer"])}</td>'
            f'<td style="white-space:nowrap;">{_esc(s["valid_from"])} ~ {_esc(s["valid_to"])}</td>'
            f'<td>{_risk_pill(s.get("status") or "-")}</td>'
            f'<td>{_esc(s["protocol"])}</td></tr>'
            for s in ssl_list
        ) or '<tr class="empty-row"><td colspan="7" style="color:var(--muted);">目标核心域名本次未返回公开 HTTPS 证书链记录。</td></tr>'
        ssl_card = (
            '<div class="card" id="sec-ssl">'
            '<div class="card-head-row">'
            '<div class="panel-title" style="margin:0;border:0;padding:0;">SSL / TLS 证书链扩展核验</div>'
            f'<button class="btn-mini" onclick="exportTableCsv(\'sslTable\',\'SSL证书链核验_{_esc(subject_name)}.csv\')">导出 CSV</button>'
            '</div>'
            '<table id="sslTable" style="margin-top:10px;"><thead><tr><th>查询站点</th><th>证书层级</th><th>CommonName</th><th>签发机构</th><th>有效期</th><th>效期状态</th><th>链校验属性</th></tr></thead>'
            f'<tbody>{ssl_tr}</tbody></table></div>'
        )

        # 6C. Authoritative Public IP Asset Ledger + CNAME Routing Table
        ip_limit = 20
        live_on = bool(live_ip_sum.get("probed"))
        ip_isp_opts = "".join(
            f'<option value="{_esc(x["name"])}">{_esc(x["name"])}（{x["count"]}）</option>'
            for x in ip_isp_dist
        )
        deploy_counts: Dict[str, int] = {}
        for p in ip_unique:
            da = str(p.get("deploy_attr") or "").strip()
            if da and da != "-":
                da_grp = da.split("（", 1)[0]
                deploy_counts[da_grp] = deploy_counts.get(da_grp, 0) + 1
        deploy_opts = "".join(
            f'<option value="{_esc(k)}">{_esc(k)}（{v}）</option>'
            for k, v in sorted(deploy_counts.items(), key=lambda kv: -kv[1])
        )

        live_strip = ""
        if live_on:
            ov_list = list(live_ip_sum.get("overseas_clues") or [])
            ov_cnt = len(ov_list)
            cn_cnt = len(live_ip_sum.get("cname_records") or [])
            active_cnt = sum(1 for p in ip_unique if p.get("source_status") == "当前活跃解析")
            pub_ip_cnt = sum(x["count"] for x in ip_isp_dist if ("云" in x["name"] or x["name"] in ("AWS", "Azure", "Google Cloud")))
            idc_ip_cnt = max(0, len(ip_unique) - pub_ip_cnt)
            top_cities = "、".join(x["name"] for x in ip_region_dist[:3]) or "-"
            isp_top4_txt = "、".join(f"{x['name']} {x['count']}" for x in ip_isp_dist[:4])
            ov_hint = (f"海外节点：{ov_list[0].get('region')}（{ov_list[0].get('host')}）" if ov_list else "已识别多云/CDN 路由链路")
            live_strip = (
                '<div class="live-ip-strip">'
                f'<div class="lip-box"><div class="lip-k">唯一公网 IP 总量</div><div class="lip-v">{len(ip_unique)} 个</div>'
                f'<div class="lip-h">当前活跃解析 {active_cnt} 个 · 全量含 ASN 与归属机构</div></div>'
                f'<div class="lip-box info"><div class="lip-k">公有云 / 运营商与 IDC</div><div class="lip-v">公有云 {pub_ip_cnt} / 运营商 {idc_ip_cnt}</div>'
                f'<div class="lip-h">{_esc(isp_top4_txt)}</div></div>'
                f'<div class="lip-box ok"><div class="lip-k">机房地域覆盖</div><div class="lip-v">{len(ip_region_dist)} 个城市</div>'
                f'<div class="lip-h">主力部署：{top_cities}</div></div>'
                f'<div class="lip-box warn"><div class="lip-k">公网路由与海外节点</div><div class="lip-v">{cn_cnt} 条 CNAME / {ov_cnt} 处海外</div>'
                f'<div class="lip-h">{_esc(ov_hint)}</div></div>'
                '</div>'
            )

        ip_tr_parts: List[str] = []
        for idx, p in enumerate(ip_unique):
            extra_cls = ' class="row-extra"' if idx >= ip_limit else ""
            src_lbl = str(p.get("source_status") or "公网备案记录")
            src_pill = '<span class="pill-ok">当前活跃解析</span>' if src_lbl == "当前活跃解析" else f'<span class="badge">{_esc(src_lbl)}</span>'
            asn_val = str(p.get("asn") or "-")
            org_val = str(p.get("org") or "-")
            asn_cell = f'<code>{_esc(asn_val)}</code><div class="sub-line">{_esc(org_val)}</div>' if asn_val != "-" else _esc(org_val)
            cn_disp = str(p.get("cname_display") or "-")
            cn_sub = f'<div class="sub-line">CNAME：<code>{_esc(cn_disp)}</code></div>' if cn_disp not in ("-", "") else ""
            ptr_val = str(p.get("reverse_ptr") or "-")
            ptr_sub = f'<div class="sub-line">PTR：<code>{_esc(ptr_val)}</code></div>' if ptr_val not in ("-", "") else ""
            dom_cnt_badge = f'<span class="tag-muted">{p["domain_count"]} 域名</span>' if p.get("domain_count") else ""
            ip_tr_parts.append(
                f'<tr{extra_cls}>'
                f'<td style="white-space:nowrap;"><code>{_esc(p["ip"])}</code><div style="margin-top:4px;">{src_pill}</div></td>'
                f'<td style="white-space:nowrap;"><span class="badge">{_esc(p["isp"])}</span></td>'
                f'<td>{asn_cell}</td>'
                f'<td style="white-space:nowrap;">{_esc(p.get("deploy_attr") or "-")}</td>'
                f'<td style="white-space:nowrap;"><strong>{_esc(p["city"])}</strong><div class="sub-line">{_esc(p["location"])}</div></td>'
                f'<td class="domain-cell">{dom_cnt_badge} {_esc(p["domains_display"])}{cn_sub}{ptr_sub}</td>'
                '</tr>'
            )
        ip_tr = "".join(ip_tr_parts) or '<tr class="empty-row"><td colspan="6" style="color:var(--muted);">未返回公网 IP 解析记录。</td></tr>'
        ip_expand_btn = (
            f'<button class="btn-mini" data-open="0" data-total="{len(ip_unique)}" data-limit="{ip_limit}" '
            f'onclick="toggleExpandRows(\'ipBody\',this)">展开全部 {len(ip_unique)} 个唯一 IP</button>'
            if len(ip_unique) > ip_limit else ""
        )
        ip_title = f'公网 IP 资产明细与网络归属台账（唯一 IP {len(ip_unique)} 个）'
        deploy_filter_html = (
            f'<select id="ipDeploySel" onchange="filterRows(\'ipFilter\',\'ipBody\',\'ipDeploySel\',3,null,\'ipIspSel\',1)"><option value="">全部部署属性</option>{deploy_opts}</select>'
            if deploy_opts else '<select id="ipDeploySel" style="display:none;"><option value=""></option></select>'
        )

        # CNAME routing sub-table (collapsible after 20 rows)
        cname_sub_html = ""
        cname_recs = [c for c in (live_ip_sum.get("cname_records") or []) if isinstance(c, Mapping)]
        if live_on and cname_recs:
            cn_limit = 20
            cn_tr_parts: List[str] = []
            for idx, cr in enumerate(cname_recs):
                extra_cls = ' class="row-extra"' if idx >= cn_limit else ""
                tags = list(cr.get("providers") or []) + list(cr.get("arch_tags") or [])
                tags_html = " ".join(f'<span class="badge">{_esc(t)}</span>' for t in tags[:4]) or "-"
                ov_list_c = list(cr.get("overseas_regions") or [])
                ov_html = _risk_pill("海外：" + "、".join(ov_list_c)) if ov_list_c else '<span style="color:var(--muted);">境内/常规</span>'
                ips_txt = "、".join(cr.get("ips") or []) or "-"
                cn_tr_parts.append(
                    f'<tr{extra_cls}><td><strong>{_esc(cr.get("host"))}</strong></td>'
                    f'<td><code>{_esc(cr.get("cname_display"))}</code></td>'
                    f'<td>{tags_html}</td>'
                    f'<td><code>{_esc(ips_txt)}</code></td>'
                    f'<td style="white-space:nowrap;">{ov_html}</td></tr>'
                )
            cn_expand_btn = (
                f'<button class="btn-mini" data-open="0" data-total="{len(cname_recs)}" data-limit="{cn_limit}" '
                f'onclick="toggleExpandRows(\'cnameBody\',this)">展开全部 {len(cname_recs)} 条</button>'
                if len(cname_recs) > cn_limit else ""
            )
            cname_sub_html = (
                '<div class="card-head-row" style="margin-top:16px;">'
                f'<div class="panel-title" style="margin:0;border:0;padding:0;">公网 DNS CNAME 路由与 CDN / GTM / 海外节点清单（{len(cname_recs)} 条）</div>'
                '<div style="display:flex;gap:6px;flex-wrap:wrap;">'
                f'{cn_expand_btn}'
                f'<button class="btn-mini" onclick="exportTableCsv(\'cnameTable\',\'公网CNAME路由清单_{_esc(subject_name)}.csv\')">导出 CSV</button>'
                '</div></div>'
                '<table id="cnameTable"><thead><tr><th>业务域名</th><th>CNAME 路由链</th><th>云商与架构标签</th><th>当前解析 IP</th><th>地域属性</th></tr></thead>'
                f'<tbody id="cnameBody">{"".join(cn_tr_parts)}</tbody></table>'
            )

        ip_card = (
            '<div class="card" id="sec-ip">'
            '<div class="card-head-row">'
            f'<div class="panel-title" style="margin:0;border:0;padding:0;">{ip_title}</div>'
            '<div style="display:flex;gap:6px;flex-wrap:wrap;">'
            f'{ip_expand_btn}'
            f'<button class="btn-mini" onclick="exportTableCsv(\'ipTable\',\'公网IP资产台账_{_esc(subject_name)}.csv\')">导出 CSV</button>'
            '</div></div>'
            f'{live_strip}'
            '<div class="filter-bar">'
            '<input id="ipFilter" type="search" placeholder="筛选 IP、ASN、机构、城市、CNAME 或域名..." oninput="filterRows(\'ipFilter\',\'ipBody\',\'ipDeploySel\',3,null,\'ipIspSel\',1)">'
            f'{deploy_filter_html}'
            f'<select id="ipIspSel" onchange="filterRows(\'ipFilter\',\'ipBody\',\'ipDeploySel\',3,null,\'ipIspSel\',1)"><option value="">全部云商/运营商</option>{ip_isp_opts}</select>'
            f'<span class="cnt-pill" id="ipBody_cnt">当前显示 {min(len(ip_unique), ip_limit)} 条</span>'
            '</div>'
            '<table id="ipTable"><thead><tr><th>公网 IP 与状态</th><th>所属云商/运营商</th><th>ASN 与归属机构</th><th>部署属性</th><th>部署城市</th><th>解析域名与 CNAME 路由</th></tr></thead>'
            f'<tbody id="ipBody">{ip_tr}</tbody></table>'
            f'{cname_sub_html}'
            '</div>'
        )

        # 6D. Mobile APP Portfolio Matrix (collapsible after 20 rows)
        app_list = list(model.get("app_rows") or [])
        app_limit = 20
        app_tot_up = model.get("app_total_upstream")
        app_sub = (
            f"全量 {len(app_list)} 款（按下载量排序）"
            if (app_tot_up and len(app_list) >= int(app_tot_up))
            else (f"公开登记共 {app_tot_up} 款，按下载量展示前 {len(app_list)} 款" if app_tot_up else f"共检出 {len(app_list)} 款")
        )
        app_tr_parts: List[str] = []
        for idx, a in enumerate(app_list):
            extra_cls = ' class="row-extra"' if idx >= app_limit else ""
            sum_html = f'<div class="sub-line">{_esc(a["summary"])}</div>' if a.get("summary") else ""
            rate_cell = _risk_pill(a.get("rating_display")) if a.get("rating_anomaly") else _esc(a.get("rating_display") or "-")
            app_tr_parts.append(
                f'<tr{extra_cls}><td><strong>{_esc(a["app_name"])}</strong>{sum_html}</td>'
                f'<td style="white-space:nowrap;"><span class="badge">{_esc(a["platform"])}</span></td>'
                f'<td style="white-space:nowrap;">{_esc(a.get("category") or "-")}</td>'
                f'<td style="white-space:nowrap;"><strong>{_esc(a.get("download_display") or "-")}</strong></td>'
                f'<td style="white-space:nowrap;">{rate_cell}</td>'
                f'<td style="white-space:nowrap;">{_esc(a.get("app_size") or "-")}</td>'
                f'<td>{_esc(a.get("stores") or "-")}</td>'
                f'<td style="white-space:nowrap;">{_esc(a["release_date"])}</td></tr>'
            )
        app_tr = "".join(app_tr_parts) or '<tr class="empty-row"><td colspan="8" style="color:var(--muted);">未返回移动应用 APP 清单。</td></tr>'
        app_expand_btn = (
            f'<button class="btn-mini" data-open="0" data-total="{len(app_list)}" data-limit="{app_limit}" '
            f'onclick="toggleExpandRows(\'appBody\',this)">展开全部 {len(app_list)} 款</button>'
            if len(app_list) > app_limit else ""
        )
        app_card = (
            '<div class="card" id="sec-app">'
            '<div class="card-head-row">'
            f'<div class="panel-title" style="margin:0;border:0;padding:0;">企业移动应用 APP 资产矩阵（{_esc(app_sub)}）</div>'
            '<div style="display:flex;gap:6px;flex-wrap:wrap;">'
            f'{app_expand_btn}'
            f'<button class="btn-mini" onclick="exportTableCsv(\'appTable\',\'移动应用APP清单_{_esc(subject_name)}.csv\')">导出 CSV</button>'
            '</div></div>'
            '<div class="filter-bar">'
            '<input id="appFilter" type="search" placeholder="筛选 APP 名称、分类或上架商店..." oninput="filterRows(\'appFilter\',\'appBody\')">'
            f'<span class="cnt-pill" id="appBody_cnt">当前显示 {min(len(app_list), app_limit)} 条</span>'
            '</div>'
            '<table id="appTable"><thead><tr><th>APP 名称与简介</th><th>系统平台</th><th>分类</th><th>累计下载量</th><th>评分</th><th>安装包</th><th>上架商店</th><th>最近更新</th></tr></thead>'
            f'<tbody id="appBody">{app_tr}</tbody></table>'
            '</div>'
        )
        ext_cards_html = tech_card + ssl_card + ip_card + app_card

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(subject_name)} · 云资产与IT技术栈拓扑看板</title>
<style>
:root{{--bg:#f4f7fb;--card:#fff;--ink:#0f172a;--muted:#475569;--navy:#0b3768;--accent:#0284c7;--border:#dbe3ef;--amber-bg:#fef3c7;--amber-fg:#92400e;--badge:#e8f1fa;--badge-fg:#0b3768;--risk-bg:#fee2e2;--risk-fg:#b91c1c;--ok-bg:#dcfce7;--ok-fg:#166534;}}
body.theme-dark{{--bg:#0b1220;--card:#111a2e;--ink:#e2e8f0;--muted:#94a3b8;--navy:#1e3a5f;--accent:#38bdf8;--border:#24324d;--amber-bg:#3b2d12;--amber-fg:#fcd34d;--badge:#1b2c48;--badge-fg:#93c5fd;--risk-bg:rgba(220,38,38,.25);--risk-fg:#fca5a5;--ok-bg:rgba(22,163,74,.24);--ok-fg:#86efac;}}
*{{box-sizing:border-box;}}body{{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;line-height:1.55;}}
.topbar{{background:var(--navy);color:#fff;padding:18px 28px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;}}
.topbar h1{{margin:0;font-size:20px;}}.topbar .sub{{font-size:12px;opacity:.88;margin-top:4px;}}
.actions{{display:flex;gap:8px;}}.btn{{border:1px solid rgba(255,255,255,.32);background:rgba(255,255,255,.12);color:#fff;padding:6px 12px;border-radius:6px;cursor:pointer;font-size:12px;font-weight:600;}}
.btn:hover{{background:rgba(255,255,255,.22);}}
.btn-mini{{border:1px solid var(--border);background:var(--bg);color:var(--ink);padding:4px 10px;border-radius:6px;cursor:pointer;font-size:12px;font-weight:600;}}
.btn-mini:hover{{background:var(--navy);color:#fff;border-color:var(--navy);}}
.wrap{{max-width:1360px;margin:0 auto;padding:20px;display:flex;flex-direction:column;gap:16px;}}
.notice{{background:var(--amber-bg);color:var(--amber-fg);border-left:4px solid #d97706;padding:10px 14px;border-radius:8px;font-size:12.5px;}}
.kpi-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;}}
.kpi{{background:var(--card);border:1px solid var(--border);border-top:3px solid var(--navy);border-radius:10px;padding:13px 15px;display:flex;flex-direction:column;justify-content:space-between;gap:4px;}}
.kl{{font-size:12px;color:var(--muted);font-weight:600;}}.kv{{font-size:20px;font-weight:800;color:var(--navy);font-variant-numeric:tabular-nums;line-height:1.25;}}body.theme-dark .kv{{color:var(--accent);}}.kh{{font-size:11.5px;color:var(--muted);line-height:1.45;}}
.chart-grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;}}
@media (max-width:920px){{.chart-grid{{grid-template-columns:1fr;}}}}
.chart-card,.card{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:16px;}}
.panel-title{{font-weight:700;color:var(--navy);font-size:14.5px;margin-bottom:10px;border-bottom:2px solid var(--border);padding-bottom:6px;}}
.chart-sub{{font-size:11.5px;font-weight:400;color:var(--muted);margin-top:2px;}}
body.theme-dark .panel-title{{color:var(--accent);}}
.card-head-row{{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;padding-bottom:8px;margin-bottom:10px;border-bottom:2px solid var(--border);}}
.chart-canvas{{width:100%;height:310px;}}
.layer-bar{{display:flex;height:10px;border-radius:999px;overflow:hidden;background:var(--border);margin-bottom:12px;gap:2px;}}
.layer-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:10px;}}
.layer-card{{background:var(--bg);border:1px solid var(--border);border-top:3px solid var(--navy);border-radius:8px;padding:10px 12px;}}
.layer-head{{display:flex;justify-content:space-between;align-items:center;gap:6px;margin-bottom:4px;}}
.layer-name{{font-weight:700;font-size:12.5px;color:var(--ink);}}.layer-val{{font-weight:800;font-size:13px;color:var(--navy);}}body.theme-dark .layer-val{{color:var(--accent);}}
.layer-meta{{font-size:11.5px;color:var(--muted);line-height:1.45;}}
.layer-dot{{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px;vertical-align:middle;}}
.cdn-strip{{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-top:10px;padding:8px 10px;background:var(--bg);border-radius:8px;border:1px solid var(--border);}}
.cdn-lbl{{font-size:12px;font-weight:700;color:var(--muted);}}
.tech-grid{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;}}
@media (max-width:920px){{.tech-grid{{grid-template-columns:repeat(2,minmax(0,1fr));}}}}
@media (max-width:600px){{.tech-grid{{grid-template-columns:1fr;}}}}
.live-ip-strip{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-bottom:12px;}}
@media (max-width:960px){{.live-ip-strip{{grid-template-columns:repeat(2,minmax(0,1fr));}}}}
.lip-box{{background:var(--bg);border:1px solid var(--border);border-left:4px solid var(--navy);border-radius:8px;padding:9px 11px;}}
.lip-box.ok{{border-left-color:#16a34a;}}.lip-box.warn{{border-left-color:#d97706;}}.lip-box.info{{border-left-color:#0284c7;}}
.lip-k{{font-size:11px;color:var(--muted);font-weight:600;}}.lip-v{{font-size:15.5px;font-weight:800;color:var(--ink);margin:2px 0;}}.lip-h{{font-size:11px;color:var(--muted);line-height:1.4;}}
.tech-item{{background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:10px 12px;}}
.tech-k{{font-size:11.5px;color:var(--muted);font-weight:600;}}.tech-v{{font-size:14.5px;font-weight:800;color:var(--ink);margin:3px 0;}}.tech-h{{font-size:11px;color:var(--muted);line-height:1.4;}}
.filter-bar{{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:10px;}}
.filter-bar input[type="search"],.filter-bar select{{padding:6px 10px;border:1px solid var(--border);border-radius:6px;background:var(--card);color:var(--ink);font-size:12.5px;}}
.filter-bar input[type="search"]{{min-width:240px;}}
.chk-lbl{{font-size:12.5px;color:var(--muted);display:inline-flex;align-items:center;gap:4px;cursor:pointer;}}
.cnt-pill{{font-size:11.5px;color:var(--muted);margin-left:auto;}}
table{{width:100%;border-collapse:collapse;font-size:12.5px;}}th{{background:var(--navy);color:#fff;text-align:left;padding:8px 10px;font-weight:600;}}td{{padding:8px 10px;border-bottom:1px solid var(--border);vertical-align:top;}}
.domain-cell{{max-width:440px;word-break:break-word;font-size:12px;color:var(--ink);}}
.sub-line{{font-size:11.5px;color:var(--muted);margin-top:3px;line-height:1.4;}}
.badge{{display:inline-block;padding:2px 8px;border-radius:999px;background:var(--badge);color:var(--badge-fg);font-size:11px;font-weight:600;white-space:nowrap;}}
.pill-risk{{display:inline-block;padding:2px 8px;border-radius:999px;background:var(--risk-bg);color:var(--risk-fg);font-size:11px;font-weight:700;white-space:nowrap;}}
.pill-warn{{display:inline-block;padding:2px 8px;border-radius:999px;background:var(--amber-bg);color:var(--amber-fg);font-size:11px;font-weight:700;white-space:nowrap;}}
.pill-ok{{display:inline-block;padding:2px 8px;border-radius:999px;background:var(--ok-bg);color:var(--ok-fg);font-size:11px;font-weight:700;white-space:nowrap;}}
.tag-muted{{display:inline-block;padding:1px 6px;border-radius:4px;background:var(--border);color:var(--muted);font-size:10.5px;margin-left:4px;}}
.row-extra{{display:none;}}tr.row-extra[data-expanded="1"],tr.row-extra[data-open="1"]{{display:table-row;}}
code{{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;}}
@media print{{
  .actions,.filter-bar,.btn-mini{{display:none !important;}}
  .chart-grid{{grid-template-columns:repeat(2,minmax(0,1fr)) !important;gap:10px !important;}}
  .chart-frame{{height:245px !important;}}
}}
</style>
</head>
<body>
<div class="topbar">
  <div>
    <h1>{_esc(subject_name)} · 云资产拓扑与 IT 技术栈看板</h1>
    <div class="sub">生成时间：{_esc(model.get('generated_at'))} ｜ 离线自包含</div>
  </div>
  <div class="actions">
    <button class="btn" onclick="document.body.classList.toggle('theme-dark')">深浅切换</button>
    <button class="btn" onclick="window.print()">打印 / 导出 PDF</button>
  </div>
</div>
<div class="wrap">
  {disc_html}
  <div class="kpi-grid">{kpi_html}</div>
  {charts_html}
  {spend_section_html}
  {forensics_html}
  <div class="card" id="sec-domains">
    <div class="card-head-row">
      <div class="panel-title" style="margin:0;border:0;padding:0;">备案域名与官网核验台账（{f"全量 {len(dom_list)} 条" if len(dom_list) >= dom_tot_up else f"公开总量 {dom_tot_up} 条，已采集 {len(dom_list)} 条"}）</div>
      <div style="display:flex;gap:6px;flex-wrap:wrap;">
        {dom_expand_btn}
        <button class="btn-mini" onclick="exportTableCsv('domTable','备案域名台账_{_esc(subject_name)}.csv')">导出 CSV</button>
      </div>
    </div>
    <div class="filter-bar">
      <input id="domFilter" type="search" placeholder="筛选域名或网站备案号..." oninput="filterRows('domFilter','domBody',null,null,'domHomeOnly')">
      <label class="chk-lbl"><input id="domHomeOnly" type="checkbox" onchange="filterRows('domFilter','domBody',null,null,'domHomeOnly')">仅看标记官网</label>
      <span class="cnt-pill" id="domBody_cnt">当前显示 {min(len(dom_list), dom_limit)} 条</span>
    </div>
    <table id="domTable"><thead><tr><th>域名网址</th><th>网站备案号</th><th>审核时间</th><th>是否官网</th></tr></thead><tbody id="domBody">{dom_rows}</tbody></table>
  </div>
  {ext_cards_html}
</div>
<script>{vendor_js}</script>
<script>{_INTERACTIVE_JS}</script>
</body>
</html>"""
    if 'class="chart-canvas"' in html_doc:
        return embed_static_charts(html_doc, vendor_path)
    return html_doc


def write_cloud_topology_html(payload: Mapping[str, Any], output_path: str | pathlib.Path) -> pathlib.Path:
    out = pathlib.Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_cloud_topology_html(payload), encoding="utf-8")
    return out

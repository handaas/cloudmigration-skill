#!/usr/bin/env python3
"""Offline interactive Cloud Assets & Technical Stack Topology Board HTML generator."""
from __future__ import annotations

import html
import json
import pathlib
from typing import Any, Dict, List, Mapping

from cloud_asset_model import build_cloud_asset_model
from static_charts import embed_static_charts


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def _chart_block(title: str, chart_type: str, spec: Dict[str, Any]) -> str:
    spec_json = html.escape(json.dumps(spec, ensure_ascii=False), quote=True)
    return (
        '<div class="chart-card">'
        f'<div class="panel-title">{_esc(title)}</div>'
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
    hygiene = ds.get("data_hygiene") if isinstance(ds.get("data_hygiene"), Mapping) else {}
    forensics = core.get("cloud_forensics") if isinstance(core.get("cloud_forensics"), Mapping) else {}
    model = core.get("cloud_asset") or build_cloud_asset_model(
        payload, dry_run=bool(ds.get("dry_run"))
    )
    vendor_path = pathlib.Path(__file__).resolve().parents[1] / "assets" / "vendor" / "echarts.min.js"
    vendor_js = vendor_path.read_text(encoding="utf-8") if vendor_path.exists() else ""

    charts: List[str] = []
    if model.get("spend_rows"):
        charts.append(
            _chart_block(
                "云厂商真实支出占比（原始精度）",
                "pie",
                {"type": "pie", "donut": True, "data": [{"name": s["vendor"], "value": s["ratio_num"]} for s in model["spend_rows"]]},
            )
        )
    if model.get("vendor_rows"):
        charts.append(
            _chart_block(
                "云厂商覆盖广度",
                "bar",
                {"type": "bar", "orient": "v", "names": [v["vendor"] for v in model["vendor_rows"]], "values": [v["services"] for v in model["vendor_rows"]]},
            )
        )
    if model.get("trend_rows"):
        charts.append(
            _chart_block(
                "域名备案审核年度趋势",
                "line",
                {"type": "line", "area": True, "x": [t["year"] for t in model["trend_rows"]], "series": [{"name": "备案新增域名", "data": [t["count"] for t in model["trend_rows"]]}]},
            )
        )
    if not charts:
        qr = (payload.get("data_source") or {}).get("quality_report") or {}
        cov = int(qr.get("coverage_pct") or 0)
        pop, tot = qr.get("populated_sections", 0), qr.get("total_sections", 0)
        charts.append(
            _chart_block(
                "上云维度证据覆盖度（稀疏样本不外推IT预算）",
                "gauge",
                {"type": "gauge", "value": cov, "max": 100, "level": f"覆盖 {cov}%（{pop}/{tot} 节）"},
            )
        )
    charts_html = f'<div class="chart-grid">{"".join(charts)}</div>'

    kpi_html = "".join(
        f'<div class="kpi"><div class="kl">{_esc(k["label"])}</div>'
        f'<div class="kv">{_esc(k["value"])}</div>'
        f'<div class="kh">{_esc(k["hint"])}</div></div>'
        for k in model.get("kpis") or []
    )
    disc_html = '<div class="notice">' + "".join(f'<div>• {_esc(d)}</div>' for d in model.get("disclosures") or []) + "</div>"
    dom_rows = "".join(
        f'<tr><td><strong>{_esc(d["url"])}</strong></td><td><code>{_esc(d["icp"])}</code></td>'
        f'<td>{_esc(d["audit_time"])}</td><td><span class="badge">{_esc(d["is_home"])}</span></td></tr>'
        for d in model.get("domain_rows") or []
    ) or '<tr><td colspan="4" style="color:#64748b;">当前未返回备案域名明细。</td></tr>'

    ext_cards_html = ""
    if ext_on:
        ssl_rows = "".join(
            f'<tr><td><strong>{_esc(s["domain"])}</strong></td><td>{_esc(s["issuer"])}</td><td>{_esc(s["valid_from"])} ~ {_esc(s["valid_to"])}</td><td>{_esc(s["protocol"])}</td></tr>'
            for s in model.get("ssl_rows") or []
        ) or '<tr><td colspan="4" style="color:#64748b;">目标站点本次未返回 SSL 证书链信息。</td></tr>'
        ip_rows = "".join(
            f'<tr><td><code>{_esc(i["ip"])}</code></td><td>{_esc(i["location"])}</td><td>{_esc(i["isp"])}</td><td>{_esc(i["port_or_service"])}</td></tr>'
            for i in model.get("ip_rows") or []
        ) or '<tr><td colspan="4" style="color:#64748b;">未返回公网 IP 列表。</td></tr>'
        app_rows = "".join(
            f'<tr><td><strong>{_esc(a["app_name"])}</strong></td><td>{_esc(a["platform"])}</td><td>{_esc(a["version"])}</td><td>{_esc(a["release_date"])}</td></tr>'
            for a in model.get("app_rows") or []
        ) or '<tr><td colspan="4" style="color:#64748b;">未返回移动应用 APP 列表。</td></tr>'
        ext_cards_html = (
            '<div class="card"><div class="panel-title">SSL / TLS 证书链扩展核验</div>'
            f'<table><thead><tr><th>站点/Subject</th><th>签发机构</th><th>有效期</th><th>协议/算法</th></tr></thead><tbody>{ssl_rows}</tbody></table></div>'
            '<div class="card"><div class="panel-title">关联公网 IP 与移动 APP 扩展清单</div>'
            f'<table><thead><tr><th>公网 IP</th><th>归属地</th><th>运营商/云属</th><th>端口/服务</th></tr></thead><tbody>{ip_rows}</tbody></table>'
            f'<table style="margin-top:12px;"><thead><tr><th>APP 名称</th><th>平台</th><th>版本</th><th>更新日期</th></tr></thead><tbody>{app_rows}</tbody></table></div>'
        )

    hygiene_html = (
        f'<div class="notice" style="border-left-color:#0284c7;background:var(--badge);color:var(--badge-fg);">'
        f'<strong>数据问题发现以及处理方式：</strong>{_esc(hygiene.get("summary_text"))}</div>'
        if hygiene.get("summary_text") else ""
    )
    findings = [f for f in (forensics.get("findings") or []) if isinstance(f, Mapping)]
    cross_rows = [c for c in (forensics.get("cross_verifications") or []) if isinstance(c, Mapping)] if deep_on else []
    forensics_html = ""
    if findings or cross_rows:
        f_tr = "".join(
            f'<tr><td><span class="badge">{_esc(f.get("layer"))}</span></td><td><strong>{_esc(f.get("title"))}</strong></td>'
            f'<td>{_esc(f.get("risk_level"))}</td><td>{_esc(f.get("evidence"))}</td><td>{_esc(f.get("action"))}</td></tr>'
            for f in findings
        )
        c_tbl = ""
        if deep_on and cross_rows:
            c_tr = "".join(
                f'<tr><td><strong>{_esc(c.get("核验维度"))}</strong></td><td><code>{_esc(c.get("来源MCP"))}</code></td><td>{_esc(c.get("核查结果"))}</td><td><span class="badge">{_esc(c.get("关注级别"))}</span></td></tr>'
                for c in cross_rows
            )
            c_tbl = f'<div class="panel-title" style="margin-top:14px;">IT/云采购与技术标签交叉印证</div><table><thead><tr><th>核验维度</th><th>数据来源</th><th>核查结果</th><th>关注级别</th></tr></thead><tbody>{c_tr}</tbody></table>'
        forensics_html = (
            '<div class="card"><div class="panel-title">单云锁定风险与数字基建穿透研判</div>'
            f'<table><thead><tr><th>层级</th><th>研判主题</th><th>关注级别</th><th>客观事实依据</th><th>架构建议</th></tr></thead><tbody>{f_tr}</tbody></table>'
            f'{c_tbl}</div>'
        )

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(model.get('subject_name'))} · 云资产与IT技术栈拓扑看板</title>
<style>
:root{{--bg:#f4f7fb;--card:#fff;--ink:#0f172a;--muted:#475569;--navy:#0b3768;--accent:#0284c7;--border:#dbe3ef;--amber-bg:#fef3c7;--amber-fg:#92400e;--badge:#e8f1fa;--badge-fg:#0b3768;}}
body.theme-dark{{--bg:#0b1220;--card:#111a2e;--ink:#e2e8f0;--muted:#94a3b8;--navy:#1e3a5f;--accent:#38bdf8;--border:#24324d;--amber-bg:#3b2d12;--amber-fg:#fcd34d;--badge:#1b2c48;--badge-fg:#93c5fd;}}
*{{box-sizing:border-box;}}body{{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;line-height:1.55;}}
.topbar{{background:var(--navy);color:#fff;padding:18px 28px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;}}
.topbar h1{{margin:0;font-size:20px;}}.topbar .sub{{font-size:12px;opacity:.85;margin-top:4px;}}
.actions{{display:flex;gap:8px;}}.btn{{border:1px solid rgba(255,255,255,.3);background:rgba(255,255,255,.12);color:#fff;padding:6px 12px;border-radius:6px;cursor:pointer;font-size:12px;}}
.wrap{{max-width:1280px;margin:0 auto;padding:20px;display:flex;flex-direction:column;gap:16px;}}
.notice{{background:var(--amber-bg);color:var(--amber-fg);border-left:4px solid #d97706;padding:10px 14px;border-radius:8px;font-size:12.5px;}}
.kpi-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px;}}
.kpi{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:14px;}}
.kl{{font-size:12px;color:var(--muted);}}.kv{{font-size:21px;font-weight:700;color:var(--navy);margin:4px 0;}}body.theme-dark .kv{{color:var(--accent);}}.kh{{font-size:11.5px;color:var(--muted);}}
.chart-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(360px,1fr));gap:16px;}}
.chart-card,.card{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:15px;}}
.panel-title{{font-weight:700;color:var(--navy);font-size:14px;margin-bottom:10px;border-bottom:2px solid var(--border);padding-bottom:6px;}}
body.theme-dark .panel-title{{color:var(--accent);}}
.chart-canvas{{width:100%;height:280px;}}
.filter-bar input{{padding:6px 10px;border:1px solid var(--border);border-radius:6px;background:var(--card);color:var(--ink);font-size:13px;min-width:260px;margin-bottom:10px;}}
table{{width:100%;border-collapse:collapse;font-size:13px;}}th{{background:var(--navy);color:#fff;text-align:left;padding:8px 10px;}}td{{padding:8px 10px;border-bottom:1px solid var(--border);}}
.badge{{display:inline-block;padding:2px 8px;border-radius:999px;background:var(--badge);color:var(--badge-fg);font-size:11.5px;}}
@media print{{.actions,.filter-bar{{display:none !important;}}}}
</style>
</head>
<body>
<div class="topbar">
  <div>
    <h1>{_esc(model.get('subject_name'))} · 云资产拓扑与 IT 技术栈看板</h1>
    <div class="sub">生成时间：{_esc(model.get('generated_at'))} | 支出占比保留原始精度 | 离线自包含</div>
  </div>
  <div class="actions">
    <button class="btn" onclick="document.body.classList.toggle('theme-dark')">深浅切换</button>
    <button class="btn" onclick="window.print()">打印/导出 PDF</button>
  </div>
</div>
<div class="wrap">
  {hygiene_html}
  {disc_html}
  <div class="kpi-grid">{kpi_html}</div>
  {charts_html}
  {forensics_html}
  <div class="card">
    <div class="panel-title">备案域名与官网核验台账</div>
    <div class="filter-bar"><input id="domFilter" type="search" placeholder="筛选域名或备案号..." oninput="filterRows('domFilter','domBody')"></div>
    <table><thead><tr><th>域名网址</th><th>网站备案号</th><th>审核时间</th><th>是否官网</th></tr></thead><tbody id="domBody">{dom_rows}</tbody></table>
  </div>
  {ext_cards_html}
</div>
<script>{vendor_js}</script>
<script>
function filterRows(inputId, bodyId){{
  var q=(document.getElementById(inputId).value||'').trim().toLowerCase();
  document.querySelectorAll('#'+bodyId+' tr').forEach(function(tr){{
    tr.style.display=(!q||tr.textContent.toLowerCase().indexOf(q)>=0)?'':'none';
  }});
}}
(function(){{
  if(typeof echarts==='undefined'||typeof handaasChartOption!=='function')return;
  document.querySelectorAll('.chart-frame').forEach(function(frame){{
    var c=frame.querySelector('.chart-canvas');if(!c)return;
    try{{
      var opt=handaasChartOption(JSON.parse(c.getAttribute('data-spec')||'null'));
      if(!opt)return;c.style.display='block';
      var ch=echarts.init(c);ch.setOption(opt);
      frame.setAttribute('data-chart-state','interactive');
      var st=frame.querySelector('.chart-static');if(st)st.style.display='none';
    }}catch(e){{}}
  }});
}})();
</script>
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

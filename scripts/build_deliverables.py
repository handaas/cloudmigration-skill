#!/usr/bin/env python3
"""V3 Step 2 — Compile data.json (+ optional ai_insights.json) into final deliverables.

Final V3 deliverables for `cloudmigration-skill` (`enterprise` mode):
  1. Institutional Editable Word Report (`.docx`) with deep-navy `#0F2744` cover,
     colored one-sentence 「数据洞察」, embedded 2x Retina ECharts PNG charts
     (rasterized strictly in-memory), structured tables, and clean 「口径与边界」+
     「指标口径与专业术语注释」appendices.
  2. Multi-sheet Cloud Assets & Technical Stack Excel Workbook (`.xlsx`).
  3. Clean structured `data.json`.

Retired formats (`.html`, `.md`, `.pdf`, `.pptx`) are never emitted and any
stale copies in `output_dir` are purged before compilation.
Automatically executes `verify_gate.py` at completion.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import pathlib
import re
import sys
from typing import Any, Dict, List, Mapping, Optional

from cloud_asset_model import SPEND_NOTE, build_cloud_asset_model, build_spend_model
from common import json_dumps, print_json
from deliver_cloud_docx import build_cloud_docx
from deliver_cloud_topology import render_cloud_topology_html
from deliver_cloud_workbook import build_cloud_workbook
from v2_visual_kit import sanitize_scope_copy
from verify_gate import verify_directory

RETIRED_EXT_GLOBS = ("*.html", "*.md", "*.pdf", "*.pptx")


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "_", str(name or "").strip()).strip("_")
    return (cleaned or "企业分析")[:40]


def _merge_ai_insights(payload: Dict[str, Any], insights: Mapping[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(payload)
    if isinstance(insights, Mapping) and isinstance(insights.get("data_insights"), list) and insights.get("data_insights"):
        out["data_insights"] = list(insights["data_insights"])
        out["data_insights_source"] = "ai_override"
    ds = out.setdefault("data_source", {})
    exec_hl = insights.get("executive_highlights")
    if isinstance(exec_hl, list) and exec_hl:
        out["executive_highlights"] = [dict(c) for c in exec_hl if isinstance(c, Mapping) and c.get("body")][:4]
    if isinstance(insights.get("executive_summary"), list) and insights["executive_summary"]:
        out["executive_summary"] = [str(x) for x in insights["executive_summary"] if str(x).strip()]
    if isinstance(insights.get("insights"), list) and insights["insights"]:
        out["insights"] = [dict(x) for x in insights["insights"] if isinstance(x, Mapping)]
    if insights.get("summary"):
        out["summary"] = str(insights["summary"])
    ds["ai_insights_applied"] = True
    ds["ai_insights_at"] = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    return out


_REPORT_COPY = (
    ('甲方自采预算 vs 对外交付中标角色剥离', '区分企业自行采购的预算与对外中标金额'),
    ('云架构风险排雷与迁云合作行动矩阵', '云架构风险和迁移建议'),
    ('核心研判结论与云资产属性', '云资源使用情况'),
    ('核心架构与安全研判信号', '系统架构与安全事项'),
    ('招采与基建研判', '采购与建设项目'),
    ('实务推进上应', '建议'),
    ('云架构研判', '云架构分析'),
    ('优势印证', '比较结果'),
    ('研判主题', '核查事项'),
    ('量化基线', '统计范围'),
)
_REPORT_FIELDS = frozenset({
    "summary", "abstract", "executive_summary", "headline", "body", "feature", "evidence",
    "interpretation", "topic", "sentence", "conclusion", "tag", "scope_note", "data_scope",
    "attention_points", "attention_text", "reference_basis", "limit", "hint", "label", "match_type",
    "action", "summary_text", "summary_line", "action_takeaway", "methodology_note", "fto_disclaimer",
    "executive_judgment", "source_tag", "pool_tag", "处理方式", "发现情况", "问题类型",
})


def _refresh_report_copy(bundle: Dict[str, Any]) -> None:
    """Update earlier report prose only. Keep record titles, source text, codes and totals intact."""
    def rewrite(value, field):
        if isinstance(value, str) and field in _REPORT_FIELDS:
            for old, new in _REPORT_COPY:
                value = value.replace(old, new)
            return value
        if isinstance(value, list):
            for index, item in enumerate(value):
                value[index] = rewrite(item, field)
            return value
        if isinstance(value, dict):
            for key, item in value.items():
                value[key] = rewrite(item, key)
            return value
        return value

    # Titles in original records (news, patents, projects) and all identifier fields stay as supplied.
    for key in ("title", "subtitle", "summary", "abstract", "executive_summary", "executive_highlights",
                "insights", "data_insights", "decision_evidence", "metrics", "caliber", "caliber_formal",
                "synthesized_conclusions", "core_analysis"):
        if key in bundle:
            bundle[key] = rewrite(bundle[key], "headline" if key in ("title", "subtitle") else key)
    for item in bundle.get("executive_highlights") or []:
        if isinstance(item, dict) and "title" in item:
            item["title"] = rewrite(item["title"], "headline")
    for key in ("quality_report", "data_hygiene"):
        source = bundle.get("data_source") or {}
        if key in source:
            source[key] = rewrite(source[key], key)


def _scrub_user_copy(obj: Any, *, key: str = "") -> Any:
    if key in (
        "mcp_server", "mcp_servers", "server", "server_name", "server_dir",
        "tool", "tools", "analysis_mode", "keywordType", "schema_version",
        "report_type", "domain", "kind", "path", "url",
    ):
        return obj
    if key == "products" and isinstance(obj, list):
        return [_scrub_user_copy(x) for x in obj]
    if isinstance(obj, str):
        return sanitize_scope_copy(obj)
    if isinstance(obj, list):
        return [_scrub_user_copy(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _scrub_user_copy(v, key=str(k)) for k, v in obj.items()}
    return obj


def _refresh_cached_spend(bundle: Dict[str, Any]) -> None:
    """Rebuild spend fields only, retaining other observations at their original dates."""
    core = bundle.get("core_analysis") or {}
    model = core.get("cloud_asset")
    if not isinstance(model, dict):
        return
    raw = [row for row in core.get("spend_dist") or [] if isinstance(row, dict)]
    if not raw:
        return
    rows, layers, _, _ = build_spend_model(raw)
    # Scope corrections to a named vendor and its original unrounded percentage.
    previous = {(row.get("clean_vendor"), row.get("ratio_raw")): row.get("ratio_display")
                for row in model.get("spend_rows") or [] if isinstance(row, dict)}
    model.update(spend_rows=rows, architecture_layers=layers)
    model["disclosures"] = [SPEND_NOTE if str(note).startswith("云厂商支出占比") else note
                            for note in model.get("disclosures") or []]
    forensic = core.get("cloud_forensics") or {}
    groups = (model.get("insights"), forensic.get("findings"), forensic.get("synthesized_conclusions"),
              bundle.get("insights"), bundle.get("executive_highlights"), bundle.get("data_insights"))
    for row in rows:
        vendor, exact = row["clean_vendor"], row["ratio_display"]
        old = previous.get((vendor, exact))
        if not old or old == exact:
            continue
        for group in groups:
            for item in group or []:
                for field in ("evidence", "body", "sentence"):
                    value = item.get(field) if isinstance(item, dict) else None
                    if not isinstance(value, str) or old not in value:
                        continue
                    for prefix in (f"{vendor}(", f"「{vendor}」单家占比 ", f"「{vendor}」占比 ", f"「{vendor}」公开登记支出占比 "):
                        value = value.replace(prefix + old, prefix + exact)
                    item[field] = value


def _clean_v2_bundle(payload: Mapping[str, Any]) -> Dict[str, Any]:
    out = _scrub_user_copy(copy.deepcopy(dict(payload)))
    _refresh_cached_spend(out)
    out["schema_version"] = "v3"
    ds = out.setdefault("data_source", {})
    ds.pop("semantic_review", None)
    for k in ("abstract", "summary"):
        if out.get(k):
            out[k] = sanitize_scope_copy(out[k])
    if isinstance(out.get("executive_summary"), list):
        out["executive_summary"] = [sanitize_scope_copy(x) for x in out["executive_summary"]]
    if isinstance(out.get("caliber"), dict) and out["caliber"].get("limit"):
        out["caliber"]["limit"] = sanitize_scope_copy(out["caliber"]["limit"])
    return out


def _purge_retired_files(out_dir: pathlib.Path) -> None:
    for legacy_name in ("report.html", "report.md"):
        leg = out_dir / legacy_name
        if leg.is_file():
            leg.unlink()
    for pat in RETIRED_EXT_GLOBS:
        for stale in out_dir.glob(pat):
            if stale.is_file():
                stale.unlink()


def compile_deliverables(
    payload: Mapping[str, Any],
    output_dir: pathlib.Path,
    *,
    ai_insights: Optional[Mapping[str, Any]] = None,
    emit_pdf: bool = False,
) -> Dict[str, Any]:
    _ = emit_pdf  # Deprecated compatibility no-op under V3 Word + Excel + data.json spec
    _ndg_dir = str(pathlib.Path(__file__).resolve().parent)
    if _ndg_dir not in sys.path:
        sys.path.insert(0, _ndg_dir)
    from no_data_guard import abort_if_no_data as _abort_if_no_data

    _abort_if_no_data(payload, domain_slug="cloudmigration-skill", domain_label="云资产与上云评估")
    out_dir = pathlib.Path(output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    # Purge stale retired & old compiled artifacts
    _purge_retired_files(out_dir)
    for old_f in list(out_dir.glob("*.docx")) + list(out_dir.glob("*.xlsx")):
        if old_f.is_file() and not old_f.name.startswith("~$"):
            old_f.unlink()

    bundle = _clean_v2_bundle(payload)
    if isinstance(ai_insights, Mapping) and ai_insights:
        bundle = _merge_ai_insights(bundle, ai_insights)

    from report_evidence import enrich_report
    enrich_report(bundle, "cloudmigration")
    _refresh_report_copy(bundle)

    core = bundle.setdefault("core_analysis", {})
    if "cloud_asset" not in core:
        core["cloud_asset"] = build_cloud_asset_model(
            bundle, dry_run=bool((bundle.get("data_source") or {}).get("dry_run"))
        )

    subj = bundle.get("subject") or {}
    safe_name = _safe_filename(
        str(subj.get("enterprise") or subj.get("keywords") or subj.get("matchKeyword") or subj.get("match_raw") or "企业分析")
    )
    docx_path = out_dir / f"云资产与技术栈分析专报_{safe_name}.docx"
    xlsx_path = out_dir / f"云资产与技术栈台账_{safe_name}.xlsx"
    data_path = out_dir / "data.json"

    # 1. Build Excel workbook (.xlsx)
    build_cloud_workbook(bundle, xlsx_path)

    # 2. Render ECharts SVGs strictly in memory (ZERO .html files on disk) and build institutional Word (.docx)
    in_memory_html = render_cloud_topology_html(bundle)
    build_cloud_docx(bundle, docx_path, cockpit_html=in_memory_html)

    # 3. Write structured data.json & fresh data_insights
    deliverables: List[Dict[str, str]] = [
        {"kind": "docx", "title": "云资产与技术栈分析专报（Word）", "path": str(docx_path)},
        {"kind": "xlsx", "title": "云资产与技术栈台账（Excel）", "path": str(xlsx_path)},
        {"kind": "data_json", "title": "结构化分析数据包", "path": str(data_path)},
    ]
    bundle["deliverables"] = deliverables
    from data_insights_engine import build_data_insights as _build_di

    bundle["data_insights"] = _build_di(bundle)
    data_path.write_text(json_dumps(bundle, pretty=True), encoding="utf-8")

    # 4. Apply institutional Word layout flow (injects colored one-sentence 「数据洞察」 before Chapter 1)
    from report_layout_flow import apply_institutional_docx_flow as _apply_docx_flow

    _apply_docx_flow(docx_path, bundle)

    # Final safeguard: ensure zero retired files exist on disk
    _purge_retired_files(out_dir)

    from workbook_metric_sheet import add_workbook_metrics
    add_workbook_metrics(deliverables, bundle, sanitize_scope_copy=sanitize_scope_copy)

    from workbook_style import style_deliverables
    style_deliverables(deliverables, bundle)

    gate = verify_directory(out_dir)
    return {
        "ok": gate["ok"],
        "output_dir": str(out_dir),
        "ai_insights_applied": bool((bundle.get("data_source") or {}).get("ai_insights_applied")),
        "deliverables": deliverables,
        "verify_gate": gate,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="V3 Step 2: Compile data.json (+ optional ai_insights.json) into final Word (.docx) + Excel (.xlsx) + data.json deliverables."
    )
    parser.add_argument("--input", required=True, help="Input data.json path")
    parser.add_argument("--insights", help="Optional ai_insights.json from host AI agent")
    parser.add_argument("--output-dir", required=True, help="Output directory")
    parser.add_argument("--pdf", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()

    payload = json.loads(pathlib.Path(args.input).expanduser().resolve().read_text(encoding="utf-8"))
    ai_ins = json.loads(pathlib.Path(args.insights).expanduser().resolve().read_text(encoding="utf-8")) if args.insights else None
    res = compile_deliverables(payload, pathlib.Path(args.output_dir), ai_insights=ai_ins, emit_pdf=args.pdf)
    print_json(res)
    if not res["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()

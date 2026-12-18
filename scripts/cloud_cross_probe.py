#!/usr/bin/env python3
"""IT/cloud bidding & planned-project alignment probe for cloudmigration-skill (single-MCP closed loop)."""
from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import json
import os
import pathlib
import re
import sys
import threading
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence

from mcp_server_wrapper import local_stdio_env

# 单 MCP 闭环配置：生产环境严格仅连接当前 Skill 专属 MCP 服务（cloudmigration-mcp-server）；
# 仅在研发测试阶段显式设置 HANDAAS_ALLOW_EXPERIMENTAL_CROSS_MCP=1 时才允许跨源实验探查。
OWN_ENV_PREFIX = 'CLOUDMIGRATION'
OWN_SERVER_DIR = 'cloudmigration-mcp-server'
SINGLE_MCP_ONLY = True
OWN_ALLOWED_TOOLS = frozenset([
    'cloudmigration_bidding_info',
    'cloudmigration_cloud_assets',
    'cloudmigration_domain_info',
    'cloudmigration_enterprise_app_list',
    'cloudmigration_enterprise_ip_list',
    'cloudmigration_fuzzy_search',
    'cloudmigration_planned_projects',
    'cloudmigration_ssl_cert_chain',
    'cloudmigration_website_tech_metrics',
])
PRUNED_TOOLS = frozenset(['operation_insight_product_tags'])

_IT_BID_KEYWORDS = (
    "云", "算力", "服务器", "数据中心", "机房", "信创", "国产化", "信息化", "数字化",
    "数字基座", "网络安全", "信息安全", "安全", "软件", "系统", "平台", "大模型",
    "人工智能", "AI", "存储", "数据库", "网络", "运维", "容灾", "带宽", "专线", "IDC", "CDN",
)
_PLANNED_IT_KEYWORDS = (
    "云", "算力", "芯片", "大模型", "人工智能", "AI", "超融合", "数据中心", "机房",
    "安全", "监测", "算法", "软件", "系统", "平台", "服务器", "研发", "机器人", "国产化", "信创",
)


def _allow_experimental_cross_mcp() -> bool:
    return os.environ.get("HANDAAS_ALLOW_EXPERIMENTAL_CROSS_MCP", "").strip().lower() in ("1", "true", "yes")


def _is_placeholder(value: str) -> bool:
    t = (value or "").strip().lower()
    return not t or "your_" in t or "example" in t or t in {"todo", "xxx"}


def _find_repo_root() -> Optional[pathlib.Path]:
    env_root = os.environ.get("HANDAAS_MCP_SERVER_ROOT", "").strip()
    if env_root:
        p = pathlib.Path(env_root).expanduser()
        if p.exists():
            return p
    here = pathlib.Path(__file__).resolve()
    for parent in here.parents:
        cand = parent / "handaas-mcp-server"
        if cand.is_dir():
            return cand
    return None


def _get_own_connection() -> Optional[Dict[str, str]]:
    url = os.environ.get(f"{OWN_ENV_PREFIX}_MCP_URL", "").strip() or os.environ.get("HANDAAS_MCP_URL", "").strip()
    if url and not _is_placeholder(url):
        tok = os.environ.get(f"{OWN_ENV_PREFIX}_MCP_TOKEN", "").strip()
        return {"mode": "remote", "url": url, "token": tok}
    repo_root = _find_repo_root()
    if repo_root:
        spath = repo_root / OWN_SERVER_DIR / "server" / "mcp_server.py"
        if spath.is_file():
            return {"mode": "local", "server_path": str(spath)}
    return None


def _get_experimental_connection(domain: str) -> Optional[Dict[str, str]]:
    if not _allow_experimental_cross_mcp():
        return None
    raw_map = os.environ.get("HANDAAS_EXPERIMENTAL_CROSS_SERVERS", "").strip()
    if not raw_map:
        return None
    try:
        mapping = json.loads(raw_map)
    except Exception:
        return None
    cfg = mapping.get(domain) if isinstance(mapping, dict) else None
    if isinstance(cfg, dict):
        url = str(cfg.get("url") or "").strip()
        if url and not _is_placeholder(url):
            return {"mode": "remote", "url": url, "token": str(cfg.get("token") or "").strip()}
        sdir = str(cfg.get("server_dir") or "").strip()
        repo_root = _find_repo_root()
        if sdir and repo_root:
            spath = repo_root / sdir / "server" / "mcp_server.py"
            if spath.is_file():
                return {"mode": "local", "server_path": str(spath)}
    return None


def _get_connection(domain: str = "own") -> Optional[Dict[str, str]]:
    if domain in ("", "own", OWN_SERVER_DIR):
        return _get_own_connection()
    return _get_experimental_connection(domain)


def _resolve_wrapper_path() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parent / "mcp_server_wrapper.py"


def _sys_exec() -> str:
    py = os.environ.get("HANDAAS_MCP_PYTHON", "").strip()
    if py:
        return py
    repo_root = _find_repo_root()
    if repo_root:
        venv_py = repo_root / "mcp_env" / "bin" / "python"
        if venv_py.is_file():
            return str(venv_py)
    return sys.executable or "python3"


def _plain(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return _plain(obj.model_dump())
    if isinstance(obj, dict):
        return {k: _plain(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_plain(v) for v in obj]
    return obj


def _extract_result(res: Any) -> Any:
    raw = _plain(res)
    if isinstance(raw, dict):
        if raw.get("structuredContent") is not None:
            return raw["structuredContent"]
        for blk in raw.get("content") or []:
            if isinstance(blk, dict) and isinstance(blk.get("text"), str):
                txt = blk["text"].strip()
                try:
                    return json.loads(txt)
                except Exception:
                    return {"text": txt}
    return raw


def _as_res(raw: Any) -> Any:
    if isinstance(raw, dict) and isinstance(raw.get("result"), (dict, list)):
        return raw["result"]
    return raw


def _first_list(raw: Any) -> List[Any]:
    r = _as_res(raw)
    if isinstance(r, list):
        return r
    if isinstance(r, dict):
        for k in ("resultList", "list", "items", "records", "data"):
            if isinstance(r.get(k), list):
                return r[k]
    return []


def _total_of(raw: Any) -> Any:
    result = _as_res(raw)
    return result.get("total") if isinstance(result, Mapping) else None


def _norm_date(val: Any) -> str:
    if val in (None, "", "-"):
        return "-"
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        ts = float(val)
        if ts > 1e12:
            ts /= 1000.0
        if ts > 1e8:
            try:
                return dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
            except (OSError, OverflowError, ValueError):
                return "-"
    s = str(val).strip()
    m = re.search(r"(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})", s)
    if m:
        return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    return s[:16]


_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _clean_title(val: Any) -> str:
    txt = _HTML_TAG_RE.sub("", str(val or ""))
    return " ".join(txt.split())


def _fmt_region(reg: Any) -> str:
    if isinstance(reg, Mapping):
        parts: List[str] = []
        for k in ("province", "city", "district"):
            v = str(reg.get(k) or "").strip()
            if not v:
                continue
            if parts and (v == parts[-1] or v.startswith(parts[-1]) or parts[-1].startswith(v)):
                if len(v) > len(parts[-1]):
                    parts[-1] = v
                continue
            parts.append(v)
        return "".join(parts) or "-"
    s = str(reg or "").strip()
    return s or "-"


def _fmt_amount_wan(val: Any) -> str:
    if val in (None, "", "-"):
        return "-"
    try:
        v = float(str(val).replace(",", "").strip())
        if v <= 0:
            return "-"
        if v >= 10000:
            return f"{v / 10000:.2f} 亿元"
        if v == int(v):
            return f"{int(v):,} 万元"
        return f"{v:,.2f} 万元"
    except (TypeError, ValueError):
        return str(val).strip() or "-"


def _extract_approval_org(content: Any) -> str:
    txt = " ".join(str(content or "").split())
    if not txt:
        return "-"
    m = re.search(r"([\u4e00-\u9fff]{2,18}(?:经发局|发改委|发改局|工信局|经信局|政务服务局|审批局|管委会|大数据局))", txt)
    return m.group(1) if m else "-"


DEFAULT_PRODUCT_QPS = 5.0

_TOOL_PRODUCT_IDS: Dict[str, tuple[str, ...]] = {
    "cloudmigration_bidding_info": ("66bf124bf134a4c21b4fc2fa",),
    "cloudmigration_planned_projects": ("66f3d8c064bd2be52d68a134",),
}


def _resolve_product_qps(default: float = DEFAULT_PRODUCT_QPS) -> float:
    raw = os.environ.get("HANDAAS_PRODUCT_QPS")
    if raw is None or not str(raw).strip():
        return default
    try:
        val = float(str(raw).strip())
    except ValueError:
        return default
    if val != val or val == float("inf") or val == float("-inf"):
        return default
    return val


def _product_keys_for_tool(tool: str) -> tuple[str, ...]:
    return _TOOL_PRODUCT_IDS.get(tool) or (tool,)


class _AsyncProductRateLimiter:
    """相同 product_id 的异步频率限制器（默认 5 QPS，不同商品互不阻塞）。"""

    def __init__(self, qps: Optional[float] = None) -> None:
        self._fixed_qps = qps
        self._lock = threading.Lock()
        self._next_allowed: Dict[str, float] = {}

    def _qps(self) -> float:
        return _resolve_product_qps() if self._fixed_qps is None else self._fixed_qps

    def _reserve_wait(self, product_ids: Sequence[str]) -> float:
        qps = self._qps()
        keys = tuple(dict.fromkeys(pid for pid in product_ids if pid))
        if qps <= 0 or not keys:
            return 0.0
        interval = 1.0 / qps
        with self._lock:
            now = time.monotonic()
            if len(self._next_allowed) > 1024:
                self._next_allowed = {k: v for k, v in self._next_allowed.items() if v > now}
            scheduled = max([now, *(self._next_allowed.get(k, now) for k in keys)])
            next_slot = scheduled + interval
            for k in keys:
                self._next_allowed[k] = next_slot
            return max(0.0, scheduled - now)

    async def acquire(self, *product_ids: str) -> float:
        wait = self._reserve_wait(product_ids)
        if wait > 0:
            await asyncio.sleep(wait)
        return wait

    def reset(self, product_id: Optional[str] = None) -> None:
        with self._lock:
            if product_id is None:
                self._next_allowed.clear()
            else:
                self._next_allowed.pop(product_id, None)


_PRODUCT_RATE_LIMITER = _AsyncProductRateLimiter()


async def _call_domain(domain: str, calls: List[tuple[str, str, Dict[str, Any]]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    own_calls: List[tuple[str, str, Dict[str, Any]]] = []
    exp_calls: List[tuple[str, str, Dict[str, Any]]] = []
    for lbl, tool, targs in calls:
        if tool in PRUNED_TOOLS:
            out[lbl] = {"_pruned": True, "_error": f"已剔除低价值冗余工具: {tool}"}
        elif tool in OWN_ALLOWED_TOOLS:
            own_calls.append((lbl, tool, targs))
        elif _allow_experimental_cross_mcp():
            exp_calls.append((lbl, tool, targs))
        else:
            out[lbl] = {"_error": f"单MCP闭环模式已禁止运行时跨源调用: {tool}"}

    async def _run_batch(target_domain: str, batch: List[tuple[str, str, Dict[str, Any]]]) -> None:
        if not batch:
            return
        conn = _get_connection(target_domain)
        if not conn:
            for lbl, _, _ in batch:
                out[lbl] = {"_error": f"{OWN_SERVER_DIR} MCP未配置"}
            return
        from mcp.client.session import ClientSession
        async with contextlib.AsyncExitStack() as stack:
            if conn["mode"] == "remote":
                import httpx
                from mcp.client.streamable_http import streamable_http_client
                headers = {"Authorization": f"Bearer {conn['token']}"} if conn.get("token") else {}
                hc = await stack.enter_async_context(
                    httpx.AsyncClient(headers=headers, timeout=httpx.Timeout(45, read=90), follow_redirects=True)
                )
                r, w, _ = await stack.enter_async_context(streamable_http_client(conn["url"], http_client=hc))
            else:
                from mcp.client.stdio import StdioServerParameters, stdio_client
                wp = _resolve_wrapper_path()
                sp = pathlib.Path(conn["server_path"])
                args = [str(wp), str(sp)]
                params = StdioServerParameters(command=_sys_exec(), args=args, cwd=str(sp.parent.parent), env=local_stdio_env())
                r, w = await stack.enter_async_context(stdio_client(params))
            sess = await stack.enter_async_context(ClientSession(r, w))
            await sess.initialize()
            for lbl, tool, targs in batch:
                try:
                    await _PRODUCT_RATE_LIMITER.acquire(*_product_keys_for_tool(tool))
                    res = await sess.call_tool(tool, targs)
                    out[lbl] = _extract_result(res)
                except Exception:
                    out[lbl] = {"_error": "调用失败"}

    await _run_batch("own", own_calls)
    await _run_batch(domain, exp_calls)
    return out


async def _call_paginated_own(
    tool: str,
    base_args: Dict[str, Any],
    *,
    page_size: int = 50,
    max_pages: int = 20,
) -> Dict[str, Any]:
    """Use the same session pool, call accounting and page checks as the base report."""
    from common import call_tool_once, collect_detail_pages
    import mcp_client

    if tool not in OWN_ALLOWED_TOOLS:
        raise ValueError("未注册的上云查询")

    def query(name: str, params: Dict[str, Any]) -> Any:
        return call_tool_once(mcp_client.call_tool, name, params)

    return await asyncio.to_thread(
        collect_detail_pages, query, tool, {**base_args, "pageSize": min(50, max(1, int(page_size)))},
        get_rows=_first_list, get_total=_total_of,
        is_error=lambda raw: isinstance(raw, dict) and bool(
            raw.get("isError") or raw.get("_error") or raw.get("error") or raw.get("success") is False
        ),
        max_pages=max_pages, continue_without_total=True,
    )


async def _probe_async(enterprise: str, *, max_pages: int = 20, probe_top: int = 20) -> Dict[str, Any]:
    page_cap = max(1, min(20, int(max_pages or probe_top or 20)))
    base_kw = {"matchKeyword": enterprise, "keywordType": "name"}
    bid_data, plan_data = await asyncio.gather(
        _call_paginated_own("cloudmigration_bidding_info", base_kw, page_size=50, max_pages=page_cap),
        _call_paginated_own("cloudmigration_planned_projects", base_kw, page_size=50, max_pages=page_cap),
    )
    bids, planned = bid_data["resultList"], plan_data["resultList"]
    bid_info, plan_info = bid_data["_pagination"], plan_data["_pagination"]

    # Deduplicate bids by biddingId or (date, title)
    seen_bids: set[str] = set()
    it_bid_records: List[Dict[str, Any]] = []
    it_buy_count = 0
    it_win_count = 0
    it_cand_count = 0
    it_other_count = 0
    ent_stem = re.sub(r"(?:股份有限公司|有限责任公司|有限公司|集团|股份)$", "", enterprise.strip())

    for b in bids:
        if not isinstance(b, Mapping):
            continue
        bid_id = str(b.get("biddingId") or "").strip()
        title = _clean_title(b.get("title"))
        dt_str = _norm_date(b.get("publishDate"))
        dedup_k = bid_id or f"{dt_str}|{title}"
        if dedup_k in seen_bids:
            continue
        seen_bids.add(dedup_k)

        subjects = [str(x).strip() for x in (b.get("subjectMatterList") or []) if str(x).strip()] if isinstance(b.get("subjectMatterList"), list) else []
        haystack = f"{title} {' '.join(subjects)}"
        matched = [k for k in _IT_BID_KEYWORDS if k in haystack]
        raw_role = str(b.get("role") or "").strip()
        is_buy = ("招标" in raw_role or "采购" in raw_role)
        # Keep ALL self-procurement (招标) bids even if title doesn't explicitly contain IT keyword, or IT-matched bids across all roles
        if not matched and not is_buy:
            continue
        if is_buy:
            role_label = "招标（自采）"
            it_buy_count += 1
            counterparty_list = b.get("winningBidderList")
        elif "中标" in raw_role:
            role_label = "中标（对外交付）"
            it_win_count += 1
            counterparty_list = b.get("purchasingBidderList")
        elif "候选" in raw_role:
            role_label = "中标候选（对外交付）"
            it_cand_count += 1
            counterparty_list = b.get("purchasingBidderList")
        else:
            role_label = raw_role or "其他角色"
            it_other_count += 1
            counterparty_list = b.get("purchasingBidderList") or b.get("winningBidderList")

        cp_name = "-"
        if isinstance(counterparty_list, list):
            for cp in counterparty_list:
                cand = str(cp.get("name") or "").strip() if isinstance(cp, Mapping) else ""
                if cand and (not ent_stem or ent_stem not in cand):
                    cp_name = cand
                    break
        it_bid_records.append({
            "title": title or "-",
            "date": dt_str,
            "role": role_label,
            "raw_role": raw_role or "-",
            "info_type": str(b.get("infoType") or "-").strip() or "-",
            "amount": _fmt_amount_wan(b.get("projectAmount")),
            "region": _fmt_region(b.get("projectRegion")),
            "counterparty": cp_name,
            "subjects": "、".join(subjects[:3]) if subjects else "-",
            "matched_keywords": "、".join(matched[:4]) if matched else ("企业自采招标" if is_buy else "-"),
        })
    # Sort buy (招标) first, then newest date descending
    it_bid_records.sort(key=lambda r: (1 if r["role"].startswith("招标") else 0, r["date"] if r["date"] != "-" else ""), reverse=True)

    # Deduplicate planned projects by ppId or (approval_time, title)
    seen_plans: set[str] = set()
    planned_records: List[Dict[str, Any]] = []
    planned_it_count = 0
    for p in planned:
        if not isinstance(p, Mapping):
            continue
        pid = str(p.get("ppId") or "").strip()
        title = _clean_title(p.get("ppTitle"))
        if not title:
            continue
        appr = _norm_date(p.get("ppApprovalTime") or p.get("ppPublishTime"))
        pk = pid or f"{appr}|{title}"
        if pk in seen_plans:
            continue
        seen_plans.add(pk)
        devs = [str(x).strip() for x in (p.get("deviceList") or []) if str(x).strip()] if isinstance(p.get("deviceList"), list) else []
        content = " ".join(str(p.get("ppContent") or "").split())
        is_it = any(k in f"{title} {' '.join(devs)}" for k in _PLANNED_IT_KEYWORDS)
        if is_it:
            planned_it_count += 1
        planned_records.append({
            "title": title,
            "approval_time": appr,
            "publish_time": _norm_date(p.get("ppPublishTime")),
            "region": _fmt_region(p.get("ppRegion")),
            "devices": "、".join(devs[:6]) if devs else "-",
            "approval_org": _extract_approval_org(content),
            "is_it_related": is_it,
        })
    planned_records.sort(key=lambda r: (r["approval_time"] if r["approval_time"] != "-" else ""), reverse=True)

    # Retain ALL self-procurement bids + up to 120 most recent IT delivery bids for compact rendering,
    # while keeping exact total counts across all scanned pages!
    buy_rows = [r for r in it_bid_records if r["role"].startswith("招标")]
    non_buy_rows = [r for r in it_bid_records if not r["role"].startswith("招标")]
    kept_bids = buy_rows + non_buy_rows[:120]

    return {
        "probed": True,
        "pagination": {"上云招投标": bid_info, "拟建项目": plan_info},
        "it_bid_count": len(it_bid_records),
        "it_buy_count": it_buy_count,
        "it_win_count": it_win_count,
        "it_cand_count": it_cand_count,
        "it_other_count": it_other_count,
        "it_delivery_count": it_win_count + it_cand_count,
        "total_bid_samples": len(seen_bids),
        "total_bid_upstream": bid_info["upstream_total"],
        "bid_pages_fetched": bid_info["pages_succeeded"],
        "planned_count": len(planned_records),
        "planned_it_count": planned_it_count,
        "planned_total_upstream": plan_info["upstream_total"],
        "planned_pages_fetched": plan_info["pages_succeeded"],
        "it_bid_records": kept_bids,
        "planned_records": planned_records,
        "tech_tags": [],
    }


def probe_cloud_cross(enterprise: str, *, max_pages: int = 20, probe_top: int = 20) -> Dict[str, Any]:
    if not enterprise or enterprise == "-":
        return {"probed": False}
    try:
        return asyncio.run(_probe_async(enterprise, max_pages=max_pages, probe_top=probe_top))
    except Exception:
        return {"probed": False}

#!/usr/bin/env python3
"""Domain data model for cloudmigration-skill deliverables (5-Sheet Cloud Workbook & Topology HTML)."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal, ROUND_HALF_UP
import re
from typing import Any, Dict, List, Mapping, Optional, Tuple

from cloud_ratio import format_source_ratio, source_ratio_percent

_AGGREGATE_BUCKETS = {"其他", "其它", "海外", "other", "unknown", "未识别"}
_PUBLIC_CLOUD_VENDORS = {
    "阿里云", "腾讯云", "华为", "华为云", "百度云", "天翼云", "金山云", "京东云",
    "火山引擎", "移动云", "联通云", "青云", "优刻得", "ucloud", "浪潮云",
    "aws", "azure", "google cloud", "oracle cloud", "ibm cloud",
}
_CARRIER_IDC_VENDORS = {
    "中国电信", "电信", "中国联通", "联通", "中国移动", "移动", "中国广电", "广电",
    "电讯盈科", "世纪互联", "万国数据", "光环新网", "鹏博士", "数据港", "奥飞数据", "宝信软件",
}
_CDN_EDGE_VENDORS = {
    "cloudflare", "akamai", "网宿", "七牛", "七牛云", "又拍云", "白山云", "帝联", "fastly", "蓝汛",
}
_MUNICIPALITIES = ("北京", "上海", "天津", "重庆")
_SPECIAL_REGIONS = ("香港", "澳门", "台湾")
_PROVINCE_PREFIXES = (
    "黑龙江", "内蒙古", "新疆", "宁夏", "广西", "西藏",
    "安徽", "福建", "甘肃", "广东", "贵州", "海南", "河北", "河南", "湖北", "湖南",
    "吉林", "江苏", "江西", "辽宁", "青海", "山东", "山西", "陕西", "四川", "云南", "浙江",
)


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


SPEND_NOTE = "云厂商支出占比保留公开数据原始精度。架构分层汇总以原始比例计算并标注「约/推算」。"


def _clean_vendor_name(raw: Any) -> str:
    s = _text(raw, "")
    s = re.sub(r"（原值：[^）]*）", "", s)
    s = re.sub(r"（上游未具名归类）", "", s)
    s = s.strip()
    if s == "华为":
        return "华为云"
    return s or "-"


def _extract_raw_tag(row: Mapping[str, Any]) -> str:
    if row.get("原始标签") not in (None, "", "-"):
        return _text(row.get("原始标签"))
    v = _text(row.get("云厂商"), "")
    m = re.search(r"（原值：([^）]*)）", v)
    if m:
        return m.group(1).strip()
    return _clean_vendor_name(v)


def _classify_vendor_layer(clean_name: str, is_aggregate: bool) -> str:
    if is_aggregate or clean_name.casefold() in _AGGREGATE_BUCKETS:
        return "未具名归类"
    key = clean_name.casefold()
    if key in _PUBLIC_CLOUD_VENDORS or any(k in clean_name for k in ("云", "AWS", "Azure", "Google Cloud")):
        if key in _CDN_EDGE_VENDORS:
            return "CDN与边缘安全"
        return "公有云厂商"
    if key in _CDN_EDGE_VENDORS:
        return "CDN与边缘安全"
    if key in _CARRIER_IDC_VENDORS:
        return "运营商/IDC"
    return "其他服务商"


def _parse_any_date(val: Any) -> Optional[dt.date]:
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


def _fmt_iso_date(val: Any) -> str:
    d = _parse_any_date(val)
    return d.isoformat() if d else _text(val)


_KNOWN_PREFECTURE_CITIES = (
    "哈尔滨", "石家庄", "秦皇岛", "连云港", "马鞍山", "景德镇", "平顶山", "驻马店",
    "张家界", "攀枝花", "呼和浩特", "乌鲁木齐", "鄂尔多斯", "齐齐哈尔",
    "合肥", "芜湖", "蚌埠", "淮南", "淮北", "铜陵", "安庆", "黄山", "滁州", "阜阳", "宿州", "六安", "亳州", "池州", "宣城",
    "广州", "深圳", "珠海", "汕头", "佛山", "韶关", "湛江", "肇庆", "江门", "茂名", "惠州", "梅州", "汕尾", "河源", "阳江", "清远", "东莞", "中山", "潮州", "揭阳", "云浮",
    "南京", "无锡", "徐州", "常州", "苏州", "南通", "淮安", "盐城", "扬州", "镇江", "泰州", "宿迁",
    "杭州", "宁波", "温州", "嘉兴", "湖州", "绍兴", "金华", "衢州", "舟山", "台州", "丽水",
    "济南", "青岛", "淄博", "枣庄", "东营", "烟台", "潍坊", "济宁", "泰安", "威海", "日照", "临沂", "德州", "聊城", "滨州", "菏泽",
    "福州", "厦门", "莆田", "三明", "泉州", "漳州", "南平", "龙岩", "宁德",
    "武汉", "襄阳", "宜昌", "长沙", "株洲", "湘潭", "成都", "绵阳", "西安", "咸阳", "郑州", "洛阳",
    "沈阳", "大连", "长春", "吉林", "太原", "南昌", "南宁", "昆明", "贵阳", "兰州", "海口", "三亚", "银川", "西宁", "拉萨", "唐山", "保定", "廊坊", "沧州",
)


_OVERSEAS_COUNTRY_MAP = (
    ("德意志联邦共和国", "德国"), ("德国", "德国"), ("Germany", "德国"),
    ("新加坡", "新加坡"), ("Singapore", "新加坡"),
    ("美利坚合众国", "美国"), ("美国", "美国"), ("United States", "美国"),
    ("日本", "日本"), ("Japan", "日本"),
    ("大韩民国", "韩国"), ("韩国", "韩国"), ("South Korea", "韩国"),
    ("大不列颠", "英国"), ("英国", "英国"), ("United Kingdom", "英国"),
    ("法兰西", "法国"), ("法国", "法国"), ("France", "法国"),
    ("爱尔兰", "爱尔兰"), ("Ireland", "爱尔兰"),
    ("荷兰", "荷兰"), ("Netherlands", "荷兰"),
    ("澳大利亚", "澳大利亚"), ("Australia", "澳大利亚"),
    ("加拿大", "加拿大"), ("Canada", "加拿大"),
    ("印度尼西亚", "印尼"), ("Indonesia", "印尼"),
    ("马来西亚", "马来西亚"), ("Malaysia", "马来西亚"),
)

_OVERSEAS_CITY_MAP = {
    "frankfurt": "法兰克福", "frankfurtammain": "法兰克福",
    "singapore": "新加坡",
    "tokyo": "东京", "osaka": "大阪",
    "seoul": "首尔",
    "london": "伦敦",
    "dublin": "都柏林",
    "paris": "巴黎",
    "amsterdam": "阿姆斯特丹",
    "sydney": "悉尼",
    "ashburn": "阿什本", "sanjose": "圣何塞", "santaclara": "圣克拉拉",
    "siliconvalley": "硅谷", "losangeles": "洛杉矶", "seattle": "西雅图",
    "newyork": "纽约", "dallas": "达拉斯", "virginia": "弗吉尼亚",
}


_PINYIN_CN_CITY_MAP = {
    "dongguan": "东莞市", "guangzhou": "广州市", "shenzhen": "深圳市", "foshan": "佛山市",
    "zhuhai": "珠海市", "huizhou": "惠州市", "zhongshan": "中山市", "shantou": "汕头市", "jieyang": "揭阳市",
    "hefei": "合肥市", "wuhu": "芜湖市", "tongling": "铜陵市", "bengbu": "蚌埠市", "maanshan": "马鞍山市",
    "hangzhou": "杭州市", "ningbo": "宁波市", "wenzhou": "温州市", "jiaxing": "嘉兴市", "shaoxing": "绍兴市",
    "nanjing": "南京市", "suzhou": "苏州市", "wuxi": "无锡市", "changzhou": "常州市", "yangzhou": "扬州市", "nantong": "南通市",
    "chengdu": "成都市", "mianyang": "绵阳市", "wuhan": "武汉市", "changsha": "长沙市",
    "xian": "西安市", "qingdao": "青岛市", "jinan": "济南市", "yantai": "烟台市",
    "fuzhou": "福州市", "xiamen": "厦门市", "quanzhou": "泉州市", "zhengzhou": "郑州市",
    "shenyang": "沈阳市", "dalian": "大连市", "changchun": "长春市", "harbin": "哈尔滨市",
    "shijiazhuang": "石家庄市", "taiyuan": "太原市", "nanchang": "南昌市", "nanning": "南宁市",
    "kunming": "昆明市", "guiyang": "贵阳市", "haikou": "海口市", "lanzhou": "兰州市",
}


def _norm_city_label(raw_loc: str) -> str:
    s_raw = _text(raw_loc, "")
    if not s_raw or s_raw == "-":
        return "未知地区"
    s = s_raw.replace(" ", "")
    if s.startswith("中国"):
        s = s[2:]
    if not s:
        return "中国（未细化）"
    for sp in _SPECIAL_REGIONS:
        if s.startswith(sp):
            return f"中国{sp}"
    for mu in _MUNICIPALITIES:
        if s.startswith(mu):
            return f"{mu}市"
    for prov in _PROVINCE_PREFIXES:
        if s.startswith(prov):
            rest = s[len(prov):]
            rest = re.sub(r"^(?:省|市|维吾尔自治区|壮族自治区|回族自治区|自治区)", "", rest)
            if not rest:
                return f"{prov}省"
            m_std = re.match(r"^([\u4e00-\u9fff]{2,6}?(?:市|自治州|地区|盟))", rest)
            if m_std:
                return m_std.group(1)
            for kc in _KNOWN_PREFECTURE_CITIES:
                if rest.startswith(kc):
                    return f"{kc}市"
            # Handle English/pinyin city or town names returned by geolocation APIs (e.g. 广东Chang’an -> 东莞市)
            ascii_key = re.sub(r"[^a-z]", "", rest.lower())
            if ascii_key:
                if ascii_key == "changan":
                    return "东莞市" if prov == "广东" else ("西安市" if prov == "陕西" else f"{prov}省")
                if ascii_key in _PINYIN_CN_CITY_MAP:
                    return _PINYIN_CN_CITY_MAP[ascii_key]
                return f"{prov}省"
            if len(rest) <= 3:
                return f"{rest}市"
            return f"{rest[:2]}市"
    low_compact = s.lower()
    for c_key, c_cn in _OVERSEAS_COUNTRY_MAP:
        if c_key.lower() in low_compact:
            for en_city, cn_city in _OVERSEAS_CITY_MAP.items():
                if en_city in low_compact:
                    return cn_city if cn_city == c_cn else f"{c_cn}·{cn_city}"
            return c_cn
    return s_raw[:16]


def _fmt_download_count(val: Any) -> Tuple[Optional[int], str]:
    if val in (None, "", "-"):
        return None, "-"
    try:
        n = int(float(str(val).replace(",", "").strip()))
    except (TypeError, ValueError):
        return None, _text(val)
    if n <= 0:
        return 0, "0"
    if n >= 100_000_000:
        return n, f"{n / 100_000_000:.2f} 亿"
    if n >= 10_000:
        return n, f"{n / 10_000:,.1f} 万"
    return n, f"{n:,}"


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


def _aggregate_unique_ips(
    ip_rows: List[Dict[str, Any]],
    live_ip_ext: Any = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    """Deduplicate domain-IP bindings and merge real-time DNS/ASN mining & corrections."""
    by_ip: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    for r in ip_rows:
        ip = _text(r.get("ip"))
        if not ip or ip == "-":
            continue
        loc = _text(r.get("location"))
        isp = _text(r.get("isp"))
        dom = _text(r.get("port_or_service"))
        if ip not in by_ip:
            order.append(ip)
            by_ip[ip] = {
                "ip": ip,
                "location": loc,
                "city": _norm_city_label(loc),
                "isp": isp,
                "static_isp": isp,
                "static_location": loc,
                "domains": [],
                "source_status": "静态接口记录",
                "asn": "-",
                "org": "-",
                "deploy_attr": "-",
                "reverse_ptr": "-",
                "cnames": [],
                "cname_display": "-",
                "corrected": False,
                "correction_note": "",
            }
        entry = by_ip[ip]
        if entry["location"] == "-" and loc != "-":
            entry["location"] = loc
            entry["static_location"] = loc
            entry["city"] = _norm_city_label(loc)
        if entry["isp"] == "-" and isp != "-":
            entry["isp"] = isp
            entry["static_isp"] = isp
        if dom != "-" and dom not in entry["domains"]:
            entry["domains"].append(dom)

    live_summary: Dict[str, Any] = {
        "probed": False,
        "probed_at": "-",
        "hosts_probed": 0,
        "hosts_resolved": 0,
        "static_unique_ips": len(order),
        "merged_unique_ips": len(order),
        "newly_mined_ips": 0,
        "confirmed_active_ips": 0,
        "static_only_ips": len(order),
        "enriched_asn_ips": 0,
        "provider_corrected_count": 0,
        "geo_corrected_count": 0,
        "overseas_clues": [],
        "cname_records": [],
        "corrections": [],
    }

    if isinstance(live_ip_ext, Mapping) and live_ip_ext.get("probed"):
        enriched_map = live_ip_ext.get("enriched_ips")
        if not isinstance(enriched_map, Mapping):
            enriched_map = {}
        for ip, rec in enriched_map.items():
            if not isinstance(rec, Mapping):
                continue
            live_loc = _text(rec.get("live_location"))
            live_prov = _text(rec.get("live_provider"))
            cnames = list(rec.get("cnames") or [])
            merged_doms = [str(d) for d in (rec.get("merged_domains") or []) if str(d).strip()]
            if ip not in by_ip:
                order.append(ip)
                by_ip[ip] = {
                    "ip": ip,
                    "location": live_loc,
                    "city": _norm_city_label(live_loc),
                    "isp": live_prov,
                    "static_isp": "-",
                    "static_location": "-",
                    "domains": merged_doms,
                    "source_status": _text(rec.get("source_status"), "实时挖掘新增"),
                    "asn": _text(rec.get("asn")),
                    "org": _text(rec.get("org")),
                    "deploy_attr": _text(rec.get("deploy_attr")),
                    "reverse_ptr": _text(rec.get("reverse_ptr")),
                    "cnames": cnames,
                    "cname_display": " → ".join(cnames) if cnames else "-",
                    "corrected": bool(rec.get("corrected")),
                    "correction_note": _text(rec.get("correction_note"), ""),
                }
            else:
                e = by_ip[ip]
                if live_prov != "-":
                    e["isp"] = live_prov
                if live_loc != "-":
                    e["location"] = live_loc
                    e["city"] = _norm_city_label(live_loc)
                for d in merged_doms:
                    if d not in e["domains"]:
                        e["domains"].append(d)
                e["source_status"] = _text(rec.get("source_status"), "静态留存（已核验ASN）")
                e["asn"] = _text(rec.get("asn"))
                e["org"] = _text(rec.get("org"))
                e["deploy_attr"] = _text(rec.get("deploy_attr"))
                e["reverse_ptr"] = _text(rec.get("reverse_ptr"))
                e["cnames"] = cnames
                e["cname_display"] = " → ".join(cnames) if cnames else "-"
                e["corrected"] = bool(rec.get("corrected"))
                e["correction_note"] = _text(rec.get("correction_note"), "")

        live_summary = {
            "probed": True,
            "probed_at": _text(live_ip_ext.get("probed_at")),
            "hosts_probed": int(live_ip_ext.get("hosts_probed") or 0),
            "hosts_resolved": int(live_ip_ext.get("hosts_resolved") or 0),
            "static_unique_ips": int(live_ip_ext.get("static_unique_ips") or 0),
            "merged_unique_ips": len(order),
            "newly_mined_ips": int(live_ip_ext.get("newly_mined_ips") or 0),
            "confirmed_active_ips": int(live_ip_ext.get("confirmed_active_ips") or 0),
            "static_only_ips": int(live_ip_ext.get("static_only_ips") or 0),
            "enriched_asn_ips": int(live_ip_ext.get("enriched_asn_ips") or 0),
            "provider_corrected_count": int(live_ip_ext.get("provider_corrected_count") or 0),
            "geo_corrected_count": int(live_ip_ext.get("geo_corrected_count") or 0),
            "overseas_clues": list(live_ip_ext.get("overseas_clues") or []),
            "cname_records": list(live_ip_ext.get("cname_records") or []),
            "corrections": list(live_ip_ext.get("corrections") or []),
        }

    status_rank = {"实时挖掘新增": 0, "实时解析一致": 1, "静态留存（已核验ASN）": 2, "静态接口记录": 3}
    unique_rows: List[Dict[str, Any]] = []
    isp_counter: Dict[str, int] = {}
    city_counter: Dict[str, int] = {}
    for ip in order:
        e = by_ip[ip]
        doms = e["domains"]
        unique_rows.append({
            "ip": e["ip"],
            "source_status": (
                "当前活跃解析" if e["source_status"] in ("实时挖掘新增", "实时解析一致")
                else ("公网备案记录" if e["source_status"] == "静态留存（已核验ASN）" else e["source_status"])
            ),
            "raw_source_status": e["source_status"],
            "location": e["location"],
            "city": e["city"],
            "isp": e["isp"],
            "static_isp": e["static_isp"],
            "static_location": e["static_location"],
            "asn": e["asn"],
            "org": e["org"],
            "deploy_attr": e["deploy_attr"],
            "reverse_ptr": e["reverse_ptr"],
            "cnames": e["cnames"],
            "cname_display": e["cname_display"],
            "corrected": e["corrected"],
            "correction_note": e["correction_note"],
            "domain_count": len(doms),
            "domains": doms,
            "domains_display": "、".join(doms) if doms else "-",
        })
        isp_k = e["isp"] if e["isp"] != "-" else "未识别"
        isp_counter[isp_k] = isp_counter.get(isp_k, 0) + 1
        city_k = e["city"]
        city_counter[city_k] = city_counter.get(city_k, 0) + 1

    unique_rows.sort(key=lambda x: (status_rank.get(x.get("raw_source_status", ""), 9), -x["domain_count"], x["isp"], x["ip"]))
    isp_dist = [{"name": k, "count": v} for k, v in sorted(isp_counter.items(), key=lambda kv: (-kv[1], kv[0]))]
    region_dist = [{"name": k, "count": v} for k, v in sorted(city_counter.items(), key=lambda kv: (-kv[1], kv[0]))]
    return unique_rows, isp_dist, region_dist, live_summary


def _parse_app_rows(raw: Any) -> Tuple[List[Dict[str, Any]], Optional[int]]:
    if not isinstance(raw, Mapping):
        return [], None
    total_upstream: Optional[int] = None
    if raw.get("total") not in (None, ""):
        try:
            total_upstream = int(raw["total"])
        except (TypeError, ValueError):
            total_upstream = None
    items = []
    for k in ("resultList", "appList", "list", "items", "data"):
        if isinstance(raw.get(k), list):
            items = raw[k]
            break
    out: List[Dict[str, Any]] = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        os_list = item.get("appOSList")
        plat_txt = (
            "、".join(_text(x, "") for x in os_list if _text(x, ""))
            if isinstance(os_list, list) and os_list
            else _text(item.get("platform") or item.get("appType") or item.get("os"))
        )
        cls_list = item.get("appClass")
        cls_txt = (
            "、".join(_text(x, "") for x in cls_list if _text(x, ""))
            if isinstance(cls_list, list) and cls_list
            else _text(item.get("category"), "")
        )
        rate_anomaly = bool(item.get("appRateAnomaly"))
        rate_raw = item.get("appRateRaw") if rate_anomaly else item.get("appRate")
        rate_str = _text(rate_raw, "")
        if not rate_anomaly and rate_str:
            try:
                rf = float(rate_str)
                if rf > 5.0 or rf < 0.0:
                    rate_anomaly = True
            except ValueError:
                pass
        rating_display = f"异常值({rate_str})" if (rate_anomaly and rate_str) else (rate_str or "-")

        dl_num, dl_disp = _fmt_download_count(item.get("appDownloadCount"))
        dl_raw = _text(item.get("appDownloadCount"), "")

        # Backward-compatible `version` string (preserves test_depth_and_conclusions_upgrade contract!)
        ver_or_meta = _text(item.get("version") or item.get("latestVersion"), "")
        if not ver_or_meta:
            bits = [
                b for b in (
                    f"评分 {rate_str}" if (rate_str and not rate_anomaly) else (f"评分异常({rate_str})" if rate_anomaly else ""),
                    f"下载 {int(dl_raw):,}" if dl_raw.isdigit() else "",
                    cls_txt if cls_txt and cls_txt != "其他" else "",
                )
                if b
            ]
            ver_or_meta = " / ".join(bits) or "-"

        stores_raw = item.get("appStores")
        stores_list: List[str] = []
        if isinstance(stores_raw, list):
            for st in stores_raw:
                sn = _text(st.get("appStore"), "") if isinstance(st, Mapping) else _text(st, "")
                if sn and sn not in stores_list:
                    stores_list.append(sn)
        size_raw = _text(item.get("appSize"), "")
        if size_raw and re.match(r"^0+(?:\.0+)?\s*(?:kb|mb|gb|m|k|g|b)?$", size_raw, re.I):
            size_raw = ""

        out.append({
            "app_name": _text(item.get("appName") or item.get("name")),
            "platform": plat_txt or "-",
            "category": cls_txt or "-",
            "download_count": dl_num,
            "download_display": dl_disp,
            "rating_display": rating_display,
            "rating_anomaly": rate_anomaly,
            "app_size": size_raw or "-",
            "stores": "、".join(stores_list[:5]) if stores_list else "-",
            "version": ver_or_meta,
            "release_date": _fmt_iso_date(item.get("appUpgradeTime") or item.get("releaseDate") or item.get("updateTime")),
            "developer": _text(item.get("enterpriseName") or item.get("developer") or size_raw or "-"),
            "summary": _text(item.get("appSummary"), ""),
        })
    out.sort(key=lambda a: (-(a["download_count"] if a["download_count"] is not None else -1), a["app_name"]))
    return out, total_upstream


def _parse_ssl_rows(raw: Any) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Parse single-site or multi-site SSL certificateChain payloads with expiry countdown."""
    empty_summary = {"queried_domains": [], "sites_checked": 0, "leaf_total": 0, "expired_count": 0, "expiring_30d_count": 0, "expiring_90d_count": 0, "nearest_expiry": None}
    if not isinstance(raw, Mapping):
        return [], empty_summary

    sites: List[Mapping[str, Any]] = []
    queried = [str(x) for x in (raw.get("queried_domains") or []) if str(x).strip()] if isinstance(raw.get("queried_domains"), list) else []
    if isinstance(raw.get("sites"), list):
        sites = [s for s in raw["sites"] if isinstance(s, Mapping)]
    elif isinstance(raw.get("certificateChain"), list):
        sites = [raw]
    else:
        items = []
        for k in ("certChain", "resultList", "list", "items", "data"):
            if isinstance(raw.get(k), list):
                items = raw[k]
                break
        if items:
            sites = [{"domain": _text(raw.get("domain"), "-"), "certificateChain": items}]
        elif any(k in raw for k in ("subject", "commonName", "issuer", "validTo", "notAfter")):
            sites = [{"domain": _text(raw.get("domain") or raw.get("commonName"), "-"), "certificateChain": [raw]}]

    today = dt.date.today()
    out: List[Dict[str, Any]] = []
    leaf_total = 0
    expired_count = 0
    exp30_count = 0
    exp90_count = 0
    nearest: Optional[Dict[str, Any]] = None
    sites_with_certs: set[str] = set()

    for site in sites:
        site_dom = _text(site.get("domain") or site.get("commonName") or site.get("subject"))
        chain = site.get("certificateChain")
        if not isinstance(chain, list):
            chain = [site]
        for idx, cert in enumerate(chain):
            if not isinstance(cert, Mapping):
                continue
            c_idx = cert.get("index", idx)
            is_leaf = (c_idx == 0)
            cn = _text(cert.get("commonName") or cert.get("subject") or cert.get("domain") or site_dom)
            issuer = _text(cert.get("issuer") or cert.get("caName"))
            dt_from = _parse_any_date(cert.get("validFrom") or cert.get("notBefore"))
            dt_to = _parse_any_date(cert.get("validTo") or cert.get("notAfter"))
            valid_from = dt_from.isoformat() if dt_from else _text(cert.get("validFrom") or cert.get("notBefore"))
            valid_to = dt_to.isoformat() if dt_to else _text(cert.get("validTo") or cert.get("notAfter"))
            days_left = (dt_to - today).days if dt_to else None

            if days_left is None:
                status = "待核验"
            elif days_left < 0:
                status = f"已过期 {abs(days_left)} 天"
            elif days_left <= 30:
                status = f"临期预警（余 {days_left} 天）"
            elif days_left <= 90:
                status = f"近期关注（余 {days_left} 天）"
            else:
                status = f"在期有效（余 {days_left} 天）"

            proto = _text(cert.get("protocol") or cert.get("sigAlg"), "")
            if not proto:
                trust_bits = []
                if cert.get("isValid") is True:
                    trust_bits.append("链校验有效")
                elif cert.get("isValid") is False:
                    trust_bits.append("校验异常")
                if cert.get("isSelfSigned") is True:
                    trust_bits.append("自签名")
                elif cert.get("isTrustedCA") is True:
                    trust_bits.append("受信任CA")
                proto = " / ".join(trust_bits) or "-"

            fp = _text(cert.get("fingerprint"), "")
            fp_short = fp.replace("SHA256 Fingerprint=", "")[:23] + "…" if len(fp) > 28 else (fp or "-")

            row_obj = {
                "site_domain": site_dom,
                "domain": cn,
                "cert_role": "终端站点证书" if is_leaf else "中间/签发 CA",
                "is_leaf": is_leaf,
                "issuer": issuer,
                "valid_from": valid_from,
                "valid_to": valid_to,
                "days_left": days_left,
                "status": status,
                "protocol": proto,
                "fingerprint_short": fp_short,
            }
            out.append(row_obj)
            if site_dom != "-":
                sites_with_certs.add(site_dom)
            if is_leaf:
                leaf_total += 1
                if days_left is not None:
                    if days_left < 0:
                        expired_count += 1
                    elif days_left <= 30:
                        exp30_count += 1
                    elif days_left <= 90:
                        exp90_count += 1
                    if nearest is None or days_left < int(nearest["days_left"]):
                        nearest = {
                            "site_domain": site_dom,
                            "common_name": cn,
                            "valid_to": valid_to,
                            "days_left": days_left,
                        }

    summary = {
        "queried_domains": queried or sorted(sites_with_certs),
        "sites_checked": len(sites_with_certs),
        "leaf_total": leaf_total,
        "expired_count": expired_count,
        "expiring_30d_count": exp30_count,
        "expiring_90d_count": exp90_count,
        "nearest_expiry": nearest,
    }
    return out, summary


def _parse_website_tech(raw: Any) -> List[Dict[str, str]]:
    """Humanize website_tech_ext English keys into clear Chinese metrics with context."""
    if not isinstance(raw, Mapping):
        return []
    today = dt.date.today()
    err_rate = _num(raw.get("avgErrorRate"))
    resp_ms = _num(raw.get("avgResponseTime"))
    out: List[Dict[str, str]] = []

    build_d = _parse_any_date(raw.get("domainBuildDate"))
    if raw.get("domainBuildDate") not in (None, "", "-"):
        age_txt = f"（已注册约 {max(0, (today - build_d).days // 365)} 年）" if build_d else ""
        out.append({"label": "官网域名注册日期", "value": f"{_fmt_iso_date(raw.get('domainBuildDate'))}{age_txt}", "hint": "WHOIS / 域名注册起始时间"})

    exp_d = _parse_any_date(raw.get("domainExpireDate"))
    if raw.get("domainExpireDate") not in (None, "", "-"):
        rem_txt = ""
        if exp_d:
            rem_days = (exp_d - today).days
            rem_txt = f"（已过期 {abs(rem_days)} 天）" if rem_days < 0 else f"（距到期约 {rem_days / 365.25:.1f} 年）"
        out.append({"label": "官网域名到期日期", "value": f"{_fmt_iso_date(raw.get('domainExpireDate'))}{rem_txt}", "hint": "域名续费与品牌资产稳定性"})

    techs = raw.get("websiteTechs")
    if isinstance(techs, list) and techs:
        t_clean = [str(x).strip() for x in techs if str(x).strip()]
        if t_clean:
            out.append({"label": "识别建站/前端技术栈", "value": "、".join(t_clean), "hint": "公开页面指纹识别结果"})

    if raw.get("W3CDeviate") not in (None, "", "-"):
        out.append({"label": "W3C 标准偏差指数", "value": _text(raw.get("W3CDeviate")), "hint": "网页前端 HTML/CSS 规范偏差度（越低越规范）"})

    if err_rate is not None:
        if err_rate >= 99.0 and (resp_ms is None or resp_ms == 0.0):
            out.append({"label": "公网主动探测拦截率", "value": f"{err_rate:.1f}%", "hint": "主动探测未获 200 响应（通常因官网启用 WAF/防爬策略，需人工访问复核）"})
        else:
            out.append({"label": "公网监测错误率", "value": f"{err_rate:.1f}%", "hint": "公网可用性拨测异常比例"})

    if resp_ms is not None:
        if resp_ms == 0.0 and err_rate is not None and err_rate >= 99.0:
            out.append({"label": "首页平均响应耗时", "value": "未测得（探测被拦截）", "hint": "因拨测请求被拦截/超时，未形成有效耗时样本"})
        else:
            out.append({"label": "首页平均响应耗时", "value": f"{resp_ms:.1f} ms", "hint": "公开拨测平均响应时长"})

    handled = {"domainBuildDate", "domainExpireDate", "websiteTechs", "W3CDeviate", "avgErrorRate", "avgResponseTime", "code", "msg", "message"}
    for k, v in raw.items():
        if str(k) not in handled and v not in (None, "", "-"):
            out.append({"label": str(k), "value": _text(v), "hint": "公开技术栈扩展字段"})
    return out


def build_spend_model(spend_raw: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[str], List[str]]:
    """Keep vendor labels exact and compute layer totals before presentation rounding."""
    spend_rows: List[Dict[str, Any]] = []
    layer_totals: Dict[str, Decimal] = {}
    layer_vendors: Dict[str, List[str]] = {}
    named_vendors: List[str] = []
    aggregate_buckets: List[str] = []

    for s in spend_raw:
        raw_val = s.get("支出占比", s.get("支出占比数值"))
        pct_dec = source_ratio_percent(raw_val, already_percent=True)
        raw_str = format_source_ratio(raw_val, already_percent=True)
        v_disp = _text(s.get("云厂商"))
        clean_v = _clean_vendor_name(v_disp)
        raw_tag = _extract_raw_tag(s)
        is_agg = ("上游未具名归类" in v_disp) or (clean_v.casefold() in _AGGREGATE_BUCKETS)
        layer = _classify_vendor_layer(clean_v, is_agg)
        spend_rows.append({
            "vendor": v_disp,
            "clean_vendor": clean_v,
            "raw_tag": raw_tag,
            "layer": layer,
            "is_aggregate": is_agg,
            "ratio_display": raw_str,
            "ratio_raw": raw_str,
            "ratio_num": float(pct_dec) if pct_dec is not None else None,
        })
        if pct_dec is not None:
            layer_totals[layer] = layer_totals.get(layer, Decimal("0")) + pct_dec
            layer_vendors.setdefault(layer, [])
            if clean_v not in layer_vendors[layer]:
                layer_vendors[layer].append(clean_v)
        if is_agg:
            if clean_v not in aggregate_buckets:
                aggregate_buckets.append(clean_v)
        else:
            if clean_v not in named_vendors:
                named_vendors.append(clean_v)

    spend_rows.sort(key=lambda r: (r["ratio_num"] is not None, r["ratio_num"]), reverse=True)

    # Derived architectural layer summary (explicitly labeled 约/推算, computed from raw Decimal values!)
    layer_order = ("运营商/IDC", "公有云厂商", "CDN与边缘安全", "其他服务商", "未具名归类")
    architecture_layers: List[Dict[str, Any]] = []
    for lname in layer_order:
        vlist = layer_vendors.get(lname) or []
        if not vlist:
            continue
        dec_sum = layer_totals.get(lname, Decimal("0"))
        dec_q = dec_sum.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        architecture_layers.append({
            "layer": lname,
            "vendor_count": len(vlist),
            "vendors": vlist,
            "vendors_display": "、".join(vlist),
            "share_num": float(dec_sum),
            "share_display": f"约 {dec_q:.2f}%（推算）",
        })

    return spend_rows, architecture_layers, named_vendors, aggregate_buckets


def build_cloud_asset_model(payload: Mapping[str, Any], *, dry_run: bool = False) -> Dict[str, Any]:
    """Build normalized Cloud Assets, Spend Ratio (raw precision), Domain/SSL & Tech Stack model."""
    subject = dict(payload.get("subject") or {})
    core = dict(payload.get("core_analysis") or {})
    ds = dict(payload.get("data_source") or {})
    enabled = ds.get("enabled_modules")
    ext_on = bool(enabled.get("extended_enabled", True)) if isinstance(enabled, Mapping) else True

    subject_name = _text(subject.get("enterprise") or subject.get("match_raw"), "目标企业")
    overview = dict(core.get("cloud_assets_overview") or {}) if isinstance(core.get("cloud_assets_overview"), Mapping) else {}
    spend_raw = [dict(r) for r in (core.get("spend_dist") or []) if isinstance(r, Mapping)]
    vendor_raw = [dict(r) for r in (core.get("vendor_dist") or []) if isinstance(r, Mapping)]
    year_trend = [dict(r) for r in (core.get("domain_year_trend") or []) if isinstance(r, Mapping)]
    cap_dist = [dict(r) for r in (core.get("capability_dist") or []) if isinstance(r, Mapping)]
    domains = [dict(r) for r in (core.get("domain_records") or []) if isinstance(r, Mapping)]

    # Extended probing fields
    ip_rows = _parse_ip_rows(core.get("ip_list_ext"))
    ip_unique_rows, ip_isp_dist, ip_region_dist, live_ip_summary = _aggregate_unique_ips(ip_rows, live_ip_ext=core.get("live_ip_ext"))
    # Authoritative live override for overseas server flag when real-time DNS/CNAME confirms overseas nodes
    ov_clues_live = list(live_ip_summary.get("overseas_clues") or []) if live_ip_summary.get("probed") else []
    if ov_clues_live:
        ov_regs = list(dict.fromkeys(str(x.get("region") or "").strip() for x in ov_clues_live if x.get("region")))
        overview["海外服务器"] = f"是（{'、'.join(ov_regs[:2])}）" if ov_regs else "是"
        cap_dist = [
            {"能力状态": "已启用（海外服务器）", "数量": "1"},
            {"能力状态": "未启用（海外服务器）", "数量": "0"},
        ]
    app_rows, app_total_upstream = _parse_app_rows(core.get("app_list_ext"))
    ssl_rows, ssl_summary = _parse_ssl_rows(core.get("ssl_chain_ext"))
    tech_kv = _parse_website_tech(core.get("website_tech_ext"))

    metrics = [dict(m) for m in (payload.get("metrics") or []) if isinstance(m, Mapping)]
    insights = [dict(i) for i in (payload.get("insights") or []) if isinstance(i, Mapping)]

    spend_rows, architecture_layers, named_vendors, aggregate_buckets = build_spend_model(spend_raw)

    vendor_rows: List[Dict[str, Any]] = [
        {
            "vendor": _text(v.get("云厂商")),
            "clean_vendor": _clean_vendor_name(v.get("云厂商")),
            "raw_tag": _extract_raw_tag(v),
            "layer": _classify_vendor_layer(_clean_vendor_name(v.get("云厂商")), False),
            "services": int(_num(v.get("覆盖服务数")) or 0),
            "display": _text(v.get("覆盖服务数")),
        }
        for v in vendor_raw
    ]
    if not named_vendors and vendor_rows:
        named_vendors = [v["clean_vendor"] for v in vendor_rows if v["clean_vendor"] != "-"]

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
    domain_total_upstream = subject.get("domain_total")
    try:
        domain_total_int = int(domain_total_upstream) if domain_total_upstream is not None else len(domain_rows)
    except (TypeError, ValueError):
        domain_total_int = len(domain_rows)

    cdn_vendors = [x.strip() for x in re.split(r"[、,，]", _text(overview.get("CDN 服务商"), "")) if x.strip() and x.strip() != "-"]

    # Clean disclosures (no internal engineering terms like pagination)
    disclosures: List[str] = [SPEND_NOTE]
    if domain_total_int > len(domain_rows) and len(domain_rows) > 0:
        disclosures.append(f"备案域名公开登记总量 {domain_total_int} 条，本次采集首屏核心样本 {len(domain_rows)} 条。")
    if app_total_upstream and app_total_upstream > len(app_rows) and len(app_rows) > 0:
        disclosures.append(f"移动应用公开登记总量 {app_total_upstream} 款，本次展示按下载量排序前 {len(app_rows)} 款。")
    if dry_run or ds.get("dry_run"):
        disclosures.append("当前为离线样例演练数据，公网 IP、SSL 证书链、移动 APP 及官网技术指标需在实采模式下获取。")

    # Build 5 crisp, balanced KPI cards (never dump an 11-vendor string wall into a KPI card!)
    top3_rows = [s for s in spend_rows if not s["is_aggregate"] and s["ratio_num"] is not None][:3]
    top3_pct = sum(float(s["ratio_num"]) for s in top3_rows)
    vendor_hint_bits = []
    if top3_rows:
        vendor_hint_bits.append(f"前{len(top3_rows)}：{'、'.join(s['clean_vendor'] for s in top3_rows)}（合计约 {top3_pct:.2f}%）")
    if aggregate_buckets:
        vendor_hint_bits.append(f"另含 {len(aggregate_buckets)} 项未具名归类")
    vendor_hint = "；".join(vendor_hint_bits) or "具名云与运营商服务商去重计数"

    tier_val = _text(overview.get("上云资产等级"))
    interval_val = _text(overview.get("云用量范围"))
    eff_dom = _text(overview.get("有效域名数量"))
    sub_dom = _text(overview.get("子域名数量"))
    cdn_num = _text(overview.get("CDN 节点规模"))
    overseas_flag = _text(overview.get("海外服务器"))

    if ext_on:
        # SSL KPI status
        if ssl_summary["leaf_total"] > 0:
            expd_n = int(ssl_summary.get("expired_count") or 0)
            exp30_n = int(ssl_summary.get("expiring_30d_count") or 0)
            if expd_n > 0 and exp30_n > 0:
                ssl_val = f"{ssl_summary['sites_checked']} 站点（{expd_n} 已过期 / {exp30_n} 临期）"
            elif expd_n > 0:
                ssl_val = f"{ssl_summary['sites_checked']} 站点（{expd_n} 已过期）"
            elif exp30_n > 0:
                ssl_val = f"{ssl_summary['sites_checked']} 站点（{exp30_n} 临期）"
            else:
                ssl_val = f"{ssl_summary['sites_checked']} 站点（均在期）"
            near = ssl_summary.get("nearest_expiry")
            if near and near.get("days_left") is not None:
                dl = int(near["days_left"])
                if dl < 0:
                    ssl_hint = f"异常证书：{near['common_name']}（{near['valid_to']}，已过期 {abs(dl)} 天）"
                else:
                    ssl_hint = f"最近到期：{near['common_name']}（{near['valid_to']}，余 {dl} 天）"
            else:
                ssl_hint = f"共检出 {len(ssl_rows)} 条证书链记录"
        else:
            ssl_val = "未返回"
            ssl_hint = "核心域名本次未检出公开 HTTPS 证书链"
        ssl_data = core.get("ssl_chain_ext")
        if isinstance(ssl_data, Mapping) and ssl_data.get("billing_status") == "unconfirmed":
            if ssl_summary["leaf_total"]:
                ssl_hint += "。其余站点证书待确认"
            else:
                ssl_val, ssl_hint = "待确认", "本次证书核验尚未完成"

        top_isp_hint = "、".join(f"{x['name']}({x['count']})" for x in ip_isp_dist[:3])
        if ip_unique_rows:
            ip_hint = f"覆盖 {len(ip_region_dist)} 城 / {len(ip_isp_dist)} 类云商 · 主力：{top_isp_hint}"
        else:
            ip_hint = "当前未返回公网 IP 解析记录"
        app_tot_disp = str(app_total_upstream) if app_total_upstream is not None else str(len(app_rows))
        dom_hint = f"全量域名 {len(domain_rows)} 条" if len(domain_rows) >= domain_total_int else f"采样域名 {len(domain_rows)} 条"
        app_hint = f"全量 APP {len(app_rows)} 款" if (app_total_upstream is not None and len(app_rows) >= app_total_upstream) else f"采样 APP {len(app_rows)} 款"
        kpis = [
            {"label": "上云资产等级", "value": tier_val, "hint": f"规模区间：{interval_val} · 有效域名 {eff_dom} / 子域名 {sub_dom}"},
            {"label": "具名云/IDC服务商", "value": f"{len(named_vendors)} 家", "hint": vendor_hint},
            {"label": "唯一公网 IP", "value": f"{len(ip_unique_rows)} 个", "hint": ip_hint},
            {"label": "备案域名 / 移动 APP", "value": f"{domain_total_int} / {app_tot_disp}", "hint": f"{dom_hint} · {app_hint} · CDN 节点 {cdn_num}"},
            {"label": "SSL 证书链核验", "value": ssl_val, "hint": ssl_hint},
        ]
    else:
        kpis = [
            {"label": "上云资产等级", "value": tier_val, "hint": f"云用量规模区间：{interval_val}"},
            {"label": "具名云/IDC服务商", "value": f"{len(named_vendors)} 家", "hint": vendor_hint},
            {"label": "有效域名 / 子域名", "value": f"{eff_dom} / {sub_dom}", "hint": "公网可观测有效域名与子域名总量"},
            {"label": "备案域名总量", "value": f"{domain_total_int} 条", "hint": f"本次采样核验 {len(domain_rows)} 条"},
            {"label": "CDN 与海外节点", "value": f"CDN {cdn_num} / 海外:{overseas_flag}", "hint": (f"CDN 服务商：{'、'.join(cdn_vendors[:4])}" if cdn_vendors else "公开 CDN 与海外服务器标识")},
        ]

    # Clean overview_kv (unified canonical vendor names, consistent with spend table & live findings)
    if named_vendors and "云服务厂商" in overview:
        overview["云服务厂商"] = "、".join(named_vendors)
    if aggregate_buckets and "上游未具名归类" in overview:
        overview["上游未具名归类"] = "、".join(aggregate_buckets)
    overview_kv = [
        {"label": str(k), "value": _text(v)}
        for k, v in overview.items()
        if str(k) not in ("云支出占比",)
    ]

    return {
        "subject_name": subject_name,
        "generated_at": _text(ds.get("generated_at")),
        "dry_run": bool(dry_run or ds.get("dry_run")),
        "kpis": kpis,
        "overview_kv": overview_kv,
        "named_vendor_count": len(named_vendors),
        "aggregate_buckets": aggregate_buckets,
        "architecture_layers": architecture_layers,
        "cdn_vendors": cdn_vendors,
        "spend_rows": spend_rows,
        "vendor_rows": vendor_rows,
        "trend_rows": trend_rows,
        "capability_rows": [{"state": _text(c.get("能力状态")), "count": int(_num(c.get("数量")) or 0)} for c in cap_dist],
        "domain_total_upstream": domain_total_int,
        "domain_rows": domain_rows,
        "ip_rows": ip_rows,
        "ip_unique_rows": ip_unique_rows,
        "ip_isp_dist": ip_isp_dist,
        "ip_region_dist": ip_region_dist,
        "live_ip_summary": live_ip_summary,
        "app_total_upstream": app_total_upstream,
        "app_rows": app_rows,
        "ssl_rows": ssl_rows,
        "ssl_summary": ssl_summary,
        "tech_kv": tech_kv,
        "metrics": metrics,
        "insights": insights,
        "disclosures": disclosures,
    }

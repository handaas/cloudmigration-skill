#!/usr/bin/env python3
"""Real-time DNS (DoH) IP mining, CNAME cloud fingerprinting, and BGP/ASN IP correction.

Zero external pip dependencies (Python stdlib only). Uses public DNS-over-HTTPS
(DNSPod / AliDNS) to bypass local Fake-IP TUN proxies (198.18.0.0/15) and
batch BGP/ASN/GeoIP lookup (ip-api.com/batch with ipwho.is fallback) to enrich
and correct static enterprise IP records with live operational details.
"""
from __future__ import annotations

import concurrent.futures
import datetime as dt
import ipaddress
import json
import re
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_IPV4_RE = re.compile(r"^(?:\d{1,3}\.){3}\d{1,3}$")
_ASN_NUM_RE = re.compile(r"\bAS(\d+)\b", re.I)

# Known ASN -> (normalized_provider, layer)
_ASN_PROVIDERS: Dict[str, Tuple[str, str]] = {
    "AS37963": ("阿里云", "公有云厂商"),
    "AS45102": ("阿里云", "公有云厂商"),
    "AS134963": ("阿里云", "公有云厂商"),
    "AS45090": ("腾讯云", "公有云厂商"),
    "AS132203": ("腾讯云", "公有云厂商"),
    "AS132591": ("腾讯云", "公有云厂商"),
    "AS133478": ("腾讯云", "公有云厂商"),
    "AS136907": ("华为云", "公有云厂商"),
    "AS55990": ("华为云", "公有云厂商"),
    "AS131444": ("华为云", "公有云厂商"),
    "AS55967": ("百度云", "公有云厂商"),
    "AS38365": ("百度云", "公有云厂商"),
    "AS138949": ("火山引擎", "公有云厂商"),
    "AS137753": ("火山引擎", "公有云厂商"),
    "AS135377": ("UCloud", "公有云厂商"),
    "AS137718": ("京东云", "公有云厂商"),
    "AS45062": ("京东云", "公有云厂商"),
    "AS136958": ("金山云", "公有云厂商"),
    "AS16509": ("AWS", "公有云厂商"),
    "AS14618": ("AWS", "公有云厂商"),
    "AS8075": ("Azure", "公有云厂商"),
    "AS15169": ("Google Cloud", "公有云厂商"),
    "AS396982": ("Google Cloud", "公有云厂商"),
    "AS13335": ("Cloudflare", "CDN与边缘安全"),
    "AS20940": ("Akamai", "CDN与边缘安全"),
    "AS16625": ("Akamai", "CDN与边缘安全"),
    "AS24151": ("网宿", "CDN与边缘安全"),
    "AS45074": ("网宿", "CDN与边缘安全"),
    "AS23724": ("中国电信IDC", "运营商/IDC"),
    "AS137697": ("中国电信IDC", "运营商/IDC"),
    "AS4134": ("中国电信", "运营商/IDC"),
    "AS4812": ("中国电信", "运营商/IDC"),
    "AS4809": ("中国电信", "运营商/IDC"),
    "AS23650": ("中国电信", "运营商/IDC"),
    "AS140292": ("中国电信", "运营商/IDC"),
    "AS136200": ("中国电信", "运营商/IDC"),
    "AS4837": ("中国联通", "运营商/IDC"),
    "AS9929": ("中国联通", "运营商/IDC"),
    "AS17621": ("中国联通", "运营商/IDC"),
    "AS140726": ("中国联通", "运营商/IDC"),
    "AS17816": ("中国联通", "运营商/IDC"),
    "AS9808": ("中国移动", "运营商/IDC"),
    "AS56040": ("中国移动", "运营商/IDC"),
    "AS56046": ("中国移动", "运营商/IDC"),
    "AS56048": ("中国移动", "运营商/IDC"),
    "AS24400": ("中国移动", "运营商/IDC"),
    "AS4760": ("电讯盈科", "运营商/IDC"),
    "AS3491": ("电讯盈科", "运营商/IDC"),
}

_CNAME_PATTERNS: Tuple[Tuple[str, str, str], ...] = (
    ("aliyuncsslbintl.com", "阿里云国际 ALB", "公有云厂商"),
    ("kunluncan.com", "阿里云 CDN", "CDN与边缘安全"),
    ("kunlunar.com", "阿里云 CDN", "CDN与边缘安全"),
    ("alikunlun.com", "阿里云 CDN", "CDN与边缘安全"),
    ("cdngslb.com", "阿里云 CDN", "CDN与边缘安全"),
    ("gtm-a4b8.com", "阿里云 GTM", "公有云厂商"),
    ("aliyuncs.com", "阿里云", "公有云厂商"),
    ("alidns.com", "阿里云 DNS/GTM", "公有云厂商"),
    ("cdn.dnsv1.com", "腾讯云 CDN", "CDN与边缘安全"),
    ("tdnsv5.com", "腾讯云 CDN", "CDN与边缘安全"),
    ("myqcloud.com", "腾讯云", "公有云厂商"),
    ("tencent-cloud.net", "腾讯云", "公有云厂商"),
    ("cdnhwc", "华为云 CDN", "CDN与边缘安全"),
    ("myhuaweicloud.com", "华为云", "公有云厂商"),
    ("wscdns.com", "网宿 CDN", "CDN与边缘安全"),
    ("wsglb0.com", "网宿 CDN", "CDN与边缘安全"),
    ("wscloudcdn.com", "网宿 CDN", "CDN与边缘安全"),
    ("wswebpic.com", "网宿 CDN", "CDN与边缘安全"),
    ("ourdvs.com", "网宿 CDN", "CDN与边缘安全"),
    ("lxdns.com", "网宿 CDN", "CDN与边缘安全"),
    ("bdydns.com", "百度云 CDN", "CDN与边缘安全"),
    ("baidubce.com", "百度云", "公有云厂商"),
    ("akamaiedge.net", "Akamai CDN", "CDN与边缘安全"),
    ("edgesuite.net", "Akamai CDN", "CDN与边缘安全"),
    ("edgekey.net", "Akamai CDN", "CDN与边缘安全"),
    ("cloudflare.net", "Cloudflare", "CDN与边缘安全"),
    ("cloudfront.net", "AWS CloudFront", "CDN与边缘安全"),
    ("amazonaws.com", "AWS", "公有云厂商"),
    ("azureedge.net", "Azure CDN", "CDN与边缘安全"),
    ("trafficmanager.net", "Azure", "公有云厂商"),
    ("volcdns.com", "火山引擎 CDN", "CDN与边缘安全"),
)

_OVERSEAS_CNAME_REGIONS: Tuple[Tuple[str, str], ...] = (
    ("ap-southeast-1", "新加坡 (ap-southeast-1)"),
    ("ap-southeast-2", "悉尼 (ap-southeast-2)"),
    ("ap-southeast-3", "吉隆坡 (ap-southeast-3)"),
    ("ap-northeast-1", "东京 (ap-northeast-1)"),
    ("us-west-1", "美国西部 (us-west-1)"),
    ("us-east-1", "美国东部 (us-east-1)"),
    ("eu-central-1", "法兰克福 (eu-central-1)"),
    ("cn-hongkong", "中国香港 (cn-hongkong)"),
    ("aliyuncsslbintl.com", "海外/国际区域"),
)

_DOMESTIC_COUNTRIES = {"中国", "中國", "中华人民共和国", "中華人民共和國", "China", "CN", ""}
_DOMESTIC_CARRIER_HINTS = ("chinanet", "chinatelecom", "china telecom", "unicom", "china169", "cmnet", "china mobile", "guangzhou", "beijing", "shanghai", "hangzhou", "shenzhen", "hefei", "jiangsu", "anhui")


def _is_global_ipv4(ip: str) -> bool:
    s = str(ip or "").strip()
    if not _IPV4_RE.match(s):
        return False
    try:
        addr = ipaddress.IPv4Address(s)
        return bool(addr.is_global)
    except ValueError:
        return False


def _clean_host(raw: Any) -> str:
    s = str(raw or "").strip().lower()
    s = re.sub(r"^https?://", "", s).split("/", 1)[0].split(":", 1)[0].strip(".")
    if not s or "." not in s or _IPV4_RE.match(s):
        return ""
    if not re.match(r"^[a-z0-9.-]+$", s):
        return ""
    return s


def classify_cname(cnames: Sequence[str]) -> Dict[str, Any]:
    """Identify cloud/CDN/LB/overseas architecture clues from CNAME targets."""
    providers: List[str] = []
    layers: List[str] = []
    overseas_regions: List[str] = []
    arch_tags: List[str] = []

    for cn in cnames:
        low = str(cn or "").lower()
        for pat, prov, lyr in _CNAME_PATTERNS:
            if pat in low:
                if prov not in providers:
                    providers.append(prov)
                if lyr not in layers:
                    layers.append(lyr)
                break
        for rpat, rlbl in _OVERSEAS_CNAME_REGIONS:
            if rpat in low:
                if rlbl not in overseas_regions:
                    overseas_regions.append(rlbl)
                break
        if "gtm" in low and "GTM全局流量调度" not in arch_tags:
            arch_tags.append("GTM全局流量调度")
        if ("alb-" in low or ".alb." in low or "slb" in low or "elb" in low) and "云负载均衡" not in arch_tags:
            arch_tags.append("云负载均衡")
        if "ingress" in low and "K8s Ingress网关" not in arch_tags:
            arch_tags.append("K8s Ingress网关")
        if ("cdn" in low or "kunlun" in low or "akamai" in low or "cloudfront" in low) and "CDN边缘加速" not in arch_tags:
            arch_tags.append("CDN边缘加速")

    return {
        "providers": providers,
        "layers": layers,
        "overseas_regions": overseas_regions,
        "arch_tags": arch_tags,
    }


def classify_live_provider(asn_raw: str, org: str, isp: str, cnames: Sequence[str] = ()) -> Tuple[str, str, str]:
    """Return (provider_name, layer, asn_code) from live ASN/Org/ISP + CNAME signals."""
    asn_code = ""
    m = _ASN_NUM_RE.search(str(asn_raw or ""))
    if m:
        asn_code = f"AS{m.group(1)}"
    if asn_code and asn_code in _ASN_PROVIDERS:
        prov, lyr = _ASN_PROVIDERS[asn_code]
        return prov, lyr, asn_code

    blob = f"{asn_raw} {org} {isp}".lower()
    if any(k in blob for k in ("alibaba", "aliyun", "alicloud")):
        return "阿里云", "公有云厂商", asn_code
    if "tencent" in blob:
        return "腾讯云", "公有云厂商", asn_code
    if "huawei" in blob:
        return "华为云", "公有云厂商", asn_code
    if "baidu" in blob:
        return "百度云", "公有云厂商", asn_code
    if any(k in blob for k in ("bytedance", "volcengine")):
        return "火山引擎", "公有云厂商", asn_code
    if "ucloud" in blob:
        return "UCloud", "公有云厂商", asn_code
    if any(k in blob for k in ("jingdong", "jdcloud")):
        return "京东云", "公有云厂商", asn_code
    if "kingsoft" in blob:
        return "金山云", "公有云厂商", asn_code
    if any(k in blob for k in ("amazon", "aws")):
        return "AWS", "公有云厂商", asn_code
    if "microsoft" in blob or "azure" in blob:
        return "Azure", "公有云厂商", asn_code
    if "google" in blob:
        return "Google Cloud", "公有云厂商", asn_code
    if "cloudflare" in blob:
        return "Cloudflare", "CDN与边缘安全", asn_code
    if "akamai" in blob:
        return "Akamai", "CDN与边缘安全", asn_code
    if any(k in blob for k in ("wangsu", "chinanetcenter")):
        return "网宿", "CDN与边缘安全", asn_code
    if any(k in blob for k in ("idc, china telecom", "chinatelecom", "chinanet", "china telecom")):
        return ("中国电信IDC" if "idc" in blob else "中国电信"), "运营商/IDC", asn_code
    if any(k in blob for k in ("unicom", "china169", "cncgroup")):
        return "中国联通", "运营商/IDC", asn_code
    if any(k in blob for k in ("china mobile", "cmnet", "cmcc")):
        return "中国移动", "运营商/IDC", asn_code
    if any(k in blob for k in ("pccw", "beyond the network")):
        return "电讯盈科", "运营商/IDC", asn_code

    cn_info = classify_cname(cnames)
    if cn_info["providers"]:
        return cn_info["providers"][0], (cn_info["layers"][0] if cn_info["layers"] else "其他服务商"), asn_code
    fallback = str(isp or org or "").strip()
    return (fallback[:24] if fallback else "未识别"), "其他服务商", asn_code


def _doh_query(host: str, *, timeout: float = 4.0) -> Dict[str, Any]:
    """Query public DoH (DNSPod primary, AliDNS fallback) for A & CNAME records."""
    endpoints = (
        f"https://doh.pub/resolve?name={urllib.parse.quote(host)}&type=A",
        f"https://dns.alidns.com/resolve?name={urllib.parse.quote(host)}&type=A",
    )
    for url in endpoints:
        try:
            req = urllib.request.Request(
                url,
                headers={"Accept": "application/dns-json", "User-Agent": "cloudmigration-skill/2.0"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            if not isinstance(data, dict):
                continue
            answers = data.get("Answer") or []
            cnames: List[str] = []
            ips: List[str] = []
            ttls: List[int] = []
            for a in answers:
                if not isinstance(a, dict):
                    continue
                atype = a.get("type")
                adata = str(a.get("data") or "").strip().rstrip(".")
                if atype == 5 and adata and adata not in cnames:
                    cnames.append(adata)
                elif atype == 1 and _is_global_ipv4(adata) and adata not in ips:
                    ips.append(adata)
                    if isinstance(a.get("TTL"), int):
                        ttls.append(a["TTL"])
            status = data.get("Status")
            if ips or cnames or status in (0, 3):
                return {"host": host, "ips": ips, "cnames": cnames, "ttl": min(ttls) if ttls else None, "ok": True}
        except Exception:
            continue
    return {"host": host, "ips": [], "cnames": [], "ttl": None, "ok": False}


def _enrich_ips_batch(ips: Sequence[str], *, timeout: float = 10.0) -> Dict[str, Dict[str, Any]]:
    """Batch enrich unique IPv4s via ip-api.com/batch (up to 90 IPs/call) with ipwho.is fallback."""
    out: Dict[str, Dict[str, Any]] = {}
    uniq = [ip for ip in dict.fromkeys(ips) if _is_global_ipv4(ip)]
    if not uniq:
        return out

    fields = "status,query,country,regionName,city,isp,org,as,asname,reverse,hosting,proxy"
    for i in range(0, len(uniq), 90):
        chunk = uniq[i:i + 90]
        try:
            req = urllib.request.Request(
                f"http://ip-api.com/batch?lang=zh-CN&fields={fields}",
                data=json.dumps([{"query": ip} for ip in chunk]).encode("utf-8"),
                headers={"Content-Type": "application/json", "User-Agent": "cloudmigration-skill/2.0"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                arr = json.loads(resp.read().decode("utf-8", errors="ignore"))
            if isinstance(arr, list):
                for item in arr:
                    if isinstance(item, dict) and item.get("status") == "success" and item.get("query"):
                        out[str(item["query"]).strip()] = item
        except Exception:
            continue

    # Lightweight fallback for up to 10 missed IPs via ipwho.is
    missed = [ip for ip in uniq if ip not in out][:10]
    if missed:
        def _ipwhois_one(ip: str) -> Tuple[str, Optional[Dict[str, Any]]]:
            try:
                req = urllib.request.Request(f"https://ipwho.is/{ip}", headers={"User-Agent": "cloudmigration-skill/2.0"})
                with urllib.request.urlopen(req, timeout=4.0) as resp:
                    j = json.loads(resp.read().decode("utf-8", errors="ignore"))
                if isinstance(j, dict) and j.get("success"):
                    conn = j.get("connection") if isinstance(j.get("connection"), dict) else {}
                    asn_n = conn.get("asn")
                    return ip, {
                        "status": "success",
                        "query": ip,
                        "country": j.get("country") or "",
                        "regionName": j.get("region") or "",
                        "city": j.get("city") or "",
                        "isp": conn.get("isp") or "",
                        "org": conn.get("org") or "",
                        "as": f"AS{asn_n} {conn.get('org') or ''}".strip() if asn_n else "",
                        "asname": conn.get("domain") or "",
                        "reverse": "",
                        "hosting": False,
                        "proxy": False,
                    }
            except Exception:
                pass
            return ip, None

        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
            for ip, rec in ex.map(_ipwhois_one, missed):
                if rec:
                    out[ip] = rec

    return out


def _norm_province_stem(text: str) -> str:
    s = str(text or "").replace("中国", "").replace("省", "").replace("市", "").replace("维吾尔自治区", "").replace("壮族自治区", "").replace("回族自治区", "").replace("自治区", "").strip()
    return s[:2] if len(s) >= 2 else s


def _same_provider_family(static_isp: str, live_provider: str) -> bool:
    st = str(static_isp or "").strip()
    lv = str(live_provider or "").strip()
    if not st or st == "-":
        return False
    if st == lv:
        return True
    # Multi-carrier fuzzy static labels like "电信&联通" or "电信&联通&移动" should be flagged as refined/corrected
    if "&" in st or "/" in st:
        return False
    if st == "电信" and lv in ("中国电信", "中国电信IDC"):
        return True
    if st == "联通" and lv == "中国联通":
        return True
    if st == "移动" and lv == "中国移动":
        return True
    return st in lv or lv in st


def _format_live_location(country: str, region: str, city: str) -> str:
    c = str(country or "").strip()
    r = str(region or "").strip()
    ct = str(city or "").strip()
    if c in _DOMESTIC_COUNTRIES and c:
        parts: List[str] = []
        for p in (r, ct):
            if not p:
                continue
            if parts and (p == parts[-1] or parts[-1].startswith(p) or p.startswith(parts[-1])):
                if len(p) > len(parts[-1]):
                    parts[-1] = p
                continue
            parts.append(p)
        return "中国" + "".join(parts) if parts else "中国"
    parts = [p for p in (c, r, ct) if p]
    return " ".join(parts) or "-"


def mine_and_correct_ips(
    *,
    domain_records: Sequence[Mapping[str, Any]],
    ip_list_ext: Any,
    effective_subdomains: Sequence[str] = (),
    homepage_hint: str = "",
    max_dns_hosts: int = 260,
) -> Dict[str, Any]:
    """Run real-time DoH DNS mining + live BGP/ASN IP enrichment & static-IP correction."""
    started_at = dt.datetime.now().astimezone().isoformat(timespec="seconds")

    # 1. Collect static unique IPs and static metadata
    static_ip_map: Dict[str, Dict[str, Any]] = {}
    static_domains: List[str] = []
    if isinstance(ip_list_ext, Mapping) and isinstance(ip_list_ext.get("icpList"), list):
        for icp in ip_list_ext["icpList"]:
            if not isinstance(icp, Mapping):
                continue
            dom = _clean_host(icp.get("domain"))
            if dom and dom not in static_domains:
                static_domains.append(dom)
            for dip in (icp.get("domainIps") or []):
                if not isinstance(dip, Mapping):
                    continue
                ip = str(dip.get("ip") or "").strip()
                if not _is_global_ipv4(ip):
                    continue
                entry = static_ip_map.setdefault(ip, {"location": "", "isp": "", "domains": []})
                if not entry["location"] and dip.get("ipAddress"):
                    entry["location"] = str(dip.get("ipAddress")).strip()
                if not entry["isp"] and dip.get("ipOperator"):
                    entry["isp"] = str(dip.get("ipOperator")).strip()
                if dom and dom not in entry["domains"]:
                    entry["domains"].append(dom)
    elif isinstance(ip_list_ext, Mapping):
        for k in ("resultList", "ipList", "list", "items", "data"):
            if isinstance(ip_list_ext.get(k), list):
                for item in ip_list_ext[k]:
                    if isinstance(item, Mapping):
                        ip = str(item.get("ip") or item.get("ipAddress") or "").strip()
                        if _is_global_ipv4(ip):
                            entry = static_ip_map.setdefault(ip, {"location": "", "isp": "", "domains": []})
                            if not entry["location"]:
                                entry["location"] = str(item.get("address") or item.get("region") or "").strip()
                            if not entry["isp"]:
                                entry["isp"] = str(item.get("isp") or item.get("operator") or "").strip()
                break

    # 2. Build prioritized live DNS host targets (homepage -> ICP domains -> static IP domains -> active subdomains)
    hosts: List[str] = []

    def _push_host(raw_h: Any, *, add_www: bool = True) -> None:
        h = _clean_host(raw_h)
        if not h:
            return
        if h not in hosts and len(hosts) < max_dns_hosts:
            hosts.append(h)
        if add_www and not h.startswith("www.") and h.count(".") <= 2:
            w = f"www.{h}"
            if w not in hosts and len(hosts) < max_dns_hosts:
                hosts.append(w)

    if homepage_hint:
        _push_host(homepage_hint, add_www=True)
    for r in domain_records:
        if isinstance(r, Mapping) and str(r.get("是否官网") or "") == "是":
            _push_host(r.get("网址"), add_www=True)
    for r in domain_records:
        if isinstance(r, Mapping):
            _push_host(r.get("网址"), add_www=True)
    for d in static_domains:
        _push_host(d, add_www=False)
    for sub in effective_subdomains[:60]:
        _push_host(sub, add_www=False)

    # 3. Concurrent DoH A + CNAME resolution
    dns_results: List[Dict[str, Any]] = []
    live_ip_hosts: Dict[str, List[str]] = {}
    live_ip_cnames: Dict[str, List[str]] = {}
    cname_records: List[Dict[str, Any]] = []
    overseas_clues: List[Dict[str, str]] = []
    doh_ok_count = 0

    if hosts:
        with concurrent.futures.ThreadPoolExecutor(max_workers=24) as ex:
            dns_results = list(ex.map(_doh_query, hosts))
        for res in dns_results:
            if res.get("ok"):
                doh_ok_count += 1
            host = res["host"]
            ips = res.get("ips") or []
            cnames = res.get("cnames") or []
            cn_sig = classify_cname(cnames)
            if cnames:
                cname_records.append({
                    "host": host,
                    "cnames": cnames,
                    "cname_display": " → ".join(cnames),
                    "ips": ips,
                    "providers": cn_sig["providers"],
                    "arch_tags": cn_sig["arch_tags"],
                    "overseas_regions": cn_sig["overseas_regions"],
                })
                for ov in cn_sig["overseas_regions"]:
                    overseas_clues.append({"host": host, "cname": cnames[0], "region": ov})
            for ip in ips:
                live_ip_hosts.setdefault(ip, [])
                if host not in live_ip_hosts[ip]:
                    live_ip_hosts[ip].append(host)
                if cnames:
                    live_ip_cnames.setdefault(ip, [])
                    for cn in cnames:
                        if cn not in live_ip_cnames[ip]:
                            live_ip_cnames[ip].append(cn)

    # 4. Batch BGP/ASN/GeoIP enrichment for ALL static + newly discovered live IPs
    all_unique_ips = list(dict.fromkeys([*static_ip_map.keys(), *live_ip_hosts.keys()]))
    live_meta_map = _enrich_ips_batch(all_unique_ips)

    # 5. Reconcile & build enriched/corrected per-IP detail records
    enriched_ips: Dict[str, Dict[str, Any]] = {}
    corrections: List[Dict[str, Any]] = []
    newly_mined_count = 0
    confirmed_active_count = 0
    static_only_count = 0
    provider_corrected_count = 0
    geo_corrected_count = 0
    overseas_ip_count = 0

    for ip in all_unique_ips:
        in_static = ip in static_ip_map
        in_live = ip in live_ip_hosts
        st = static_ip_map.get(ip) or {"location": "", "isp": "", "domains": []}
        lm = live_meta_map.get(ip) or {}
        cnames = live_ip_cnames.get(ip) or []
        cn_sig = classify_cname(cnames)

        if in_static and in_live:
            source_status = "实时解析一致"
            confirmed_active_count += 1
        elif in_live and not in_static:
            source_status = "实时挖掘新增"
            newly_mined_count += 1
        else:
            source_status = "静态留存（已核验ASN）"
            static_only_count += 1

        asn_full = str(lm.get("as") or "").strip()
        org = str(lm.get("org") or "").strip()
        isp = str(lm.get("isp") or "").strip()
        country = str(lm.get("country") or "").strip()
        region = str(lm.get("regionName") or "").strip()
        city = str(lm.get("city") or "").strip()
        reverse_ptr = str(lm.get("reverse") or "").strip()
        hosting = bool(lm.get("hosting"))

        live_prov, live_layer, asn_code = classify_live_provider(asn_full, org, isp, cnames)
        live_loc = _format_live_location(country, region, city) if lm else ""

        asn_org_blob = f"{asn_full} {org} {isp}".lower()
        is_domestic_carrier = any(h in asn_org_blob for h in _DOMESTIC_CARRIER_HINTS)
        is_overseas_ip = bool(country and country not in _DOMESTIC_COUNTRIES and not is_domestic_carrier)
        if is_overseas_ip:
            overseas_ip_count += 1
            overseas_clues.append({"host": (live_ip_hosts.get(ip) or st["domains"] or [ip])[0], "cname": ip, "region": f"{country} {region}".strip()})

        # Provider correction check
        static_isp = st["isp"] or "-"
        static_loc = st["location"] or "-"
        corr_notes: List[str] = []

        final_provider = live_prov if (lm or cn_sig["providers"]) else static_isp
        if in_static and lm and live_prov != "未识别" and not _same_provider_family(static_isp, live_prov):
            provider_corrected_count += 1
            corr_notes.append(f"云商/运营商修正：{static_isp} → {live_prov}({asn_code or 'BGP'})")

        # Smart geographic reconciliation
        final_loc = live_loc or static_loc
        if in_static and static_loc != "-" and live_loc:
            st_prov = _norm_province_stem(static_loc)
            lv_prov = _norm_province_stem(region or live_loc)
            if is_overseas_ip:
                final_loc = live_loc
                geo_corrected_count += 1
                corr_notes.append(f"地域修正：{static_loc} → {live_loc}")
            elif st_prov and lv_prov and st_prov == lv_prov:
                final_loc = static_loc
            elif not is_domestic_carrier and not _same_provider_family(static_isp, live_prov):
                final_loc = live_loc
                geo_corrected_count += 1
                corr_notes.append(f"地域修正：{static_loc} → {live_loc}")
            else:
                final_loc = static_loc

        # Hosting / deployment attribute label
        if cn_sig["providers"] and any("CDN" in p for p in cn_sig["providers"]):
            deploy_attr = f"CDN边缘节点（{cn_sig['providers'][0]}）"
        elif live_layer == "公有云厂商":
            deploy_attr = "公有云/云主机"
        elif "IDC" in live_prov or "idc" in asn_org_blob or hosting:
            deploy_attr = "运营商IDC/托管机房"
        elif live_layer == "运营商/IDC":
            deploy_attr = "运营商骨干/专网"
        else:
            deploy_attr = "公网节点"

        merged_domains = list(dict.fromkeys([*(live_ip_hosts.get(ip) or []), *(st["domains"] or [])]))
        rec = {
            "ip": ip,
            "source_status": source_status,
            "static_isp": static_isp,
            "static_location": static_loc,
            "live_provider": final_provider,
            "live_layer": live_layer,
            "live_location": final_loc,
            "live_geo_raw": live_loc or "-",
            "asn": asn_code or "-",
            "as_desc": asn_full or "-",
            "org": org or isp or "-",
            "deploy_attr": deploy_attr,
            "hosting": hosting,
            "reverse_ptr": reverse_ptr or "-",
            "cnames": cnames,
            "cname_providers": cn_sig["providers"],
            "arch_tags": cn_sig["arch_tags"],
            "live_domains": live_ip_hosts.get(ip) or [],
            "static_domains": st["domains"] or [],
            "merged_domains": merged_domains,
            "corrected": bool(corr_notes),
            "correction_note": "；".join(corr_notes) if corr_notes else ("实时 DNS 挖掘新增 IP" if source_status == "实时挖掘新增" else ""),
        }
        enriched_ips[ip] = rec
        if corr_notes:
            corrections.append({
                "ip": ip,
                "static_isp": static_isp,
                "live_provider": final_provider,
                "asn": asn_code or "-",
                "org": org or isp or "-",
                "static_location": static_loc,
                "live_location": final_loc,
                "note": "；".join(corr_notes),
            })

    # Deduplicate overseas clues
    seen_ov: set[Tuple[str, str]] = set()
    uniq_overseas: List[Dict[str, str]] = []
    for ov in overseas_clues:
        k = (ov["host"], ov["region"])
        if k not in seen_ov:
            seen_ov.add(k)
            uniq_overseas.append(ov)

    probed_ok = doh_ok_count > 0 or len(live_meta_map) > 0
    return {
        "probed": probed_ok,
        "probed_at": started_at,
        "hosts_probed": len(hosts),
        "hosts_resolved": sum(1 for r in dns_results if r.get("ips") or r.get("cnames")),
        "static_unique_ips": len(static_ip_map),
        "live_resolved_ips": len(live_ip_hosts),
        "merged_unique_ips": len(all_unique_ips),
        "newly_mined_ips": newly_mined_count,
        "confirmed_active_ips": confirmed_active_count,
        "static_only_ips": static_only_count,
        "enriched_asn_ips": len(live_meta_map),
        "provider_corrected_count": provider_corrected_count,
        "geo_corrected_count": geo_corrected_count,
        "overseas_clues": uniq_overseas[:30],
        "cname_records": cname_records[:100],
        "corrections": corrections[:60],
        "enriched_ips": enriched_ips,
    }

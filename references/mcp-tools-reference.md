# MCP 工具参考 — cloudmigration-mcp-server

本 skill 连接专属 MCP 服务：`handaas-mcp-server/cloudmigration-mcp-server`（“上云大数据”），全部 9 个工具均在单服务闭环内完成。

> **重要**：企业维度工具入参为 `matchKeyword`（**企业全称** / 注册号 / 统一社会信用代码 / 企业 id）+ `keywordType`；当用户只给企业简称或关键词时，先调用 `cloudmigration_fuzzy_search` 补全企业全称。`cloudmigration_ssl_cert_chain` 入参为具体业务域名（如 `iflytek.com`、`xfyun.cn`）。

## 通用约定

- `keywordType` 枚举：`name`（企业名称）/ `nameId`（企业 id）/ `regNumber`（注册号）/ `socialCreditCode`（统一社会信用代码）。
- 分页：`pageIndex` 从 1 开始；`pageSize` 单页最多 50（备案域名默认拉取 50 条）。
- 0/1 布尔字段：`0` 表示“否”，`1` 表示“是”。

---

## 工具清单（9 个）

| 工具名 | 用途 | product_id |
| --- | --- | --- |
| `cloudmigration_fuzzy_search` | 关键词模糊查询企业全称与基础工商/官网信息 | `675cea1f0e009a9ea37edaa1` |
| `cloudmigration_cloud_assets` | 企业云上资产概况（云厂商、支出占比、云用量、CDN、有效/子域名） | `6704f43fa9a1ec205f429e05` |
| `cloudmigration_domain_info` | 企业备案域名明细（网址、备案号、审核时间、是否官网） | `66a0f258ce3408eb23b56706` |
| `cloudmigration_enterprise_ip_list` | 企业备案域名关联公网 IP 地址、归属地与云商/运营商列表 | `66bf124af134a4c21b4fc2b1` |
| `cloudmigration_ssl_cert_chain` | 目标核心域名的 SSL/TLS 证书链、签发机构与有效期核验 | `6a3e3a83a0fe581b9d344cfb` |
| `cloudmigration_website_tech_metrics` | 企业官网域名注册/到期日期、前端技术栈与公网拨测指标 | `66c33eff3c0917a9a02febd4` |
| `cloudmigration_enterprise_app_list` | 企业移动应用 APP 明细（平台、分类、下载量、评分、上架商店、更新时间） | `66c702b725f04ab44cd24c53` |
| `cloudmigration_bidding_info` | 企业参与的招投标公告（区分甲方自采招标与对外中标交付） | `66bf124bf134a4c21b4fc2fa` |
| `cloudmigration_planned_projects` | 企业拟在建项目立项备案信息与待采设备线索 | `66f3d8c064bd2be52d68a134` |

## 推荐调用顺序

1. （若仅有简称/关键词）`cloudmigration_fuzzy_search` → 补全企业全称。
2. 基础层：`cloudmigration_cloud_assets` + `cloudmigration_domain_info`（默认 `pageSize=50`）。
3. 扩展资产层（未传 `--basic-only` 时）：`cloudmigration_enterprise_ip_list` + `cloudmigration_website_tech_metrics` + `cloudmigration_enterprise_app_list` + `cloudmigration_ssl_cert_chain`（优先探测标记官网及 IP 最活跃核心域名）。
4. 招采与拟建核对层（未传 `--no-deep-probe` 时）：`cloudmigration_bidding_info` + `cloudmigration_planned_projects`。

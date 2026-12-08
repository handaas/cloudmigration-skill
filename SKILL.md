---
name: cloudmigration-skill
description: >-
  基于公开域名备案、云厂商使用占比、公网 IP、SSL 证书与移动应用资产数据的企业上云与 IT 技术栈分析工具，支持单云依赖排查、证书效期预警、公网暴露面盘点及 IT 招采关联核对。
  输出交互式 HTML 拓扑看板（支持 A4 打印与 PDF 导出）、多工作表 Excel 云资产台账、Markdown 摘要速报与结构化 data.json。
  触发词：上云分析、云迁移、云厂商占比、IT技术栈、域名ICP备案、SSL证书、公网资产、多云架构。
---

# 企业上云消费与 IT 技术栈分析（cloudmigration-skill）

基于企业公开云厂商使用记录、域名 ICP 备案、SSL/TLS 证书、公网 IP 与移动 App 资产，结合按需关联的 IT 招投标信息，梳理目标企业的公网云架构特征与潜在技术合作切入点。

## 1. 适用业务场景

- **云服务售前与多云拓展**：识别目标企业当前使用的公有云厂商及公开消费占比，判断是否存在单云集中依赖，辅助评估多云容灾或迁移切入窗口。
- **数字资产与安全暴露面盘点**：汇总备案域名、解析公网 IP、移动 App 清单与 SSL 证书到期时间，排查临期或已过期证书等公网运维隐患。
- **IT 数字化预算交叉核对**：结合目标企业近期 IT/云服务/信创招投标记录与技术标签，验证其数字化建设方向。

## 2. 支持的查询模式与命令参数示例

```bash
# 默认全维采集（含 SSL 证书、IP/App 扩展资产与 IT 招采核对）并一键生成交付物
python3 <SKILL_DIR>/scripts/collect_data.py \
  --enterprise "<企业全称>" \
  --max-pages 1 \
  --output-dir <输出目录> \
  --build

# 同步导出 A4 PDF
python3 <SKILL_DIR>/scripts/collect_data.py \
  --enterprise "<企业全称>" \
  --max-pages 3 \
  --output-dir <输出目录> \
  --build --pdf

# 可选参数：
#   --basic-only       仅采集基础云消费占比与备案域名（跳过 SSL/IP/App 扩展资产）
#   --no-deep-probe    关闭 IT 招采投入与技术标签关联核对
#   --probe-top N      控制关联核对上限（默认 10）

# 离线样例验证（不消耗接口额度）
python3 <SKILL_DIR>/scripts/collect_data.py \
  --enterprise "示例科技有限公司" \
  --dry-run \
  --output-dir <输出目录> \
  --build
```

已有 `data.json` 时可单独编译与复检：

```bash
python3 <SKILL_DIR>/scripts/build_deliverables.py --input <输出目录>/data.json --output-dir <输出目录> [--pdf]
python3 <SKILL_DIR>/scripts/verify_gate.py --dir <输出目录>
```

## 3. 交付物清单及用途

| 文件名 | 用途 |
| --- | --- |
| `云资产拓扑与IT技术栈看板_<主体>.html` | 离线交互式 HTML 看板，展示云厂商分布、域名/SSL/IP/App 资产与架构风险核对，支持 A4 打印 |
| `云资产与技术栈台账_<主体>.xlsx` | 5 工作表 Excel 台账（含 `云资产总览`、`云厂商与消费结构`、`域名ICP与SSL台账`（或 `备案域名ICP台账`）、`IP与APP技术栈清单`、`架构风险与关联核对`（或 `云架构深度研判`）） |
| `上云技术栈速报_<主体>.md` | 适合团队同步的 Markdown 摘要速报 |
| `data.json` | 清洗后的结构化云资产数据与 `quality_report` |
| `云资产拓扑与IT技术栈看板_<主体>.pdf` | 传入 `--pdf` 时导出的 A4 PDF |

## 4. 数据口径与边界

- **公网可观测边界**：仅覆盖公网可观测的云资产、ICP 备案域名与公开解析记录；企业内部私有云、离线生产系统及未备案内部应用不在范围内，需通过技术交流核实。
- **占比原精度保留**：云厂商支出占比严格保留公开登记原始精度，各行未证明互斥时不强行求和或归一化至 100%。
- **空值约定**：`-` 表示未披露，`0` 表示确认为零。

## 5. 运行依赖与配置说明

- **运行环境**：Python 3.10+、Node.js（预渲染离线 SVG 图表）；导出 PDF 需 Chromium 或 Playwright。执行 `pip install -r cloudmigration-skill/requirements.txt` 安装依赖。
- **服务配置**：远程模式配置专属环境变量 `CLOUDMIGRATION_MCP_URL` 与 `CLOUDMIGRATION_MCP_TOKEN`；未配置时自动连接本地 `handaas-mcp-server/cloudmigration-mcp-server/server/mcp_server.py`。
- **凭证安全**：令牌仅通过受控环境变量或客户端密钥设置注入，切勿提交到 Git 仓库、写入 URL 或打印到日志中。

详见 [交付物规范](references/deliverable-spec.md) 与 [接口参考](references/mcp-tools-reference.md)。

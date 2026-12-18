---
name: cloudmigration-skill
description: >-
  基于公开域名备案、云厂商使用占比、公网 IP、SSL 证书与移动应用资产数据的企业上云与 IT 技术栈分析工具，支持单云依赖排查、证书效期预警、公网暴露面盘点及 IT 招采关联核对。
  输出可编辑Word 专报（.docx，含封面、数据洞察与高清矢量图表）、多工作表 Excel 云资产台账（.xlsx）与结构化 data.json。
  触发词：上云分析、云迁移、云厂商占比、IT技术栈、域名ICP备案、SSL证书、公网资产、多云架构。
---

# 企业上云消费与 IT 技术栈分析（cloudmigration-skill）

基于企业公开云厂商使用记录、域名 ICP 备案、SSL/TLS 证书、公网 IP 与移动 App 资产，结合按需关联的 IT 招投标与拟建项目信息，梳理目标企业的公网云架构特征与迁云技术合作切入点。

## 1. 适用业务场景

- **云服务售前与混合云拓展**：识别目标企业在运营商/IDC、公有云厂商与 CDN 边缘层的分布结构及支出占比，判断单云集中度与 IDC 平滑迁云窗口。
- **数字资产与安全暴露面盘点**：汇总备案域名、移动 App 清单、官网技术栈与核心站点 SSL 证书效期，并对公网 IP 执行实时 DNS（A/CNAME）挖掘与 BGP/ASN 归属纠偏，识别新增活跃 IP、CDN/GTM/海外云路由与临期证书隐患。
- **IT 招采角色区分与拟建项目核对**：严格区分甲方自采招标与对外中标交付，并结合拟在建研发/算力项目立项记录判断真实基建扩容方向。

## 2. 支持的查询模式与命令参数示例

```bash
# 默认全量分页拉取（最多 20 页/每页 50 条，含 SSL/IP/App 与招采拟建核对）并生成 Word + Excel + data.json
python3 <SKILL_DIR>/scripts/collect_data.py \
  --enterprise "<企业全称>" \
  --output-dir <输出目录> \
  --build

# 可选参数：
#   --max-pages N      控制各分页接口最大翻页数（默认 20，自动拉取全量直至末页）
#   --basic-only       仅采集基础云消费占比与备案域名（跳过 SSL/IP/App 扩展资产与实时 IP 挖掘）
#   --no-live-ip       关闭公网 IP 实时 DNS 挖掘与 BGP/ASN 归属纠偏（仅使用静态接口 IP 数据）
#   --no-deep-probe    关闭 IT 招采投入与技术标签关联核对
#   --probe-top N      控制关联核对上限（默认 20）

# 离线样例验证（不消耗接口额度）
python3 <SKILL_DIR>/scripts/collect_data.py \
  --enterprise "示例科技有限公司" \
  --dry-run \
  --output-dir <输出目录> \
  --build
```

已有 `data.json` 时可单独编译与复检：

```bash
python3 <SKILL_DIR>/scripts/build_deliverables.py --input <输出目录>/data.json --output-dir <输出目录>
python3 <SKILL_DIR>/scripts/verify_gate.py --dir <输出目录>
```

> 注：V3 最终交付物固定为可编辑 Word 专报（`.docx`）+ 多工作表 Excel 台账（`.xlsx`）+ `data.json`，不再产出 `.html`、`.md` 或 `.pdf` 文件。

## 3. 交付物清单与 V3 检查项

**Word 版式**随业务场景确定。云服务与技术架构采用芯片与线路。同一场景沿用对应的构图和配色。A4 封面文字用可编辑段落排版，禁用表格和文本框。正文表格不设可见边框，保留业务图表、数据来源和统计口径。按 `requirements.txt` 安装依赖，Pillow 用于绘制封面插图。使用 `scripts/build_deliverables.py` 生成，并由 `scripts/verify_gate.py` 校验。

| 文件名 | 用途 |
| --- | --- |
| `云资产与技术栈分析专报_<主体>.docx` | 机构级可编辑 Word 专报：独立 A4 报告封面（首页隐藏页眉页脚，采用场景插图）、中文字体使用微软雅黑，语言设为 `zh-CN`、顶部「数据洞察」、内存光栅化 2x 高清图表、云架构与支出结构、实时公网 IP 与 CNAME 路由、域名/SSL 效期核验、IT 招采自采/中标区分、移动 APP 矩阵、迁云行动建议及文末两个附录（「附录一：口径与边界」+「附录二：指标口径与专业术语注释」） |
| `云资产与技术栈台账_<主体>.xlsx` | 记录云资产、域名、证书、公网 IP 和移动应用。按查询范围列出云厂商与消费结构，以及架构或采购核查结果。 |
| `data.json` | 清洗后的结构化云资产数据包、`data_insights` 与 `quality_report` |

- **质量检查（`verify_gate.py`）**：内置 V3 检查项，强制校验仅交付 `.docx` + `.xlsx` + `data.json`（禁止残留 `.html`/`.md`/`.pdf`/`.pptx`）、Word 独立封面/首页隐藏页眉页脚/`微软雅黑`+`zh-CN` 字体锁定/顶部彩色「数据洞察」/嵌入式 2x 高清图表/文末两个附录、跨文件指标一致性及零底层技术标识泄露。

**Excel 阅读重点**　先看企业云资产、使用厂商及公开支出，再查域名、证书和公网资产。详见 [Excel 阅读重点及格式](references/deliverable-spec.md#excel-阅读重点及格式)。

## 4. 数据口径与边界

- **公网可观测边界**：仅覆盖公网可观测的云资产、ICP 备案域名与公开解析记录；企业内部私有云、离线生产系统及未备案内部应用不在范围内，需通过技术交流核实。
- **占比展示口径**：云厂商支出占比保留公开数据的原始精度；架构分层汇总基于原始比例计算并标注「约/推算」。
- **空值约定**：`-` 表示未披露，`0` 表示确认为零。

## 5. 运行依赖与配置说明

- **运行环境**：Python 3.10+、Node.js（内存渲染离线 SVG 图表）与 Playwright/Chromium（将矢量图内存栅格化为 2x 高清 PNG 嵌入 Word）。执行 `pip install -r cloudmigration-skill/requirements.txt` 安装依赖。
- **服务配置**：远程模式配置专属环境变量 `CLOUDMIGRATION_MCP_URL` 与 `CLOUDMIGRATION_MCP_TOKEN`；未配置时自动连接本地 `handaas-mcp-server/cloudmigration-mcp-server/server/mcp_server.py`。
- **凭证安全**：令牌仅通过受控环境变量或客户端密钥设置注入，切勿提交到 Git 仓库、写入 URL 或打印到日志中。

详见 [交付物规范](references/deliverable-spec.md) 与 [接口参考](references/mcp-tools-reference.md)。

## 无数据早退约定

- 若实时查询在当前业务维度全库 0 命中，脚本将**直接终止报告生成**（不产出空壳 Word/Excel），输出结构化 `status="no_data"` 提示并以退出码 `2` 结束。
- 遇到退出码 `2` 时，请直接向用户说明无法分析的原因与排查建议（核对工商全称或切换核心运营子公司），严禁编造数据或强行生成空报告。

## 报告写法

Excel 中有可列示的指标时，另附「指标口径」表。注明域名、证书和应用的来源与日期。发现云服务商名称时，采购金额和合同期限仍按采购记录填写。

按域名、证书、网络地址分别列出观测时间和厂商。仅凭公开资产无法确认合同金额、实际用量或迁移计划。

标题直接写所查事项。正文先列事实与统计范围，再写判断或待核实的材料。保留原始名称和披露精度，避免用颜色代替具体建议。

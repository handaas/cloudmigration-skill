# 企业上云消费与 IT 技术栈分析（cloudmigration-skill）

基于公开域名备案、云厂商使用占比、SSL 证书、公网 IP 与移动 App 数据的企业云资产分析工具，输出交互式 HTML 拓扑看板、多工作表 Excel 云资产台账、Markdown 摘要速报与结构化 `data.json`。

## 一句话安装

```bash
pip install -r cloudmigration-skill/requirements.txt
# （可选）配置远程服务专属环境变量；未配置时自动连接本地 handaas-mcp-server
export CLOUDMIGRATION_MCP_URL="https://mcp.handaas.com/cloudmigration/cloudmigration_bigdata"
export CLOUDMIGRATION_MCP_TOKEN="<你的专属令牌>"
```

> **令牌安全提示**：专属 `CLOUDMIGRATION_MCP_TOKEN` 由你妥善保管，仅通过受控环境变量或客户端密钥设置注入，**切勿提交到 Git 代码仓库、写入 URL、日志或对话记录中**；如发生泄露请立即轮换。

## 快速上手

### 1. 环境检查与离线样例验通（不消耗接口额度）

`--dry-run` 仅使用内置示例数据验证脚本与输出流程，不调用真实数据接口：

```bash
python3 cloudmigration-skill/scripts/validate_config.py --allow-placeholders
python3 cloudmigration-skill/scripts/collect_data.py \
  --enterprise "示例科技有限公司" \
  --dry-run \
  --output-dir cloudmigration-skill/output/dry_demo \
  --build
```

### 2. 真实企业云资产分析（含可选 PDF）

```bash
python3 cloudmigration-skill/scripts/collect_data.py \
  --enterprise "<企业全称>" \
  --max-pages 1 \
  --output-dir cloudmigration-skill/output/case1 \
  --build --pdf

# 基于已有 data.json 重编译与质量复检
python3 cloudmigration-skill/scripts/build_deliverables.py \
  --input cloudmigration-skill/output/case1/data.json \
  --output-dir cloudmigration-skill/output/case1 \
  --pdf

python3 cloudmigration-skill/scripts/verify_gate.py --dir cloudmigration-skill/output/case1
```

## 交付物清单

| 文件 | 用途 |
| --- | --- |
| `云资产拓扑与IT技术栈看板_<主体>.html` | 离线交互式云资产看板（内嵌 SVG 图表，支持 A4 打印） |
| `云资产与技术栈台账_<主体>.xlsx` | 5 工作表 Excel 台账（总览、云厂商结构、域名与 SSL、IP/App 清单、架构风险核对） |
| `上云技术栈速报_<主体>.md` | 精简 Markdown 摘要速报 |
| `data.json` | 清洗后的结构化数据与 `quality_report` |
| `云资产拓扑与IT技术栈看板_<主体>.pdf` | 传入 `--pdf` 时导出的 A4 PDF |

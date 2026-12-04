# Workspace API

默认根地址：`http://127.0.0.1:8000`。请求和响应使用 JSON，文件上传除外。启动后可在 `/docs` 查看 FastAPI 自动生成的 OpenAPI 页面。

## 通用约定

- 研究运行内部状态：`queued`、`running`、`succeeded`、`failed`、`canceled`；前端适配为 `completed/cancelled`。
- 只有 `succeeded` run 可读取报告和使用 Copilot。失败 run 仅开放 `failure.json`、`tool_trace.json`、`run_config.json` 中实际存在的诊断文件。
- API Key 只通过 `/api/settings/llm` 或 `/api/settings/llm/test` 提交；读取设置不会返回 Key。
- 422 校验错误只返回字段位置、消息和错误类型，不回显完整请求，避免反射被拒绝的密钥。

## ResearchConfig

```json
{
  "tickers": ["NVDA", "MSFT"],
  "as_of": "2026-12-03",
  "snapshot_only": false,
  "annual_years": 3,
  "quarter_limit": 8,
  "history_days": 365,
  "document_window_days": 1095,
  "modules": ["fundamental_analysis", "valuation_analysis"],
  "metrics": ["revenue", "gross_margin"],
  "custom_instructions": "Focus on source-grounded analysis.",
  "preset": "deep",
  "benchmark": "SPY",
  "peer": "MSFT",
  "report_language": "en",
  "report_length": "standard",
  "report_formats": ["md", "pdf", "json"],
  "data_sources": ["sec_edgar", "yahoo_finance", "corporate_ir", "uploads"]
}
```

- `tickers`：1–2 个，仅 NVDA/MSFT，不重复。
- `preset`：`quick`、`standard`、`deep` 或 null。Deep 使用更高调查预算。
- `report_length`：`short/standard/long`。
- `report_formats`：MD/PDF/JSON 可选组合；研究 JSON 始终是内部审计产物。
- `modules`、`metrics`、`data_sources` 的合法值由 `/api/capabilities` 返回。
- `history_days` 30–3650，`document_window_days` 1–3650，`annual_years` 1–10，`quarter_limit` 1–20。

## 健康与能力

| Method | Path | 说明 |
|---|---|---|
| GET | `/api/health` | 数据库与 worker 状态 |
| GET | `/api/capabilities` | 公司、模块、指标、来源、执行模式与已知限制 |
| GET | `/api/companies/search?q=NV` | 只搜索受支持公司 |

## 研究与运行

| Method | Path | 说明 |
|---|---|---|
| POST | `/api/research` | body `{ "config": ResearchConfig }`；201 返回 batch 与 runs |
| GET | `/api/runs?limit=100` | 最近运行，limit 1–200 |
| GET | `/api/runs/{run_id}` | 配置、七阶段、持久化事件、实际进度、产物清单 |
| POST | `/api/runs/{run_id}/cancel` | 取消 queued/running 任务 |
| GET | `/api/runs/{run_id}/events?after=0` | 增量事件；返回 `next_after` |
| GET | `/api/runs/{run_id}/events/stream?after=0` | SSE；标准 `message` 事件，JSON 内保留具体 type |
| GET | `/api/runs/{run_id}/report` | 真实 research/evidence/depth/metrics/audit/artifacts |
| GET | `/api/runs/{run_id}/artifacts/{artifact}` | 白名单内实际文件下载 |
| POST | `/api/runs/{run_id}/versions` | body `{ "overrides": { "custom_instructions": "..." } }`；保持原 ticker，版本加一 |

产物别名包括 `report.md`、`report.pdf`、`report.json`、`research.json`、`evidence.json`、`depth.json`、`metrics.json`、`audit.json`、`tool_trace.json`、审核与修订 JSON 等。路径穿越、非白名单和未请求格式返回 404。

SSE 示例：

```text
id: 76
data: {"id":76,"type":"run","stage":"complete","status":"succeeded","message":"V4 research completed for NVDA"}
```

`run.completed` 是 V4 的预完成事件；`type=run,status=succeeded` 才是 worker 校验并提交数据库后的权威完成事件。

## Copilot

| Method | Path | 说明 |
|---|---|---|
| POST | `/api/copilot/{run_id}/messages` | body `{ "session_id": "session-1", "message": "..." }` |
| GET | `/api/copilot/{run_id}/sessions/{session_id}` | 恢复完整会话 |

POST 成功直接返回完整 `messages`，以及 `answer`、`citations.source_ids`、`citations.metric_keys` 和 `tool_calls`，无需再次 GET。模型失败返回 502，不持久化半条问答。

工具：`search_evidence`、`lookup_metric`、`calculate_growth`、`calculate_ratio`、`get_report_section`。计算优先使用 metric key 以保留来源 lineage。

## 模板

| Method | Path | 说明 |
|---|---|---|
| GET | `/api/templates` | 模板列表 |
| POST | `/api/templates` | `{name, description, config}` |
| GET | `/api/templates/{template_id}` | 单个模板 |
| PUT | `/api/templates/{template_id}` | 完整更新 |
| DELETE | `/api/templates/{template_id}` | 删除，204 |

## 定期任务与比较

| Method | Path | 说明 |
|---|---|---|
| GET | `/api/schedules` | 任务、下次执行、错误和带状态的历史 run |
| POST | `/api/schedules` | 创建任务 |
| GET | `/api/schedules/{schedule_id}` | 任务详情 |
| PUT | `/api/schedules/{schedule_id}` | 完整更新/启停 |
| DELETE | `/api/schedules/{schedule_id}` | 删除任务，不删除历史报告 |
| GET | `/api/reports/compare?left={run_id}&right={run_id}` | 两个成功报告的确定性指标和 claim 差异 |

调度字段：

```json
{
  "name": "Weekly NVDA",
  "config": {"tickers": ["NVDA"], "as_of": "2026-12-03"},
  "frequency": "weekly",
  "time": "09:30",
  "timezone": "Asia/Shanghai",
  "weekday": 0,
  "day_of_month": null,
  "interval_days": null,
  "start_date": "2027-01-04",
  "enabled": true
}
```

- weekly 必须提供 `weekday`（Monday=0）；monthly 必须提供 `day_of_month`；custom 必须提供 `interval_days`。
- `start_date` 对所有频率生效。
- 入队和推进 next_run 在同一 SQLite 事务内完成；失败记录 `last_error` 并一分钟后重试，不伪造 last_run。

## LLM 设置

| Method | Path | 说明 |
|---|---|---|
| GET | `/api/settings/llm` | `{key_configured, base_url, model}` |
| PUT | `/api/settings/llm` | 保存设置；`api_key` 留空表示保留，不存在字段不会清空 |
| POST | `/api/settings/llm/test` | 用当前提交的 URL/model 发真实请求；不自动保存 |

```json
{
  "api_key": "server-side-secret",
  "base_url": "https://api.deepseek.com",
  "model": "deepseek-flash",
  "clear_api_key": false
}
```

清除 Key：省略 `api_key`，设置 `clear_api_key: true`。Base URL 必须是 HTTPS，不允许 userinfo、query 或 fragment。测试时 Key 留空会复用服务端凭据。

## 数据来源与上传

| Method | Path | 说明 |
|---|---|---|
| GET | `/api/data-sources` | 设置和带来源状态的目录 |
| PUT | `/api/data-sources` | 完整设置更新；允许 GET 的已知只读目录字段回传，但不会持久化 |
| PUT | `/api/data-sources/{source_id}` | 单来源 enabled/cache_fallback/priority/官方 URL |
| POST | `/api/filings/upload` | multipart 上传本地证据 |

单来源示例：

```json
{
  "enabled": true,
  "cache_fallback": true,
  "priority": 10,
  "official_url": "https://investor.nvidia.com/news/example",
  "ticker": "NVDA",
  "title": "Official release title",
  "published_at": "2026-12-01",
  "period_end": null
}
```

自定义 URL 仅允许 HTTPS 的 `investor.nvidia.com`、`www.microsoft.com`、`news.microsoft.com`，必须带 ticker、真实标题和披露日期；不是任意 URL 抓取器。

上传表单字段：`file`、`ticker`、`published_at`、`period_end`（可选）、`document_type`。支持 NVDA/MSFT，最大 10 MB，日期需为 YYYY-MM-DD，文件名会净化并检查内容哈希去重。上传表示“用户提供的本地证据”，不代表服务端已独立核验。

# Equity Research Agent Workspace

基于现有 **V4 单智能体金融研究内核**的本地全栈研究工作台。后端保留 DeepSeek 工具调用、证据审核、确定性财务计算、Markdown/PDF 生成；新增 React 工作台、FastAPI、SQLite 持久化、SSE 实时事件、报告 Copilot、模板、定期研究和数据来源管理。

本项目不使用前端模拟研究数据。报告、指标、证据和运行事件均来自 V4 实际产物；缺少兼容输入时保留 `N/A`，不会补零或在浏览器重新编造金融数据。

## 功能

- **New Research**：NVDA/MSFT，单公司或双公司任务，as-of date、年度/季度/行情/文档窗口、Quick/Deep、模块、指标、自定义要求、英文报告长度和 MD/PDF/JSON。
- **Agent Monitor**：七个真实阶段、模型请求、工具输入/输出摘要、耗时、来源 ID、错误、重试、取消和 SQLite 事件恢复；SSE 断开后仍可轮询。
- **Research Reports**：真实执行摘要、指标、年度/季度/SPY 对照趋势、估值、跨公司指标、证据、N/A 原因、审核结果和产物下载；支持创建新版本。
- **Research Copilot**：真实模型 tool calling；检索本 run 证据、查询指标、计算增长率/比率、读取章节，回答携带来源或指标键。不会访问该 run 之外的外部数据。
- **Scheduled Research**：每日、每周、每月、自定义间隔、IANA 时区、首个执行日期、启停、历史 run 与确定性报告比较。
- **Data Sources**：真实来源状态、启停、缓存回退、优先级、官方 URL 白名单和本地文件上传。
- **Settings**：DeepSeek/OpenAI-compatible HTTP 端点、模型、Key 保存/清除和真实连接测试。

## 架构

```text
React + TypeScript + Vite + Recharts
                  │ HTTP / SSE
                  ▼
FastAPI ── SQLite（runs/events/settings/templates/schedules/copilot）
   │
   └── 独立串行 subprocess worker
          └── V4 ResearchAgent + DeepSeek + dated evidence + deterministic tools
                    └── workspace_data/artifacts/<run_id>/<ticker>/
```

串行 worker 避免阻塞 API，也降低 V4 共享缓存并发写入风险。研究失败保留错误与允许的诊断文件；服务重启会把未完成的 running 记录标为中断失败，不伪造完成状态。

## 环境与安装

建议 Windows PowerShell、Python 3.12+、Node.js 20+。

```powershell
cd equity_research_agent
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
npm --prefix frontend install
```

Linux/macOS 使用 `.venv/bin/python`，并把路径分隔符改为 `/`。

### 服务端环境变量

```dotenv
DEEPSEEK_API_KEY=
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-flash
DATASINK_API_KEY=
SEC_UA=
```

- DeepSeek Key 也可在 Settings 页面配置；设置保存在服务端 SQLite，前端只收到 `key_configured`。
- `.env`、数据库、上传文件、缓存和研究产物均被 Git 忽略。
- 不要把 Key 放进研究配置、Custom instructions、前端源码或 Git。
- 在线 SEC 更新需要真实 `SEC_UA` 联系方式。DataSinking 只有报告发现元数据，不等于已核验财报证据。

## 启动

### 后端（终端 1）

```powershell
$env:PYTHONPATH = (Get-Location).Path
.venv\Scripts\python.exe -m uvicorn workspace.app:create_app --factory --host 127.0.0.1 --port 8000
```

- API：http://127.0.0.1:8000
- 健康检查：http://127.0.0.1:8000/api/health
- OpenAPI：http://127.0.0.1:8000/docs

### 前端（终端 2）

```powershell
npm --prefix frontend run dev
```

打开 http://127.0.0.1:5173 。Vite 将 `/api` 代理到 `127.0.0.1:8000`。

生产构建：

```powershell
npm --prefix frontend run build
npm --prefix frontend run preview
```

`frontend/dist/` 为静态构建结果；通过其他静态服务器托管时需自行配置 `/api` 反向代理和 SSE。

FastAPI 也可直接托管已构建前端，实现单端口生产运行：

```bash
npm --prefix frontend run build
python -m uvicorn workspace.app:app --host 0.0.0.0 --port "${PORT:-8000}"
```

### GitHub Pages 静态前端

`.github/workflows/pages.yml` 会在 `main` 分支的前端或工作流变更后，构建并发布到：

**https://zijie0423.github.io/ResearchLLM/**

首次使用时，在仓库 **Settings → Pages → Build and deployment** 中将 Source 设为 **GitHub Actions**。工作流已设置 `VITE_BASE_PATH=/ResearchLLM/`，并生成 `404.html` 支持前端路由刷新。

GitHub Pages **只托管静态前端，不运行 FastAPI、SQLite、后台 worker 或 DeepSeek**。因此线上站点以**真实历史运行快照**的方式展示产品形态：3 份真实报告、七阶段事件流、证据链、Copilot 历史问答与确定性计算结果均可浏览；发起新研究、保存模板、上传文件和修改 LLM 设置在静态站点中被明确禁用，不会伪造成功响应。

演示数据由 `frontend/scripts/export_demo.py` 从本地真实运行导出到 `frontend/public/demo/`（约 830 KB），已裁剪披露原文、移除本地路径、不含任何密钥。重新生成：

```powershell
$env:PYTHONPATH = (Get-Location).Path
.venv\Scripts\python.exe frontend\scripts\export_demo.py
```

后端部署后，可在仓库 **Settings → Secrets and variables → Actions → Variables** 新增 `VITE_API_BASE_URL`（例如 `https://research-api.example.com`，不带 `/api`），再重新运行 Pages 工作流。前端检测到该变量后会自动停用快照层、全部改走真实 API。后端需允许 Pages 来源跨域：

```dotenv
WORKSPACE_CORS_ORIGINS=https://zijie0423.github.io
```

不要把 DeepSeek Key 写入 Actions Variables、前端环境变量或仓库；Key 只能留在独立后端服务端。

本地预览静态构建（复现 Pages 的 `/ResearchLLM/` 基路径与路由回退）：

```powershell
npm --prefix frontend run build
python frontend\scripts\preview_server.py 8091
# 浏览 http://127.0.0.1:8091/ResearchLLM/
```

## 数据准备与公开仓库边界

**公开 GitHub 仓库不包含课程数据包、第三方全文、上传文件、真实 Key 或生成的研究报告。** 这些数据只保留在本地。克隆公开仓库后，需按数据许可自行恢复：

- `data/snapshot/`：历史 SEC/公司披露、行情、电话会等归档。
- `data/live_cache/`：在线采集缓存，运行时生成。
- `data/filings/`：用户上传且有使用权的本地证据。
- `v4_runs/`：需要导入报告库的历史 V4 结果，可选。

缺少数据时可以启动页面和运行离线测试，但不能据此声称真实研究已覆盖。DataSinking、新闻元数据和旧 consensus 均不被当作公司一手披露；归档可能过期，需核对报告 as-of date 与覆盖。

## 测试

```powershell
$env:PYTHONPATH = (Get-Location).Path
.venv\Scripts\python.exe -m unittest discover -s tests -v
npm --prefix frontend run build
npm --prefix frontend audit
```

2026-12-04 本地结果：**后端共 37 项测试，36 项通过，1 项 Windows 符号链接权限测试跳过；前端构建通过；npm audit 0 vulnerabilities。** 另有真实 NVDA 在线研究、Copilot 和页面渲染记录，见 [实测记录](docs/VALIDATION.md)。

## API 文档

见 [docs/API.md](docs/API.md)，或启动后端后访问 `/docs`。所有请求都不应在研究 config 中携带 API Key。

## 已实现与边界

### 已实现

- V4 真实模型调用、工具调用、证据审核、确定性重算和 PDF。
- 配置注入、实时事件、SSE、串行执行、取消、失败诊断。
- 报告展示与下载、证据/N/A、历史报告导入、报告比较、版本任务。
- Copilot 工具与完整会话恢复；模型失败不会保存半条问答。
- 模板、时区调度、开始日期、调度失败持久化与重试。
- 来源配置实际上传到 V4 输入路径；synthetic demo 不会作为真实历史报告导入。

### 尚未实现 / 限制

- 仅支持 **NVDA、MSFT**；SPY 是基准，不是第三家研究报告。
- 仅支持英文报告；中文/双语尚未实现。
- FRED 适配器未实现，因此无可靠无风险利率时 Sharpe 保持 N/A。
- DataSinking 仅发现未核验元数据；没有自动证券映射、下载和全文核验。
- 官方 IR 是目标 URL 采集，不是完整新闻发现；SEC/外部网络可用性取决于本机配置。
- 来源优先级会保存并进入配置，但当前 V4 没有独立的 priority-based failover scheduler。
- 报告比较是数值和 claim 的精确差异，不做语义等价判断。
- 同一模型的审核不等于独立人工审计；引用 ID 有效不等于全部语义已获外部认证。
- 当前面向受信任的本地单用户环境，没有生产级登录、多用户权限或公网安全加固。
- 系统不执行交易，也不提供个性化投资建议。

## 原 V4 CLI

```powershell
.venv\Scripts\python.exe v4.py --ticker NVDA --as-of 2026-12-03
.venv\Scripts\python.exe v4.py --ticker MSFT --as-of 2026-12-03
```

V4 原始入口仍可使用；Workspace 不依赖 LangChain 或多智能体框架。历史 V3/V2/V1 说明已被当前文档收敛，旧 `main.py` 仍保留用于兼容既有实验。

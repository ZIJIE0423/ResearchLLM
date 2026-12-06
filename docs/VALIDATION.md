# 本地实测记录

日期：2026-12-04。以下均为本机真实接口、模型和页面运行结果；历史报告数值不作为当前市场数据或投资建议。

## 自动测试

- 后端：`python -m unittest discover -s tests -v`
  - 共 37 项测试：**36 项通过，1 项显式 skip**。
  - 跳过项为 Windows 符号链接权限测试；不是伪造通过。
  - 覆盖财务/风险计算、引用与截止日期、快照完整性、研究窗口、模块、缓存策略、事件、上传目录、官方来源失败、工作流、Copilot、模板、调度、数据源、报告比较、密钥脱敏和 synthetic 导入隔离。
- 前端：`npm run build`，TypeScript 与 Vite 生产构建通过。
- 依赖：`npm audit --audit-level=high`，**0 vulnerabilities**。

## 真实 V4 在线研究

- Ticker：NVDA
- Research as-of：2026-12-03
- Run ID：`run_68d0ddf11f4b4b9987f4357b9e87769a`
- 模式：在线采集 + DeepSeek，Quick/Short，MD/PDF/JSON
- 最终状态：`succeeded`
- Worker 总耗时：74.879 秒；V4 内部耗时：74.36 秒
- 七阶段：全部 completed
- 持久化事件：76 条
  - 7 个 stage.started，7 个 stage.completed
  - 19 个 tool.started，19 个 tool.finished，全部 completed
  - 10 个 llm.started，10 个 llm.finished
  - 预完成 `run.completed` 和数据库提交后的权威 `run/succeeded` 均存在
- 报告：51 条证据，263 条指标记录，其中 261 条非空；2 条保持 N/A。
- 确定性审核：`formula_errors=[]`；42 个年度 XBRL 与本地原始 10-K 核对项匹配。
- 同模型语义筛查：13 supported、10 partial、0 unsupported、3 not_applicable、0 unreviewed。该结果不等于独立人工审计。
- PDF：9 页，下载响应 28,300 bytes，文件头 `%PDF-`。
- 报告读取无 `read_errors`，17 类允许产物实际可下载。

## 历史报告导入

- NVDA 历史 run：14 个研究栏目、36 条证据、完整审计与 MD/PDF 产物。
- MSFT 历史 run：14 个研究栏目、71 条证据、完整审计与 MD/PDF 产物。
- 导入记录不编造运行事件、耗时或进度。

## 真实 Research Copilot

在同一 NVDA run 上请求使用指标键计算 FY2026 相对 FY2025 的营收增长：

- 模型自主调用 `calculate_growth`，随后调用 `lookup_metric` 交叉检查。
- 返回来源 S002/S003 和两个精确年度 revenue metric keys。
- 工具计算结果与 run 内已有 `revenue_growth` 确定性指标一致。
- POST 一次返回完整两条消息、工具 receipts 和 citations；会话可通过 GET 恢复。

## 其他真实接口

- DeepSeek `/api/settings/llm/test`：`ok=true`，模型 `deepseek-flash`。
- 设置 GET 仅返回 `key_configured/base_url/model`，未回显 Key。
- 数据源 GET → PUT 回传成功，目录包含 8 个条目（含未实现 FRED 的明确状态）。
- Deep Research 配置成功用于临时模板。
- 每周 Asia/Shanghai、首个日期 2027-01-04、禁用状态的临时定期任务返回正确 UTC 下次执行时间。
- 临时模板和定期任务已在验证后删除。

## 浏览器渲染

使用本地无头 Chrome 访问 React 开发服务中的真实 NVDA 报告：

- 页面成功显示真实标题、公司、版本、执行摘要、关键指标和导航。
- 执行摘要按 research claim 展示，来源 ID 可点击；不是原始 Type/Text 字段转储。
- 未见加载失败、明显重叠或错位。
- 截图仅保存在被 Git 忽略的 `workspace_data/`，不进入公开仓库。

## GitHub Pages 静态发布（2026-12-05）

- 公网地址：https://zijie0423.github.io/ResearchLLM/
- `.github/workflows/pages.yml` 的正式 workflow dispatch 运行成功；后续 `main` 前端变更会自动构建发布。
- 公网 HTML、JS、CSS 均实测返回 200，资源路径正确使用 `/ResearchLLM/`。
- `404.html` 已生成，前端深链接返回 SPA 页面内容；GitHub Pages 对该回退使用 404 状态是其静态托管行为。
- 无头 Chrome 已验证公网导航、静态预览提示和后端未连接提示；不会把 GitHub 404 HTML 原样展示给用户。
- 静态构建未检出 DeepSeek Key；前端依赖审计仍为 0 vulnerabilities。
- GitHub Pages 仅托管静态前端。FastAPI、SQLite、worker、真实研究和 Copilot 后端尚未公网部署。

## 交互式产品样例（2026-12-06）

静态 Pages 不再是「接口报错的空壳」，而是加载真实历史运行快照的只读演示。

### 快照来源

- 导出脚本：`frontend/scripts/export_demo.py`（通过 FastAPI TestClient 读取真实 SQLite 与产物目录，不发起模型调用或网络请求）。
- 公开数据：`frontend/public/demo/`，共 21 个文件、约 830 KB。
- 包含 3 份真实报告：`run_68d0ddf11f4b4b9987f4357b9e87769a`（NVDA，76 事件 / 51 证据 / 9 页 PDF）、NVDA 历史 run、MSFT 历史 run。
- 裁剪内容：披露原文截断至 700 字符、`depth.raw` 与图表中间数据移除、本地绝对路径替换、密钥与第三方全文不导出。
- 导出脚本自带泄露检查：出现本地路径或 `sk-` 形态密钥即抛错中止。

### 演示行为

| 能力 | 静态 Pages | 接入后端 |
| --- | --- | --- |
| 浏览 3 份真实报告、指标、图表、证据、N/A 原因 | 支持 | 支持 |
| 查看七阶段、76 条真实事件、工具调用与耗时 | 支持（持久化快照） | 支持（实时 SSE） |
| 查看 Copilot 历史问答、工具 receipts、来源引用 | 支持（只读） | 支持（可继续追问） |
| 报告比较、模板、定时任务配置展示 | 支持（只读） | 支持（可写） |
| 发起新研究、保存模板、上传文件、改 LLM 设置 | 明确禁用 | 支持 |

- 只读边界由 `frontend/src/api/demo.ts` 强制：任何非 GET 请求直接抛错，不会返回伪造的成功响应。
- 静态构建使用 `VITE_STATIC_PREVIEW=true` 且未配置 `VITE_API_BASE_URL` 时才启用演示层；配置了后端地址即自动走真实 API。

### 验证

- 本地预览服务器 `frontend/scripts/preview_server.py` 复现 GitHub Pages 的 `/ResearchLLM/` 基路径与 SPA 回退。
- 无头 Chrome 渲染四个页面：报告页、Agent Monitor、Copilot、New Research。
  - 报告页：真实标题、Executive Summary 的 FACT/INFERENCE 卡片、来源 ID、9 项关键指标、Pb 与 TTM FCF Yield 的 N/A 原因全部可见。
  - Agent Monitor：七阶段全部 completed 并显示各自真实耗时（30 ms → 150 ms），事件分类计数为「全部事件 76 / 工具调用 38 / 错误与重试 0」。
  - Copilot：真实回答、`calculate_growth` 的 arguments/result/unit/formula、S003/S002 来源 ID 与年度 metric keys 全部可见，输入框已禁用。
  - 根路径自动重定向到报告页，与报告页截图完全一致。
- 关键指标抽查：`NVDA.quarter.revenue_yoy = 1.0321`（115.844 bn vs 去年同期 57.006 bn）与 `depth.json` 中后端确定性计算一致，前端未重算或篡改。
- 后端回归：37 项测试，**36 项通过，1 项显式 skip**（Windows 符号链接权限）。
- 敏感信息扫描：`frontend/public/demo/` 未检出密钥、本地路径或 API Key 字段。

### 边界

- 样例是**历史运行快照**，不是实时研究，也不构成投资建议。
- 静态站点不会创建任务、调用模型或消耗额度；所有写操作在 UI 与数据层双重禁用。
- 完整功能仍需独立部署 FastAPI 后端，并配置 `VITE_API_BASE_URL` 与 `WORKSPACE_CORS_ORIGINS`。

## 尚需人工或外部环境验证

- 未对每一份报告的全部语义、数字与外部原件做独立人工审计。
- 外部网站、SEC、Yahoo、官方 IR 的未来可用性不能由一次测试保证。
- FRED、中文/双语、其他公司、公网多用户权限仍未实现。
- 静态 Pages 默认不连接后端；需独立部署 FastAPI 后配置 `VITE_API_BASE_URL` 与 `WORKSPACE_CORS_ORIGINS`。

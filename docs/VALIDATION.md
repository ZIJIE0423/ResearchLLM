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

## 尚需人工或外部环境验证

- 未对每一份报告的全部语义、数字与外部原件做独立人工审计。
- 外部网站、SEC、Yahoo、官方 IR 的未来可用性不能由一次测试保证。
- FRED、中文/双语、其他公司、公网多用户权限仍未实现。
- 静态 Pages 默认不连接后端；需独立部署 FastAPI 后配置 `VITE_API_BASE_URL` 与 `WORKSPACE_CORS_ORIGINS`。

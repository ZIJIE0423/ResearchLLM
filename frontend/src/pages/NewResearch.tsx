import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowRight, Bookmark, CalendarClock, CheckCircle2, FileText, Play, Save, Trash2 } from 'lucide-react';
import { researchApi } from '../api';
import { STATIC_DEMO } from '../api/client';
import { DEMO_RUN_ID } from '../api/demo';
import { useAsync } from '../api/hooks';
import ResearchConfigForm, { createDefaultConfig } from '../components/ResearchConfigForm';
import ScheduleFormModal from '../components/ScheduleFormModal';
import { useWorkspace } from '../components/Layout';
import { Button, Card, EmptyState, ErrorState, Field, LoadingState, Modal, Notice, PageHeader } from '../components/ui';
import type { ResearchRun, ResearchTemplate } from '../types';

export default function NewResearch() {
  const navigate = useNavigate();
  const { capabilities, loading, error, refreshCapabilities } = useWorkspace();
  const [config, setConfig] = useState(createDefaultConfig);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState('');
  const [createdRuns, setCreatedRuns] = useState<ResearchRun[]>([]);
  const [batchId, setBatchId] = useState('');
  const [showSchedule, setShowSchedule] = useState(false);
  const [showTemplates, setShowTemplates] = useState(false);
  const [templateName, setTemplateName] = useState('');
  const [templateSaving, setTemplateSaving] = useState(false);
  const [templateError, setTemplateError] = useState('');
  const templates = useAsync(researchApi.templates, []);

  const launch = async () => {
    if (STATIC_DEMO) {
      navigate(`/monitor/${DEMO_RUN_ID}`);
      return;
    }
    if (!config.tickers.length) return setSubmitError('请至少选择一家受支持的公司。');
    if (!config.as_of) return setSubmitError('请选择研究截止日期。');
    if (!config.modules.length) return setSubmitError('请至少选择一个可用研究模块。');
    if (!config.report_formats.length) return setSubmitError('请至少选择一种交付格式。');
    setSubmitting(true);
    setSubmitError('');
    setCreatedRuns([]);
    try {
      const result = await researchApi.createResearch(config);
      setCreatedRuns(result.runs);
      setBatchId(result.batch_id ?? '');
      if (!result.runs.length) setSubmitError('服务端已接受请求，但响应中没有 run。请前往 Agent Monitor 核实任务状态。');
    } catch (caught) {
      setSubmitError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setSubmitting(false);
    }
  };

  const saveTemplate = async () => {
    if (!templateName.trim()) return setTemplateError('请输入模板名称。');
    setTemplateSaving(true);
    setTemplateError('');
    try {
      await researchApi.createTemplate(templateName.trim(), config);
      setTemplateName('');
      await templates.reload();
    } catch (caught) {
      setTemplateError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setTemplateSaving(false);
    }
  };

  const loadTemplate = (template: ResearchTemplate) => {
    setConfig(template.config);
    setCreatedRuns([]);
    setShowTemplates(false);
  };

  const removeTemplate = async (template: ResearchTemplate) => {
    if (!window.confirm(`确定删除模板“${template.name}”吗？此操作不可撤销。`)) return;
    try {
      await researchApi.deleteTemplate(template.id);
      await templates.reload();
    } catch (caught) {
      setTemplateError(caught instanceof Error ? caught.message : String(caught));
    }
  };

  if (loading) return <LoadingState label="正在读取研究能力与数据源配置…" />;
  if (error) return <><PageHeader title="New Research" description="配置并启动 evidence-first 基本面研究。" /><ErrorState error={error} onRetry={() => void refreshCapabilities()} /></>;
  if (!capabilities) return null;

  return <div className="new-research-page">
    <PageHeader eyebrow="RESEARCH BUILDER" title="New Research" description="定义研究边界，让 Agent 基于可追溯证据完成财务分析、风险评估与报告生成。" actions={<><Button variant="secondary" icon={<Bookmark size={16} />} onClick={() => setShowTemplates(true)}>研究模板</Button><Button variant="secondary" icon={<CalendarClock size={16} />} disabled={STATIC_DEMO || !config.tickers.length} title={STATIC_DEMO ? '静态快照不会创建服务端定期任务' : !config.tickers.length ? '请先选择研究公司' : undefined} onClick={() => setShowSchedule(true)}>转定期</Button></>} />

    {STATIC_DEMO && <Notice tone="success" title="完整真实运行样例已加载"><p>最新 NVDA 样例包含 7 个已完成阶段、76 条真实事件、51 条证据和 9 页 PDF。你可以先体验结果，再返回这里查看研究配置。</p><div className="created-runs"><div><CheckCircle2 size={16} /><span><strong>NVDA · Evidence-first Research</strong><small>As of 2026-12-03 · Run ID: {DEMO_RUN_ID}</small></span><Link to={`/monitor/${DEMO_RUN_ID}`}>查看全流程 <ArrowRight size={14} /></Link></div><div><FileText size={16} /><span><strong>真实报告与证据链</strong><small>指标、趋势、N/A 原因、审计与报告下载</small></span><Link to={`/reports/${DEMO_RUN_ID}`}>打开报告 <ArrowRight size={14} /></Link></div></div></Notice>}

    {createdRuns.length > 0 && <Notice tone="success" title={`研究任务已创建${batchId ? ` · Batch ${batchId}` : ''}`}><div className="created-runs">{createdRuns.map((run) => <div key={run.id}><CheckCircle2 size={16} /><span><strong>{run.ticker || run.id}</strong><small>Run ID: {run.id}</small></span><Link to={`/monitor/${run.id}`}>查看 Agent Monitor <ArrowRight size={14} /></Link></div>)}</div></Notice>}
    {submitError && <Notice tone="error" title="无法启动研究">{submitError}</Notice>}

    <div className="research-builder-layout">
      <div><ResearchConfigForm config={config} onChange={setConfig} capabilities={capabilities} /></div>
      <aside className="launch-sidebar">
        <Card className="launch-card">
          <div className="launch-card-top"><span className="eyebrow">RUN SUMMARY</span><h2>研究配置摘要</h2><p>提交前确认范围与数据口径。</p></div>
          <dl className="summary-list"><div><dt>研究公司</dt><dd>{config.tickers.length ? config.tickers.join(' · ') : '尚未选择'}</dd></div><div><dt>As-of date</dt><dd>{config.as_of || '—'}</dd></div><div><dt>Research preset</dt><dd><span className={`preset-tag ${config.preset}`}>{config.preset === 'deep' ? 'Deep Research' : 'Quick Research'}</span></dd></div><div><dt>数据策略</dt><dd>{config.snapshot_only ? 'Snapshot only' : 'Live data + cache'}</dd></div><div><dt>历史窗口</dt><dd>{config.annual_years} 年 / {config.quarter_limit} 季度</dd></div><div><dt>研究模块</dt><dd>{config.modules.length} selected</dd></div><div><dt>计算指标</dt><dd>{config.metrics.length} selected</dd></div><div><dt>输出</dt><dd>{config.report_language.toUpperCase()} · {config.report_formats.join(' / ').toUpperCase()}</dd></div></dl>
          <Button className="launch-button" size="md" loading={submitting} disabled={!capabilities.companies.some((company) => company.available)} icon={<Play size={16} fill="currentColor" />} onClick={launch}>{submitting ? '正在创建研究…' : STATIC_DEMO ? '查看完整 Agent 运行样例' : '启动 Research Agent'}<ArrowRight size={16} /></Button>
          <p className="launch-disclaimer">{STATIC_DEMO ? '打开已完成的真实历史运行；不会创建任务或产生模型费用。' : '运行可能产生模型及数据服务费用。研究输出仅供学习与研究，不构成投资建议。'}</p>
        </Card>
        <Card className="workflow-card"><h3>标准研究流程</h3><ol><li><span>1</span>Research Planning</li><li><span>2</span>Data Collection & Evidence</li><li><span>3</span>Calculation & Analysis</li><li><span>4</span>Review & Report</li></ol><Link to="/monitor">打开 Agent Monitor <ArrowRight size={14} /></Link></Card>
      </aside>
    </div>

    {showSchedule && <ScheduleFormModal config={config} onClose={() => setShowSchedule(false)} onSaved={() => undefined} />}
    {showTemplates && <Modal title="Research Templates" description="模板保存于研究服务端，可复用完整研究配置。" onClose={() => setShowTemplates(false)} wide>
      <div className="template-save-bar"><Field label="保存当前配置"><input value={templateName} onChange={(event) => setTemplateName(event.target.value)} placeholder="例如：NVDA + MSFT 季度深度跟踪" disabled={STATIC_DEMO} /></Field><Button icon={<Save size={15} />} loading={templateSaving} disabled={STATIC_DEMO} title={STATIC_DEMO ? '静态快照不保存新模板' : undefined} onClick={saveTemplate}>保存模板</Button></div>
      {templateError && <Notice tone="error">{templateError}</Notice>}
      {templates.loading ? <LoadingState compact label="正在加载模板…" /> : templates.error ? <ErrorState compact error={templates.error} onRetry={() => void templates.reload()} /> : templates.data?.length ? <div className="template-list">{templates.data.map((template) => <div className="template-row" key={template.id}><span className="template-icon"><FileText size={18} /></span><div><strong>{template.name}</strong><p>{template.config.tickers.join(' · ') || '未指定公司'} · {template.config.preset} · {template.config.modules.length} modules</p>{template.description && <small>{template.description}</small>}</div><Button variant="secondary" size="sm" onClick={() => loadTemplate(template)}>加载配置</Button><Button variant="ghost" size="sm" icon={<Trash2 size={15} />} aria-label={`删除 ${template.name}`} disabled={STATIC_DEMO} onClick={() => void removeTemplate(template)} /></div>)}</div> : <EmptyState title="暂无研究模板" description="在上方输入名称，将当前配置保存为第一个模板。" />}
    </Modal>}
  </div>;
}

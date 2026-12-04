import { useMemo, useState } from 'react';
import {
  AlertCircle, ArrowDownRight, ArrowUpRight, BarChart3, BookOpen, CheckCircle2,
  Download, ExternalLink, FileJson, FileText, Link2, ShieldCheck,
} from 'lucide-react';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { Artifact, ReportData, TrendSeries } from '../types';
import { artifactUrl } from '../api/client';
import { downloadText, formatValue } from '../utils/format';
import { Button, Card, DataContent, EmptyState, JsonPreview, Notice, Tabs } from './ui';

function TrendPanel({ title, description, series }: { title: string; description: string; series: TrendSeries[] }) {
  const [selectedId, setSelectedId] = useState(series[0]?.id ?? '');
  const selected = series.find((item) => item.id === selectedId) ?? series[0];
  if (!series.length) return <Card className="trend-card"><div className="card-title-row"><div><h3>{title}</h3><p>{description}</p></div><BarChart3 size={18} /></div><EmptyState title="暂无趋势数据" description="后端未返回可绘制的数值序列；不会以估算值补齐。" /></Card>;
  return <Card className="trend-card">
    <div className="card-title-row"><div><h3>{title}</h3><p>{description}</p></div><select className="compact-select" value={selected?.id} onChange={(event) => setSelectedId(event.target.value)} aria-label={`${title}指标`}>{series.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}</select></div>
    {selected && <><div className="chart-unit">Unit: {selected.unit ?? 'reported value'} · Period: {selected.data[0]?.period ?? '—'} – {selected.data.at(-1)?.period ?? '—'}</div><div className="trend-chart"><ResponsiveContainer width="100%" height="100%"><LineChart data={selected.data} margin={{ top: 12, right: 18, left: 4, bottom: 4 }}><CartesianGrid stroke="#e8edf4" strokeDasharray="3 3" vertical={false} /><XAxis dataKey="period" tick={{ fill: '#718096', fontSize: 11 }} axisLine={{ stroke: '#dce3ed' }} tickLine={false} /><YAxis tick={{ fill: '#718096', fontSize: 11 }} axisLine={false} tickLine={false} width={62} tickFormatter={(value: number) => new Intl.NumberFormat('zh-CN', { notation: 'compact', maximumFractionDigits: 1 }).format(value)} /><Tooltip formatter={(value) => [formatValue(value, selected.unit), selected.label]} contentStyle={{ border: '1px solid #dce3ed', borderRadius: 8, boxShadow: '0 8px 24px rgba(15, 35, 65, .1)', fontSize: 12 }} /><Line type="monotone" dataKey="value" stroke="#2563eb" strokeWidth={2.2} dot={{ r: 3, fill: '#fff', strokeWidth: 2 }} activeDot={{ r: 5 }} connectNulls={false} /></LineChart></ResponsiveContainer></div><div className="trend-source-table">{selected.data.map((point, index) => <div key={`${point.period}-${index}`}><span>{point.period || '—'}</span><strong>{formatValue(point.value, selected.unit)}</strong><small>{point.source ? `Source: ${point.source}` : point.value === null ? 'N/A · 未提供原因时请勿补零' : 'Source 未随序列返回'}</small></div>)}</div></>}
  </Card>;
}

function ResearchClaims({ value, empty }: { value: unknown; empty?: string }) {
  const claims = Array.isArray(value) ? value : [];
  if (!claims.length || !claims.every((claim) => typeof claim === 'object' && claim !== null && typeof (claim as { text?: unknown }).text === 'string')) {
    return <DataContent value={value} empty={empty} />;
  }
  return <div className="research-claims">{claims.map((value, index) => {
    const claim = value as { type?: unknown; text: string; source_ids?: unknown };
    const sources = Array.isArray(claim.source_ids) ? claim.source_ids.map(String) : [];
    return <article className="research-claim" key={`${claim.text.slice(0, 40)}-${index}`}><div className="research-claim-type">{typeof claim.type === 'string' ? claim.type.replaceAll('_', ' ') : 'research finding'}</div><p>{claim.text}</p>{sources.length > 0 && <div className="citation-chips">{sources.map((source) => <a key={source} href={`#evidence-${encodeURIComponent(source)}`}>[{source}]</a>)}</div>}</article>;
  })}</div>;
}

function artifactIcon(artifact: Artifact) {
  return artifact.format.toLowerCase().includes('json') ? <FileJson size={16} /> : <FileText size={16} />;
}

function ArtifactDownloads({ report }: { report: ReportData }) {
  const localArtifacts: Artifact[] = [];
  if (report.markdown) localArtifacts.push({ name: 'markdown-local', label: 'Report Markdown', format: 'md', available: true });
  localArtifacts.push({ name: 'json-local', label: 'Report JSON (current response)', format: 'json', available: true });
  const downloadLocal = (artifact: Artifact) => {
    if (artifact.name === 'markdown-local') downloadText(`${report.ticker || report.run_id}-report.md`, report.markdown ?? '', 'text/markdown;charset=utf-8');
    else downloadText(`${report.ticker || report.run_id}-report.json`, JSON.stringify(report.raw, null, 2), 'application/json');
  };
  return <div className="artifact-panel">
    <div><h3>Report Artifacts</h3><p>下载或在新窗口检查服务端产物；不可用的产物不会伪造下载链接。</p></div>
    {!!report.artifacts.length && <div className="artifact-grid">{report.artifacts.map((artifact) => artifact.available ? <div className="artifact-item" key={artifact.name}><span>{artifactIcon(artifact)}<strong>{artifact.label}</strong><small>{artifact.format.toUpperCase()}</small></span><div><a className="button button-ghost button-sm" href={artifactUrl(report.run_id, artifact.name)} target="_blank" rel="noreferrer">查看 <ExternalLink size={13} /></a><a className="button button-secondary button-sm" href={artifactUrl(report.run_id, artifact.name)} download><Download size={14} />下载</a></div></div> : <div className="artifact-item disabled" key={artifact.name} title={artifact.reason}><span>{artifactIcon(artifact)}<strong>{artifact.label}</strong><small>不可用 · {artifact.reason ?? '服务端未生成'}</small></span><Button size="sm" disabled>不可用</Button></div>)}</div>}
    {!report.artifacts.length && <Notice>服务端未返回 artifact manifest，因此不展示未经验证的 PDF / 计算 / 证据 / 日志链接。</Notice>}
    <div className="local-downloads"><span>基于当前响应：</span>{localArtifacts.map((artifact) => <Button key={artifact.name} variant="secondary" size="sm" icon={<Download size={14} />} onClick={() => downloadLocal(artifact)}>{artifact.label}</Button>)}</div>
  </div>;
}

export default function ReportView({ report }: { report: ReportData }) {
  const [tab, setTab] = useState('overview');
  const sectionMap = useMemo(() => new Map(report.sections.map((section) => [section.id, section])), [report.sections]);
  const analysisSections = report.sections.filter((section) => ['macro_analysis', 'industry_analysis', 'company_analysis', 'recent_events', 'management_guidance', 'future_outlook', 'bull_case', 'bear_case', 'key_risks', 'historical_market_risk', 'cross_company', 'cross_company_analysis', 'limitations'].includes(section.id));
  const otherSections = report.sections.filter((section) => !analysisSections.includes(section) && section.id !== 'financial_analysis' && section.id !== 'valuation_analysis');

  const renderSection = (id: string, fallbackTitle: string) => {
    const section = sectionMap.get(id);
    if (!section) return null;
    return <Card className="report-section" key={section.id}><div className="report-section-title"><h3>{section.title || fallbackTitle}</h3>{section.citations.length > 0 && <span><Link2 size={13} />{section.citations.length} citations</span>}</div><ResearchClaims value={section.content} />{section.citations.length > 0 && <div className="citation-chips">{section.citations.map((citation) => <a key={citation} href={`#evidence-${encodeURIComponent(citation)}`}>[{citation}]</a>)}</div>}</Card>;
  };

  return <div className="report-view">
    <div className="report-document-header"><div><span className="eyebrow">EQUITY RESEARCH · {report.as_of ?? 'AS-OF NOT PROVIDED'}</span><h2>{report.title}</h2><p>{report.company_name ?? report.ticker} {report.ticker && <span className="ticker-badge">{report.ticker}</span>} {report.version !== undefined && <span>Version {report.version}</span>}</p></div><div className="report-seal"><ShieldCheck size={20} /><span>Evidence<br />Referenced</span></div></div>
    <Tabs label="报告栏目" value={tab} onChange={setTab} items={[{ id: 'overview', label: 'Overview' }, { id: 'financials', label: 'Financials & Valuation' }, { id: 'analysis', label: 'Research Analysis' }, { id: 'evidence', label: 'Evidence & Missing', count: report.evidence.length }, { id: 'audit', label: 'Audit & Artifacts' }]} />

    {tab === 'overview' && <div className="report-tab-content">
      <Card className="executive-summary"><div className="report-section-title"><h3>Executive Summary</h3><span>INVESTMENT RESEARCH</span></div><ResearchClaims value={report.executive_summary} empty="报告未返回 Executive Summary。" /></Card>
      <section><div className="subsection-heading"><h3>Key Metrics</h3><p>数值保留原始单位、期间和来源；N/A 不代表零。</p></div>{report.key_metrics.length ? <div className="metric-card-grid">{report.key_metrics.map((metric) => <Card className="metric-card" key={metric.id}><div className="metric-label">{metric.label}</div><div className="metric-value">{formatValue(metric.value, metric.unit)}</div>{metric.change !== undefined && <div className={`metric-change ${metric.change >= 0 ? 'positive' : 'negative'}`}>{metric.change >= 0 ? <ArrowUpRight size={14} /> : <ArrowDownRight size={14} />}{formatValue(Math.abs(metric.change), '%')}<span>reported change</span></div>}<div className="metric-meta"><span>{metric.period ?? 'Period N/A'}</span><span>{metric.source ?? 'Source N/A'}</span></div>{metric.value === null && <div className="na-reason"><AlertCircle size={12} />{metric.reason ?? 'N/A：后端未提供不可用原因'}</div>}</Card>)}</div> : <EmptyState title="未返回关键指标" description="请检查报告原始 JSON 或运行产物，页面不会自行计算并冒充报告指标。" />}</section>
      {renderSection('financial_analysis', 'Financial Analysis')}
      {!!report.findings && <Card className="report-section"><div className="report-section-title"><h3>Research Findings</h3></div><ResearchClaims value={report.findings} /></Card>}
      {analysisSections.filter((section) => ['historical_market_risk', 'key_risks'].includes(section.id)).map((section) => renderSection(section.id, section.title))}
    </div>}

    {tab === 'financials' && <div className="report-tab-content">
      <div className="trend-grid"><TrendPanel title="Annual Trends" description="年度财务趋势 · 仅绘制服务端返回值" series={report.annual} /><TrendPanel title="Quarterly Trends" description="季度财务趋势 · 不混合累计期与单季度" series={report.quarterly} /><TrendPanel title="Market Performance" description="公司与 SPY 在共同交易日归一化至 100 · 不代表预测" series={report.market} /></div>
      {renderSection('financial_analysis', 'Financial Analysis')}
      <Card className="report-section"><div className="report-section-title"><h3>Valuation</h3><span>口径与共识日期以报告为准</span></div><DataContent value={report.valuation} empty="报告未返回估值数据。" /></Card>
      {otherSections.filter((section) => section.id.includes('valuation')).map((section) => renderSection(section.id, section.title))}
    </div>}

    {tab === 'analysis' && <div className="report-tab-content">
      {analysisSections.length || otherSections.length ? <>{analysisSections.map((section) => renderSection(section.id, section.title))}{otherSections.map((section) => renderSection(section.id, section.title))}</> : <EmptyState title="未返回分析栏目" description="可在 Audit & Artifacts 中查看当前报告响应的原始 JSON。" />}
    </div>}

    {tab === 'evidence' && <div className="report-tab-content">
      <Card className="report-section"><div className="report-section-title"><h3>Evidence & Citations</h3><span>{report.evidence.length} 条可追溯证据</span></div>{report.evidence.length ? <div className="evidence-list">{report.evidence.map((evidence, index) => <article id={`evidence-${encodeURIComponent(evidence.id)}`} key={`${evidence.id}-${index}`}><div className="evidence-index">{String(index + 1).padStart(2, '0')}</div><div><div className="evidence-title"><strong>{evidence.title}</strong><code>{evidence.id}</code></div><div className="evidence-meta">{evidence.source && <span>{evidence.source}</span>}{evidence.published_at && <span>Published: {evidence.published_at}</span>}{evidence.period && <span>Period: {evidence.period}</span>}{evidence.locator && <span>{evidence.locator}</span>}</div>{evidence.excerpt && <blockquote>{evidence.excerpt}</blockquote>}{evidence.url ? <a href={evidence.url} target="_blank" rel="noreferrer">打开原始来源 <ExternalLink size={13} /></a> : <small>未提供外部 URL，请通过服务端证据产物核查。</small>}</div></article>)}</div> : <EmptyState icon={<BookOpen size={26} />} title="未返回证据列表" description="报告引用不能据此视为已验证；请下载证据产物进行核查。" />}</Card>
      <Card className="report-section missing-section"><div className="report-section-title"><h3>Missing Data & N/A Reasons</h3></div><DataContent value={report.missing} empty="报告未返回 missing data 信息。此处不代表数据完整。" /></Card>
    </div>}

    {tab === 'audit' && <div className="report-tab-content">
      <Card className="report-section"><div className="report-section-title"><h3>Research Audit</h3><span><CheckCircle2 size={14} />SERVER RESPONSE</span></div>{report.audit ? <><DataContent value={report.audit} /><details className="raw-details"><summary>查看原始 Audit JSON</summary><JsonPreview value={report.audit} /></details></> : <Notice tone="warning">报告响应未包含 audit 字段。不能据此推断审核已通过，请查看独立 audit artifact。</Notice>}</Card>
      <Card><ArtifactDownloads report={report} /></Card>
      <Card><details className="raw-details"><summary>查看完整 Report API Response</summary><JsonPreview value={report.raw} /></details></Card>
    </div>}
  </div>;
}

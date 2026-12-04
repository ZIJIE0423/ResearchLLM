import { useEffect, useMemo, useRef, useState } from 'react';
import { Check, ChevronDown, ChevronUp, Search, SlidersHorizontal, X } from 'lucide-react';
import { researchApi } from '../api';
import type { Capabilities, ResearchConfig } from '../types';
import { availabilityLabel, toLocalDate } from '../utils/format';
import { Field, Notice } from './ui';

export function createDefaultConfig(): ResearchConfig {
  return {
    tickers: [], as_of: toLocalDate(), snapshot_only: false, annual_years: 3,
    quarter_limit: 8, history_days: 365, document_window_days: 1095,
    modules: [], metrics: [], custom_instructions: '', preset: 'quick', benchmark: 'SPY', peer: '',
    report_language: 'en', report_length: 'standard', report_formats: ['pdf', 'md', 'json'], data_sources: [],
  };
}

interface Props {
  config: ResearchConfig;
  onChange: (config: ResearchConfig) => void;
  capabilities: Capabilities;
}

export default function ResearchConfigForm({ config, onChange, capabilities }: Props) {
  const [companyQuery, setCompanyQuery] = useState('');
  const [searchResults, setSearchResults] = useState<Capabilities['companies']>([]);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState('');
  const [showMetrics, setShowMetrics] = useState(false);
  const initialized = useRef(false);

  useEffect(() => {
    if (initialized.current) return;
    initialized.current = true;
    onChange({
      ...config,
      modules: config.modules.length ? config.modules : capabilities.modules.filter((item) => item.status !== 'unavailable').map((item) => item.id),
      metrics: config.metrics.length ? config.metrics : capabilities.metrics.filter((item) => item.status === 'available').map((item) => item.id),
      data_sources: config.data_sources.length ? config.data_sources : capabilities.data_sources.filter((item) => item.enabled && item.status !== 'unavailable').map((item) => item.id),
    });
    // Initialization must only merge server capabilities into the initial config once.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [capabilities]);

  useEffect(() => {
    if (!companyQuery.trim()) {
      setSearchResults([]);
      setSearchError('');
      return;
    }
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setSearching(true);
      setSearchError('');
      try {
        if (!controller.signal.aborted) setSearchResults(await researchApi.searchCompanies(companyQuery.trim()));
      } catch (error) {
        if (!controller.signal.aborted) setSearchError(error instanceof Error ? error.message : String(error));
      } finally {
        if (!controller.signal.aborted) setSearching(false);
      }
    }, 250);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [companyQuery]);

  const companies = useMemo(() => {
    const merged = new Map(capabilities.companies.map((company) => [company.ticker, company]));
    searchResults.forEach((company) => merged.set(company.ticker, company));
    return [...merged.values()];
  }, [capabilities.companies, searchResults]);

  const visibleCompanies = useMemo(() => {
    const query = companyQuery.trim().toLowerCase();
    return companies.filter((company) => !query || company.ticker.toLowerCase().includes(query) || company.name.toLowerCase().includes(query));
  }, [companies, companyQuery]);

  const update = <K extends keyof ResearchConfig>(key: K, value: ResearchConfig[K]) => onChange({ ...config, [key]: value });
  const toggleListItem = (key: 'modules' | 'metrics' | 'data_sources' | 'report_formats', id: string) => {
    const list = config[key];
    update(key, list.includes(id) ? list.filter((item) => item !== id) : [...list, id]);
  };
  const toggleTicker = (ticker: string) => update('tickers', config.tickers.includes(ticker) ? config.tickers.filter((item) => item !== ticker) : [...config.tickers, ticker]);
  const selectedCompanies = config.tickers.map((ticker) => companies.find((company) => company.ticker === ticker) ?? { ticker, name: ticker });
  const metricGroups = capabilities.metrics.reduce<Record<string, Capabilities['metrics']>>((groups, metric) => {
    const group = metric.group ?? 'Other metrics';
    groups[group] = [...(groups[group] ?? []), metric];
    return groups;
  }, {});

  return <div className="research-form">
    <section className="form-section">
      <div className="form-section-heading"><span className="step-number">01</span><div><h2>研究范围</h2><p>选择公司与历史截止日期，所有采集和分析均遵循 point-in-time 边界。</p></div></div>
      <Field label="覆盖公司" required hint={capabilities.companies.length ? `当前服务提供 ${capabilities.companies.filter((item) => item.available).length} 家可用公司；不支持的公司不可提交。` : '后端尚未返回可用公司。'}>
        <div className="company-selector">
          <div className="search-input"><Search size={16} /><input value={companyQuery} onChange={(event) => setCompanyQuery(event.target.value)} placeholder="搜索 ticker 或公司名称…" aria-label="搜索公司" />{searching && <span className="mini-loader" />}</div>
          {!!selectedCompanies.length && <div className="selected-chips">{selectedCompanies.map((company) => <span className="ticker-chip" key={company.ticker}><strong>{company.ticker}</strong>{company.name}<button aria-label={`移除 ${company.ticker}`} onClick={() => toggleTicker(company.ticker)}><X size={13} /></button></span>)}</div>}
          <div className="company-options">{visibleCompanies.map((company) => <button key={company.ticker} className={`company-option ${config.tickers.includes(company.ticker) ? 'selected' : ''}`} disabled={!company.available} title={!company.available ? company.reason ?? '当前研究服务不支持该公司' : undefined} onClick={() => toggleTicker(company.ticker)}>
            <span className="company-avatar">{company.ticker.slice(0, 2)}</span><span><strong>{company.ticker}<small>{company.exchange ?? 'Listed equity'}</small></strong><span>{company.name}</span></span>{config.tickers.includes(company.ticker) && <Check size={17} />}{!company.available && <em>{company.reason ?? '不可用'}</em>}
          </button>)}{!visibleCompanies.length && <div className="small-empty">未找到匹配公司{searchError && ` · ${searchError}`}</div>}</div>
        </div>
      </Field>
      <div className="form-grid form-grid-3">
        <Field label="Research as-of date" required><input type="date" value={config.as_of} max={toLocalDate()} onChange={(event) => update('as_of', event.target.value)} /></Field>
        <Field label="Benchmark"><input value={config.benchmark} onChange={(event) => update('benchmark', event.target.value)} placeholder="例如 SPY（须由数据源覆盖）" /></Field>
        <Field label="Peer / 对比公司"><input value={config.peer} onChange={(event) => update('peer', event.target.value)} placeholder="可选；须为受支持 ticker" /></Field>
      </div>
      <label className="switch-row"><span><strong>Snapshot only</strong><small>仅使用本地归档，禁止实时外部采集；可获得更好的复现性。</small></span><input type="checkbox" role="switch" checked={config.snapshot_only} onChange={(event) => update('snapshot_only', event.target.checked)} /></label>
    </section>

    <section className="form-section">
      <div className="form-section-heading"><span className="step-number">02</span><div><h2>研究深度与窗口</h2><p>预设控制研究策略；时间窗口限制实际输入数据范围。</p></div></div>
      <div className="preset-grid">
        <button className={`preset-card ${config.preset === 'quick' ? 'selected' : ''}`} onClick={() => update('preset', 'quick')}><span className="preset-icon">Q</span><span><strong>Quick Research</strong><small>聚焦核心财务、估值与风险，适合快速更新。</small></span><span className="radio-indicator" /></button>
        <button className={`preset-card ${config.preset === 'deep' ? 'selected' : ''}`} onClick={() => update('preset', 'deep')}><span className="preset-icon">D</span><span><strong>Deep Research</strong><small>更完整的证据提取、交叉分析与 review 流程。</small></span><span className="radio-indicator" /></button>
      </div>
      <div className="form-grid form-grid-4">
        <Field label="年度历史" hint="年"><input type="number" min={1} max={10} value={config.annual_years} onChange={(event) => update('annual_years', Number(event.target.value))} /></Field>
        <Field label="季度数量" hint="个季度"><input type="number" min={1} max={20} value={config.quarter_limit} onChange={(event) => update('quarter_limit', Number(event.target.value))} /></Field>
        <Field label="行情窗口" hint="自然日"><input type="number" min={30} max={3650} value={config.history_days} onChange={(event) => update('history_days', Number(event.target.value))} /></Field>
        <Field label="文档窗口" hint="自然日"><input type="number" min={1} max={3650} value={config.document_window_days} onChange={(event) => update('document_window_days', Number(event.target.value))} /></Field>
      </div>
    </section>

    <section className="form-section">
      <div className="form-section-heading"><span className="step-number">03</span><div><h2>Research Modules</h2><p>选择本次运行涵盖的研究模块；未实现模块由服务端明确标记。</p></div><button className="text-button" onClick={() => update('modules', capabilities.modules.filter((item) => item.status !== 'unavailable').map((item) => item.id))}>选择全部可用</button></div>
      {capabilities.modules.length ? <div className="module-grid">{capabilities.modules.map((module) => <label key={module.id} className={`check-card ${module.status === 'unavailable' ? 'disabled' : ''}`} title={module.reason}>
        <input type="checkbox" disabled={module.status === 'unavailable'} checked={config.modules.includes(module.id)} onChange={() => toggleListItem('modules', module.id)} />
        <span><strong>{module.name}</strong>{module.description && <small>{module.description}</small>}{module.status !== 'available' && <em>{availabilityLabel(module.status)}{module.reason ? ` · ${module.reason}` : ''}</em>}</span>
      </label>)}</div> : <div className="small-empty">后端未返回模块列表，无法配置研究模块。</div>}
      <button className="advanced-toggle" onClick={() => setShowMetrics(!showMetrics)}><SlidersHorizontal size={16} /><span>高级指标选择</span><small>已选 {config.metrics.length} / {capabilities.metrics.length}</small>{showMetrics ? <ChevronUp size={16} /> : <ChevronDown size={16} />}</button>
      {showMetrics && <div className="metrics-panel">{Object.entries(metricGroups).map(([group, metrics]) => <div className="metric-group" key={group}><h3>{group}</h3><div>{metrics.map((metric) => <label key={metric.id} className={`metric-option ${metric.status === 'unavailable' ? 'disabled' : ''}`} title={metric.reason ?? metric.dependencies?.join(', ')}><input type="checkbox" disabled={metric.status === 'unavailable'} checked={config.metrics.includes(metric.id)} onChange={() => toggleListItem('metrics', metric.id)} /><span>{metric.name}<small>{metric.reason ?? metric.dependencies?.join(' · ')}</small></span><em className={`availability availability-${metric.status}`}>{availabilityLabel(metric.status)}</em></label>)}</div></div>)}{!capabilities.metrics.length && <div className="small-empty">后端未返回指标目录。</div>}</div>}
    </section>

    <section className="form-section">
      <div className="form-section-heading"><span className="step-number">04</span><div><h2>输出与数据源</h2><p>定义报告语言、篇幅和交付格式。</p></div></div>
      <div className="form-grid form-grid-2">
        <Field label="报告语言" hint="当前 V4 的 prompt、校验器与 PDF 字体仅支持英文。"><select value={config.report_language} onChange={(event) => update('report_language', event.target.value)}><option value="en">English</option><option value="zh" disabled>中文（尚未实现）</option><option value="bilingual" disabled>Bilingual（尚未实现）</option></select></Field>
        <Field label="报告篇幅"><select value={config.report_length} onChange={(event) => update('report_length', event.target.value)}><option value="short">Short · 精简</option><option value="standard">Standard · 标准</option><option value="long">Long · 深入</option></select></Field>
      </div>
      <Field label="交付格式"><div className="inline-checks">{['pdf', 'md', 'json'].map((format) => <label key={format} title={format === 'json' ? 'JSON 是研究、证据与审计所需的内部产物，始终保留' : undefined}><input type="checkbox" disabled={format === 'json'} checked={format === 'json' || config.report_formats.includes(format)} onChange={() => toggleListItem('report_formats', format)} /><span>{format.toUpperCase()}</span></label>)}</div></Field>
      <Field label="Data sources" hint="仅显示 capabilities 返回的来源；实际可用性以运行时的连接与覆盖检查为准。"><div className="source-checks">{capabilities.data_sources.map((source) => <label key={source.id} className={!source.enabled || source.status === 'unavailable' ? 'disabled' : ''} title={source.error}><input type="checkbox" disabled={!source.enabled || source.status === 'unavailable'} checked={config.data_sources.includes(source.id)} onChange={() => toggleListItem('data_sources', source.id)} /><span>{source.name}</span><small>{source.type}</small></label>)}{!capabilities.data_sources.length && <span className="muted">未返回数据源目录，由后端默认策略决定。</span>}</div></Field>
      <Field label="Custom instructions" hint="要求不得替代事实与证据；相互冲突的指令可能由后端拒绝。"><textarea rows={5} value={config.custom_instructions} onChange={(event) => update('custom_instructions', event.target.value)} placeholder="例如：重点分析数据中心收入增速与毛利率的关系，并明确区分管理层 guidance 与已实现业绩。" /></Field>
      {!!capabilities.limitations.length && <Notice tone="warning" title="当前研究边界"><ul>{capabilities.limitations.map((limitation, index) => <li key={index}>{limitation}</li>)}</ul></Notice>}
    </section>
  </div>;
}

import type { Artifact, Evidence, MetricValue, ReportData, ReportSection, TrendPoint, TrendSeries, UnknownRecord } from '../types';

const obj = (value: unknown): UnknownRecord => typeof value === 'object' && value !== null && !Array.isArray(value) ? value as UnknownRecord : {};
const str = (value: unknown, fallback = ''): string => typeof value === 'string' || typeof value === 'number' ? String(value) : fallback;
const num = (value: unknown): number | string | null => typeof value === 'number' && Number.isFinite(value) ? value : typeof value === 'string' ? value : null;
const title = (key: string) => key.replaceAll('_', ' ').replace(/\b\w/g, (letter) => letter.toUpperCase());
const stringList = (value: unknown): string[] => Array.isArray(value) ? value.map(String) : [];
const sourceIds = (value: UnknownRecord) => {
  const inputIds = stringList(value.input_source_ids);
  return inputIds.length ? inputIds : stringList(value.source_ids);
};

function metricValue(key: string, value: unknown, naReasons: Map<string, string>): MetricValue {
  const metric = obj(value);
  return {
    id: key,
    label: title(key.split('.').at(-1) ?? key),
    value: num(metric.value),
    unit: str(metric.unit) || undefined,
    period: str(metric.period) || undefined,
    source: sourceIds(metric).join(', ') || undefined,
    reason: metric.value === null ? str(metric.notes, naReasons.get(key) || 'Compatible dated inputs are unavailable') : undefined,
  };
}

function series(id: string, label: string, unit: string | undefined, data: TrendPoint[]): TrendSeries {
  return { id, label, unit, data };
}

function trendPoints(metrics: UnknownRecord, keys: string[], periods: string[]): TrendPoint[] {
  return periods.map((period, index) => {
    const metric = obj(metrics[keys[index]]);
    return { period, value: typeof metric.value === 'number' ? metric.value : null, source: sourceIds(metric).join(', ') || undefined };
  });
}

/** Convert the actual V4 artifact bundle without recomputing or inventing financial values. */
export function normalizeV4Report(raw: UnknownRecord): ReportData | null {
  if (!obj(raw.research).executive_summary || !obj(raw.depth).metrics) return null;
  const ticker = str(raw.ticker).toUpperCase();
  const research = obj(raw.research);
  const depth = obj(raw.depth);
  const metrics = obj(depth.metrics);
  const legacyMetrics = obj(raw.metrics);
  const tables = obj(depth.tables);
  const naReasons = new Map<string, string>();
  const na = obj(raw.na);
  if (Array.isArray(na.metrics)) na.metrics.forEach((item) => naReasons.set(str(obj(item).metric_key), str(obj(item).reason)));

  const sections: ReportSection[] = Object.entries(research).filter(([id]) => !['executive_summary', 'missing_data'].includes(id)).map(([id, claims]) => {
    const rows = Array.isArray(claims) ? claims.map(obj) : [];
    return { id, title: title(id), content: claims, citations: [...new Set(rows.flatMap((claim) => Array.isArray(claim.source_ids) ? claim.source_ids.map(String) : []))] };
  });

  const evidence: Evidence[] = Object.entries(obj(raw.evidence)).map(([id, item]) => {
    const source = obj(item);
    return { id, title: str(source.title, str(source.kind, id)), source: str(source.source, str(source.kind)) || undefined,
      url: str(source.url) || undefined, published_at: str(source.published_at) || undefined,
      period: str(source.period_end) || undefined, excerpt: str(source.text) || undefined,
      locator: source.offset !== undefined ? `Offset ${str(source.offset)}` : undefined };
  });

  const latestAnnual = stringList(tables[`${ticker}_annual`]).at(-1);
  const curated = [
    `${ticker}.quarter.revenue`, `${ticker}.quarter.revenue_yoy`, `${ticker}.quarter.gross_margin`,
    `${ticker}.quarter.net_margin`, `${ticker}.quarter.ocf`, `${ticker}.quarter.capex`, `${ticker}.quarter.fcf`,
    `${ticker}.quarter.current_ratio`, `${ticker}.quarter.debt_equity`, `${ticker}.valuation.approx_trailing_pe`,
    `${ticker}.valuation.pb`, `${ticker}.valuation.ttm_fcf_yield`, 'risk.annual_volatility', 'risk.max_drawdown',
    'risk.var95', 'risk.cvar95', ...(latestAnnual ? [`${ticker}.annual.${latestAnnual}.roe`, `${ticker}.annual.${latestAnnual}.roa`] : []),
  ];
  const combined: UnknownRecord = { ...metrics, ...legacyMetrics };
  const selected = Array.isArray(raw.selected_metrics) ? raw.selected_metrics.map(String) : [];
  const keys = curated.filter((key) => combined[key] !== undefined && (!selected.length || selected.includes(key.split('.').at(-1) ?? key)));
  const covered = new Set(keys.map((key) => key.split('.').at(-1)));
  selected.forEach((name) => {
    if (covered.has(name)) return;
    const alternatives = [`${ticker}.quarter.${name}`, `${ticker}.valuation.${name}`, `${ticker}.ttm.${name}`,
      latestAnnual ? `${ticker}.annual.${latestAnnual}.${name}` : '', `risk.${name}`, `valuation.${name}`].filter(Boolean);
    const key = alternatives.find((candidate) => combined[candidate] !== undefined);
    if (key) { keys.push(key); covered.add(name); }
  });
  const keyMetrics = keys.slice(0, 24).map((key) => metricValue(key, combined[key], naReasons));

  const annualPeriods = stringList(tables[`${ticker}_annual`]);
  const annual = ['revenue', 'net_income', 'gross_margin', 'fcf', 'capex'].map((name) => {
    const keysForSeries = annualPeriods.map((period) => `${ticker}.annual.${period}.${name}`);
    const unit = str(obj(metrics[keysForSeries[0]]).unit) || undefined;
    return series(`annual-${name}`, title(name), unit, trendPoints(metrics, keysForSeries, annualPeriods));
  }).filter((item) => item.data.some((point) => point.value !== null));

  const historyPeriods = stringList(tables[`${ticker}_quarter_history`]);
  const latestQuarter = str(tables[`${ticker}_quarter`]);
  const quarterPeriods = [...historyPeriods.filter((period) => period !== latestQuarter), ...(latestQuarter ? [latestQuarter] : [])];
  const quarterly = ['revenue', 'net_income', 'ocf'].map((name) => {
    const keysForSeries = quarterPeriods.map((period) => period === latestQuarter ? `${ticker}.quarter.${name}` : `${ticker}.history.${period}.${name}`);
    const unit = str(obj(metrics[keysForSeries[0]]).unit) || 'USD';
    return series(`quarterly-${name}`, title(name), unit, trendPoints(metrics, keysForSeries, quarterPeriods));
  }).filter((item) => item.data.some((point) => point.value !== null));

  const comparison = obj(tables.market_comparison);
  const dates = Array.isArray(comparison.dates) ? comparison.dates.map(String) : [];
  const stock = Array.isArray(comparison.stock_index) ? comparison.stock_index : [];
  const benchmark = Array.isArray(comparison.benchmark_index) ? comparison.benchmark_index : [];
  const sources = Array.isArray(comparison.source_ids) ? comparison.source_ids.map(String).join(', ') : undefined;
  const market = [
    series('market-stock', `${ticker} rebased`, 'index', dates.map((period, index) => ({ period, value: typeof stock[index] === 'number' ? stock[index] : null, source: sources }))),
    series('market-benchmark', 'SPY rebased', 'index', dates.map((period, index) => ({ period, value: typeof benchmark[index] === 'number' ? benchmark[index] : null, source: sources }))),
  ].filter((item) => item.data.length > 0);

  const peer = str(raw.peer).toUpperCase() || (ticker === 'NVDA' ? 'MSFT' : 'NVDA');
  const selectedModules = stringList(raw.selected_modules);
  const showCrossCompany = selectedModules.includes('cross_company_factor_analysis') || selectedModules.includes('peer_comparison');
  const peerAnnual = stringList(tables[`${peer}_annual`]).at(-1);
  if (showCrossCompany) {
    const crossRows = ['revenue', 'operating_margin', 'net_margin', 'capex_intensity', 'fcf', 'fcf_margin'].map((name) => ({
      metric: title(name), [`${ticker}_period`]: latestAnnual ?? 'N/A', [`${peer}_period`]: peerAnnual ?? 'N/A',
      [ticker]: latestAnnual ? metricValue(`${ticker}.annual.${latestAnnual}.${name}`, metrics[`${ticker}.annual.${latestAnnual}.${name}`], naReasons) : null,
      [peer]: peerAnnual ? metricValue(`${peer}.annual.${peerAnnual}.${name}`, metrics[`${peer}.annual.${peerAnnual}.${name}`], naReasons) : null,
    }));
    sections.push({ id: 'cross_company', title: 'Cross-company Factor Analysis', content: { note: 'Derived from stored deterministic metrics. Issuer fiscal periods are shown separately and are not calendar-aligned.', rows: crossRows, market_comparison: comparison }, citations: sources ? sources.split(', ') : [] });
  }

  const artifacts: Artifact[] = (Array.isArray(raw.artifacts) ? raw.artifacts : []).map((item) => {
    const name = str(item);
    return { name, label: name, format: name.split('.').at(-1) ?? 'file', available: true };
  });
  return {
    run_id: str(raw.run_id), ticker, company_name: ticker === 'NVDA' ? 'NVIDIA' : 'Microsoft',
    title: `${ticker} Equity Research`, as_of: str(raw.as_of) || undefined, status: 'completed', version: typeof raw.version === 'number' ? raw.version : undefined,
    executive_summary: research.executive_summary, key_metrics: keyMetrics, annual, quarterly, market,
    valuation: { claims: research.valuation_analysis ?? [], metrics: keyMetrics.filter((item) => item.id.includes('valuation')) },
    sections, findings: raw.insights ?? [], evidence,
    missing: { claims: research.missing_data ?? [], unavailable_metrics: na.metrics ?? [], warnings: na.depth_warnings ?? [] },
    audit: raw.audit, artifacts, raw,
  };
}

import type {
  Artifact, Availability, Capabilities, Company, CopilotMessage, CopilotSession,
  DataSource, Evidence, LlmSettings, MetricDefinition, MetricValue, ModuleDefinition,
  ReportData, ReportSection, ResearchConfig, ResearchRun, ResearchTemplate, RunEvent,
  RunStage, RunStatus, Schedule, TrendPoint, TrendSeries, UnknownRecord,
} from '../types';
import { normalizeV4Report } from './v4Report';

export function record(value: unknown): UnknownRecord {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? value as UnknownRecord : {};
}

export function text(value: unknown, fallback = ''): string {
  return typeof value === 'string' || typeof value === 'number' ? String(value) : fallback;
}

export function numberValue(value: unknown): number | undefined {
  if (typeof value === 'number' && Number.isFinite(value)) return value;
  if (typeof value === 'string' && value.trim() && Number.isFinite(Number(value))) return Number(value);
  return undefined;
}

export function boolValue(value: unknown, fallback = false): boolean {
  return typeof value === 'boolean' ? value : fallback;
}

export function listPayload(value: unknown, keys: string[] = ['items']): unknown[] {
  if (Array.isArray(value)) return value;
  const raw = record(value);
  for (const key of keys) if (Array.isArray(raw[key])) return raw[key] as unknown[];
  return [];
}

function collection(value: unknown, keys: string[] = ['items']): unknown[] {
  const listed = listPayload(value, keys);
  if (listed.length || Array.isArray(value)) return listed;
  return Object.entries(record(value)).map(([id, item]) => ({ id, ...record(item) }));
}

function pick(raw: UnknownRecord, keys: string[]): unknown {
  for (const key of keys) if (raw[key] !== undefined && raw[key] !== null) return raw[key];
  return undefined;
}

function availability(value: unknown): Availability {
  if (typeof value === 'boolean') return value ? 'available' : 'unavailable';
  const status = text(value, 'available').toLowerCase();
  if (['unavailable', 'unsupported', 'not_implemented', 'disabled'].includes(status)) return 'unavailable';
  if (['conditional', 'limited', 'requires_configuration'].includes(status)) return 'conditional';
  return 'available';
}

export function normalizeCompany(value: unknown): Company {
  if (typeof value === 'string') return { ticker: value, name: value, available: true };
  const raw = record(value);
  const ticker = text(pick(raw, ['ticker', 'symbol', 'id'])).toUpperCase();
  return {
    ticker,
    name: text(pick(raw, ['name', 'company_name', 'display_name']), ticker),
    exchange: text(pick(raw, ['exchange', 'market'])) || undefined,
    currency: text(raw.currency) || undefined,
    available: boolValue(pick(raw, ['available', 'enabled', 'supported']), availability(raw.status) !== 'unavailable'),
    reason: text(pick(raw, ['reason', 'limitation', 'unavailable_reason'])) || undefined,
  };
}

function normalizeModule(value: unknown): ModuleDefinition {
  if (typeof value === 'string') return { id: value, name: value, status: 'available' };
  const raw = record(value);
  const id = text(pick(raw, ['id', 'key', 'name', 'module']));
  return {
    id,
    name: text(pick(raw, ['label', 'display_name', 'name']), id),
    description: text(pick(raw, ['description', 'detail'])) || undefined,
    status: availability(pick(raw, ['status', 'availability', 'implemented'])),
    reason: text(pick(raw, ['reason', 'limitation', 'unavailable_reason'])) || undefined,
  };
}

export function normalizeDataSource(value: unknown, fallbackId = ''): DataSource {
  if (typeof value === 'string') return {
    id: value, name: value, type: 'unknown', status: 'unknown', cache_fallback: false, enabled: true,
  };
  const raw = record(value);
  const id = text(pick(raw, ['id', 'key', 'name']), fallbackId);
  return {
    id,
    name: text(pick(raw, ['label', 'display_name', 'name']), id),
    type: text(pick(raw, ['type', 'source_type', 'category']), 'unknown'),
    status: text(pick(raw, ['status', 'health']), 'unknown'),
    coverage: typeof raw.coverage === 'string' ? raw.coverage : Array.isArray(raw.coverage) ? raw.coverage.join(', ') : undefined,
    last_success_at: text(pick(raw, ['last_success_at', 'last_success', 'last_sync_at'])) || undefined,
    connected: typeof raw.connected === 'boolean' ? raw.connected : undefined,
    key_configured: typeof raw.key_configured === 'boolean' ? raw.key_configured : undefined,
    key_required: typeof raw.key_required === 'boolean' ? raw.key_required : undefined,
    error: text(pick(raw, ['error', 'last_error', 'message'])) || undefined,
    url: text(raw.url) || undefined,
    official_url: text(pick(raw, ['official_url', 'custom_url', 'base_url'])) || undefined,
    cache_fallback: boolValue(pick(raw, ['cache_fallback', 'allow_cache_fallback', 'fallback_to_cache'])),
    enabled: boolValue(raw.enabled, true),
    config: { ...record(raw.config), ...(raw.priority !== undefined ? { priority: raw.priority } : {}) },
  };
}

export function normalizeCapabilities(value: unknown): Capabilities {
  const raw = record(value);
  const moduleValues = collection(raw.modules);
  const metricValues = collection(raw.metrics);
  const sourceValues = collection(raw.data_sources);
  const limitations = Array.isArray(raw.limitations)
    ? raw.limitations.map((item) => typeof item === 'string' ? item : text(record(item).message, JSON.stringify(item)))
    : [];
  return {
    companies: collection(raw.companies).map(normalizeCompany).filter((item) => item.ticker),
    modules: moduleValues.map(normalizeModule).filter((item) => item.id),
    metrics: metricValues.map((value) => {
      const base = normalizeModule(value);
      const item = record(value);
      return {
        ...base,
        group: text(pick(item, ['group', 'category'])) || undefined,
        dependencies: Array.isArray(item.dependencies) ? item.dependencies.map(String) : undefined,
      } as MetricDefinition;
    }).filter((item) => item.id),
    data_sources: sourceValues.map((item) => normalizeDataSource(item)),
    limitations,
  };
}

export function normalizeConfig(value: unknown): ResearchConfig {
  const raw = record(value);
  return {
    tickers: Array.isArray(raw.tickers) ? raw.tickers.map(String) : [],
    as_of: text(raw.as_of),
    snapshot_only: boolValue(raw.snapshot_only),
    annual_years: numberValue(raw.annual_years) ?? 3,
    quarter_limit: numberValue(raw.quarter_limit) ?? 8,
    history_days: numberValue(raw.history_days) ?? 365,
    document_window_days: numberValue(raw.document_window_days) ?? 1095,
    modules: Array.isArray(raw.modules) ? raw.modules.map(String) : [],
    metrics: Array.isArray(raw.metrics) ? raw.metrics.map(String) : [],
    custom_instructions: text(raw.custom_instructions),
    preset: raw.preset === 'deep' || raw.preset === 'quick' || raw.preset === 'standard' ? raw.preset : raw.preset === null ? null : 'quick',
    benchmark: text(raw.benchmark),
    peer: text(raw.peer),
    report_language: text(raw.report_language, 'en'),
    report_length: text(raw.report_length, 'standard'),
    report_formats: Array.isArray(raw.report_formats) ? raw.report_formats.map(String) : ['pdf', 'md'],
    data_sources: Array.isArray(raw.data_sources) ? raw.data_sources.map(String) : [],
  };
}

const runStatuses: RunStatus[] = ['queued', 'running', 'completed', 'failed', 'cancelled'];

export function normalizeRunEvent(value: unknown, index = 0): RunEvent {
  const raw = record(value);
  const details = record(pick(raw, ['details', 'payload', 'data']));
  const compact = (input: unknown) => input === undefined ? undefined : JSON.stringify(input)?.slice(0, 1600);
  const durationSeconds = numberValue(raw.duration_seconds);
  const sources = Array.isArray(raw.sources) ? raw.sources : Array.isArray(raw.source_ids) ? raw.source_ids : [];
  const failed = text(raw.status) === 'failed';
  return {
    id: text(pick(raw, ['id', 'event_id']), `event-${index}`),
    type: text(pick(raw, ['type', 'event_type', 'kind']), 'event'),
    stage: text(raw.stage) || undefined,
    status: text(raw.status) || undefined,
    timestamp: text(pick(raw, ['timestamp', 'created_at', 'time'])) || undefined,
    message: text(pick(raw, ['message', 'summary', 'current_task', 'name']), '研究事件'),
    duration_ms: numberValue(pick(raw, ['duration_ms', 'elapsed_ms'])) ?? (durationSeconds !== undefined ? durationSeconds * 1000 : undefined),
    current_task: text(raw.current_task) || undefined,
    tool_name: text(pick(raw, ['tool_name', 'tool'])) || undefined,
    input_summary: text(pick(raw, ['input_summary', 'input'])) || compact(details.arguments),
    output_summary: text(pick(raw, ['output_summary', 'output'])) || compact(details.result),
    sources: sources.map(String),
    error: text(raw.error) || text(details.error) || (failed ? text(raw.message) : '') || undefined,
    retry: numberValue(pick(raw, ['retry', 'retry_count'])) ?? numberValue(details.attempt),
    cache_hit: typeof raw.cache_hit === 'boolean' ? raw.cache_hit : undefined,
    details: pick(raw, ['details', 'payload', 'data']),
  };
}

export function normalizeRun(value: unknown): ResearchRun {
  const raw = record(value);
  const rawStatus = text(raw.status, 'unknown').toLowerCase();
  const statusText = rawStatus === 'succeeded' ? 'completed' : rawStatus === 'canceled' ? 'cancelled' : rawStatus;
  const status: RunStatus = runStatuses.includes(statusText as RunStatus) ? statusText as RunStatus : 'unknown';
  return {
    id: text(pick(raw, ['id', 'run_id'])),
    batch_id: text(raw.batch_id) || undefined,
    ticker: text(pick(raw, ['ticker', 'symbol'])).toUpperCase(),
    company_name: text(raw.company_name) || undefined,
    status,
    as_of: text(raw.as_of) || text(record(raw.config).as_of) || undefined,
    preset: text(raw.preset) || text(record(raw.config).preset) || undefined,
    created_at: text(raw.created_at) || undefined,
    started_at: text(raw.started_at) || undefined,
    completed_at: text(pick(raw, ['completed_at', 'finished_at'])) || undefined,
    updated_at: text(raw.updated_at) || undefined,
    progress: numberValue(raw.progress),
    current_stage: text(pick(raw, ['current_stage', 'stage'])) || undefined,
    current_task: text(raw.current_task) || undefined,
    error: text(raw.error) || undefined,
    stages: listPayload(raw.stages).map((item, index): RunStage => {
      const stage = record(item);
      return {
        id: text(pick(stage, ['id', 'key', 'name']), `stage-${index}`),
        name: text(pick(stage, ['name', 'label', 'title']), `Stage ${index + 1}`),
        status: text(stage.status, 'pending'),
        started_at: text(stage.started_at) || undefined,
        completed_at: text(stage.completed_at) || undefined,
        duration_ms: numberValue(pick(stage, ['duration_ms', 'elapsed_ms'])),
        current_task: text(stage.current_task) || undefined,
        progress: numberValue(stage.progress),
        error: text(stage.error) || undefined,
      };
    }),
    events: listPayload(raw.events, ['recent_events']).map(normalizeRunEvent),
    config: raw.config ? normalizeConfig(raw.config) : undefined,
    report_id: text(raw.report_id) || undefined,
    version: numberValue(raw.version),
    parent_run_id: text(pick(raw, ['parent_run_id', 'parent_id'])) || undefined,
    raw,
  };
}

export function normalizeRuns(value: unknown): ResearchRun[] {
  return listPayload(value, ['runs', 'items']).map(normalizeRun).filter((run) => run.id);
}

function normalizeMetric(value: unknown, index: number): MetricValue {
  const raw = record(value);
  const numeric = numberValue(raw.value);
  return {
    id: text(pick(raw, ['id', 'key', 'metric']), `metric-${index}`),
    label: text(pick(raw, ['label', 'name', 'metric']), `Metric ${index + 1}`),
    value: numeric ?? (typeof raw.value === 'string' ? raw.value : null),
    unit: text(pick(raw, ['unit', 'units'])) || undefined,
    period: text(pick(raw, ['period', 'as_of', 'fiscal_period'])) || undefined,
    source: text(pick(raw, ['source', 'source_id', 'citation'])) || undefined,
    change: numberValue(pick(raw, ['change', 'yoy', 'growth'])),
    reason: text(pick(raw, ['reason', 'na_reason', 'unavailable_reason'])) || undefined,
  };
}

function trendPoint(value: unknown, fallbackPeriod = ''): TrendPoint {
  if (typeof value === 'number') return { period: fallbackPeriod, value };
  const raw = record(value);
  return {
    period: text(pick(raw, ['period', 'date', 'year', 'quarter', 'fiscal_period']), fallbackPeriod),
    value: numberValue(pick(raw, ['value', 'amount', 'metric_value'])) ?? null,
    source: text(pick(raw, ['source', 'source_id'])) || undefined,
  };
}

function normalizeTrends(value: unknown, prefix: string): TrendSeries[] {
  if (Array.isArray(value)) {
    const rows = value.map(record);
    const isRowLevel = rows.length > 0 && rows.every((row) => numberValue(row.value) !== undefined || row.value === null)
      && rows.some((row) => pick(row, ['metric', 'metric_id', 'name', 'label']) !== undefined);
    if (isRowLevel) {
      const groups = new Map<string, UnknownRecord[]>();
      rows.forEach((row) => {
        const label = text(pick(row, ['metric', 'metric_id', 'name', 'label']), 'value');
        groups.set(label, [...(groups.get(label) ?? []), row]);
      });
      return [...groups.entries()].map(([label, items], index) => ({
        id: `${prefix}-${label}-${index}`,
        label: label.replaceAll('_', ' '),
        unit: text(items.find((row) => row.unit)?.unit) || undefined,
        data: items.map((row) => trendPoint(row)),
      }));
    }
    const keys = [...new Set(rows.flatMap((row) => Object.keys(row)))].filter((key) =>
      !['period', 'date', 'year', 'quarter', 'fiscal_period', 'source', 'unit'].includes(key)
      && rows.some((row) => numberValue(row[key]) !== undefined || row[key] === null),
    );
    return keys.map((key, index) => ({
      id: `${prefix}-${key}-${index}`,
      label: key.replaceAll('_', ' '),
      unit: text(rows.find((row) => row.unit)?.unit) || undefined,
      data: rows.map((row) => ({ period: text(pick(row, ['period', 'date', 'year', 'quarter', 'fiscal_period'])), value: numberValue(row[key]) ?? null, source: text(row.source) || undefined })),
    }));
  }
  const raw = record(value);
  return Object.entries(raw).map(([key, item], index) => {
    const itemRaw = record(item);
    const points = Array.isArray(item) ? item : Array.isArray(itemRaw.data) ? itemRaw.data : [];
    return {
      id: text(itemRaw.id, `${prefix}-${key}-${index}`),
      label: text(pick(itemRaw, ['label', 'name']), key.replaceAll('_', ' ')),
      unit: text(itemRaw.unit) || undefined,
      data: points.map((point) => trendPoint(point)),
    };
  }).filter((series) => series.data.length > 0);
}

function normalizeEvidence(value: unknown, index: number): Evidence {
  if (typeof value === 'string') return { id: value, title: value };
  const raw = record(value);
  return {
    id: text(pick(raw, ['id', 'evidence_id', 'citation_id', 'source_id']), `evidence-${index}`),
    title: text(pick(raw, ['title', 'name', 'source', 'document']), `Evidence ${index + 1}`),
    source: text(pick(raw, ['source', 'publisher', 'source_type'])) || undefined,
    url: text(pick(raw, ['url', 'link', 'uri'])) || undefined,
    published_at: text(pick(raw, ['published_at', 'date', 'filing_date'])) || undefined,
    period: text(pick(raw, ['period', 'fiscal_period'])) || undefined,
    excerpt: text(pick(raw, ['excerpt', 'quote', 'text', 'snippet'])) || undefined,
    locator: text(pick(raw, ['locator', 'section', 'page'])) || undefined,
  };
}

const sectionTitles: Record<string, string> = {
  executive_summary: 'Executive Summary', macro_analysis: 'Macro Analysis', industry_analysis: 'Industry & Value Chain',
  company_analysis: 'Company Analysis', financial_analysis: 'Financial Analysis', valuation_analysis: 'Valuation',
  historical_market_risk: 'Market Risk', recent_events: 'Recent Events', management_guidance: 'Management Guidance',
  future_outlook: 'Future Outlook', bull_case: 'Bull Case', bear_case: 'Bear Case', key_risks: 'Key Risks',
  cross_company: 'Cross-company Analysis', cross_company_analysis: 'Cross-company Analysis', findings: 'Research Findings',
  missing_data: 'Missing Data', limitations: 'Limitations',
};

function normalizeSection(value: unknown, key = '', index = 0): ReportSection {
  const raw = record(value);
  const id = text(pick(raw, ['id', 'key']), key || `section-${index}`);
  return {
    id,
    title: text(pick(raw, ['title', 'name', 'label']), sectionTitles[id] ?? id.replaceAll('_', ' ')),
    content: pick(raw, ['content', 'text', 'body', 'summary']) ?? value,
    citations: Array.isArray(raw.citations) ? raw.citations.map(String) : Array.isArray(raw.citation_ids) ? raw.citation_ids.map(String) : [],
  };
}

function normalizeArtifact(value: unknown, index: number): Artifact {
  if (typeof value === 'string') {
    const extension = value.split('.').pop()?.toLowerCase() ?? value;
    return { name: value, label: value, format: extension, available: true };
  }
  const raw = record(value);
  const name = text(pick(raw, ['name', 'artifact', 'filename', 'path']), `artifact-${index}`);
  return {
    name,
    label: text(pick(raw, ['label', 'title']), name),
    format: text(pick(raw, ['format', 'type']), name.split('.').pop() ?? 'file'),
    available: boolValue(raw.available, true),
    reason: text(raw.reason) || undefined,
    size: numberValue(raw.size),
  };
}

export function normalizeReport(value: unknown): ReportData {
  const raw = record(value);
  const v4 = normalizeV4Report(raw);
  if (v4) return v4;
  const sectionValues = Array.isArray(raw.sections)
    ? raw.sections.map((item, index) => normalizeSection(item, '', index))
    : Object.entries(record(raw.sections)).map(([key, item], index) => normalizeSection(item, key, index));
  const knownSectionKeys = new Set(sectionValues.map((section) => section.id));
  Object.entries(sectionTitles).forEach(([key, title]) => {
    if (!knownSectionKeys.has(key) && raw[key] !== undefined && !['executive_summary', 'findings'].includes(key)) {
      sectionValues.push({ id: key, title, content: raw[key], citations: [] });
    }
  });
  const evidence = collection(raw.evidence, ['citations', 'items']).map(normalizeEvidence);
  const metricValues = Array.isArray(raw.key_metrics)
    ? raw.key_metrics
    : Object.entries(record(raw.key_metrics)).map(([key, item]) => ({
      key,
      ...record(item),
      value: typeof item === 'object' && item !== null ? record(item).value ?? null : item,
    }));
  const artifactValues = Array.isArray(raw.artifacts)
    ? raw.artifacts
    : Object.entries(record(raw.artifacts)).map(([name, item]) => typeof item === 'string' ? item : { name, ...record(item) });
  return {
    run_id: text(pick(raw, ['run_id', 'id'])),
    ticker: text(raw.ticker).toUpperCase(),
    company_name: text(raw.company_name) || undefined,
    title: text(pick(raw, ['title', 'report_title']), `${text(raw.ticker, 'Company')} Equity Research`),
    as_of: text(raw.as_of) || undefined,
    status: text(raw.status) || undefined,
    version: numberValue(raw.version),
    executive_summary: raw.executive_summary ?? raw.summary ?? null,
    key_metrics: metricValues.map(normalizeMetric),
    annual: normalizeTrends(raw.annual ?? raw.annual_trends ?? record(raw.trends).annual, 'annual'),
    quarterly: normalizeTrends(raw.quarterly ?? raw.quarterly_trends ?? record(raw.trends).quarterly, 'quarterly'),
    market: normalizeTrends(raw.market ?? raw.market_trends, 'market'),
    valuation: raw.valuation ?? raw.valuation_analysis ?? null,
    sections: sectionValues,
    findings: raw.findings ?? null,
    evidence,
    missing: raw.missing ?? raw.missing_data ?? null,
    audit: raw.audit ?? null,
    artifacts: artifactValues.map(normalizeArtifact),
    markdown: text(pick(raw, ['markdown', 'report_markdown', 'md'])) || undefined,
    raw,
  };
}

export function normalizeTemplate(value: unknown): ResearchTemplate {
  const raw = record(value);
  return {
    id: text(pick(raw, ['id', 'template_id'])),
    name: text(raw.name, 'Untitled template'),
    description: text(raw.description) || undefined,
    config: normalizeConfig(raw.config),
    created_at: text(raw.created_at) || undefined,
    updated_at: text(raw.updated_at) || undefined,
  };
}

export function normalizeSchedule(value: unknown): Schedule {
  const raw = record(value);
  return {
    id: text(pick(raw, ['id', 'schedule_id'])),
    name: text(raw.name, 'Scheduled Research'),
    frequency: text(raw.frequency, 'weekly'),
    time: text(raw.time, '09:00'),
    timezone: text(raw.timezone, 'UTC'),
    interval_days: numberValue(raw.interval_days),
    weekday: numberValue(raw.weekday),
    day_of_month: numberValue(raw.day_of_month),
    start_date: text(raw.start_date) || undefined,
    enabled: boolValue(raw.enabled, true),
    config: normalizeConfig(raw.config),
    last_run_at: text(pick(raw, ['last_run_at', 'last_run'])) || undefined,
    next_run_at: text(pick(raw, ['next_run_at', 'next_run'])) || undefined,
    last_run_id: text(raw.last_run_id) || undefined,
    run_ids: Array.isArray(raw.run_ids) ? raw.run_ids.map(String) : listPayload(raw.history, ['runs']).map((item) => text(pick(record(item), ['id', 'run_id']))).filter(Boolean),
    run_history: listPayload(raw.history, ['runs']).map((item) => {
      const run = record(item);
      return { run_id: text(pick(run, ['run_id', 'id'])), status: text(run.status, 'unknown'), created_at: text(run.created_at) || undefined };
    }).filter((run) => run.run_id),
    created_at: text(raw.created_at) || undefined,
    error: text(raw.error) || undefined,
  };
}

export function normalizeLlmSettings(value: unknown): LlmSettings {
  const raw = record(value);
  return {
    provider: text(raw.provider, 'deepseek'),
    base_url: text(raw.base_url),
    model: text(raw.model),
    key_configured: boolValue(raw.key_configured),
    timeout: numberValue(raw.timeout),
    temperature: numberValue(raw.temperature),
  };
}

export function normalizeCopilotMessage(value: unknown, index = 0): CopilotMessage {
  const raw = record(value);
  const role = text(raw.role);
  const receipts = Array.isArray(raw.tools) ? raw.tools.map(record) : [];
  const evidenceFromTools = receipts.flatMap((receipt) => {
    const result = record(receipt.result);
    const direct = Array.isArray(result.results) ? result.results : [];
    const metricSources = (Array.isArray(result.matches) ? result.matches.map(record) : [result]).flatMap((item) =>
      (Array.isArray(item.source_ids) ? item.source_ids : []).map((sourceId) => ({
        source_id: sourceId, title: `${text(item.metric_key, text(receipt.tool, 'Research citation'))} · ${String(sourceId)}`,
      })));
    const sectionSources = (Array.isArray(result.source_ids) ? result.source_ids : []).map((sourceId) => ({
      source_id: sourceId, title: `${text(receipt.tool, 'Research citation')} · ${String(sourceId)}`,
    }));
    return [...direct, ...metricSources, ...sectionSources];
  });
  const citationValues = [...listPayload(raw.citations, ['evidence']), ...evidenceFromTools];
  const calculations = receipts.map((receipt) => ({ tool: receipt.tool, arguments: receipt.arguments, result: receipt.result }))
    .filter((item) => ['calculate_growth', 'calculate_ratio'].includes(text(item.tool)));
  return {
    id: text(pick(raw, ['id', 'message_id']), `message-${index}`),
    role: role === 'assistant' || role === 'system' ? role : 'user',
    content: text(pick(raw, ['content', 'message', 'text'])),
    created_at: text(raw.created_at) || undefined,
    citations: citationValues.map(normalizeEvidence),
    calculation: raw.calculation ?? raw.calculation_note ?? (calculations.length ? calculations : undefined),
    can_generate_version: typeof raw.can_generate_version === 'boolean' ? raw.can_generate_version : undefined,
  };
}

export function normalizeCopilotSession(value: unknown): CopilotSession {
  const raw = record(value);
  const session = record(raw.session);
  return {
    id: text(pick(raw, ['id', 'session_id'])) || text(session.session_id),
    run_id: text(raw.run_id) || text(session.run_id),
    messages: listPayload(raw.messages).map(normalizeCopilotMessage),
    created_at: text(raw.created_at) || text(session.created_at) || undefined,
    updated_at: text(raw.updated_at) || text(session.updated_at) || undefined,
  };
}

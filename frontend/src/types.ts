export type UnknownRecord = Record<string, unknown>;
export type Availability = 'available' | 'conditional' | 'unavailable';
export type RunStatus = 'queued' | 'running' | 'completed' | 'failed' | 'cancelled' | 'unknown';

export interface Company {
  ticker: string;
  name: string;
  exchange?: string;
  currency?: string;
  available: boolean;
  reason?: string;
}

export interface ModuleDefinition {
  id: string;
  name: string;
  description?: string;
  status: Availability;
  reason?: string;
}

export interface MetricDefinition extends ModuleDefinition {
  group?: string;
  dependencies?: string[];
}

export interface DataSource {
  id: string;
  name: string;
  type: string;
  status: string;
  coverage?: string;
  last_success_at?: string;
  connected?: boolean;
  key_configured?: boolean;
  key_required?: boolean;
  error?: string;
  url?: string;
  official_url?: string;
  cache_fallback: boolean;
  enabled: boolean;
  config?: UnknownRecord;
}

export interface Capabilities {
  companies: Company[];
  modules: ModuleDefinition[];
  metrics: MetricDefinition[];
  data_sources: DataSource[];
  limitations: string[];
}

export interface ResearchConfig {
  tickers: string[];
  as_of: string;
  snapshot_only: boolean;
  annual_years: number;
  quarter_limit: number;
  history_days: number;
  document_window_days: number;
  modules: string[];
  metrics: string[];
  custom_instructions: string;
  preset: 'quick' | 'deep' | 'standard' | null;
  benchmark: string;
  peer: string;
  report_language: string;
  report_length: string;
  report_formats: string[];
  data_sources: string[];
}

export interface ResearchTemplate {
  id: string;
  name: string;
  description?: string;
  config: ResearchConfig;
  created_at?: string;
  updated_at?: string;
}

export interface RunEvent {
  id: string;
  type: string;
  stage?: string;
  status?: string;
  timestamp?: string;
  message: string;
  duration_ms?: number;
  current_task?: string;
  tool_name?: string;
  input_summary?: string;
  output_summary?: string;
  sources: string[];
  error?: string;
  retry?: number;
  cache_hit?: boolean;
  details?: unknown;
}

export interface RunStage {
  id: string;
  name: string;
  status: string;
  started_at?: string;
  completed_at?: string;
  duration_ms?: number;
  current_task?: string;
  progress?: number;
  error?: string;
}

export interface ResearchRun {
  id: string;
  batch_id?: string;
  ticker: string;
  company_name?: string;
  status: RunStatus;
  as_of?: string;
  preset?: string;
  created_at?: string;
  started_at?: string;
  completed_at?: string;
  updated_at?: string;
  progress?: number;
  current_stage?: string;
  current_task?: string;
  error?: string;
  stages: RunStage[];
  events: RunEvent[];
  config?: ResearchConfig;
  report_id?: string;
  version?: number;
  parent_run_id?: string;
  raw: UnknownRecord;
}

export interface MetricValue {
  id: string;
  label: string;
  value: number | string | null;
  unit?: string;
  period?: string;
  source?: string;
  change?: number;
  reason?: string;
}

export interface TrendPoint {
  period: string;
  value: number | null;
  source?: string;
}

export interface TrendSeries {
  id: string;
  label: string;
  unit?: string;
  data: TrendPoint[];
}

export interface Evidence {
  id: string;
  title: string;
  source?: string;
  url?: string;
  published_at?: string;
  period?: string;
  excerpt?: string;
  locator?: string;
}

export interface ReportSection {
  id: string;
  title: string;
  content: unknown;
  citations: string[];
}

export interface Artifact {
  name: string;
  label: string;
  format: string;
  available: boolean;
  reason?: string;
  size?: number;
}

export interface ReportData {
  run_id: string;
  ticker: string;
  company_name?: string;
  title: string;
  as_of?: string;
  status?: string;
  version?: number;
  executive_summary: unknown;
  key_metrics: MetricValue[];
  annual: TrendSeries[];
  quarterly: TrendSeries[];
  market: TrendSeries[];
  valuation: unknown;
  sections: ReportSection[];
  findings: unknown;
  evidence: Evidence[];
  missing: unknown;
  audit: unknown;
  artifacts: Artifact[];
  markdown?: string;
  raw: UnknownRecord;
}

export interface Schedule {
  id: string;
  name: string;
  frequency: string;
  time: string;
  timezone: string;
  interval_days?: number;
  weekday?: number;
  day_of_month?: number;
  start_date?: string;
  enabled: boolean;
  config: ResearchConfig;
  last_run_at?: string;
  next_run_at?: string;
  last_run_id?: string;
  run_ids: string[];
  run_history: { run_id: string; status: string; created_at?: string }[];
  created_at?: string;
  error?: string;
}

export interface LlmSettings {
  provider: string;
  base_url: string;
  model: string;
  key_configured: boolean;
  timeout?: number;
  temperature?: number;
}

export interface CopilotMessage {
  id: string;
  role: 'user' | 'assistant' | 'system';
  content: string;
  created_at?: string;
  citations: Evidence[];
  calculation?: unknown;
  can_generate_version?: boolean;
}

export interface CopilotSession {
  id: string;
  run_id: string;
  messages: CopilotMessage[];
  created_at?: string;
  updated_at?: string;
}

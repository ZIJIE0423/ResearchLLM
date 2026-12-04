import { api } from './client';
import {
  listPayload, normalizeCapabilities, normalizeCompany, normalizeConfig, normalizeCopilotSession,
  normalizeDataSource, normalizeLlmSettings, normalizeReport, normalizeRun, normalizeRuns,
  normalizeSchedule, normalizeTemplate, record, text,
} from './adapters';
import type {
  Capabilities, Company, CopilotSession, DataSource, LlmSettings, ReportData,
  ResearchConfig, ResearchRun, ResearchTemplate, Schedule, UnknownRecord,
} from '../types';

export const researchApi = {
  capabilities: async (): Promise<Capabilities> => normalizeCapabilities(await api.get('/api/capabilities')),

  searchCompanies: async (query: string): Promise<Company[]> => {
    const result = await api.get<unknown>(`/api/companies/search?q=${encodeURIComponent(query)}`);
    return listPayload(result, ['companies', 'items', 'results']).map(normalizeCompany).filter((company) => company.ticker);
  },

  createResearch: async (config: ResearchConfig): Promise<{ runs: ResearchRun[]; batch_id?: string }> => {
    const result = await api.post<unknown>('/api/research', { config });
    return { runs: normalizeRuns(record(result).runs), batch_id: text(record(result).batch_id) || undefined };
  },

  runs: async (): Promise<ResearchRun[]> => normalizeRuns(await api.get('/api/runs')),

  run: async (id: string): Promise<ResearchRun> => {
    const result = await api.get<unknown>(`/api/runs/${encodeURIComponent(id)}`);
    return normalizeRun(record(result).run ?? result);
  },

  cancelRun: (id: string) => api.post(`/api/runs/${encodeURIComponent(id)}/cancel`),

  report: async (id: string): Promise<ReportData> => {
    const result = await api.get<unknown>(`/api/runs/${encodeURIComponent(id)}/report`);
    const report = normalizeReport(record(result).report ?? result);
    return { ...report, run_id: report.run_id || id };
  },

  createVersion: async (id: string, instructions = ''): Promise<ResearchRun> => {
    const result = await api.post<unknown>(`/api/runs/${encodeURIComponent(id)}/versions`, { overrides: instructions ? { custom_instructions: instructions } : {} });
    return normalizeRun(record(result).run ?? result);
  },

  templates: async (): Promise<ResearchTemplate[]> => listPayload(await api.get('/api/templates'), ['templates', 'items']).map(normalizeTemplate),

  createTemplate: async (name: string, config: ResearchConfig, description = ''): Promise<ResearchTemplate> => {
    const result = await api.post<unknown>('/api/templates', { name, description, config });
    return normalizeTemplate(record(result).template ?? result);
  },

  updateTemplate: async (id: string, name: string, config: ResearchConfig, description = ''): Promise<ResearchTemplate> => {
    const result = await api.put<unknown>(`/api/templates/${encodeURIComponent(id)}`, { name, description, config });
    return normalizeTemplate(record(result).template ?? result);
  },

  deleteTemplate: (id: string) => api.delete(`/api/templates/${encodeURIComponent(id)}`),

  schedules: async (): Promise<Schedule[]> => listPayload(await api.get('/api/schedules'), ['schedules', 'items']).map(normalizeSchedule),

  createSchedule: async (payload: UnknownRecord): Promise<Schedule> => {
    const result = await api.post<unknown>('/api/schedules', payload);
    return normalizeSchedule(record(result).schedule ?? result);
  },

  updateSchedule: async (id: string, payload: UnknownRecord): Promise<Schedule> => {
    const result = await api.put<unknown>(`/api/schedules/${encodeURIComponent(id)}`, payload);
    return normalizeSchedule(record(result).schedule ?? result);
  },

  deleteSchedule: (id: string) => api.delete(`/api/schedules/${encodeURIComponent(id)}`),

  compareReports: (left: string, right: string) =>
    api.get<unknown>(`/api/reports/compare?left=${encodeURIComponent(left)}&right=${encodeURIComponent(right)}`),

  llmSettings: async (): Promise<LlmSettings> => {
    const result = await api.get<unknown>('/api/settings/llm');
    return normalizeLlmSettings(record(result).settings ?? result);
  },

  saveLlmSettings: async (settings: UnknownRecord): Promise<LlmSettings> => {
    const result = await api.put<unknown>('/api/settings/llm', settings);
    return normalizeLlmSettings(record(result).settings ?? result);
  },

  testLlmSettings: (settings: UnknownRecord) => api.post<unknown>('/api/settings/llm/test', settings),

  copilotSession: async (runId: string, sessionId: string): Promise<CopilotSession> =>
    normalizeCopilotSession(await api.get<unknown>(`/api/copilot/${encodeURIComponent(runId)}/sessions/${encodeURIComponent(sessionId)}`)),

  sendCopilotMessage: async (runId: string, sessionId: string, message: string): Promise<CopilotSession> => {
    const result = await api.post<unknown>(`/api/copilot/${encodeURIComponent(runId)}/messages`, { session_id: sessionId, message });
    return normalizeCopilotSession(record(result).session ?? result);
  },

  dataSources: async (): Promise<DataSource[]> => {
    const result = await api.get<unknown>('/api/data-sources');
    if (Array.isArray(result)) return result.map((item) => normalizeDataSource(item));
    const raw = record(result);
    const values = Array.isArray(raw.data_sources)
      ? raw.data_sources
      : Array.isArray(raw.items) ? raw.items
        : Object.entries(raw).map(([id, source]) => ({ id, ...record(source) }));
    return values.map((item) => normalizeDataSource(item));
  },

  updateDataSource: async (source: DataSource, details: UnknownRecord): Promise<DataSource> =>
    normalizeDataSource(await api.put(`/api/data-sources/${encodeURIComponent(source.id)}`, details)),

  uploadDataSourceFile: (_sourceId: string, file: File, metadata: UnknownRecord) =>
    api.upload<unknown>('/api/filings/upload', file, Object.fromEntries(Object.entries(metadata).map(([key, value]) => [key, String(value ?? '')]))),
};

export function configFromUnknown(value: unknown): ResearchConfig {
  return normalizeConfig(value);
}

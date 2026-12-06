export const DEMO_RUN_ID = 'run_68d0ddf11f4b4b9987f4357b9e87769a';
export const DEMO_NVDA_HISTORY_ID = 'history_20261204T060843913221Z_NVDA';
export const DEMO_MSFT_HISTORY_ID = 'history_20261204T060843910235Z_MSFT';

const base = import.meta.env.BASE_URL;

async function load<T>(path: string): Promise<T> {
  const response = await fetch(`${base}demo/${path}`);
  if (!response.ok) throw new Error(`静态演示数据加载失败（HTTP ${response.status}）。`);
  return await response.json() as T;
}

function readOnly(): never {
  throw new Error('当前为真实历史运行快照：可以浏览、筛选和下载样例，但不会创建研究、修改设置或调用模型。');
}

/** Serve only curated GET requests. Mutations never fall through to a fake success response. */
export async function demoRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method ?? 'GET').toUpperCase();
  if (method !== 'GET') readOnly();

  if (path === '/api/capabilities') return load<T>('capabilities.json');
  if (path === '/api/runs') return load<T>('runs.json');
  if (path === '/api/templates') return load<T>('templates.json');
  if (path === '/api/schedules') return load<T>('schedules.json');
  if (path === '/api/data-sources') return load<T>('data-sources.json');
  if (path === '/api/settings/llm') return load<T>('llm-settings.json');

  if (path.startsWith('/api/companies/search')) {
    const capabilities = await load<{ companies: Record<string, unknown>[] }>('capabilities.json');
    const query = new URLSearchParams(path.split('?')[1] ?? '').get('q')?.toLowerCase() ?? '';
    const results = capabilities.companies.filter((company) =>
      String(company.ticker).toLowerCase().includes(query) || String(company.name).toLowerCase().includes(query));
    return { results } as T;
  }

  const report = path.match(/^\/api\/runs\/([^/]+)\/report$/);
  if (report) return load<T>(`reports/${encodeURIComponent(decodeURIComponent(report[1]))}.json`);
  const run = path.match(/^\/api\/runs\/([^/]+)$/);
  if (run) return load<T>(`runs/${encodeURIComponent(decodeURIComponent(run[1]))}.json`);

  const copilot = path.match(/^\/api\/copilot\/([^/]+)\/sessions\/([^/]+)$/);
  if (copilot) {
    const runId = decodeURIComponent(copilot[1]);
    if (runId === DEMO_RUN_ID) return load<T>(`copilot/${DEMO_RUN_ID}.json`);
    return {
      session: { run_id: runId, session_id: decodeURIComponent(copilot[2]) }, messages: [],
    } as T;
  }

  if (path.startsWith('/api/reports/compare')) {
    const params = new URLSearchParams(path.split('?')[1] ?? '');
    const left = params.get('left') ?? '';
    const right = params.get('right') ?? '';
    return load<T>(`compare/${encodeURIComponent(left)}--${encodeURIComponent(right)}.json`);
  }
  throw new Error('该接口不在静态快照范围内；连接独立后端后可使用完整功能。');
}

export function demoArtifactUrl(runId: string, artifact: string): string {
  return `${base}demo/artifacts/${encodeURIComponent(runId)}/${encodeURIComponent(artifact)}`;
}

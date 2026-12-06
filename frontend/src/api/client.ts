import { demoArtifactUrl, demoRequest } from './demo';

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/+$/, '');
export const STATIC_DEMO = import.meta.env.VITE_STATIC_PREVIEW === 'true' && !API_BASE_URL;

export function apiUrl(path: string): string {
  return `${API_BASE_URL}${path}`;
}

export class ApiError extends Error {
  status: number;
  details?: unknown;

  constructor(message: string, status: number, details?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.details = details;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  if (STATIC_DEMO) return demoRequest<T>(path, init);
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  let response: Response;
  try {
    response = await fetch(apiUrl(path), { ...init, headers });
  } catch (error) {
    throw new ApiError(
      `无法连接研究服务。请检查网络或稍后重试；本地开发时请确认后端已启动。${error instanceof Error ? ` ${error.message}` : ''}`,
      0,
    );
  }

  const contentType = response.headers.get('content-type') ?? '';
  const payload = contentType.includes('application/json')
    ? await response.json()
    : await response.text();

  if (!response.ok) {
    const staticOffline = STATIC_DEMO;
    const detail = staticOffline
      ? '当前为 GitHub Pages 静态预览，尚未连接独立后端 API；实时研究和历史数据不可用。'
      : contentType.includes('text/html')
        ? `研究服务返回了网页而非 API 数据（HTTP ${response.status}），请检查 VITE_API_BASE_URL 配置。`
        : typeof payload === 'object' && payload !== null
          ? (payload as Record<string, unknown>).detail ?? (payload as Record<string, unknown>).message
          : payload;
    throw new ApiError(
      typeof detail === 'string' ? detail : `请求失败（HTTP ${response.status}）`,
      response.status,
      staticOffline ? undefined : payload,
    );
  }
  return payload as T;
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body?: unknown) => request<T>(path, {
    method: 'POST',
    body: body instanceof FormData ? body : JSON.stringify(body ?? {}),
  }),
  put: <T>(path: string, body: unknown) => request<T>(path, {
    method: 'PUT',
    body: JSON.stringify(body),
  }),
  delete: <T>(path: string) => request<T>(path, { method: 'DELETE' }),
  upload: <T>(path: string, file: File, fields: Record<string, string> = {}) => {
    const body = new FormData();
    body.append('file', file);
    Object.entries(fields).forEach(([key, value]) => body.append(key, value));
    return request<T>(path, { method: 'POST', body });
  },
};

export function artifactUrl(runId: string, artifact: string): string {
  return STATIC_DEMO ? demoArtifactUrl(runId, artifact) : apiUrl(`/api/runs/${encodeURIComponent(runId)}/artifacts/${encodeURIComponent(artifact)}`);
}

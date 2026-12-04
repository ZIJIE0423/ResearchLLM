export function formatDateTime(value?: string | number | null): string {
  if (value === undefined || value === null || value === '') return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', hour12: false,
  }).format(date);
}

export function formatDuration(milliseconds?: number | null): string {
  if (milliseconds === undefined || milliseconds === null || !Number.isFinite(milliseconds)) return '—';
  if (milliseconds < 1000) return `${Math.round(milliseconds)} ms`;
  const seconds = milliseconds / 1000;
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  const minutes = Math.floor(seconds / 60);
  return `${minutes} min ${Math.round(seconds % 60)} s`;
}

export function formatValue(value: unknown, unit?: string): string {
  if (value === undefined || value === null || value === '') return 'N/A';
  if (typeof value === 'number') {
    if (unit === 'ratio' || unit === '%') return `${new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 2 }).format(unit === 'ratio' ? value * 100 : value)}%`;
    if (unit === 'pp') return `${new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 2 }).format(value * 100)} pp`;
    if (unit === 'multiple') return `${new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 2 }).format(value)}x`;
    if (unit === 'USD/share') return `$${new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 2 }).format(value)}`;
    if (unit === 'USD' || unit === 'shares') {
      const scaled = Math.abs(value) >= 1e9 ? value / 1e9 : Math.abs(value) >= 1e6 ? value / 1e6 : value;
      const suffix = Math.abs(value) >= 1e9 ? 'bn' : Math.abs(value) >= 1e6 ? 'mn' : '';
      return `${new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 2 }).format(scaled)}${suffix ? ` ${suffix}` : ''} ${unit}`;
    }
    const formatted = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 2 }).format(value);
    return unit ? `${formatted} ${unit}` : formatted;
  }
  return `${String(value)}${unit && !String(value).includes(unit) ? ` ${unit}` : ''}`;
}

export function statusLabel(status?: string): string {
  const labels: Record<string, string> = {
    queued: '排队中', running: '运行中', completed: '已完成', failed: '失败',
    cancelled: '已取消', pending: '等待中', skipped: '已跳过', active: '运行中',
    success: '成功', healthy: '正常', degraded: '降级', unavailable: '不可用',
    connected: '已连接', disconnected: '未连接', unverified: '未验证', requires_configuration: '待配置',
    disabled: '已停用', unknown: '未知',
  };
  return labels[status ?? ''] ?? status ?? '未知';
}

export function availabilityLabel(status: string): string {
  return ({ available: '已实现', conditional: '条件可用', unavailable: '未实现' } as Record<string, string>)[status] ?? status;
}

export function toLocalDate(): string {
  const now = new Date();
  const offset = now.getTimezoneOffset() * 60_000;
  return new Date(now.getTime() - offset).toISOString().slice(0, 10);
}

export function downloadText(filename: string, content: string, type = 'text/plain;charset=utf-8'): void {
  const blob = new Blob([content], { type });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}

export function displayJson(value: unknown): string {
  return JSON.stringify(value, null, 2) ?? String(value);
}

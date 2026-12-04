import type { ButtonHTMLAttributes, HTMLAttributes, ReactNode } from 'react';
import { AlertCircle, CheckCircle2, Inbox, LoaderCircle, RefreshCw, X } from 'lucide-react';
import { displayJson, statusLabel } from '../utils/format';

export function Button({ children, variant = 'primary', size = 'md', loading, icon, className = '', disabled, ...props }: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'primary' | 'secondary' | 'ghost' | 'danger';
  size?: 'sm' | 'md';
  loading?: boolean;
  icon?: ReactNode;
}) {
  return <button className={`button button-${variant} button-${size} ${className}`} disabled={disabled || loading} {...props}>
    {loading ? <LoaderCircle size={15} className="spin" /> : icon}{children}
  </button>;
}

export function IconButton({ label, children, className = '', ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { label: string; children: ReactNode }) {
  return <button className={`icon-button ${className}`} aria-label={label} title={label} {...props}>{children}</button>;
}

export function StatusBadge({ status, label }: { status?: string; label?: string }) {
  return <span className={`status-badge status-${status ?? 'unknown'}`}><span className="status-dot" />{label ?? statusLabel(status)}</span>;
}

export function Card({ children, className = '', ...props }: HTMLAttributes<HTMLDivElement>) {
  return <section className={`card ${className}`} {...props}>{children}</section>;
}

export function SectionHeader({ title, description, action, eyebrow }: { title: string; description?: string; action?: ReactNode; eyebrow?: string }) {
  return <div className="section-header">
    <div>{eyebrow && <div className="eyebrow">{eyebrow}</div>}<h2>{title}</h2>{description && <p>{description}</p>}</div>
    {action && <div className="section-actions">{action}</div>}
  </div>;
}

export function PageHeader({ title, description, actions, eyebrow }: { title: string; description: string; actions?: ReactNode; eyebrow?: string }) {
  return <header className="page-header">
    <div>{eyebrow && <div className="eyebrow">{eyebrow}</div>}<h1>{title}</h1><p>{description}</p></div>
    {actions && <div className="page-actions">{actions}</div>}
  </header>;
}

export function LoadingState({ label = '正在加载研究数据…', compact = false }: { label?: string; compact?: boolean }) {
  return <div className={`state-panel loading-state ${compact ? 'compact' : ''}`} role="status"><LoaderCircle className="spin" size={22} /><span>{label}</span></div>;
}

export function ErrorState({ error, onRetry, compact = false }: { error: Error | string; onRetry?: () => void; compact?: boolean }) {
  return <div className={`state-panel error-state ${compact ? 'compact' : ''}`} role="alert">
    <AlertCircle size={22} />
    <div><strong>数据加载失败</strong><p>{typeof error === 'string' ? error : error.message}</p></div>
    {onRetry && <Button variant="secondary" size="sm" icon={<RefreshCw size={14} />} onClick={onRetry}>重试</Button>}
  </div>;
}

export function EmptyState({ title, description, action, icon }: { title: string; description: string; action?: ReactNode; icon?: ReactNode }) {
  return <div className="state-panel empty-state">{icon ?? <Inbox size={28} />}<strong>{title}</strong><p>{description}</p>{action}</div>;
}

export function Notice({ children, tone = 'info', title }: { children: ReactNode; tone?: 'info' | 'warning' | 'error' | 'success'; title?: string }) {
  return <div className={`notice notice-${tone}`}>{tone === 'success' ? <CheckCircle2 size={17} /> : <AlertCircle size={17} />}<div>{title && <strong>{title}</strong>}<div>{children}</div></div></div>;
}

export function Field({ label, hint, required, children, className = '' }: { label: string; hint?: string; required?: boolean; children: ReactNode; className?: string }) {
  return <label className={`field ${className}`}><span className="field-label">{label}{required && <span className="required">*</span>}</span>{children}{hint && <span className="field-hint">{hint}</span>}</label>;
}

export function Modal({ title, description, children, onClose, wide = false }: { title: string; description?: string; children: ReactNode; onClose: () => void; wide?: boolean }) {
  return <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
    <div className={`modal ${wide ? 'modal-wide' : ''}`} role="dialog" aria-modal="true" aria-label={title}>
      <div className="modal-header"><div><h2>{title}</h2>{description && <p>{description}</p>}</div><IconButton label="关闭" onClick={onClose}><X size={19} /></IconButton></div>
      <div className="modal-body">{children}</div>
    </div>
  </div>;
}

export function DataContent({ value, empty = '暂无内容' }: { value: unknown; empty?: string }) {
  if (value === null || value === undefined || value === '') return <p className="muted">{empty}</p>;
  if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') {
    return <div className="prose">{String(value).split(/\n{2,}|\n/).filter(Boolean).map((paragraph, index) => <p key={index}>{paragraph}</p>)}</div>;
  }
  if (Array.isArray(value)) {
    if (!value.length) return <p className="muted">{empty}</p>;
    return <ul className="content-list">{value.map((item, index) => <li key={index}>{typeof item === 'object' && item !== null ? <DataContent value={item} /> : String(item)}</li>)}</ul>;
  }
  const entries = Object.entries(value as Record<string, unknown>);
  if (!entries.length) return <p className="muted">{empty}</p>;
  const simple = entries.every(([, item]) => item === null || ['string', 'number', 'boolean'].includes(typeof item));
  if (simple) return <dl className="data-list">{entries.map(([key, item]) => <div key={key}><dt>{key.replaceAll('_', ' ')}</dt><dd>{item === null || item === '' ? 'N/A' : String(item)}</dd></div>)}</dl>;
  return <div className="nested-content">{entries.map(([key, item]) => <div key={key}><h4>{key.replaceAll('_', ' ')}</h4><DataContent value={item} /></div>)}</div>;
}

export function JsonPreview({ value }: { value: unknown }) {
  return <pre className="json-preview">{displayJson(value)}</pre>;
}

export function Tabs({ items, value, onChange, label }: { items: { id: string; label: string; count?: number }[]; value: string; onChange: (id: string) => void; label: string }) {
  return <div className="tabs" role="tablist" aria-label={label}>{items.map((item) => <button key={item.id} role="tab" aria-selected={value === item.id} className={value === item.id ? 'active' : ''} onClick={() => onChange(item.id)}>{item.label}{item.count !== undefined && <span>{item.count}</span>}</button>)}</div>;
}

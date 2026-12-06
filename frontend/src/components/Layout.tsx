import { createContext, useContext, useState } from 'react';
import { NavLink, Link, Outlet, useLocation } from 'react-router-dom';
import {
  Activity, BarChart3, Bot, CalendarClock, ChevronRight, Database, FileText,
  Menu, PlusSquare, Settings, ShieldCheck, X,
} from 'lucide-react';
import { researchApi } from '../api';
import { STATIC_DEMO } from '../api/client';
import { DEMO_RUN_ID } from '../api/demo';
import { useAsync } from '../api/hooks';
import type { Capabilities } from '../types';
import { IconButton } from './ui';

interface WorkspaceContextValue {
  capabilities: Capabilities | null;
  loading: boolean;
  error: Error | null;
  refreshCapabilities: () => Promise<Capabilities | null>;
}

const WorkspaceContext = createContext<WorkspaceContextValue>({ capabilities: null, loading: true, error: null, refreshCapabilities: async () => null });
export const useWorkspace = () => useContext(WorkspaceContext);

const navItems = [
  { to: '/research/new', label: 'New Research', caption: '新建研究', icon: PlusSquare },
  { to: '/monitor', label: 'Agent Monitor', caption: '运行监控', icon: Activity },
  { to: '/reports', label: 'Research Reports', caption: '研究报告', icon: FileText },
  { to: '/copilot', label: 'Research Copilot', caption: '研究助手', icon: Bot },
  { to: '/schedules', label: 'Scheduled Research', caption: '定期研究', icon: CalendarClock },
  { to: '/data-sources', label: 'Data Sources', caption: '数据源', icon: Database },
  { to: '/settings', label: 'Settings', caption: '系统设置', icon: Settings },
];

const pageTitles: Record<string, string> = Object.fromEntries(navItems.map((item) => [item.to, item.label]));

export default function Layout() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();
  const { data, loading, error, reload } = useAsync(researchApi.capabilities, []);
  const basePath = `/${location.pathname.split('/').slice(1, 3).join('/')}`;
  const title = pageTitles[location.pathname] ?? pageTitles[basePath] ?? (location.pathname.startsWith('/reports') ? 'Research Reports' : 'Workspace');

  return <WorkspaceContext.Provider value={{ capabilities: data, loading, error, refreshCapabilities: reload }}>
    <div className="app-shell">
      {mobileOpen && <button className="sidebar-scrim" aria-label="关闭导航" onClick={() => setMobileOpen(false)} />}
      <aside className={`sidebar ${mobileOpen ? 'mobile-open' : ''}`}>
        <div className="brand">
          <div className="brand-mark"><BarChart3 size={22} strokeWidth={2.2} /></div>
          <div><strong>Equity Research</strong><span>AGENT WORKSPACE</span></div>
          <IconButton label="关闭导航" className="mobile-close" onClick={() => setMobileOpen(false)}><X size={18} /></IconButton>
        </div>
        <div className="nav-label">WORKSPACE</div>
        <nav className="main-nav">{navItems.map(({ to, label, caption, icon: Icon }) => <NavLink key={to} to={to} onClick={() => setMobileOpen(false)} className={({ isActive }) => isActive ? 'active' : ''}>
          <Icon size={18} /><span><strong>{label}</strong><small>{caption}</small></span><ChevronRight className="nav-chevron" size={14} />
        </NavLink>)}</nav>
        <div className="sidebar-foot">
          <div className="trust-note"><ShieldCheck size={18} /><div><strong>Evidence-first</strong><span>可追溯研究，非投资建议</span></div></div>
          <div className="connection-row"><span className={`connection-dot ${error && !STATIC_DEMO ? 'offline' : ''}`} /><span>{STATIC_DEMO ? '真实运行快照 · 只读演示' : loading ? '正在连接研究服务' : error ? '研究服务未连接' : '研究服务已连接'}</span></div>
        </div>
      </aside>
      <div className="main-column">
        <header className="topbar">
          <div className="topbar-left"><IconButton label="打开导航" className="mobile-menu" onClick={() => setMobileOpen(true)}><Menu size={20} /></IconButton><span className="topbar-section">Research Workspace</span><ChevronRight size={13} /><strong>{title}</strong></div>
          <div className="topbar-right"><span className="env-badge">{STATIC_DEMO ? 'DEMO SNAPSHOT' : 'RESEARCH'}</span><span className="topbar-divider" /><span className="api-label"><span className={`connection-dot ${error && !STATIC_DEMO ? 'offline' : ''}`} />{STATIC_DEMO ? 'Sample Ready' : `API ${error ? 'Offline' : 'Online'}`}</span></div>
        </header>
        {STATIC_DEMO && <div className="static-preview-notice demo-notice" role="status">
          <div><strong>交互式产品样例 · 真实历史运行快照</strong><span>3 份真实报告可浏览；不会发起新研究或调用模型。披露原文已裁剪，数据截至 2026-12-03。</span></div>
          <nav aria-label="样例快捷入口"><Link to={`/reports/${DEMO_RUN_ID}`}>完整报告</Link><Link to={`/monitor/${DEMO_RUN_ID}`}>七阶段全流程</Link><Link to={`/copilot/${DEMO_RUN_ID}`}>Copilot 问答</Link><Link to="/research/new">研究配置</Link></nav>
        </div>}
        <main className="page-content"><Outlet /></main>
        <footer className="app-footer">Equity Research Agent · 所有结论需结合原始披露独立核验 <span>数据截至各报告 as-of date</span></footer>
      </div>
    </div>
  </WorkspaceContext.Provider>;
}

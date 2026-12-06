import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  Activity, AlertTriangle, ArrowRight, Check, ChevronDown, ChevronRight, Circle,
  Clock3, Database, ExternalLink, ListFilter, LoaderCircle, Plus, RefreshCw,
  RotateCcw, Square, Terminal, Wrench, XCircle,
} from 'lucide-react';
import { researchApi } from '../api';
import { normalizeRunEvent } from '../api/adapters';
import { apiUrl, STATIC_DEMO } from '../api/client';
import { useAsync } from '../api/hooks';
import { Button, Card, EmptyState, ErrorState, LoadingState, Notice, PageHeader, StatusBadge, Tabs } from '../components/ui';
import type { ResearchRun, RunEvent } from '../types';
import { formatDateTime, formatDuration } from '../utils/format';

const stages = [
  { id: 'research_planning', name: 'Research Planning', caption: '研究计划' },
  { id: 'data_collection', name: 'Data Collection', caption: '数据采集' },
  { id: 'evidence_extraction', name: 'Evidence Extraction', caption: '证据提取' },
  { id: 'financial_calculation', name: 'Financial Calculation', caption: '财务计算' },
  { id: 'research_analysis', name: 'Research Analysis', caption: '研究分析' },
  { id: 'review_and_self_reflection', name: 'Review and Self-reflection', caption: '复核与自反思' },
  { id: 'report_generation', name: 'Report Generation', caption: '报告生成' },
];

function stageStatus(run: ResearchRun, id: string, name: string, index: number) {
  const normalize = (value: string) => value.toLowerCase().replace(/[^a-z0-9]/g, '');
  const serverStage = run.stages.find((stage) => normalize(stage.id) === normalize(id))
    ?? run.stages.find((stage) => {
      const stageName = normalize(stage.name);
      return stageName === normalize(name) || stageName === normalize(id);
    }) ?? run.stages[index];
  if (serverStage) return { ...serverStage, name };
  const current = normalize(run.current_stage ?? '');
  if (current && (current === normalize(id) || current.includes(normalize(name.split(' ')[0])))) {
    return { id, name, status: run.status === 'running' ? 'running' : run.status, current_task: run.current_task };
  }
  return { id, name, status: 'pending' };
}

function StageIcon({ status }: { status: string }) {
  if (status === 'completed' || status === 'success') return <Check size={16} />;
  if (status === 'failed') return <XCircle size={16} />;
  if (status === 'running' || status === 'active') return <LoaderCircle size={16} className="spin" />;
  return <Circle size={13} />;
}

function EventRow({ event }: { event: RunEvent }) {
  const [expanded, setExpanded] = useState(false);
  const hasDetails = event.tool_name || event.input_summary || event.output_summary || event.sources.length || event.error || event.details !== undefined;
  return <div className={`event-row ${event.error ? 'event-error' : ''}`}>
    <button className="event-summary" onClick={() => hasDetails && setExpanded(!expanded)} disabled={!hasDetails}>
      <span className={`event-icon ${event.tool_name ? 'tool' : ''}`}>{event.error ? <AlertTriangle size={16} /> : event.tool_name ? <Wrench size={15} /> : <Terminal size={15} />}</span>
      <span className="event-main"><span><strong>{event.message}</strong><StatusBadge status={event.status ?? event.type} label={event.status ? undefined : event.type.replaceAll('_', ' ')} /></span><small>{formatDateTime(event.timestamp)}{event.stage ? ` · ${event.stage}` : ''}{event.tool_name ? ` · ${event.tool_name}` : ''}</small></span>
      <span className="event-meta">{event.cache_hit !== undefined && <em className={event.cache_hit ? 'cache-hit' : ''}>{event.cache_hit ? 'CACHE HIT' : 'LIVE'}</em>}{event.retry !== undefined && event.retry > 0 && <em className="retry-tag"><RotateCcw size={11} /> Retry {event.retry}</em>}{event.duration_ms !== undefined && <em>{formatDuration(event.duration_ms)}</em>}{hasDetails && (expanded ? <ChevronDown size={16} /> : <ChevronRight size={16} />)}</span>
    </button>
    {expanded && <div className="event-details"><dl>{event.current_task && <div><dt>Current task</dt><dd>{event.current_task}</dd></div>}{event.tool_name && <div><dt>Tool</dt><dd><code>{event.tool_name}</code></dd></div>}{event.input_summary && <div><dt>Input summary</dt><dd>{event.input_summary}</dd></div>}{event.output_summary && <div><dt>Output summary</dt><dd>{event.output_summary}</dd></div>}{event.error && <div><dt>Error</dt><dd className="error-text">{event.error}</dd></div>}{event.sources.length > 0 && <div><dt>Sources</dt><dd>{event.sources.map((source) => <span className="source-tag" key={source}><Database size={12} />{source}</span>)}</dd></div>}</dl>{event.details !== undefined && <details><summary>查看原始事件数据</summary><pre>{JSON.stringify(event.details, null, 2)}</pre></details>}</div>}
  </div>;
}

export default function AgentMonitor() {
  const { runId } = useParams();
  const navigate = useNavigate();
  const runsState = useAsync(researchApi.runs, []);
  const [selectedId, setSelectedId] = useState(runId ?? '');
  const [eventFilter, setEventFilter] = useState('all');
  const [streamState, setStreamState] = useState<'connecting' | 'live' | 'closed'>('closed');
  const [cancelling, setCancelling] = useState(false);
  const [actionError, setActionError] = useState('');
  const detailState = useAsync(() => selectedId ? researchApi.run(selectedId) : Promise.resolve(null), [selectedId]);

  useEffect(() => { if (runId) setSelectedId(runId); }, [runId]);
  useEffect(() => {
    if (!runId && runsState.data?.length && !selectedId) {
      const preferred = runsState.data.find((run) => run.status === 'running') ?? runsState.data[0];
      setSelectedId(preferred.id);
      navigate(`/monitor/${preferred.id}`, { replace: true });
    }
  }, [runId, runsState.data, selectedId, navigate]);
  useEffect(() => {
    if (STATIC_DEMO) return;
    const timer = window.setInterval(() => { void runsState.reload(); }, 10000);
    return () => window.clearInterval(timer);
  }, [runsState.reload]);
  useEffect(() => {
    if (!selectedId || !detailState.data || !['running', 'queued'].includes(detailState.data.status)) return;
    const timer = window.setInterval(() => { void detailState.reload(); }, 10000);
    return () => window.clearInterval(timer);
  }, [selectedId, detailState.data?.status, detailState.reload]);

  useEffect(() => {
    if (STATIC_DEMO) { setStreamState('closed'); return; }
    if (!selectedId || !detailState.data || !['running', 'queued'].includes(detailState.data.status)) {
      setStreamState('closed');
      return;
    }
    setStreamState('connecting');
    const source = new EventSource(apiUrl(`/api/runs/${encodeURIComponent(selectedId)}/events/stream`));
    source.onopen = () => setStreamState('live');
    source.onmessage = (message) => {
      try {
        const event = normalizeRunEvent(JSON.parse(message.data), Date.now());
        detailState.setData((current) => {
          if (!current) return current;
          const duplicate = current.events.some((item) => item.id === event.id && item.timestamp === event.timestamp && item.message === event.message);
          const eventStatus = event.status === 'succeeded' ? 'completed' : event.status === 'canceled' ? 'cancelled' : event.status;
          const authoritativeTerminal = (event.type === 'run' && ['completed', 'failed', 'cancelled'].includes(eventStatus ?? ''))
            || (event.type === 'error' && event.stage === 'worker' && eventStatus === 'failed');
          const nextStatus = authoritativeTerminal ? eventStatus as ResearchRun['status'] : current.status;
          return { ...current, status: nextStatus, current_stage: event.stage ?? current.current_stage, current_task: event.current_task ?? event.message, events: duplicate ? current.events : [...current.events, event] };
        });
        if ((event.type === 'run' || (event.type === 'error' && event.stage === 'worker')) && event.status && ['succeeded', 'canceled', 'failed'].includes(event.status)) {
          window.setTimeout(() => { void detailState.reload(); void runsState.reload(); }, 300);
        }
      } catch {
        // Ignore malformed keep-alive messages; the next detail poll remains authoritative.
      }
    };
    ['stage_update', 'tool_call', 'run_update', 'progress', 'research_event'].forEach((eventName) => {
      if (source.onmessage) source.addEventListener(eventName, source.onmessage as EventListener);
    });
    source.onerror = () => setStreamState('connecting');
    return () => { source.close(); setStreamState('closed'); };
  }, [selectedId, detailState.data?.status]);

  const run = detailState.data;
  const events = useMemo(() => {
    const all = run?.events ?? [];
    if (eventFilter === 'tools') return all.filter((event) => event.tool_name);
    if (eventFilter === 'errors') return all.filter((event) => event.error || event.status === 'failed');
    return all;
  }, [run?.events, eventFilter]);

  const selectRun = (id: string) => {
    setSelectedId(id);
    setEventFilter('all');
    navigate(`/monitor/${id}`);
  };

  const cancel = async () => {
    if (!run || !window.confirm(`确定取消 ${run.ticker} 的运行 ${run.id} 吗？已生成的产物会保留。`)) return;
    setCancelling(true);
    setActionError('');
    try {
      await researchApi.cancelRun(run.id);
      await Promise.all([detailState.reload(), runsState.reload()]);
    } catch (error) {
      setActionError(error instanceof Error ? error.message : String(error));
    } finally {
      setCancelling(false);
    }
  };

  return <div className="monitor-page">
    <PageHeader eyebrow={STATIC_DEMO ? 'PERSISTED RUN REPLAY' : 'LIVE OPERATIONS'} title="Agent Monitor" description={STATIC_DEMO ? '查看真实历史运行的七阶段、工具调用、来源与耗时；事件顺序和数值来自 SQLite 持久化记录。' : '观察真实研究阶段、工具调用和证据流；所有状态与耗时来自研究服务。'} actions={<Button variant="secondary" icon={<RefreshCw size={15} />} onClick={() => { void runsState.reload(); void detailState.reload(); }}>刷新状态</Button>} />
    {actionError && <Notice tone="error">{actionError}</Notice>}
    <div className="monitor-layout">
      <Card className="runs-sidebar">
        <div className="runs-sidebar-header"><div><h2>Research Runs</h2><span>{runsState.data?.length ?? 0} 个运行</span></div><Link to="/research/new" title="新建研究"><Plus size={18} /></Link></div>
        {runsState.loading && !runsState.data ? <LoadingState compact /> : runsState.error && !runsState.data ? <ErrorState compact error={runsState.error} onRetry={() => void runsState.reload()} /> : runsState.data?.length ? <div className="run-list">{runsState.data.map((item) => <button key={item.id} className={selectedId === item.id ? 'selected' : ''} onClick={() => selectRun(item.id)}><span className="run-list-top"><strong>{item.ticker || 'Research Run'}</strong><StatusBadge status={item.status} /></span><span className="run-company">{item.company_name ?? item.id}</span><span className="run-list-bottom"><small>{item.as_of ?? 'No as-of date'}</small><small>{formatDateTime(item.created_at)}</small></span></button>)}</div> : <EmptyState title="暂无研究运行" description="创建研究后，可在这里观察 Agent 的实际执行过程。" action={<Link className="button button-primary button-sm" to="/research/new">New Research</Link>} />}
      </Card>

      <div className="monitor-detail">
        {!selectedId ? <Card><EmptyState title="选择一个研究运行" description="从左侧选择 run，查看七阶段执行状态与事件流。" /></Card> : detailState.loading && !run ? <Card><LoadingState label="正在加载运行详情…" /></Card> : detailState.error && !run ? <ErrorState error={detailState.error} onRetry={() => void detailState.reload()} /> : run && <>
          <Card className="run-overview">
            <div className="run-title-row"><div><div className="eyebrow">RUN {run.id}</div><h2>{run.ticker} <span>{run.company_name}</span></h2><p>As of {run.as_of ?? '—'} · {run.preset ?? 'Research'} · Created {formatDateTime(run.created_at)}</p></div><div className="run-title-actions"><StatusBadge status={run.status} />{['running', 'queued'].includes(run.status) && <Button variant="danger" size="sm" loading={cancelling} icon={<Square size={13} />} onClick={cancel}>取消运行</Button>}{run.status === 'completed' && <Link className="button button-primary button-sm" to={`/reports/${run.id}`}>查看报告 <ArrowRight size={14} /></Link>}</div></div>
            {run.error && <Notice tone="error" title="运行错误">{run.error}</Notice>}
            <div className="run-kpis"><div><span>当前阶段</span><strong>{run.current_stage ?? '—'}</strong></div><div><span>当前任务</span><strong>{run.current_task ?? '—'}</strong></div><div><span>实际进度</span><strong>{run.progress !== undefined ? `${run.progress <= 1 ? Math.round(run.progress * 100) : Math.round(run.progress)}%` : '未提供'}</strong></div><div><span>事件流</span><strong className={`stream-label ${streamState}`}><span />{STATIC_DEMO ? 'Persisted Snapshot' : streamState === 'live' ? 'SSE Live' : streamState === 'connecting' ? 'SSE Reconnecting' : 'Polling / Closed'}</strong></div></div>
          </Card>

          <Card className="pipeline-card"><div className="card-title-row"><div><h2>Research Pipeline</h2><p>七阶段执行视图 · 未返回的状态明确保留为等待中</p></div><Activity size={19} /></div><div className="pipeline">{stages.map((stage, index) => {
            const state = stageStatus(run, stage.id, stage.name, index);
            return <div className={`pipeline-stage stage-${state.status}`} key={stage.id}><div className="stage-rail"><span><StageIcon status={state.status} /></span>{index < stages.length - 1 && <i />}</div><div className="stage-content"><div><strong>{stage.name}</strong><StatusBadge status={state.status} /></div><small>{stage.caption}</small>{state.current_task && <p>{state.current_task}</p>}{state.error && <p className="error-text">{state.error}</p>}</div><div className="stage-time"><Clock3 size={13} />{formatDuration(state.duration_ms)}</div></div>;
          })}</div></Card>

          <Card className="events-card"><div className="card-title-row"><div><h2>Agent Event Stream</h2><p>展开事件以检查工具输入输出摘要、来源、重试与缓存信息。</p></div><ListFilter size={18} /></div><Tabs label="事件筛选" value={eventFilter} onChange={setEventFilter} items={[{ id: 'all', label: '全部事件', count: run.events.length }, { id: 'tools', label: '工具调用', count: run.events.filter((event) => event.tool_name).length }, { id: 'errors', label: '错误与重试', count: run.events.filter((event) => event.error || event.status === 'failed').length }]} />
            {events.length ? <div className="event-list">{[...events].reverse().map((event, index) => <EventRow key={`${event.id}-${event.timestamp}-${index}`} event={event} />)}</div> : <EmptyState icon={<Terminal size={26} />} title={run.events.length ? '当前筛选下没有事件' : '尚未收到运行事件'} description={run.events.length ? '切换到其他筛选查看事件。' : '事件由后端 SSE 或运行详情接口提供；等待期间不会生成模拟日志。'} />}
          </Card>
          {run.status === 'completed' && <Link className="report-ready-banner" to={`/reports/${run.id}`}><span><Check size={18} /></span><div><strong>研究报告已就绪</strong><small>查看关键指标、趋势、估值、风险与证据引用</small></div><ExternalLink size={17} /></Link>}
        </>}
      </div>
    </div>
  </div>;
}

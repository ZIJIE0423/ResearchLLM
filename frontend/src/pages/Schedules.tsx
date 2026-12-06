import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, CalendarClock, Clock3, Edit3, GitCompareArrows, History, Pause, Play, Plus, RefreshCw, Trash2 } from 'lucide-react';
import { researchApi } from '../api';
import { STATIC_DEMO } from '../api/client';
import { DEMO_NVDA_HISTORY_ID, DEMO_RUN_ID } from '../api/demo';
import { useAsync } from '../api/hooks';
import { useWorkspace } from '../components/Layout';
import { createDefaultConfig } from '../components/ResearchConfigForm';
import ScheduleFormModal from '../components/ScheduleFormModal';
import { Button, Card, DataContent, EmptyState, ErrorState, Field, JsonPreview, LoadingState, Modal, Notice, PageHeader } from '../components/ui';
import type { Schedule } from '../types';
import { formatDateTime } from '../utils/format';

export default function Schedules() {
  const schedulesState = useAsync(researchApi.schedules, []);
  const { capabilities, loading: capabilitiesLoading, error: capabilitiesError } = useWorkspace();
  const [showCreate, setShowCreate] = useState(false);
  const [editing, setEditing] = useState<Schedule | null>(null);
  const [draftConfig, setDraftConfig] = useState(createDefaultConfig);
  const [busyId, setBusyId] = useState('');
  const [actionError, setActionError] = useState('');
  const [compareOpen, setCompareOpen] = useState(false);
  const [left, setLeft] = useState('');
  const [right, setRight] = useState('');
  const [compareLoading, setCompareLoading] = useState(false);
  const [compareResult, setCompareResult] = useState<unknown>(null);
  const [compareError, setCompareError] = useState('');

  const runOptions = useMemo(() => [...new Set((schedulesState.data ?? []).flatMap((schedule) =>
    schedule.run_history.length ? schedule.run_history.filter((run) => run.status === 'succeeded').map((run) => run.run_id) : schedule.run_ids,
  ))], [schedulesState.data]);

  const openCreate = () => {
    setDraftConfig(createDefaultConfig());
    setShowCreate(true);
  };
  const openEdit = (schedule: Schedule) => {
    setDraftConfig(schedule.config);
    setEditing(schedule);
  };

  const toggle = async (schedule: Schedule) => {
    setBusyId(schedule.id);
    setActionError('');
    try {
      await researchApi.updateSchedule(schedule.id, { name: schedule.name, frequency: schedule.frequency, time: schedule.time, timezone: schedule.timezone, interval_days: schedule.interval_days ?? null, weekday: schedule.weekday ?? null, day_of_month: schedule.day_of_month ?? null, start_date: schedule.start_date ?? null, enabled: !schedule.enabled, config: schedule.config });
      await schedulesState.reload();
    } catch (error) {
      setActionError(error instanceof Error ? error.message : String(error));
    } finally {
      setBusyId('');
    }
  };

  const remove = async (schedule: Schedule) => {
    if (!window.confirm(`确定删除定期任务“${schedule.name}”吗？历史研究运行与报告不会删除。`)) return;
    setBusyId(schedule.id);
    setActionError('');
    try {
      await researchApi.deleteSchedule(schedule.id);
      await schedulesState.reload();
    } catch (error) {
      setActionError(error instanceof Error ? error.message : String(error));
    } finally {
      setBusyId('');
    }
  };

  const compare = async () => {
    if (!left || !right || left === right) return setCompareError('请选择两个不同的历史报告 run。');
    setCompareLoading(true);
    setCompareError('');
    setCompareResult(null);
    try {
      setCompareResult(await researchApi.compareReports(left, right));
    } catch (error) {
      setCompareError(error instanceof Error ? error.message : String(error));
    } finally {
      setCompareLoading(false);
    }
  };

  return <div className="schedules-page">
    <PageHeader eyebrow="AUTOMATION" title="Scheduled Research" description="管理定期研究频率、执行时区与历史版本，并对比两次真实报告。" actions={<><Button variant="secondary" icon={<GitCompareArrows size={15} />} disabled={runOptions.length < 2} title={runOptions.length < 2 ? '至少需要两个历史报告 run' : undefined} onClick={() => { if (STATIC_DEMO) { setLeft(DEMO_NVDA_HISTORY_ID); setRight(DEMO_RUN_ID); } setCompareOpen(true); }}>对比历史报告</Button><Button icon={<Plus size={16} />} disabled={STATIC_DEMO || capabilitiesLoading || !!capabilitiesError || !capabilities} title={STATIC_DEMO ? '静态快照不会创建真实调度' : capabilitiesError ? '研究能力加载失败，无法配置任务' : undefined} onClick={openCreate}>新建定期研究</Button></>} />
    {STATIC_DEMO && <Notice title="调度配置快照">这里展示频率、时区、历史 run 与确定性报告比较的设计；静态页面没有后台时钟，不会实际执行任务。</Notice>}
    {actionError && <Notice tone="error">{actionError}</Notice>}
    {schedulesState.loading ? <LoadingState label="正在加载定期研究任务…" /> : schedulesState.error ? <ErrorState error={schedulesState.error} onRetry={() => void schedulesState.reload()} /> : schedulesState.data?.length ? <div className="schedule-list">{schedulesState.data.map((schedule) => <Card className={`schedule-card ${!schedule.enabled ? 'schedule-disabled' : ''}`} key={schedule.id}>
      <div className="schedule-main"><div className="schedule-heading"><span className="schedule-icon"><CalendarClock size={20} /></span><div><h2>{schedule.name}</h2><p>{schedule.config.tickers.join(' · ') || '未配置公司'} <span>·</span> {schedule.config.preset} research</p></div><span className={`enabled-badge ${schedule.enabled ? 'enabled' : ''}`}>{schedule.enabled ? '已启用' : '已停用'}</span></div>
        <div className="schedule-timing"><div><Clock3 size={15} /><span><small>执行计划</small><strong>{schedule.frequency} · {schedule.time}</strong><em>{schedule.timezone}</em></span></div><div><History size={15} /><span><small>上次运行</small><strong>{formatDateTime(schedule.last_run_at)}</strong>{schedule.last_run_id && <Link to={`/reports/${schedule.last_run_id}`}>查看报告 <ArrowRight size={12} /></Link>}</span></div><div><CalendarClock size={15} /><span><small>下次运行</small><strong>{schedule.enabled ? formatDateTime(schedule.next_run_at) : '调度已停用'}</strong></span></div></div>
        {schedule.error && <Notice tone="error" title="最近一次调度错误">{schedule.error}</Notice>}
        <div className="schedule-history"><span>历史运行 <em>{schedule.run_ids.length}</em></span>{schedule.run_ids.length ? <div>{(schedule.run_history.length ? schedule.run_history : schedule.run_ids.map((run_id) => ({ run_id, status: 'succeeded' }))).map((run) => run.status === 'succeeded' ? <Link key={run.run_id} to={`/reports/${run.run_id}`}>{run.run_id}<ArrowRight size={12} /></Link> : <span key={run.run_id}>{run.run_id} · {run.status}</span>)}</div> : <small>尚无由该任务返回的历史 run ID。</small>}</div>
      </div>
      <div className="schedule-actions"><Button variant="secondary" size="sm" icon={<Edit3 size={14} />} onClick={() => openEdit(schedule)}>{STATIC_DEMO ? '查看配置' : '编辑'}</Button><Button variant="secondary" size="sm" loading={busyId === schedule.id} disabled={STATIC_DEMO} icon={schedule.enabled ? <Pause size={14} /> : <Play size={14} />} onClick={() => void toggle(schedule)}>{schedule.enabled ? '停用' : '启用'}</Button><Button variant="ghost" size="sm" icon={<Trash2 size={14} />} disabled={STATIC_DEMO || busyId === schedule.id} onClick={() => void remove(schedule)}>删除</Button></div>
    </Card>)}</div> : <Card><EmptyState icon={<CalendarClock size={30} />} title="暂无定期研究" description="创建调度后，服务端会按设定频率生成研究；历史报告可在此进行对比。" action={<Button icon={<Plus size={15} />} onClick={openCreate} disabled={!capabilities}>新建定期研究</Button>} /></Card>}
    <Card className="schedule-note"><RefreshCw size={17} /><div><strong>{STATIC_DEMO ? '静态样例不运行后台调度' : '调度由研究服务执行'}</strong><p>{STATIC_DEMO ? '上次/下次时间与历史报告均来自已导出的真实运行和配置快照；页面不会用浏览器定时器模拟任务。' : '此页面不会通过浏览器定时器模拟任务。上次/下次时间与历史报告均来自 /api/schedules。'}</p></div></Card>

    {showCreate && capabilities && <ScheduleFormModal config={draftConfig} capabilities={capabilities} onConfigChange={setDraftConfig} onClose={() => setShowCreate(false)} onSaved={() => void schedulesState.reload()} />}
    {editing && capabilities && <ScheduleFormModal schedule={editing} config={draftConfig} capabilities={capabilities} onConfigChange={setDraftConfig} onClose={() => setEditing(null)} onSaved={() => void schedulesState.reload()} />}
    {compareOpen && <Modal title="Compare Research Reports" description="对比由后端计算，前端不推测指标差异或结论变化。" onClose={() => setCompareOpen(false)} wide><div className="modal-form"><div className="form-grid form-grid-2"><Field label="Left / 基准版本"><select value={left} onChange={(event) => setLeft(event.target.value)}><option value="">选择 run…</option>{runOptions.map((id) => <option value={id} key={id}>{id}</option>)}</select></Field><Field label="Right / 对比版本"><select value={right} onChange={(event) => setRight(event.target.value)}><option value="">选择 run…</option>{runOptions.map((id) => <option value={id} key={id}>{id}</option>)}</select></Field></div><Button icon={<GitCompareArrows size={15} />} loading={compareLoading} disabled={!left || !right || left === right} onClick={compare}>生成对比</Button>{compareError && <Notice tone="error">{compareError}</Notice>}{compareResult !== null && <div className="compare-result"><DataContent value={compareResult} /><details className="raw-details"><summary>查看原始 Compare Response</summary><JsonPreview value={compareResult} /></details></div>}</div></Modal>}
  </div>;
}

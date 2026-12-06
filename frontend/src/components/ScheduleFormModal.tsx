import { useState } from 'react';
import { researchApi } from '../api';
import { STATIC_DEMO } from '../api/client';
import type { Capabilities, ResearchConfig, Schedule, UnknownRecord } from '../types';
import ResearchConfigForm from './ResearchConfigForm';
import { Button, Field, Modal, Notice } from './ui';

export default function ScheduleFormModal({ config, schedule, onClose, onSaved, capabilities, onConfigChange }: {
  config: ResearchConfig;
  schedule?: Schedule;
  onClose: () => void;
  onSaved: () => void;
  capabilities?: Capabilities;
  onConfigChange?: (config: ResearchConfig) => void;
}) {
  const [name, setName] = useState(schedule?.name ?? `${config.tickers.join(' + ') || 'Equity'} Research`);
  const [frequency, setFrequency] = useState(schedule?.frequency ?? 'weekly');
  const [time, setTime] = useState(schedule?.time ?? '09:00');
  const [timezone, setTimezone] = useState(schedule?.timezone ?? Intl.DateTimeFormat().resolvedOptions().timeZone ?? 'UTC');
  const [enabled, setEnabled] = useState(schedule?.enabled ?? true);
  const [weekday, setWeekday] = useState(schedule?.weekday ?? 1);
  const [dayOfMonth, setDayOfMonth] = useState(schedule?.day_of_month ?? 1);
  const [intervalDays, setIntervalDays] = useState(schedule?.interval_days ?? 7);
  const [startDate, setStartDate] = useState(schedule?.start_date ?? config.as_of);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const save = async () => {
    if (!name.trim() || !config.tickers.length || !config.as_of) {
      setError('请填写名称，并确保研究配置至少包含一家公司及截止日期。');
      return;
    }
    setSaving(true);
    setError('');
    const payload: UnknownRecord = { name: name.trim(), frequency, time, timezone, enabled, config,
      weekday: frequency === 'weekly' ? weekday : null, day_of_month: frequency === 'monthly' ? dayOfMonth : null,
      interval_days: frequency === 'custom' ? intervalDays : null, start_date: startDate || null };
    try {
      if (schedule) await researchApi.updateSchedule(schedule.id, payload);
      else await researchApi.createSchedule(payload);
      onSaved();
      onClose();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setSaving(false);
    }
  };

  return <Modal title={schedule ? '编辑定期研究' : '转为定期研究'} description="服务端将按频率与时区调度；每次运行沿用以下研究配置。" onClose={onClose}>
    <div className="modal-form">
      {STATIC_DEMO && <Notice title="只读配置快照">可以检查调度与研究参数，但静态页面不会保存修改或创建真实任务。</Notice>}
      {error && <Notice tone="error">{error}</Notice>}
      <Field label="任务名称" required><input value={name} onChange={(event) => setName(event.target.value)} /></Field>
      <div className="form-grid form-grid-3">
        <Field label="频率"><select value={frequency} onChange={(event) => setFrequency(event.target.value)}><option value="daily">Daily · 每日</option><option value="weekly">Weekly · 每周</option><option value="monthly">Monthly · 每月</option><option value="custom">Custom · 自定义间隔</option></select></Field>
        <Field label="执行时间"><input type="time" value={time} onChange={(event) => setTime(event.target.value)} /></Field>
        <Field label="时区"><select value={timezone} onChange={(event) => setTimezone(event.target.value)}><option value="UTC">UTC</option><option value="America/New_York">America/New_York</option><option value="Asia/Shanghai">Asia/Shanghai</option><option value="Asia/Hong_Kong">Asia/Hong_Kong</option>{!['UTC', 'America/New_York', 'Asia/Shanghai', 'Asia/Hong_Kong'].includes(timezone) && <option value={timezone}>{timezone}</option>}</select></Field>
      </div>
      <div className="form-grid form-grid-3">
        {frequency === 'weekly' && <Field label="星期"><select value={weekday} onChange={(event) => setWeekday(Number(event.target.value))}>{['周一', '周二', '周三', '周四', '周五', '周六', '周日'].map((label, index) => <option key={label} value={index}>{label}</option>)}</select></Field>}
        {frequency === 'monthly' && <Field label="每月日期" hint="不存在的日期使用该月最后一天"><input type="number" min={1} max={31} value={dayOfMonth} onChange={(event) => setDayOfMonth(Number(event.target.value))} /></Field>}
        {frequency === 'custom' && <Field label="间隔天数"><input type="number" min={1} max={365} value={intervalDays} onChange={(event) => setIntervalDays(Number(event.target.value))} /></Field>}
        <Field label="首个执行日期"><input type="date" value={startDate} onChange={(event) => setStartDate(event.target.value)} /></Field>
      </div>
      <div className="schedule-config-summary"><span>研究公司<strong>{config.tickers.join(', ') || '尚未选择'}</strong></span><span>Research preset<strong>{config.preset}</strong></span><span>数据模式<strong>{config.snapshot_only ? 'Snapshot only' : 'Live + cache'}</strong></span><span>Modules<strong>{config.modules.length}</strong></span></div>
      {capabilities && onConfigChange && <details className="schedule-config-editor"><summary>编辑完整研究配置</summary><ResearchConfigForm config={config} onChange={onConfigChange} capabilities={capabilities} /></details>}
      <Notice>首次配置 as-of date 为 {config.as_of || '未设置'}；后续每次触发会使用任务时区的执行日作为新截止日期，仍按实际可得数据过滤。</Notice>
      <label className="switch-row"><span><strong>启用调度</strong><small>停用后保留配置与历史，不再创建新运行。</small></span><input type="checkbox" role="switch" checked={enabled} onChange={(event) => setEnabled(event.target.checked)} /></label>
      <div className="modal-actions"><Button variant="secondary" onClick={onClose}>取消</Button><Button loading={saving} onClick={save}>{schedule ? '保存修改' : '创建定期研究'}</Button></div>
    </div>
  </Modal>;
}

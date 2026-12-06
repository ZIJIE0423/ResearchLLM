import { useState } from 'react';
import { CheckCircle2, Database, ExternalLink, FileUp, KeyRound, Link2, RefreshCw, Settings2, ShieldAlert, UploadCloud } from 'lucide-react';
import { researchApi } from '../api';
import { STATIC_DEMO } from '../api/client';
import { useAsync } from '../api/hooks';
import { Button, Card, DataContent, EmptyState, ErrorState, Field, LoadingState, Modal, Notice, PageHeader, StatusBadge } from '../components/ui';
import type { DataSource } from '../types';
import { formatDateTime, toLocalDate } from '../utils/format';

export default function DataSources() {
  const sourcesState = useAsync(researchApi.dataSources, []);
  const [editing, setEditing] = useState<DataSource | null>(null);
  const [officialUrl, setOfficialUrl] = useState('');
  const [cacheFallback, setCacheFallback] = useState(false);
  const [enabled, setEnabled] = useState(true);
  const [priority, setPriority] = useState(100);
  const [customTicker, setCustomTicker] = useState('NVDA');
  const [customTitle, setCustomTitle] = useState('');
  const [customPublishedAt, setCustomPublishedAt] = useState(toLocalDate());
  const [customPeriodEnd, setCustomPeriodEnd] = useState('');
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState('');
  const [pendingUpload, setPendingUpload] = useState<{ source: DataSource; file: File } | null>(null);
  const [uploadTicker, setUploadTicker] = useState('NVDA');
  const [uploadPublishedAt, setUploadPublishedAt] = useState(toLocalDate());
  const [uploadPeriodEnd, setUploadPeriodEnd] = useState('');
  const [uploadDocumentType, setUploadDocumentType] = useState('other');
  const [uploading, setUploading] = useState(false);
  const [uploadResults, setUploadResults] = useState<Record<string, unknown>>({});
  const [uploadErrors, setUploadErrors] = useState<Record<string, string>>({});

  const openEdit = (source: DataSource) => {
    setEditing(source); setOfficialUrl(''); setCacheFallback(source.cache_fallback);
    setEnabled(source.enabled); setPriority((source.config?.priority as number | undefined) ?? 100); setSaveError('');
    setCustomTicker('NVDA'); setCustomTitle(''); setCustomPublishedAt(toLocalDate()); setCustomPeriodEnd('');
  };
  const save = async () => {
    if (!editing) return;
    if (officialUrl.trim()) {
      try {
        const url = new URL(officialUrl.trim());
        if (url.protocol !== 'https:' || url.username || url.password || url.hash) throw new Error();
      } catch { setSaveError('官方 URL 必须是不含账号或 fragment 的 HTTPS 地址。'); return; }
      if (!customTitle.trim() || !customPublishedAt) { setSaveError('新增官方 URL 必须同时填写标题和披露日期。'); return; }
    }
    setSaving(true); setSaveError('');
    try {
      await researchApi.updateDataSource(editing, { enabled, cache_fallback: cacheFallback, priority,
        official_url: officialUrl.trim() || null, ticker: customTicker, title: customTitle.trim() || null,
        published_at: customPublishedAt || null, period_end: customPeriodEnd || null });
      await sourcesState.reload(); setEditing(null);
    } catch (error) { setSaveError(error instanceof Error ? error.message : String(error)); }
    finally { setSaving(false); }
  };
  const upload = async () => {
    if (!pendingUpload) return;
    if (pendingUpload.file.size > 10 * 1024 * 1024) { setUploadErrors((current) => ({ ...current, uploads: '文件超过 10 MB 限制' })); return; }
    setUploading(true); setUploadErrors((current) => ({ ...current, uploads: '' }));
    try {
      const metadata = { ticker: uploadTicker, published_at: uploadPublishedAt, document_type: uploadDocumentType,
        ...(uploadPeriodEnd ? { period_end: uploadPeriodEnd } : {}) };
      const result = await researchApi.uploadDataSourceFile(pendingUpload.source.id, pendingUpload.file, metadata);
      setUploadResults((current) => ({ ...current, uploads: result })); await sourcesState.reload(); setPendingUpload(null);
    } catch (error) { setUploadErrors((current) => ({ ...current, uploads: error instanceof Error ? error.message : String(error) })); }
    finally { setUploading(false); }
  };

  return <div className="data-sources-page">
    <PageHeader eyebrow="DATA GOVERNANCE" title="Data Sources" description="检查真实连接状态、数据覆盖与缓存降级，管理官方 URL 和本地研究文件。" actions={<Button variant="secondary" icon={<RefreshCw size={15} />} onClick={() => void sourcesState.reload()}>刷新状态</Button>} />
    <Notice title="Point-in-time 数据边界"><p>连接状态只来自实际工具事件；未运行过时显示未验证。最后成功时间不代表覆盖完整，研究仍按 as-of date 过滤。</p></Notice>
    {STATIC_DEMO && <Notice title="数据源配置快照"><p>这里展示各数据源的真实字段与启停、缓存降级设计。状态来自真实历史运行的工具事件；静态站点不会修改服务端配置或上传文件。</p></Notice>}
    {sourcesState.loading ? <LoadingState label="正在检查数据源状态…" /> : sourcesState.error ? <ErrorState error={sourcesState.error} onRetry={() => void sourcesState.reload()} /> : sourcesState.data?.length ? <div className="source-grid">{sourcesState.data.map((source) => <Card className="source-card" key={source.id}>
      <div className="source-card-header"><span className="source-icon"><Database size={20} /></span><div><h2>{source.name}</h2><p>{source.id} · {source.type}</p></div><StatusBadge status={source.status} /></div>
      <dl className="source-details"><div><dt>连接</dt><dd>{source.connected === undefined ? '未验证' : source.connected ? <span className="connected-text"><CheckCircle2 size={13} />最近一次成功</span> : '最近失败/未配置'}</dd></div><div><dt>数据覆盖</dt><dd>{source.coverage ?? '未提供覆盖说明'}</dd></div><div><dt>最后成功</dt><dd>{formatDateTime(source.last_success_at)}</dd></div><div><dt>API Key</dt><dd>{source.key_required === false ? '无需 Key / 使用服务端 SEC_UA 等配置' : source.key_configured ? <span className="key-configured"><KeyRound size={12} />服务端已配置</span> : '服务端未配置'}</dd></div><div><dt>Cache fallback</dt><dd>{source.cache_fallback ? '已启用' : '未启用'}</dd></div><div><dt>Official URL</dt><dd>{source.official_url ? <a href={source.official_url} target="_blank" rel="noreferrer">打开 <ExternalLink size={12} /></a> : '未配置'}</dd></div></dl>
      {source.error && <div className="source-error"><ShieldAlert size={15} /><div><strong>状态 / 最近错误</strong><p>{source.error}</p></div></div>}
      <div className="source-card-actions"><Button variant="secondary" size="sm" disabled={STATIC_DEMO || source.status === 'unavailable'} title={STATIC_DEMO ? '静态快照不修改服务端数据源' : undefined} icon={<Settings2 size={14} />} onClick={() => openEdit(source)}>配置来源</Button>{source.id === 'uploads' && <label className="button button-secondary button-sm upload-button"><FileUp size={14} />上传本地文件<input type="file" accept=".json,.txt,.md,.pdf" disabled={STATIC_DEMO} onChange={(event) => { const file = event.target.files?.[0]; if (file) setPendingUpload({ source, file }); event.target.value = ''; }} /></label>}</div>
      {uploadErrors[source.id] && <Notice tone="error" title="文件上传失败">{uploadErrors[source.id]}</Notice>}
      {uploadResults[source.id] !== undefined && <details className="upload-result"><summary>查看最近一次上传响应</summary><DataContent value={uploadResults[source.id]} /></details>}
    </Card>)}</div> : <EmptyState title="未返回数据源" description="请检查后端 /api/data-sources 响应。" />}

    {editing && <Modal title={`配置 ${editing.name}`} description="设置保存在研究服务端，并在下一次研究任务构建时生效。" onClose={() => setEditing(null)}><div className="modal-form">
      {saveError && <Notice tone="error">{saveError}</Notice>}
      <div className="source-edit-status"><span>当前状态 <StatusBadge status={editing.status} /></span><span>类型 <strong>{editing.type}</strong></span></div>
      <Field label="来源优先级" hint="数值越小越优先；当前 V4 不提供独立 failover 调度器。"><input type="number" min={0} max={100} value={priority} onChange={(event) => setPriority(Number(event.target.value))} /></Field>
      {editing.id === 'corporate_ir' && <><Field label="新增自定义官方 URL" hint="仅允许 NVIDIA/Microsoft 官方域名；不会访问任意地址。"><div className="input-with-icon"><Link2 size={15} /><input type="url" value={officialUrl} onChange={(event) => setOfficialUrl(event.target.value)} placeholder="https://investor.nvidia.com/..." /></div></Field>{officialUrl.trim() && <div className="form-grid form-grid-2"><Field label="Ticker"><select value={customTicker} onChange={(event) => setCustomTicker(event.target.value)}><option>NVDA</option><option>MSFT</option></select></Field><Field label="披露日期" required><input type="date" max={toLocalDate()} value={customPublishedAt} onChange={(event) => setCustomPublishedAt(event.target.value)} /></Field><Field label="标题" required><input value={customTitle} onChange={(event) => setCustomTitle(event.target.value)} /></Field><Field label="期末日期"><input type="date" value={customPeriodEnd} onChange={(event) => setCustomPeriodEnd(event.target.value)} /></Field></div>}</>}
      {editing.id === 'datasinking' && <Notice>DataSinking 使用服务端环境变量 DATASINK_API_KEY。页面不读取、不回显也不保存该密钥。</Notice>}
      <label className="switch-row"><span><strong>启用数据源</strong><small>停用后，新研究的对应采集与读取会返回 disabled。</small></span><input type="checkbox" role="switch" checked={enabled} onChange={(event) => setEnabled(event.target.checked)} /></label>
      {['sec_edgar', 'yahoo_finance', 'corporate_ir', 'transcripts', 'seeking_alpha'].includes(editing.id) && <label className="switch-row"><span><strong>Allow cache fallback</strong><small>允许使用已有归档；缓存覆盖与截止日期仍需核查。</small></span><input type="checkbox" role="switch" checked={cacheFallback} onChange={(event) => setCacheFallback(event.target.checked)} /></label>}
      <div className="modal-actions"><Button variant="secondary" onClick={() => setEditing(null)}>取消</Button><Button loading={saving} icon={<UploadCloud size={15} />} onClick={save}>保存到服务端</Button></div>
    </div></Modal>}

    {pendingUpload && <Modal title="上传本地财报 / 研究文件" description={`${pendingUpload.file.name} · 最大 10 MB；元数据必须由上传者确认。`} onClose={() => setPendingUpload(null)}><div className="modal-form">
      {uploadErrors.uploads && <Notice tone="error">{uploadErrors.uploads}</Notice>}
      <div className="form-grid form-grid-2"><Field label="Ticker" required><select value={uploadTicker} onChange={(event) => setUploadTicker(event.target.value)}><option>NVDA</option><option>MSFT</option></select></Field><Field label="文件类型"><select value={uploadDocumentType} onChange={(event) => setUploadDocumentType(event.target.value)}>{['10-K', '10-Q', '8-K', 'official_announcement', 'transcript', 'other'].map((value) => <option key={value}>{value}</option>)}</select></Field><Field label="披露日期" required><input type="date" max={toLocalDate()} value={uploadPublishedAt} onChange={(event) => setUploadPublishedAt(event.target.value)} /></Field><Field label="期末日期"><input type="date" value={uploadPeriodEnd} onChange={(event) => setUploadPeriodEnd(event.target.value)} /></Field></div>
      <Notice>文件仅写入本地 data/filings，并作为用户提供的证据参与后续研究；上传不代表内容已获独立核验。</Notice>
      <div className="modal-actions"><Button variant="secondary" onClick={() => setPendingUpload(null)}>取消</Button><Button loading={uploading} icon={<FileUp size={15} />} onClick={upload}>验证并上传</Button></div>
    </div></Modal>}
  </div>;
}

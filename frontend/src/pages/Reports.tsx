import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, ArrowRight, FileSearch, FileText, RefreshCw, Search } from 'lucide-react';
import { researchApi } from '../api';
import { useAsync } from '../api/hooks';
import ReportView from '../components/ReportView';
import { Button, Card, EmptyState, ErrorState, LoadingState, PageHeader, StatusBadge } from '../components/ui';
import { formatDateTime } from '../utils/format';

export default function Reports() {
  const { runId } = useParams();
  const navigate = useNavigate();
  const runsState = useAsync(researchApi.runs, []);
  const [selectedId, setSelectedId] = useState(runId ?? '');
  const [query, setQuery] = useState('');
  const reportState = useAsync(() => selectedId ? researchApi.report(selectedId) : Promise.resolve(null), [selectedId]);

  useEffect(() => { if (runId) setSelectedId(runId); }, [runId]);
  useEffect(() => {
    if (!runId && !selectedId && runsState.data?.length) {
      const first = runsState.data.find((run) => run.status === 'completed');
      if (first) {
        setSelectedId(first.id);
        navigate(`/reports/${first.id}`, { replace: true });
      }
    }
  }, [runId, runsState.data, selectedId, navigate]);

  const filteredRuns = useMemo(() => (runsState.data ?? []).filter((run) => {
    const needle = query.toLowerCase().trim();
    return !needle || run.ticker.toLowerCase().includes(needle) || run.company_name?.toLowerCase().includes(needle) || run.id.toLowerCase().includes(needle);
  }), [runsState.data, query]);

  const select = (id: string) => {
    setSelectedId(id);
    navigate(`/reports/${id}`);
  };

  return <div className="reports-page">
    <PageHeader eyebrow="RESEARCH LIBRARY" title="Research Reports" description="检查研究结论、财务趋势和证据链，下载真实服务端产物。" actions={<Button variant="secondary" icon={<RefreshCw size={15} />} onClick={() => { void runsState.reload(); void reportState.reload(); }}>刷新</Button>} />
    {!selectedId ? <>
      <Card className="report-library-toolbar"><div className="search-input"><Search size={16} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="搜索公司、ticker 或 run ID…" /></div><span>{filteredRuns.length} 个研究运行</span></Card>
      {runsState.loading ? <LoadingState label="正在加载研究报告库…" /> : runsState.error ? <ErrorState error={runsState.error} onRetry={() => void runsState.reload()} /> : filteredRuns.length ? <div className="report-card-grid">{filteredRuns.map((run) => <button className="report-library-card" key={run.id} onClick={() => select(run.id)}><div className="report-library-top"><span className="report-file-icon"><FileText size={22} /></span><StatusBadge status={run.status} /></div><span className="eyebrow">EQUITY RESEARCH</span><h2>{run.ticker}</h2><p>{run.company_name ?? run.id}</p><dl><div><dt>As-of date</dt><dd>{run.as_of ?? '—'}</dd></div><div><dt>Preset</dt><dd>{run.preset ?? '—'}</dd></div><div><dt>Created</dt><dd>{formatDateTime(run.created_at)}</dd></div></dl><span className="open-report">{run.status === 'completed' ? '打开研究报告' : '尝试加载报告'}<ArrowRight size={15} /></span></button>)}</div> : <EmptyState icon={<FileSearch size={30} />} title={query ? '没有匹配的研究运行' : '暂无研究报告'} description={query ? '请调整搜索关键词。' : '完成一次研究后，报告将出现在这里。'} action={<Link className="button button-primary button-sm" to="/research/new">创建研究</Link>} />}
    </> : <div className="report-detail-layout">
      <aside className="report-run-panel"><Link to="/reports" className="back-link"><ArrowLeft size={14} />报告库</Link><div className="search-input"><Search size={15} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="筛选 runs…" /></div><div className="report-run-list">{filteredRuns.map((run) => <button key={run.id} className={run.id === selectedId ? 'selected' : ''} onClick={() => select(run.id)}><span><strong>{run.ticker}</strong><StatusBadge status={run.status} /></span><small>{run.as_of ?? run.id}</small></button>)}</div></aside>
      <div className="report-document">{reportState.loading && !reportState.data ? <Card><LoadingState label="正在加载报告、指标与证据…" /></Card> : reportState.error && !reportState.data ? <ErrorState error={reportState.error} onRetry={() => void reportState.reload()} /> : reportState.data ? <ReportView report={reportState.data} /> : <EmptyState title="报告为空" description="服务端未返回报告内容。" />}</div>
    </div>}
  </div>;
}

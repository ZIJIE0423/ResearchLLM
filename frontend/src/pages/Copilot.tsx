import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ArrowRight, Bot, Calculator, ExternalLink, FileText, Link2, Plus, Send, Sparkles, User } from 'lucide-react';
import { researchApi } from '../api';
import { STATIC_DEMO } from '../api/client';
import { DEMO_RUN_ID } from '../api/demo';
import { useAsync } from '../api/hooks';
import { Button, Card, DataContent, EmptyState, ErrorState, Field, LoadingState, Modal, Notice, PageHeader } from '../components/ui';
import type { CopilotMessage } from '../types';
import { formatDateTime } from '../utils/format';

const prompts = [
  '总结这份报告最重要的三个 findings，并逐条给出引用。',
  '补充说明估值指标的计算口径、输入期间与局限。',
  '哪些关键结论只有部分证据支持？请引用 missing data。',
];

function newSessionId(): string {
  return typeof crypto.randomUUID === 'function' ? crypto.randomUUID() : `session-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function MessageBubble({ message }: { message: CopilotMessage }) {
  return <article className={`chat-message ${message.role}`}>
    <div className="chat-avatar">{message.role === 'assistant' ? <Bot size={18} /> : <User size={18} />}</div>
    <div className="chat-bubble"><div className="chat-role"><strong>{message.role === 'assistant' ? 'Research Copilot' : 'You'}</strong><span>{formatDateTime(message.created_at)}</span></div><DataContent value={message.content} />
      {message.calculation !== undefined && message.calculation !== null && <div className="calculation-note"><div><Calculator size={15} /><strong>补充计算说明</strong></div><DataContent value={message.calculation} /></div>}
      {message.citations.length > 0 && <div className="chat-citations"><span><Link2 size={13} />Citations</span>{message.citations.map((citation) => <div key={citation.id}><code>[{citation.id}]</code><span><strong>{citation.title}</strong>{citation.excerpt && <small>{citation.excerpt}</small>}</span>{citation.url && <a href={citation.url} target="_blank" rel="noreferrer" aria-label="打开引用"><ExternalLink size={13} /></a>}</div>)}</div>}
    </div>
  </article>;
}

export default function Copilot() {
  const { runId } = useParams();
  const navigate = useNavigate();
  const runsState = useAsync(researchApi.runs, []);
  const [selectedId, setSelectedId] = useState(runId ?? '');
  const [sessionId, setSessionId] = useState('');
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState('');
  const [showVersion, setShowVersion] = useState(false);
  const [versionInstructions, setVersionInstructions] = useState('');
  const [creatingVersion, setCreatingVersion] = useState(false);
  const [versionError, setVersionError] = useState('');
  const chatEndRef = useRef<HTMLDivElement>(null);
  const completedRuns = (runsState.data ?? []).filter((run) => run.status === 'completed');
  const selectedRun = runsState.data?.find((run) => run.id === selectedId);
  const reportState = useAsync(() => selectedId ? researchApi.report(selectedId) : Promise.resolve(null), [selectedId]);
  const sessionState = useAsync(() => selectedId && sessionId ? researchApi.copilotSession(selectedId, sessionId) : Promise.resolve(null), [selectedId, sessionId]);

  useEffect(() => { if (runId) setSelectedId(runId); }, [runId]);
  useEffect(() => {
    if (!runId && !selectedId && completedRuns.length) {
      setSelectedId(completedRuns[0].id);
      navigate(`/copilot/${completedRuns[0].id}`, { replace: true });
    }
  }, [runId, selectedId, completedRuns, navigate]);
  useEffect(() => {
    if (!selectedId) { setSessionId(''); return; }
    if (STATIC_DEMO) {
      setSessionId(selectedId === DEMO_RUN_ID ? 'live_validation' : 'demo-empty-session');
      return;
    }
    const key = `equity-copilot-session:${selectedId}`;
    const saved = window.localStorage.getItem(key);
    const id = saved || newSessionId();
    if (!saved) window.localStorage.setItem(key, id);
    setSessionId(id);
  }, [selectedId]);
  useEffect(() => { chatEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); }, [sessionState.data?.messages.length, sending]);

  const bindRun = (id: string) => {
    setSelectedId(id);
    navigate(`/copilot/${id}`);
  };

  const send = async (value = input) => {
    if (STATIC_DEMO) return;
    const message = value.trim();
    if (!message || !selectedId || !sessionId || sending) return;
    setSending(true);
    setSendError('');
    setInput('');
    try {
      let session = await researchApi.sendCopilotMessage(selectedId, sessionId, message);
      if (session.id && session.id !== sessionId) {
        setSessionId(session.id);
        window.localStorage.setItem(`equity-copilot-session:${selectedId}`, session.id);
      }
      if (!session.messages.length) session = await researchApi.copilotSession(selectedId, session.id || sessionId);
      sessionState.setData(session);
    } catch (error) {
      setInput(message);
      setSendError(error instanceof Error ? error.message : String(error));
    } finally {
      setSending(false);
    }
  };

  const resetSession = () => {
    if (!selectedId || !window.confirm('开始新会话？当前会话仍保留在服务端，但此浏览器将不再显示它。')) return;
    const id = newSessionId();
    window.localStorage.setItem(`equity-copilot-session:${selectedId}`, id);
    setSessionId(id);
    sessionState.setData(null);
  };

  const createVersion = async () => {
    if (!selectedId) return;
    setCreatingVersion(true);
    setVersionError('');
    try {
      const run = await researchApi.createVersion(selectedId, versionInstructions.trim());
      if (!run.id) throw new Error('服务端未返回新版本的 run ID。');
      navigate(`/monitor/${run.id}`);
    } catch (error) {
      setVersionError(error instanceof Error ? error.message : String(error));
    } finally {
      setCreatingVersion(false);
    }
  };

  return <div className="copilot-page">
    <PageHeader eyebrow="GROUNDED ASSISTANT" title="Research Copilot" description="围绕已绑定报告提问，回答保留证据引用；可补充计算说明并创建可追溯的新版本。" actions={<><Button variant="secondary" onClick={resetSession} disabled={STATIC_DEMO || !selectedId}>新会话</Button><Button icon={<Plus size={15} />} disabled={STATIC_DEMO || !selectedId} title={STATIC_DEMO ? '静态快照不会创建新研究版本' : undefined} onClick={() => setShowVersion(true)}>生成新版本</Button></>} />
    {STATIC_DEMO && <Notice title="真实 Copilot 历史问答快照"><p>主样例保留了模型真实调用 calculate_growth 与 lookup_metric 的回答、计算输入和来源引用。输入框在静态站点中只读，接入后端后可继续追问。</p></Notice>}
    <Card className="copilot-binding"><div><FileText size={18} /><span>绑定研究报告</span></div><select value={selectedId} onChange={(event) => bindRun(event.target.value)} disabled={runsState.loading || !completedRuns.length}><option value="">选择已完成的报告…</option>{completedRuns.map((run) => <option key={run.id} value={run.id}>{run.ticker} · {run.as_of ?? run.id} · v{run.version ?? 1}</option>)}</select>{selectedRun && <Link to={`/reports/${selectedRun.id}`}>查看原报告 <ArrowRight size={14} /></Link>}</Card>
    {runsState.error && <ErrorState error={runsState.error} onRetry={() => void runsState.reload()} />}
    {!runsState.loading && !completedRuns.length && !runsState.error && <EmptyState title="暂无可绑定的已完成报告" description="先完成一次研究运行，再使用 Copilot 进行有引用的追问。" action={<Link className="button button-primary button-sm" to="/research/new">New Research</Link>} />}
    {selectedId && <div className="copilot-layout">
      <Card className="chat-panel">
        <div className="chat-header"><div><span className="copilot-icon"><Sparkles size={18} /></span><div><strong>{reportState.data?.title ?? `${selectedRun?.ticker ?? 'Research'} Copilot`}</strong><small>Session {sessionId.slice(0, 8)} · {STATIC_DEMO ? '真实历史问答快照' : '会话由服务端持久化'}</small></div></div><span className="grounded-badge"><Link2 size={12} />Grounded in report</span></div>
        <div className="chat-messages">
          {sessionState.loading && !sessionState.data ? <LoadingState label="正在恢复持久会话…" /> : <>
            {sessionState.error && !sessionState.data?.messages.length && <Notice tone="warning" title="未能恢复已有会话">{sessionState.error.message}。你仍可发送第一条消息以创建会话。</Notice>}
            {!sessionState.data?.messages.length && <div className="chat-welcome"><span><Bot size={25} /></span><h2>一起审阅这份研究</h2><p>回答应基于报告与证据。若数据不足，请要求 Copilot 明确说明，而不是推测。</p><div className="suggested-prompts">{prompts.map((prompt) => <button key={prompt} onClick={() => void send(prompt)} disabled={STATIC_DEMO || sending}>{prompt}<ArrowRight size={14} /></button>)}</div></div>}
            {sessionState.data?.messages.map((message, index) => <MessageBubble key={`${message.id}-${index}`} message={message} />)}
            {sending && <div className="assistant-thinking"><Bot size={16} /><span>Copilot 正在检索报告与证据…</span><i /><i /><i /></div>}
          </>}
          <div ref={chatEndRef} />
        </div>
        <div className="chat-composer">{sendError && <Notice tone="error">{sendError}</Notice>}<textarea value={input} onChange={(event) => setInput(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); void send(); } }} placeholder={STATIC_DEMO ? '静态演示仅展示已导出的真实问答；连接后端后可继续提问。' : '询问报告结论、计算口径或证据… (Enter 发送，Shift+Enter 换行)'} rows={3} disabled={STATIC_DEMO || sending || !sessionId} /><div><span>回答不构成投资建议 · 请核查原始引用</span><Button icon={<Send size={15} />} loading={sending} disabled={STATIC_DEMO || !input.trim() || !sessionId} onClick={() => void send()}>发送</Button></div></div>
      </Card>
      <aside className="copilot-context"><Card><h3>Report Context</h3>{reportState.loading ? <LoadingState compact /> : reportState.error ? <Notice tone="warning">报告上下文加载失败：{reportState.error.message}</Notice> : reportState.data && <><dl className="summary-list"><div><dt>公司</dt><dd>{reportState.data.ticker}</dd></div><div><dt>As-of date</dt><dd>{reportState.data.as_of ?? '—'}</dd></div><div><dt>Version</dt><dd>{reportState.data.version ?? '—'}</dd></div><div><dt>Evidence</dt><dd>{reportState.data.evidence.length} 条</dd></div></dl><div className="context-summary"><strong>Executive Summary</strong><DataContent value={reportState.data.executive_summary} /></div></>}</Card><Card className="copilot-boundary"><Calculator size={18} /><h3>计算透明性</h3><p>可直接要求“补充计算说明”。Copilot 返回的公式、输入与限制会显示在对应回答中。</p></Card></aside>
    </div>}
    {showVersion && <Modal title="生成报告新版本" description={`基于 ${selectedRun?.ticker ?? ''} / ${selectedId} 创建新的研究运行，原版本不会被覆盖。`} onClose={() => setShowVersion(false)}><div className="modal-form">{versionError && <Notice tone="error">{versionError}</Notice>}<Field label="版本修改要求" hint="留空则沿用原配置；填写的要求会随版本请求提交。"><textarea rows={5} value={versionInstructions} onChange={(event) => setVersionInstructions(event.target.value)} placeholder="例如：补充最新季度的毛利率桥接分析，并保留原报告引用边界。" /></Field><Notice>新版本创建后将跳转至 Agent Monitor。实际运行配置与父版本关系以服务端响应为准。</Notice><div className="modal-actions"><Button variant="secondary" onClick={() => setShowVersion(false)}>取消</Button><Button loading={creatingVersion} onClick={createVersion}>创建并监控新版本</Button></div></div></Modal>}
  </div>;
}

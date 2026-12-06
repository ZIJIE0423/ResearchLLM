import { useEffect, useState } from 'react';
import { CheckCircle2, KeyRound, LockKeyhole, Save, Server, Settings2, TestTube2 } from 'lucide-react';
import { researchApi } from '../api';
import { STATIC_DEMO } from '../api/client';
import { useAsync } from '../api/hooks';
import { Button, Card, DataContent, Field, LoadingState, ErrorState, Notice, PageHeader } from '../components/ui';
import type { UnknownRecord } from '../types';

export default function Settings() {
  const settingsState = useAsync(researchApi.llmSettings, []);
  const [baseUrl, setBaseUrl] = useState('');
  const [model, setModel] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [actionError, setActionError] = useState('');
  const [saveSuccess, setSaveSuccess] = useState('');
  const [testResult, setTestResult] = useState<unknown>(null);

  useEffect(() => {
    if (!settingsState.data) return;
    setBaseUrl(settingsState.data.base_url);
    setModel(settingsState.data.model);
    setApiKey('');
  }, [settingsState.data]);

  const payload = (): UnknownRecord => ({ base_url: baseUrl.trim(), model: model.trim(), ...(apiKey ? { api_key: apiKey } : {}) });

  const validate = () => {
    if (!baseUrl.trim() || !model.trim()) {
      setActionError('请填写 Base URL 和模型名称。');
      return false;
    }
    try {
      const url = new URL(baseUrl.trim());
      if (url.protocol !== 'https:' || url.username || url.password || url.search || url.hash) throw new Error();
    } catch {
      setActionError('Base URL 必须是 HTTPS，且不能包含账号、查询参数或 fragment。');
      return false;
    }
    return true;
  };

  const save = async () => {
    if (!validate()) return;
    setSaving(true);
    setActionError('');
    setSaveSuccess('');
    setTestResult(null);
    try {
      const saved = await researchApi.saveLlmSettings(payload());
      settingsState.setData(saved);
      setApiKey('');
      setSaveSuccess('LLM 配置已由服务端保存。页面未持久化 API Key。');
    } catch (error) {
      setActionError(error instanceof Error ? error.message : String(error));
    } finally {
      setSaving(false);
    }
  };

  const clearKey = async () => {
    if (!window.confirm('确定清除服务端保存的 LLM API Key 吗？清除后，新研究和 Copilot 将无法调用模型。')) return;
    setSaving(true); setActionError(''); setSaveSuccess(''); setTestResult(null);
    try {
      const saved = await researchApi.saveLlmSettings({ ...payload(), clear_api_key: true });
      settingsState.setData(saved); setApiKey(''); setSaveSuccess('服务端 API Key 已清除。');
    } catch (error) { setActionError(error instanceof Error ? error.message : String(error)); }
    finally { setSaving(false); }
  };

  const test = async () => {
    if (!validate()) return;
    setTesting(true);
    setActionError('');
    setSaveSuccess('');
    setTestResult(null);
    try {
      setTestResult(await researchApi.testLlmSettings(payload()));
    } catch (error) {
      setActionError(error instanceof Error ? error.message : String(error));
    } finally {
      setTesting(false);
    }
  };

  return <div className="settings-page">
    <PageHeader eyebrow="SYSTEM CONFIGURATION" title="Settings" description="配置研究 Agent 使用的 DeepSeek 或 OpenAI-compatible 模型服务。" />
    {STATIC_DEMO && <Notice title="配置结构快照"><p>这里展示服务端 LLM 配置界面的字段与安全边界。静态站点不保存设置、不测试连接，也不保存任何密钥；真实配置由后端 <code>PUT /api/settings/llm</code> 完成。</p></Notice>}
    <div className="settings-layout"><Card className="settings-form-card"><div className="card-title-row"><div><h2>LLM Connection</h2><p>凭据由后端保存；前端只接收 key_configured 状态。</p></div><Settings2 size={19} /></div>
      {settingsState.loading ? <LoadingState label="正在读取模型配置…" /> : settingsState.error && !settingsState.data ? <ErrorState error={settingsState.error} onRetry={() => void settingsState.reload()} /> : <div className="settings-form">
        {actionError && <Notice tone="error">{actionError}</Notice>}{saveSuccess && <Notice tone="success">{saveSuccess}</Notice>}
        <Field label="Base URL" required hint="包含服务端要求的 API 路径，例如兼容服务通常使用 /v1。"><div className="input-with-icon"><Server size={15} /><input type="url" value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} placeholder="https://api.deepseek.com" /></div></Field>
        <Field label="Model" required hint="模型名称必须与当前服务商账户可用模型一致。"><input value={model} onChange={(event) => setModel(event.target.value)} placeholder="deepseek-chat" /></Field>
        <Field label="API Key" hint={settingsState.data?.key_configured ? '服务端已配置 Key。留空保存不会替换现有 Key。' : '当前未配置 Key。留空可保存其他连接字段，但不能进行需要认证的调用。'}><div className="input-with-icon"><KeyRound size={15} /><input type="password" autoComplete="new-password" value={apiKey} onChange={(event) => setApiKey(event.target.value)} placeholder={settingsState.data?.key_configured ? '••••••••••••（留空保持不变）' : '输入 API Key'} /></div></Field>
        <div className="key-status-row"><span>服务端凭据状态</span>{settingsState.data?.key_configured ? <span className="key-configured"><CheckCircle2 size={14} />Key configured</span> : <span className="key-missing">Key not configured</span>}</div>
        <div className="settings-actions"><Button variant="secondary" icon={<TestTube2 size={15} />} loading={testing} disabled={STATIC_DEMO || !settingsState.data?.key_configured && !apiKey} title={STATIC_DEMO ? '静态快照不会发起模型连接测试' : !settingsState.data?.key_configured && !apiKey ? '请先输入 API Key，或先在服务端配置 Key' : undefined} onClick={test}>测试当前配置</Button><Button variant="secondary" disabled={STATIC_DEMO || saving || !settingsState.data?.key_configured} onClick={clearKey}>清除服务端 Key</Button><Button icon={<Save size={15} />} loading={saving} disabled={STATIC_DEMO} title={STATIC_DEMO ? '静态快照不保存服务端设置' : undefined} onClick={save}>保存设置</Button></div>
        {testResult !== null && <div className="test-result"><h3>连接测试响应</h3><DataContent value={testResult} /></div>}
      </div>}
    </Card><aside className="settings-aside"><Card className="security-card"><LockKeyhole size={22} /><h3>凭据安全</h3><p>API Key 仅在本次输入期间存在于页面内存，并通过 PUT /api/settings/llm 或测试接口发送。</p><ul><li>不写入 localStorage</li><li>不从服务端回显密钥</li><li>保存后立即清空输入框</li><li>不要在报告或 Custom instructions 中粘贴密钥</li></ul></Card><Card><h3>连接说明</h3><p className="muted">测试当前配置会发送页面中的 base_url、model；只有新输入的 Key 才会随请求发送。Key 留空时复用服务端凭据，且测试不会保存页面配置。</p></Card></aside></div>
  </div>;
}

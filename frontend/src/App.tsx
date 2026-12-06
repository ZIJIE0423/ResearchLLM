import { lazy, Suspense } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import Layout from './components/Layout';
import { LoadingState } from './components/ui';
import { STATIC_DEMO } from './api/client';
import { DEMO_RUN_ID } from './api/demo';

const NewResearch = lazy(() => import('./pages/NewResearch'));
const AgentMonitor = lazy(() => import('./pages/AgentMonitor'));
const Reports = lazy(() => import('./pages/Reports'));
const Copilot = lazy(() => import('./pages/Copilot'));
const Schedules = lazy(() => import('./pages/Schedules'));
const DataSources = lazy(() => import('./pages/DataSources'));
const Settings = lazy(() => import('./pages/Settings'));

export default function App() {
  return <Suspense fallback={<LoadingState label="正在加载工作区…" />}><Routes>
    <Route element={<Layout />}>
      <Route index element={<Navigate to={STATIC_DEMO ? `/reports/${DEMO_RUN_ID}` : '/research/new'} replace />} />
      <Route path="/research/new" element={<NewResearch />} />
      <Route path="/monitor" element={<AgentMonitor />} />
      <Route path="/monitor/:runId" element={<AgentMonitor />} />
      <Route path="/reports" element={<Reports />} />
      <Route path="/reports/:runId" element={<Reports />} />
      <Route path="/copilot" element={<Copilot />} />
      <Route path="/copilot/:runId" element={<Copilot />} />
      <Route path="/schedules" element={<Schedules />} />
      <Route path="/data-sources" element={<DataSources />} />
      <Route path="/settings" element={<Settings />} />
      <Route path="*" element={<Navigate to="/research/new" replace />} />
    </Route>
  </Routes></Suspense>;
}

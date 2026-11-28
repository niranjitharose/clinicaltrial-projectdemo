import { useEffect, useState } from 'react';
import { api } from './api.js';
import { RoleContext } from './components/ui.jsx';
import Dashboard from './pages/Dashboard.jsx';
import Investigate from './pages/Investigate.jsx';
import ReviewQueue from './pages/ReviewQueue.jsx';
import Memory from './pages/Memory.jsx';

const NAV = [
  { key: 'dashboard', label: 'Dashboard' },
  { key: 'investigate', label: 'Trial investigation' },
  { key: 'review', label: 'Review queue', reviewer: true },
  { key: 'memory', label: 'Memory and history', reviewer: true },
];

export default function App() {
  const [page, setPage] = useState('dashboard');
  const [selected, setSelected] = useState(null);
  const [role, setRole] = useState('user');
  const [health, setHealth] = useState(null);
  const [offline, setOffline] = useState(false);

  useEffect(() => { api.health().then(setHealth).catch(() => setOffline(true)); }, []);

  function switchRole(r) {
    setRole(r);
    if (r === 'user' && (page === 'review' || page === 'memory')) setPage('dashboard');
  }
  function openTrial(id) { setSelected(id); setPage('investigate'); }

  return (
    <RoleContext.Provider value={role}>
      <div className="layout">
        <aside className="sidebar">
          <div className="brand">
            <div className="brand-name">RegiTrace</div>
            <div className="brand-sub">Research-integrity gap detector</div>
          </div>
          <div className="role">
            <button className={role === 'user' ? 'on' : ''} onClick={() => switchRole('user')}>User</button>
            <button className={role === 'reviewer' ? 'on' : ''} onClick={() => switchRole('reviewer')}>Reviewer</button>
          </div>
          <nav>
            {NAV.filter((n) => !n.reviewer || role === 'reviewer').map((n) => (
              <button key={n.key} className={`nav ${page === n.key ? 'active' : ''}`} onClick={() => setPage(n.key)}>{n.label}</button>
            ))}
          </nav>
          <div className="sidebar-foot">
            {health && (<><div>Agents: <b>{health.engine}</b></div><div>Explanations: <b>{health.llm}</b></div></>)}
            <div className="demo-note">Demo data is synthetic (fictional trials).</div>
          </div>
        </aside>
        <main className="main">
          <div className="disclaimer">
            Demo analyses are illustrative. They are not clinical judgements or findings of research misconduct. Every gap is a flag for human review.
          </div>
          {offline && (<div className="banner">Cannot reach the backend. Start it with <code>uvicorn main:app --reload --port 8000</code> in the backend folder.</div>)}
          {page === 'dashboard' && <Dashboard onOpenTrial={openTrial} />}
          {page === 'investigate' && <Investigate selectedId={selected} onSelect={setSelected} />}
          {page === 'review' && <ReviewQueue onOpenTrial={openTrial} />}
          {page === 'memory' && <Memory />}
        </main>
      </div>
    </RoleContext.Provider>
  );
}

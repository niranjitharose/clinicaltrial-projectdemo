import { useEffect, useState } from 'react';
import { api } from '../api.js';
import { AGENT_LABEL, Stat, RiskBadge, Badge } from '../components/ui.jsx';

function Bars({ data, labels = {}, colour }) {
  const entries = Object.entries(data || {});
  const max = Math.max(1, ...entries.map(([, v]) => v));
  if (!entries.length) return <div className="muted">No data yet.</div>;
  return (
    <div className="bars">
      {entries.map(([k, v]) => (
        <div className="bar-row" key={k}>
          <div className="bar-label">{labels[k] || k}</div>
          <div className="bar-track"><div className={`bar-fill ${colour || ''}`} style={{ width: `${(v / max) * 100}%` }} /></div>
          <div className="bar-num">{v}</div>
        </div>
      ))}
    </div>
  );
}

export default function Dashboard({ onOpenTrial }) {
  const [stats, setStats] = useState(null);
  const [trials, setTrials] = useState([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');

  async function load() {
    try {
      const [s, t] = await Promise.all([api.stats(), api.trials()]);
      setStats(s);
      setTrials(t);
    } catch (e) {
      setErr(e.message);
    }
  }
  useEffect(() => { load(); }, []);

  async function runAll() {
    setBusy(true);
    try { await api.auditAll(); await load(); } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }
  async function resetDemo() {
    if (!window.confirm('Reset demo data? This clears all review decisions and memory.')) return;
    setBusy(true);
    try { await api.reset(); await load(); } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }

  if (err) return <div className="error">{err}</div>;
  if (!stats) return <div className="muted">Loading...</div>;

  // Put trials that still need their first audit at the top for easy demoing.
  const sorted = [...trials].sort((a, b) => {
    if (!a.audit_id && b.audit_id) return -1;
    if (a.audit_id && !b.audit_id) return 1;
    return (b.score ?? -1) - (a.score ?? -1);
  });

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Dashboard</h1>
          <p className="muted">Overview of trials checked and possible reporting gaps. Gaps are flags for human review, not proof of misconduct.</p>
        </div>
        <div className="actions">
          <button className="btn" disabled={busy} onClick={resetDemo}>Reset demo</button>
          <button className="btn btn-primary" disabled={busy} onClick={runAll}>{busy ? 'Running agents...' : 'Audit all trials'}</button>
        </div>
      </div>

      <div className="stat-grid">
        <Stat label="Trials in registry" value={stats.trials_total} />
        <Stat label="Trials checked" value={stats.trials_checked} hint={`${stats.trials_total - stats.trials_checked} not yet audited`} />
        <Stat label="Trials with possible gaps" value={stats.trials_with_gaps} />
        <Stat label="Possible gaps found" value={stats.gaps_found} />
        <Stat label="Awaiting review" value={stats.in_queue} hint={`${stats.reviewed} reviewed`} />
      </div>

      <div className="grid-3">
        <div className="card"><h3>Gaps by agent</h3><Bars data={stats.by_agent} labels={AGENT_LABEL} /></div>
        <div className="card"><h3>Gaps by severity</h3><Bars data={stats.by_severity} colour="amber" /></div>
        <div className="card"><h3>Review outcomes</h3>
          <Bars data={stats.by_status} labels={{ pending: 'Pending', valid: 'Valid', false_positive: 'False positive', inconclusive: 'Inconclusive' }} colour="purple" />
        </div>
      </div>

      <div className="card">
        <h3>Trials by audit status and risk score</h3>
        <table className="table">
          <thead><tr><th>Trial</th><th>Title</th><th>Sponsor</th><th>Audit status</th><th>Risk</th><th>Score</th><th>Gaps</th><th>Pending</th></tr></thead>
          <tbody>
            {sorted.map((t) => (
              <tr key={t.id} className="clickable" onClick={() => onOpenTrial(t.id)}>
                <td><b>{t.id}</b></td>
                <td>{t.title}</td>
                <td>{t.sponsor}</td>
                <td><Badge kind={t.audit_id ? 'green' : 'amber'}>{t.audit_id ? 'Checked' : 'Not checked'}</Badge></td>
                <td><RiskBadge risk={t.risk} /></td>
                <td>{t.score ?? '-'}</td>
                <td>{t.finding_count ?? '-'}</td>
                <td>{t.pending ? <Badge kind="amber">{t.pending}</Badge> : '-'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

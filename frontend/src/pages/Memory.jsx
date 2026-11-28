import { useEffect, useState } from 'react';
import { api } from '../api.js';
import { AGENT_LABEL, Badge, Empty, StatusBadge } from '../components/ui.jsx';

export default function Memory() {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');

  async function load() {
    try { setData(await api.memory()); } catch (e) { setErr(e.message); }
  }
  useEffect(() => { load(); }, []);

  async function reapply() {
    setBusy(true);
    try { await api.auditAll(); await load(); } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }

  if (err) return <div className="error">{err}</div>;
  if (!data) return <div className="muted">Loading...</div>;

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Memory</h1>
          <p className="muted">RegiTrace saves every review decision. When the same kind of finding appears again, its confidence is adjusted, and a decision already made for the same trial is carried forward.</p>
        </div>
        <button className="btn btn-primary" disabled={busy} onClick={reapply}>{busy ? 'Running agents...' : 'Re-run all audits with memory'}</button>
      </div>

      <div className="card">
        <h3>Learned rules (procedural memory)</h3>
        {data.rules.length === 0 ? (
          <Empty>No rules yet. Review some findings and they will appear here.</Empty>
        ) : (
          <table className="table">
            <thead><tr><th>Agent</th><th>Finding type</th><th>Valid</th><th>False positive</th><th>Inconclusive</th><th>Confidence factor</th><th>Effect</th></tr></thead>
            <tbody>
              {data.rules.map((r) => (
                <tr key={r.agent + r.type}>
                  <td>{AGENT_LABEL[r.agent]}</td>
                  <td>{r.type.replaceAll('_', ' ')}</td>
                  <td>{r.valid}</td><td>{r.false_positive}</td><td>{r.inconclusive}</td>
                  <td><b>x{r.factor}</b></td>
                  <td><Badge kind={r.factor < 1 ? 'green' : r.factor > 1 ? 'red' : 'gray'}>{r.effect}</Badge></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <div className="card">
        <h3>Review history (episodic memory)</h3>
        {data.history.length === 0 ? (
          <Empty>No review decisions saved yet.</Empty>
        ) : (
          <table className="table">
            <thead><tr><th>When</th><th>Trial</th><th>Agent and finding</th><th>Decision</th><th>Note</th></tr></thead>
            <tbody>
              {data.history.map((h) => (
                <tr key={h.id}>
                  <td className="nowrap">{h.reviewed_at.replace('T', ' ')}</td>
                  <td><b>{h.trial_id}</b><div className="muted small">{h.trial_title}</div></td>
                  <td>{AGENT_LABEL[h.agent]}<div className="muted small">{h.type.replaceAll('_', ' ')}</div></td>
                  <td><StatusBadge status={h.decision} /></td>
                  <td>{h.note || <span className="muted">-</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

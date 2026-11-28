import { createContext, useContext, useState } from 'react';
import { api } from '../api.js';

export const RoleContext = createContext('user');

export const AGENT_LABEL = {
  broken_promises: 'Broken Promises',
  missing_results: 'Missing Results',
  track_record: 'Track Record',
  pattern_finder: 'Pattern Finder',
  side_effect_checker: 'Side Effect Checker',
  timeline_analyst: 'Timeline Analyst',
};

export const DECISIONS = [
  { key: 'valid', label: 'Valid' },
  { key: 'false_positive', label: 'False positive' },
  { key: 'inconclusive', label: 'Inconclusive' },
];

export const STATUS_LABEL = {
  pending: 'Pending review',
  valid: 'Valid',
  false_positive: 'False positive',
  inconclusive: 'Inconclusive',
};

export function Badge({ kind = 'gray', children }) {
  return <span className={`badge badge-${kind}`}>{children}</span>;
}

export function RiskBadge({ risk }) {
  if (!risk) return <Badge kind="gray">Not audited</Badge>;
  const kind = risk === 'High' ? 'red' : risk === 'Medium' ? 'amber' : 'green';
  return <Badge kind={kind}>{risk} risk</Badge>;
}

export function SevBadge({ severity }) {
  const kind = severity === 'high' ? 'red' : severity === 'medium' ? 'amber' : 'blue';
  return <Badge kind={kind}>{severity}</Badge>;
}

export function StatusBadge({ status }) {
  const kind = status === 'valid' ? 'red' : status === 'false_positive' ? 'green'
    : status === 'inconclusive' ? 'purple' : 'gray';
  return <Badge kind={kind}>{STATUS_LABEL[status] || status}</Badge>;
}

export function Stat({ label, value, hint }) {
  return (
    <div className="card stat">
      <div className="stat-value">{value}</div>
      <div className="stat-label">{label}</div>
      {hint && <div className="stat-hint">{hint}</div>}
    </div>
  );
}

export function ConfBar({ raw, value }) {
  const pct = Math.round(value * 100);
  const changed = raw !== undefined && Math.round(raw * 100) !== pct;
  return (
    <div className="conf">
      <div className="conf-track"><div className="conf-fill" style={{ width: `${pct}%` }} /></div>
      <span className="conf-text">
        {pct}%{changed && <span className="muted"> (was {Math.round(raw * 100)}%)</span>}
      </span>
    </div>
  );
}

export function Empty({ children }) {
  return <div className="empty">{children}</div>;
}

export function ReviewControls({ finding, onDone }) {
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');

  async function decide(decision) {
    setBusy(true);
    setErr('');
    try {
      await api.review(finding.id, { decision, note });
      setNote('');
      if (onDone) await onDone();
    } catch (e) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="review">
      <input
        className="note"
        placeholder="Optional note for the record"
        value={note}
        onChange={(e) => setNote(e.target.value)}
      />
      <div className="review-buttons">
        {DECISIONS.map((d) => (
          <button
            key={d.key}
            disabled={busy}
            className={`btn btn-${d.key} ${finding.status === d.key ? 'active' : ''}`}
            onClick={() => decide(d.key)}
          >
            {d.label}
          </button>
        ))}
      </div>
      {err && <div className="error">{err}</div>}
    </div>
  );
}

export function FindingCard({ finding, onDone, showTrial, onOpenTrial }) {
  const role = useContext(RoleContext);
  const ev = finding.evidence || {};
  const shown = Object.fromEntries(Object.entries(ev).filter(([k]) => !k.startsWith('memory')));
  const factor = ev.memory_factor;
  return (
    <div className={`card finding sev-${finding.severity}`}>
      <div className="finding-head">
        <div>
          {showTrial && (
            <div className="finding-trial">
              <button className="link" onClick={() => onOpenTrial(finding.trial_id)}>{finding.trial_id}</button>
              <span className="muted"> {finding.trial_title}</span>
            </div>
          )}
          <div className="finding-title">{finding.title}</div>
        </div>
        <div className="badges">
          <SevBadge severity={finding.severity} />
          <Badge kind="teal">{AGENT_LABEL[finding.agent]}</Badge>
          <StatusBadge status={finding.status} />
          {finding.flagged && finding.status === 'pending' && <Badge kind="amber">Flagged for review</Badge>}
          {finding.remembered && <Badge kind="purple">From memory</Badge>}
        </div>
      </div>
      <p className="finding-desc">{finding.description}</p>
      <div className="finding-meta">
        <div><span className="muted">Confidence</span><ConfBar raw={finding.raw_confidence} value={finding.confidence} /></div>
        {finding.needs_review && <Badge kind="amber">Low confidence: please review</Badge>}
        {factor !== undefined && factor !== 1 && (
          <span className="muted small">Memory adjustment x{factor}</span>
        )}
      </div>
      {finding.flagged && finding.flag_reason && <div className="muted small">Flag reason: {finding.flag_reason}</div>}
      <details className="evidence">
        <summary>Evidence</summary>
        <pre>{JSON.stringify(shown, null, 2)}</pre>
      </details>
      {role === 'reviewer' ? <ReviewControls finding={finding} onDone={onDone} /> : <FlagControls finding={finding} onDone={onDone} />}
    </div>
  );
}

export function FlagControls({ finding, onDone }) {
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  async function flag(on) {
    setBusy(true);
    try { await api.flag(finding.id, { flagged: on, reason }); setReason(''); if (onDone) await onDone(); } finally { setBusy(false); }
  }
  if (finding.status !== 'pending') {
    return <div className="muted small">A reviewer has decided: <b>{STATUS_LABEL[finding.status]}</b>.</div>;
  }
  if (finding.flagged) {
    return (
      <div className="review">
        <span className="muted small">Sent to the reviewer queue. Waiting for a decision.</span>
        <button className="btn" disabled={busy} onClick={() => flag(false)}>Withdraw flag</button>
      </div>
    );
  }
  return (
    <div className="review">
      <input className="note" placeholder="Why should a reviewer check this? (optional)" value={reason} onChange={(e) => setReason(e.target.value)} />
      <button className="btn btn-primary" disabled={busy} onClick={() => flag(true)}>Flag for review</button>
    </div>
  );
}

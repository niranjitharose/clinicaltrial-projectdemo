import { useEffect, useState } from 'react';
import { api } from '../api.js';
import { Empty, FindingCard } from '../components/ui.jsx';

const FILTERS = [
  { key: 'queue', label: 'Awaiting review' },
  { key: 'all', label: 'All findings' },
  { key: 'valid', label: 'Valid' },
  { key: 'false_positive', label: 'False positive' },
  { key: 'inconclusive', label: 'Inconclusive' },
];

export default function ReviewQueue({ onOpenTrial }) {
  const [filter, setFilter] = useState('queue');
  const [items, setItems] = useState(null);
  const [err, setErr] = useState('');

  async function load(f = filter) {
    try { setItems(await api.findings(f)); } catch (e) { setErr(e.message); }
  }
  useEffect(() => { load(filter); /* eslint-disable-next-line */ }, [filter]);

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Review queue</h1>
          <p className="muted">Gaps flagged by users, and low-confidence findings, wait here. A reviewer decides whether each is valid, a false positive or inconclusive. Low-confidence findings are shown first. Decisions are saved to memory.</p>
        </div>
      </div>
      <div className="tabs">
        {FILTERS.map((f) => (
          <button key={f.key} className={`tab ${filter === f.key ? 'active' : ''}`} onClick={() => setFilter(f.key)}>{f.label}</button>
        ))}
      </div>
      {err && <div className="error">{err}</div>}
      {!items && <div className="muted">Loading...</div>}
      {items && items.length === 0 && <Empty>Nothing here. {filter === 'queue' ? 'All findings have been reviewed.' : ''}</Empty>}
      {items && items.map((f) => (
        <FindingCard key={f.id} finding={f} showTrial onOpenTrial={onOpenTrial} onDone={() => load(filter)} />
      ))}
    </div>
  );
}

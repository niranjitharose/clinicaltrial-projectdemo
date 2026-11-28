import { useCallback, useEffect, useState } from 'react';
import { api } from '../api.js';
import { AGENT_LABEL, Badge, ConfBar, Empty, FindingCard, RiskBadge, SevBadge } from '../components/ui.jsx';

const EMPTY = { q: '', area: '', status: '', risk: '', publication: '', review: '' };

const TABS = [
  { key: 'compare', label: 'Outcome comparison' },
  { key: 'findings', label: 'Findings and review' },
  { key: 'analysis', label: 'AI analysis' },
  { key: 'agents', label: 'Agent activity' },
  { key: 'history', label: 'Review history' },
];

function OutcomeStatus({ status }) {
  const kind = status === 'Reported' ? 'green' : status === 'Timeframe changed' ? 'amber' : 'red';
  return <Badge kind={kind}>{status}</Badge>;
}

function Comparison({ audit, publication }) {
  const c = audit.comparison;
  return (
    <div>
      <div className="two-col">
        <div className="card">
          <h3>Registry entry</h3>
          <p className="muted small">Outcomes the researchers promised before the trial.</p>
        </div>
        <div className="card">
          <h3>Publication</h3>
          {publication ? (
            <>
              <div><b>{publication.title}</b></div>
              <div className="muted small">{publication.journal}, {publication.year} (PMID {publication.pmid})</div>
            </>
          ) : (
            <div className="muted">No linked publication was found for this trial.</div>
          )}
        </div>
      </div>

      <div className="card">
        <h3>Registered outcomes vs published outcomes</h3>
        <table className="table">
          <thead><tr><th>Type</th><th>Registered outcome</th><th>Published outcome</th><th>Match</th><th>Status</th></tr></thead>
          <tbody>
            {c.rows.map((r, i) => (
              <tr key={i} className={r.status === 'Not reported' || r.status === 'No publication' ? 'row-bad' : r.status === 'Timeframe changed' ? 'row-warn' : ''}>
                <td>{r.kind}</td>
                <td>{r.registered}</td>
                <td>{r.published || <span className="muted">Not found</span>}</td>
                <td>{c.has_publication ? `${Math.round(r.similarity * 100)}%` : '-'}</td>
                <td><OutcomeStatus status={r.status} /></td>
              </tr>
            ))}
          </tbody>
        </table>
        {c.added.length > 0 && (
          <div className="added">
            <h4>Reported in the publication but never registered</h4>
            <ul>{c.added.map((a, i) => <li key={i}>{a.published} <Badge kind="amber">Not pre-registered</Badge></li>)}</ul>
          </div>
        )}
        {c.has_publication && (
          <p className="muted small">
            Primary outcomes reported: {c.summary.primary_reported}/{c.summary.primary_total}. Secondary outcomes reported: {c.summary.secondary_reported}/{c.summary.secondary_total}.
          </p>
        )}
      </div>
    </div>
  );
}

function Analysis({ audit }) {
  const a = audit.analysis;
  return (
    <div>
      <div className="card analysis">
        <div className="analysis-head">
          <h3>AI analysis: what may be missing</h3>
          <Badge kind="purple">Source: {a.source}</Badge>
        </div>
        <p className="analysis-summary">{a.summary}</p>
        <p className="muted small">{a.disclaimer}</p>
      </div>
      {a.points.map((p, i) => (
        <div className="card" key={i}>
          <div className="finding-head">
            <div className="finding-title">{p.title}</div>
            <div className="badges"><SevBadge severity={p.severity} /><Badge kind="teal">{AGENT_LABEL[p.agent]}</Badge></div>
          </div>
          <p><b>Why it matters. </b>{p.explanation}</p>
          <p><b>Suggested next step. </b>{p.next_step}</p>
          {p.memory_note && <p className="muted small">{p.memory_note}</p>}
        </div>
      ))}
    </div>
  );
}

function Agents({ audit }) {
  return (
    <div className="card">
      <h3>Agent activity for the latest run</h3>
      <p className="muted small">Orchestrated by: <b>{audit.engine}</b>. The supervisor selects agents (filter-first), the selected agents run in parallel, then findings are merged using memory.</p>
      <table className="table">
        <thead><tr><th>Agent</th><th>Status</th><th>Gaps found</th><th>Time</th><th>Note</th></tr></thead>
        <tbody>
          {audit.trace.map((t, i) => (
            <tr key={i}>
              <td><b>{t.label}</b></td>
              <td><Badge kind={t.status === 'ok' ? 'green' : 'gray'}>{t.status === 'ok' ? 'ran' : 'skipped'}</Badge></td>
              <td>{t.agent === 'supervisor' ? '-' : t.count}</td>
              <td>{t.ms ? `${t.ms} ms` : '-'}</td>
              <td className="muted">{t.note}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function History({ reviews }) {
  return (
    <div className="card">
      <h3>Review history for this trial</h3>
      {reviews.length === 0 ? <Empty>No review decisions yet for this trial.</Empty> : (
        <table className="table">
          <thead><tr><th>When</th><th>Finding</th><th>Decision</th><th>Note</th></tr></thead>
          <tbody>{reviews.map((r) => (
            <tr key={r.id}><td className="nowrap">{r.reviewed_at.replace('T', ' ')}</td><td>{r.title}</td>
              <td><Badge kind={r.decision === 'valid' ? 'red' : r.decision === 'false_positive' ? 'green' : 'purple'}>{r.decision.replace('_', ' ')}</Badge></td>
              <td>{r.note || '-'}</td></tr>
          ))}</tbody>
        </table>
      )}
    </div>
  );
}

export default function Investigate({ selectedId, onSelect }) {
  const [trials, setTrials] = useState([]);
  const [filters, setFilters] = useState(EMPTY);
  const [facets, setFacets] = useState({ areas: [], statuses: [] });
  const setF = (k, v) => setFilters((f) => ({ ...f, [k]: v }));
  const [detail, setDetail] = useState(null);
  const [tab, setTab] = useState('compare');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');

  const loadTrials = useCallback(() => api.trials(filters).then(setTrials).catch((e) => setErr(e.message)), [filters]);
  const loadDetail = useCallback(async () => {
    if (!selectedId) return;
    try { setDetail(await api.trial(selectedId)); } catch (e) { setErr(e.message); }
  }, [selectedId]);

  useEffect(() => { loadTrials(); }, [loadTrials]);
  useEffect(() => { api.facets().then(setFacets).catch(() => {}); }, []);
  useEffect(() => { setDetail(null); loadDetail(); }, [loadDetail]);

  async function refresh() { await Promise.all([loadDetail(), loadTrials()]); }

  async function runAudit() {
    setBusy(true);
    try { setDetail(await api.audit(selectedId)); await loadTrials(); } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }

  const t = detail && detail.trial;
  const audit = detail && detail.audit;

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Trial investigation</h1>
          <p className="muted">Select a clinical trial, then compare what was registered with what was published.</p>
        </div>
      </div>
      {err && <div className="error">{err}</div>}

      <div className="investigate">
        <div className="left">
        <div className="card filters">
          <input placeholder="Search title, sponsor, condition or ID" value={filters.q} onChange={(e) => setF('q', e.target.value)} />
          <select value={filters.area} onChange={(e) => setF('area', e.target.value)}>
            <option value="">All research areas</option>{facets.areas.map((a) => <option key={a}>{a}</option>)}
          </select>
          <select value={filters.status} onChange={(e) => setF('status', e.target.value)}>
            <option value="">Any status</option>{facets.statuses.map((a) => <option key={a}>{a}</option>)}
          </select>
          <select value={filters.risk} onChange={(e) => setF('risk', e.target.value)}>
            <option value="">Any risk</option><option>High</option><option>Medium</option><option>Low</option>
          </select>
          <select value={filters.publication} onChange={(e) => setF('publication', e.target.value)}>
            <option value="">Publication: any</option><option value="yes">Has publication</option><option value="no">No publication</option>
          </select>
          <select value={filters.review} onChange={(e) => setF('review', e.target.value)}>
            <option value="">Review: any</option><option value="flagged">Flagged for review</option><option value="pending">Has unreviewed gaps</option>
          </select>
          <button className="btn" onClick={() => setFilters(EMPTY)}>Clear filters</button>
          <div className="muted small filters-count">{trials.length} trial(s) shown</div>
        </div>
        <div className="trial-list card">
          {trials.map((x) => (
            <button key={x.id} className={`trial-item ${x.id === selectedId ? 'active' : ''}`} onClick={() => onSelect(x.id)}>
              <div className="trial-item-top"><b>{x.id}</b><RiskBadge risk={x.risk} /></div>
              <div className="trial-item-title">{x.title}</div>
              <div className="muted small">{x.sponsor} · {x.research_area}</div>
            </button>
          ))}
        </div>
        </div>

        <div className="trial-detail">
          {!selectedId && <Empty>Select a trial from the list to investigate it.</Empty>}
          {selectedId && !detail && <div className="muted">Loading...</div>}
          {detail && (
            <>
              <div className="card">
                <div className="finding-head">
                  <div>
                    <div className="muted small">{t.id} · {t.phase} · {t.status}</div>
                    <h2>{t.title}</h2>
                    <div className="muted small">
                      {t.sponsor} · {t.condition} · {t.enrollment} participants · Start {t.start_date || '-'} · Planned end {t.planned_completion || '-'} · Actual end {t.actual_completion || '-'} · Registry results: {t.results_posted ? 'posted' : 'not posted'}
                    </div>
                  </div>
                  <div className="actions">
                    <a className="btn" target="_blank" rel="noopener noreferrer" href={`https://clinicaltrials.gov/search?term=${t.id}`} title="Demo IDs are placeholders; with real data this opens the actual registry record">Open in ClinicalTrials.gov</a>
                    <button className="btn btn-primary" disabled={busy} onClick={runAudit}>{busy ? 'Running agents...' : audit ? 'Re-run audit' : 'Run audit'}</button>
                  </div>
                </div>
                {audit && (
                  <div className="scoreline">
                    <RiskBadge risk={audit.risk} />
                    <div className="score">Reliability <b>{100 - audit.score}%</b> <span className="muted small">(risk score {audit.score}/100)</span></div>
                    <div className="muted small">{audit.finding_count} possible gap(s) · last run {audit.run_at.replace('T', ' ')} · {detail.history.length} run(s)</div>
                  </div>
                )}
              </div>

              {!audit && <Empty>This trial has not been audited yet. Click "Run audit".</Empty>}
              {audit && (
                <>
                  <div className="tabs">
                    {TABS.map((x) => (
                      <button key={x.key} className={`tab ${tab === x.key ? 'active' : ''}`} onClick={() => setTab(x.key)}>
                        {x.label}{x.key === 'findings' ? ` (${audit.findings.length})` : ''}
                      </button>
                    ))}
                  </div>
                  {tab === 'compare' && <Comparison audit={audit} publication={detail.publication} />}
                  {tab === 'findings' && (
                    audit.findings.length === 0
                      ? <Empty>No possible gaps were found for this trial.</Empty>
                      : audit.findings.map((f) => <FindingCard key={f.id} finding={f} onDone={refresh} />)
                  )}
                  {tab === 'analysis' && <Analysis audit={audit} />}
                  {tab === 'agents' && <Agents audit={audit} />}
                  {tab === 'history' && <History reviews={detail.reviews || []} />}
                </>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}

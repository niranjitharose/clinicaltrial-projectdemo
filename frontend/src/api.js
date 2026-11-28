async function req(path, opts = {}) {
  const res = await fetch('/api' + path, {
    headers: { 'Content-Type': 'application/json' },
    ...opts,
  });
  if (!res.ok) {
    let msg = res.statusText;
    try { msg = (await res.json()).detail || msg; } catch (e) { /* ignore */ }
    throw new Error(msg);
  }
  return res.json();
}

export const api = {
  health: () => req('/health'),
  stats: () => req('/stats'),
  trials: (p = {}) => req('/trials?' + new URLSearchParams(Object.entries(p).filter(([, v]) => v))),
  facets: () => req('/facets'),
  flag: (id, body) => req(`/findings/${id}/flag`, { method: 'POST', body: JSON.stringify(body) }),
  trial: (id) => req(`/trials/${id}`),
  audit: (id) => req(`/trials/${id}/audit`, { method: 'POST' }),
  auditAll: () => req('/audit-all', { method: 'POST' }),
  findings: (status = 'all') => req(`/findings?status=${status}`),
  review: (id, body) => req(`/findings/${id}/review`, { method: 'POST', body: JSON.stringify(body) }),
  memory: () => req('/memory'),
  reset: () => req('/reset', { method: 'POST' }),
};

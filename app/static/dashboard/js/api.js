// Fetch wrapper + error parsing. All paths are relative to the server root.
export class ApiError extends Error {
  constructor(message, { status = 0, errorType = null, runId = null, detail = null } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status; this.errorType = errorType; this.runId = runId; this.detail = detail;
  }
}

function describeDetail(detail, status) {
  if (detail == null) return { message: `Request failed (HTTP ${status})` };
  if (typeof detail === 'string') return { message: detail };
  if (Array.isArray(detail)) {
    const parts = detail.map((d) => {
      const loc = Array.isArray(d.loc) ? d.loc.filter((x) => x !== 'body').join('.') : '';
      return loc ? `${loc}: ${d.msg}` : String(d.msg || JSON.stringify(d));
    });
    return { message: parts.join(' · ') || 'Validation error' };
  }
  if (typeof detail === 'object') {
    return { message: detail.message || detail.error_type || JSON.stringify(detail),
      errorType: detail.error_type || null, runId: detail.run_id || null };
  }
  return { message: String(detail) };
}

export async function request(method, path, body) {
  let res;
  try {
    res = await fetch(path, {
      method,
      headers: body === undefined ? { Accept: 'application/json' } : { Accept: 'application/json', 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (e) {
    throw new ApiError('Cannot reach the server. Is it running?', { status: 0 });
  }
  let data = null;
  const text = await res.text();
  if (text) { try { data = JSON.parse(text); } catch { data = null; } }
  if (!res.ok) {
    const d = describeDetail(data && data.detail !== undefined ? data.detail : null, res.status);
    throw new ApiError(d.message, { status: res.status, errorType: d.errorType, runId: d.runId, detail: data && data.detail });
  }
  return { data, status: res.status };
}

export function qs(params) {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params || {})) if (v !== '' && v != null) u.set(k, v);
  const s = u.toString();
  return s ? `?${s}` : '';
}

export const api = {
  health: () => request('GET', '/health').then((r) => r.data),
  config: () => request('GET', '/agents/config').then((r) => r.data),
  stats: (days) => request('GET', `/agents/stats${qs({ days })}`).then((r) => r.data),
  runs: (p) => request('GET', `/agents/runs${qs(p)}`).then((r) => r.data),
  run: (id) => request('GET', `/agents/runs/${encodeURIComponent(id)}`).then((r) => r.data),
  resume: (id) => request('POST', `/agents/runs/${encodeURIComponent(id)}/resume`).then((r) => r.data),
  review: (id, body) => request('POST', `/agents/runs/${encodeURIComponent(id)}/review`, body).then((r) => r.data),
  logs: (p) => request('GET', `/agents/logs${qs(p)}`).then((r) => r.data),
  research: (body, params) => request('POST', `/agents/research-product${qs(params)}`, body),
  adCopy: (body, params) => request('POST', `/agents/generate-ad-copy${qs(params)}`, body),
  handleMessage: (body, params) => request('POST', `/agents/handle-message${qs(params)}`, body),
  analyze: (body) => request('POST', '/agents/analyze-campaign', body),
  // v0.3 — products
  products: () => request('GET', '/products').then((r) => r.data),
  createProduct: (body) => request('POST', '/products', body).then((r) => r.data),
  updateProduct: (id, body) => request('PATCH', `/products/${encodeURIComponent(id)}`, body).then((r) => r.data),
  deleteProduct: (id) => request('DELETE', `/products/${encodeURIComponent(id)}`).then((r) => r.data),
  productRuns: (id, p) => request('GET', `/products/${encodeURIComponent(id)}/runs${qs(p)}`).then((r) => r.data),
  // v0.3 — orders
  orders: (p) => request('GET', `/orders${qs(p)}`).then((r) => r.data),
  orderStats: (days) => request('GET', `/orders/stats${qs({ days })}`).then((r) => r.data),
  importOrders: (body) => request('POST', '/orders/import', body).then((r) => r.data),
  updateOrder: (id, body) => request('PATCH', `/orders/${encodeURIComponent(id)}`, body).then((r) => r.data),
  deleteOrder: (id) => request('DELETE', `/orders/${encodeURIComponent(id)}`).then((r) => r.data),
  contactOrder: (id, kind) => request('POST', `/orders/${encodeURIComponent(id)}/contact${qs({ kind: kind && kind !== 'confirmation' ? kind : '' })}`).then((r) => r.data),
  bulkOrders: (body) => request('POST', '/orders/bulk', body).then((r) => r.data),
  replyOrder: (id, body) => request('POST', `/orders/${encodeURIComponent(id)}/reply`, body).then((r) => r.data),
  // v0.4 — business settings, templates
  businessSettings: () => request('GET', '/settings/business').then((r) => r.data),
  saveBusinessSettings: (body) => request('PUT', '/settings/business', body).then((r) => r.data),
  templates: () => request('GET', '/settings/templates').then((r) => r.data),
  saveTemplate: (kind, lang, body) => request('PUT', `/settings/templates/${encodeURIComponent(kind)}/${encodeURIComponent(lang)}`, { body }).then((r) => r.data),
  resetTemplate: (kind, lang) => request('DELETE', `/settings/templates/${encodeURIComponent(kind)}/${encodeURIComponent(lang)}`).then((r) => r.data),
  previewTemplate: (body) => request('POST', '/settings/templates/preview', body).then((r) => r.data),
  // v0.4 — profit and ad spend
  profit: (p) => request('GET', `/analytics/profit${qs(p)}`).then((r) => r.data),
  adSpend: (p) => request('GET', `/ad-spend${qs(p)}`).then((r) => r.data),
  putAdSpend: (body) => request('PUT', '/ad-spend', body).then((r) => r.data),
  importAdSpend: (body) => request('POST', '/ad-spend/import', body).then((r) => r.data),
  deleteAdSpend: (id) => request('DELETE', `/ad-spend/${encodeURIComponent(id)}`).then((r) => r.data),
  // v0.4 — customers, today, search
  customers: (p) => request('GET', `/customers${qs(p)}`).then((r) => r.data),
  customer: (key) => request('GET', `/customers/${encodeURIComponent(key)}`).then((r) => r.data),
  blockCustomer: (key, reason) => request('POST', `/customers/${encodeURIComponent(key)}/block`, { reason }).then((r) => r.data),
  unblockCustomer: (key) => request('DELETE', `/customers/${encodeURIComponent(key)}/block`).then((r) => r.data),
  today: () => request('GET', '/today').then((r) => r.data),
  search: (q) => request('GET', `/search${qs({ q })}`).then((r) => r.data),
};

const TERMINAL = new Set(['succeeded', 'failed', 'needs_review', 'reviewed']);
// Poll a run every 2 s (max 5 min). onTick(run) is called on each response; returns the final run.
export async function pollRun(id, { onTick, signal, intervalMs = 2000, maxMs = 300000 } = {}) {
  const start = Date.now();
  for (;;) {
    if (signal && signal.aborted) throw new ApiError('Polling cancelled');
    const run = await api.run(id);
    if (onTick) onTick(run);
    if (TERMINAL.has(run.status)) return run;
    if (Date.now() - start > maxMs) throw new ApiError('Still running after 5 minutes. Check the run later in Activity Log.', { runId: id });
    await new Promise((r) => setTimeout(r, intervalMs));
  }
}

export function errorText(e) {
  if (e instanceof ApiError) {
    let m = e.message;
    if (e.errorType) m = `${m} (${e.errorType})`;
    return m;
  }
  return (e && e.message) || String(e);
}

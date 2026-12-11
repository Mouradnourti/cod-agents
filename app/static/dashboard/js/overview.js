import { api, errorText } from './api.js';
import { el, txt, skeleton, emptyState, notice, segmented, fmtMoney, fmtMoney0, fmtNum, fmtPct, timeAgo, statusPill, typeChip, button, STAGES, stageKind, colorClass, kpiTile } from './ui.js';
import { openRunDrawer } from './drawer.js';
import { barChart, hBars, sparkline, donut } from './charts.js';
import { state } from './state.js';

const TYPE_ROUTE = { new_product: 'research', generate_ad_copy: 'ads', handle_whatsapp_message: 'inbox', analyze_campaign: 'campaigns' };

function kpi(label, value, sub, onClick) {
  const tag = onClick ? 'button' : 'div';
  const n = el(tag, { class: 'card kpi', type: onClick ? 'button' : undefined, onClick }, el('div', { class: 'k-label' }, label), el('div', { class: 'k-value' }, value), el('div', { class: 'k-sub' }, sub || ' '));
  return n;
}

export function runsTable(items, onRow) {
  const tbody = el('tbody');
  items.forEach((r) => tbody.append(el('tr', { class: 'click', tabindex: 0, onClick: () => onRow(r), onKeydown: (e) => { if (e.key === 'Enter') onRow(r); } },
    el('td', null, el('div', { class: 'trunc', dir: 'auto', text: r.headline || r.request_type })), el('td', null, typeChip(r.request_type)), el('td', null, statusPill(r.status)),
    el('td', { class: 'small muted', style: 'white-space:nowrap' }, timeAgo(r.created_at)))));
  return el('div', { class: 'table-wrap' }, el('table', null, el('thead', null, el('tr', null, ['Run', 'Type', 'Status', 'When'].map((h) => el('th', null, h)))), tbody));
}

export function mount(root) {
  let days = 7; let alive = true;
  const kpis = el('div', { class: 'grid kpis' });
  const charts = el('div', { class: 'grid two' });
  const recent = el('div', { class: 'card flush' });
  const notices = el('div');
  const ordersRow = el('div', { class: 'stack sm hidden' });
  const picker = segmented([['7', 'Last 7 days'], ['30', 'Last 30 days']], '7', (v) => { days = Number(v); load(); });
  root.append(el('div', { class: 'page-head' }, el('div', null, el('h2', null, 'Overview'), el('div', { class: 'muted' }, 'How your agents, orders and profit are doing')), el('div', { class: 'actions' }, picker.node)), notices, kpis, ordersRow, el('div', { class: 'gap-s' }), charts, el('div', { class: 'gap-s' }), recent);

  const loadStats = async () => {
    kpis.replaceChildren(...[1, 2, 3, 4].map(() => el('div', { class: 'card' }, skeleton(3))));
    charts.replaceChildren(el('div', { class: 'card' }, skeleton(6)), el('div', { class: 'card' }, skeleton(6)));
    try {
      const s = await api.stats(days); if (!alive) return;
      kpis.replaceChildren(
        kpiTile('Runs', fmtNum(s.total_runs), `last ${s.days} days`, null, { spark: (s.runs_per_day || []).length > 1 ? sparkline(s.runs_per_day.map((d) => d.count)) : null }),
        kpi('Needs review', fmtNum(s.needs_review_open), 'open — click to review', () => { location.hash = '#/inbox'; }),
        kpi('Success rate', s.success_rate == null ? '—' : fmtPct(s.success_rate), 'of finished runs'),
        kpi('Est. AI cost', fmtMoney(s.estimated_cost_usd, 'USD'), s.cost_note));
      const perDay = (s.runs_per_day || []).map((d) => ({ label: d.date.slice(5), value: d.count }));
      const byAgent = Object.entries(s.cost_by_agent || {}).map(([label, value]) => ({ label, value })).sort((a, b) => b.value - a.value);
      const byType = Object.entries(s.by_type || {}).map(([label, value]) => ({ label, value }));
      charts.replaceChildren(
        el('div', { class: 'card' }, el('div', { class: 'card-head' }, el('h3', null, 'Runs per day')), s.total_runs ? barChart(perDay) : emptyState('No runs yet', 'Try Product Research to create the first one.')),
        el('div', { class: 'card' }, el('div', { class: 'card-head' }, el('h3', null, byAgent.some((a) => a.value > 0) ? 'AI cost by agent' : 'Runs by type')),
          byAgent.some((a) => a.value > 0) ? hBars(byAgent, { format: (v) => fmtMoney(v, 'USD') })
            : byType.length ? hBars(byType) : emptyState('No data', s.llm_kind === 'fake' ? 'Demo answers are free, so cost stays at zero.' : 'Costs appear once agents run.')));
    } catch (e) {
      if (!alive) return;
      kpis.replaceChildren(); charts.replaceChildren();
      notices.replaceChildren(notice(e.status === 404 ? 'Statistics are not available yet' : 'Could not load statistics', e.status === 404 ? 'The server does not provide /agents/stats yet — update the backend to see KPIs.' : errorText(e), e.status === 404 ? '' : 'error'));
    }
  };
  // v0.3 — orders KPIs + products by stage (hidden silently when the backend has no /orders or /products)
  const loadOrders = async () => {
    const [os, pr, pf] = await Promise.allSettled([api.orderStats(days), api.products(), api.profit({ days })]); if (!alive) return;
    ordersRow.replaceChildren(); ordersRow.classList.add('hidden');
    if (os.status === 'fulfilled') {
      const s = os.value; const cur = s.currency || state.config?.default_currency || 'MAD';
      ordersRow.append(el('div', { class: 'row between', style: 'margin-top:8px' }, el('h3', null, `Orders · last ${days} days`), el('a', { href: '#/orders', class: 'small' }, 'Open Orders →')),
        el('div', { class: 'grid kpis five' },
          kpiTile('Confirmation rate', fmtPct(s.confirmation_rate), 'confirmed or beyond'), kpiTile('Delivery rate', fmtPct(s.delivery_rate), 'delivered vs returned'),
          kpiTile('To contact', fmtNum(s.pending_contact), `${fmtNum(s.awaiting_reply)} awaiting reply — click to work`, () => { location.hash = '#/orders'; }),
          kpiTile('Delivered revenue', fmtMoney(s.delivered_revenue || 0, cur), `${fmtNum(s.total)} orders`),
          pf.status === 'fulfilled' && pf.value.totals ? kpiTile(`Profit · ${days} days`, fmtMoney0(pf.value.totals.profit, pf.value.currency || cur), 'open Profit →', () => { location.hash = '#/profit'; },
            { tone: pf.value.totals.profit > 0 ? 'good' : pf.value.totals.profit < 0 ? 'bad' : '', spark: (pf.value.daily || []).length > 1 ? sparkline(pf.value.daily.map((d) => d.profit), { color: pf.value.totals.profit < 0 ? 'var(--red)' : 'var(--green)' }) : null })
            : kpiTile('Profit', '—', 'Profit engine not available yet', () => { location.hash = '#/profit'; })));
      ordersRow.classList.remove('hidden');
    }
    if (pr.status === 'fulfilled') {
      const list = Array.isArray(pr.value) ? pr.value : (pr.value.items || []); const counts = Object.fromEntries(STAGES.map(([v]) => [v, list.filter((p) => p.stage === v).length]));
      const total = list.length;
      const bar = el('div', { class: 'stackbar', role: 'img', 'aria-label': 'Products by stage' }, STAGES.filter(([v]) => counts[v]).map(([v, l, k]) => el('span', { class: colorClass(k), style: `flex:${counts[v]} 1 0`, title: `${l}: ${counts[v]}` })));
      const STAGE_COLOR = { blue: 'var(--blue)', amber: 'var(--amber)', green: 'var(--green)', red: 'var(--red)', '': 'var(--text-3)' };
      ordersRow.append(el('div', { class: 'card stack sm' },
        el('div', { class: 'row between' }, el('h3', null, 'Products by stage'), el('a', { href: '#/products', class: 'small' }, `${total} product${total === 1 ? '' : 's'} · open pipeline →`)),
        total ? donut(STAGES.filter(([v]) => counts[v]).map(([v, l, k]) => ({ label: l, value: counts[v], color: STAGE_COLOR[k] || STAGE_COLOR[''] })), { size: 132, centerLabel: 'products' }) : el('div', { class: 'muted small' }, 'No products yet — add one to start the pipeline.')));
      ordersRow.classList.remove('hidden');
    }
  };
  const loadRuns = async () => {
    recent.replaceChildren(el('div', { class: 'card-head' }, el('h3', null, 'Recent runs')), el('div', { style: 'padding:20px' }, skeleton(5)));
    try {
      const p = await api.runs({ limit: 10 }); if (!alive) return;
      recent.replaceChildren(el('div', { class: 'card-head' }, el('h3', null, 'Recent runs'), el('a', { href: '#/logs', class: 'small' }, 'Activity log →')),
        p.items.length ? runsTable(p.items, (r) => openRunDrawer(r.run_id, { summary: r, onChange: load }))
          : emptyState('No runs yet — try Product Research', 'Every agent run shows up here.', el('a', { class: 'btn primary', href: '#/research' }, 'Open Product Research')));
    } catch (e) {
      if (!alive) return;
      recent.replaceChildren(el('div', { class: 'card-head' }, el('h3', null, 'Recent runs')), el('div', { style: 'padding:20px' }, notice(e.status === 404 ? 'Run history is not available yet' : 'Could not load runs', e.status === 404 ? 'The server does not provide /agents/runs yet.' : errorText(e), e.status === 404 ? '' : 'error'), button('Retry', { onClick: loadRuns })));
    }
  };
  function load() { notices.replaceChildren(); loadStats(); loadOrders(); loadRuns(); }
  load();
  return () => { alive = false; };
}
export { TYPE_ROUTE };

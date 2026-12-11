// Today: the home page. A to-do list built from GET /today plus a 7-day profit tile.
import { api, errorText } from './api.js';
import { state } from './state.js';
import { el, txt, icon, button, toast, skeleton, notice, kpiTile, fmtMoney0, fmtNum, waOpenStart, illustration, LOCALE } from './ui.js';
import { sparkline } from './charts.js';
import { contactOrder, openReplyModal, openOrderDrawer } from './orders.js';

const SEV_ORDER = { danger: 0, warn: 1, info: 2 };
const ACTION_LABEL = { contact: 'WhatsApp', followup: 'Follow up', reply: 'Paste reply', review: 'Review', ship: 'Ship', open: 'Open', research: 'Research' };
const ACTION_ICON = { contact: 'chat', followup: 'clock', reply: 'chat', review: 'inbox', ship: 'truck', open: 'external', research: 'research' };
// Where "see all" goes for each section
const MORE = {
  to_contact: () => { state.ordersFilter = { status: 'new' }; location.hash = '#/orders'; },
  follow_ups: () => { state.ordersFilter = { follow_up_due: true }; location.hash = '#/orders'; },
  suggest_no_answer: () => { state.ordersFilter = { status: 'awaiting_reply' }; location.hash = '#/orders'; },
  inbox_review: () => { location.hash = '#/inbox'; },
  to_ship: () => { state.ordersFilter = { status: 'confirmed' }; location.hash = '#/orders'; },
  risky_orders: () => { state.ordersFilter = { risk: 'high' }; location.hash = '#/orders'; },
  product_alerts: () => { location.hash = '#/profit'; },
};

function greeting() {
  const h = new Date().getHours();
  return h < 5 ? 'Working late' : h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening';
}

// Today items only carry the order id: find the full order (needed for the drawer and paste-reply).
async function findOrder(item) {
  const m = String(item.title || '').match(/#\s*([^\s·,—-]+)/);
  const tries = [m ? m[1] : null, String(item.title || '').split(/[\s·]/)[0]].filter(Boolean);
  for (const q of tries) {
    try { const p = await api.orders({ q, limit: 20 }); const o = (p.items || []).find((x) => x.id === item.id); if (o) return o; } catch (e) { toast(errorText(e), 'error'); return null; }
  }
  try { const p = await api.orders({ limit: 100 }); const o = (p.items || []).find((x) => x.id === item.id); if (o) return o; } catch { /* fall through */ }
  toast('Could not find that order — it may have changed. Opening Orders instead.', 'error'); location.hash = '#/orders';
  return null;
}
async function findProduct(id) {
  try { const l = await api.products(); const list = Array.isArray(l) ? l : (l.items || []); return list.find((p) => p.id === id) || null; } catch { return null; }
}

export function mount(root) {
  let alive = true;
  const head = el('div', { class: 'page-head greet' });
  const kpis = el('div', { class: 'grid kpis five' });
  const notices = el('div');
  const body = el('div', { class: 'stack' });
  root.append(head, notices, kpis, el('div', { class: 'gap-s' }), body);

  head.append(el('div', null, el('h2', null, `${greeting()} 👋`), el('div', { class: 'muted' }, new Date().toLocaleDateString(LOCALE, { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' }))),
    el('div', { class: 'actions' }, button('Refresh', { onClick: () => load(true) })));

  let data = null, profit = null, profitErr = null;

  function paintKpis() {
    const cnt = (k) => { const s = (data.sections || []).find((x) => x.key === k); return s ? s.count : ((data.counts && data.counts[k]) || 0); };
    const go = (filter) => () => { state.ordersFilter = filter; location.hash = '#/orders'; };
    const t = profit && profit.totals; const cur = (profit && profit.currency) || (state.config && state.config.default_currency) || 'MAD';
    const spark = profit && (profit.daily || []).length > 1 ? sparkline(profit.daily.map((d) => d.profit), { color: t && t.profit < 0 ? 'var(--red)' : 'var(--green)' }) : null;
    kpis.replaceChildren(
      kpiTile('To contact', fmtNum(cnt('to_contact')), 'new orders waiting', go({ status: 'new' })),
      kpiTile('Follow-ups due', fmtNum(cnt('follow_ups')), 'no reply yet', go({ follow_up_due: true }), { tone: cnt('follow_ups') ? 'bad' : '' }),
      kpiTile('To review', fmtNum(cnt('inbox_review')), 'AI replies for you', () => { location.hash = '#/inbox'; }),
      kpiTile('To ship', fmtNum(cnt('to_ship')), 'confirmed, not shipped', go({ status: 'confirmed' })),
      kpiTile('Profit · 7 days', t ? fmtMoney0(t.profit, cur) : '—', t ? `${fmtMoney0(t.revenue, cur)} revenue · ${fmtMoney0(t.spend, cur)} ads` : (profitErr || 'Open Profit'), () => { location.hash = '#/profit'; }, { tone: t ? (t.profit > 0 ? 'good' : t.profit < 0 ? 'bad' : '') : '', spark }));
  }

  function itemRow(sec, it) {
    const open = async () => {
      if (it.kind === 'order') { const o = await findOrder(it); if (o) openOrderDrawer(o, { onChange: () => load(true) }); }
      else if (it.kind === 'run') { state.inboxSelect = it.id; location.hash = '#/inbox'; }
      else if (it.kind === 'product') { const p = await findProduct(it.id); if (p) { const m = await import('./products.js'); m.openProductDrawer(p, { onChange: () => load(true) }); } else location.hash = '#/products'; }
    };
    const label = ACTION_LABEL[it.action] || 'Open';
    const b = button([icon(ACTION_ICON[it.action] || 'external', 14), label], { sm: true, kind: it.action === 'contact' || it.action === 'followup' ? 'primary' : '' });
    b.setAttribute('aria-label', `${label}: ${it.title}`);
    b.addEventListener('click', async () => {
      b.disabled = true;
      try {
        if (it.kind === 'order' && (it.action === 'contact' || it.action === 'followup')) {
          const w = waOpenStart(); const r = await contactOrder({ id: it.id }, w, it.action === 'followup' ? 'followup' : 'confirmation');
          if (r) { toast('WhatsApp opened — message pre-filled', 'success', 2500); await load(true); } else b.disabled = false;
          return;
        }
        if (it.kind === 'order' && it.action === 'reply') { const o = await findOrder(it); if (o) openReplyModal(o, { onUpdated: () => load(true) }); b.disabled = false; return; }
        if (it.kind === 'order' && it.action === 'ship') { const o = await findOrder(it); if (o) openOrderDrawer(o, { focus: 'shipping', onChange: () => load(true) }); b.disabled = false; return; }
        if (it.kind === 'run' && it.action === 'review') { state.inboxSelect = it.id; location.hash = '#/inbox'; return; }
        if (it.kind === 'product' && it.action === 'research') {
          const p = await findProduct(it.id); b.disabled = false;
          if (p) { const m = await import('./products.js'); m.goResearch(p); } else { state.researchPrefill = { product_id: it.id, query: it.title, markets: [], notes: '' }; location.hash = '#/research'; }
          return;
        }
        await open(); b.disabled = false;
      } catch (e) { toast(errorText(e), 'error'); b.disabled = false; }
    });
    return el('div', { class: 'titem' },
      el('button', { type: 'button', class: 't-main', onClick: open, 'aria-label': `Open ${it.title}` }, txt('div', it.title, 't-title'), it.subtitle ? txt('div', it.subtitle, 't-sub') : null), b);
  }

  function paintSections() {
    const secs = (data.sections || []).filter((s) => (s.count || 0) > 0 || (s.items || []).length)
      .sort((a, b) => (SEV_ORDER[a.severity] ?? 3) - (SEV_ORDER[b.severity] ?? 3));
    if (!secs.length) {
      body.replaceChildren(el('div', { class: 'card allclear' }, illustration('check'), el('h3', null, 'All clear 🎉'), el('div', { class: 'muted' }, 'Nothing needs you right now. Good time to research a new product or check your profit.'),
        el('div', { class: 'row' }, el('a', { class: 'btn primary', href: '#/profit' }, 'Open Profit'), el('a', { class: 'btn', href: '#/research' }, 'Research a product'))));
      return;
    }
    const cards = secs.map((s) => {
      const items = (s.items || []); const more = (s.count || items.length) - items.length;
      const card = el('section', { class: `card tsec sev-${s.severity || 'info'}`, 'aria-label': s.title },
        el('div', { class: 'tsec-head' }, el('div', { style: 'flex:1;min-width:0' }, el('h3', null, s.title, el('span', { class: 'count' }, String(s.count ?? items.length))), s.hint ? el('div', { class: 'small faint', style: 'margin-top:2px' }, s.hint) : null),
          MORE[s.key] ? button('See all', { kind: 'ghost', sm: true, onClick: MORE[s.key] }) : null),
        ...items.map((it) => itemRow(s, it)));
      if (more > 0) card.append(el('div', { class: 'tsec-more' }, `+ ${more} more`));
      return card;
    });
    body.replaceChildren(el('div', { class: 'today-sections' }, cards));
  }

  async function load(quiet) {
    if (!quiet) { kpis.replaceChildren(...[1, 2, 3, 4, 5].map(() => el('div', { class: 'card' }, skeleton(2)))); body.replaceChildren(skeleton(5)); }
    const [t, p] = await Promise.allSettled([api.today(), api.profit({ days: 7 })]);
    if (!alive) return;
    notices.replaceChildren();
    if (t.status === 'rejected') {
      kpis.replaceChildren(); body.replaceChildren();
      const e = t.reason;
      notices.replaceChildren(e && e.status === 404 ? notice('Today is not available yet', 'This server does not provide /today yet — update the backend to v0.4. Orders, Products and the rest still work from the menu.') : notice('Could not load Today', errorText(e), 'error'), e && e.status === 404 ? null : button('Retry', { onClick: () => load() }));
      return;
    }
    data = t.value; profit = p.status === 'fulfilled' ? p.value : null; profitErr = p.status === 'rejected' ? (p.reason && p.reason.status === 404 ? 'Profit not available yet' : 'Profit unavailable') : null;
    paintKpis(); paintSections();
  }
  load();
  return () => { alive = false; };
}

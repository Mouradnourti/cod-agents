// Customers: grouped by phone, risk scoring, blocklist. Drawer with history.
import { api, errorText } from './api.js';
import { state } from './state.js';
import { el, txt, icon, field, selectEl, button, withLoading, toast, skeleton, emptyState, pill, riskPill, fmtMoney0, fmtNum, relTime, fmtDateTime, openDrawer, openModal, confirmDialog,
  orderStatusPill, loadErrorNotice, RISK, isWaUrl, WA_PREFIX, debounce, notice } from './ui.js';
import { openOrderDrawer } from './orders.js';

const PAGE = 50;
const cur = () => (state.config && state.config.default_currency) || 'MAD';

export function openCustomerDrawer(phoneKey, { onChange } = {}) {
  const body = el('div', { class: 'stack' }, skeleton(4), skeleton(6));
  let changed = false;
  const d = openDrawer('Customer', body, { onClose: () => { if (changed && onChange) onChange(); } });
  async function load() {
    let res;
    try { res = await api.customer(phoneKey); } catch (e) { body.replaceChildren(loadErrorNotice(e, 'Customer details', '/customers')); return; }
    const c = res.customer || {}; const orders = res.orders || [];
    d.setTitle(c.name || c.phone_masked || 'Customer');
    const risk = c.risk || {}; const [label] = RISK[risk.level] || ['Unknown'];
    const digits = String(c.phone_key || phoneKey).replace(/\D/g, '');
    const url = `${WA_PREFIX}${digits}`;
    const wa = button([icon('chat', 14), 'WhatsApp'], { kind: 'primary', disabled: !(digits.length >= 8 && digits.length <= 15 && isWaUrl(url)), onClick: () => { if (isWaUrl(url)) window.open(url, '_blank', 'noopener'); } });
    const blockBtn = c.blocked
      ? button('Unblock', { onClick: async (e) => { if (!(await confirmDialog('Unblock this phone?', 'Their orders will no longer be flagged as blocked.', { confirmLabel: 'Unblock' }))) return; await withLoading(e.currentTarget, async () => { try { await api.unblockCustomer(c.phone_key); toast('Customer unblocked', 'success', 2000); changed = true; await load(); } catch (err) { toast(errorText(err), 'error'); } }); } })
      : button([icon('shield', 14), 'Block'], { kind: 'danger', onClick: () => openBlockModal(c, async () => { changed = true; await load(); }) });
    const stat = (l, v) => el('div', { class: 'card kpi tile-sm' }, el('div', { class: 'k-label' }, l), el('div', { class: 'k-value' }, v));
    const tb = el('tbody');
    orders.forEach((o) => tb.append(el('tr', { class: 'click', tabindex: 0, onClick: () => openOrderDrawer(o, { onChange: load }), onKeydown: (e) => { if (e.key === 'Enter') openOrderDrawer(o, { onChange: load }); } },
      el('td', null, el('span', { class: 'ext', style: 'font-family:var(--mono);font-weight:600' }, `#${o.external_id}`)), txt('td', o.product_name), el('td', { class: 'r num' }, fmtMoney0(o.total_price, o.currency)), el('td', null, orderStatusPill(o.status)), el('td', { class: 'small muted' }, relTime(o.ordered_at || o.created_at)))));
    body.replaceChildren(
      el('div', { class: 'row between' }, el('div', null, txt('h3', c.name || '—'), el('div', { class: 'small muted' }, `${c.phone_masked || ''}${c.city ? ' · ' : ''}`, txt('span', c.city || ''))), el('div', { class: 'row' }, riskPill(risk, { showLow: true }))),
      el('div', { class: 'row' }, wa, blockBtn),
      el('div', { class: `risk-box ${risk.level || ''}` }, icon(risk.level === 'low' ? 'check' : 'shield', 20), el('div', null, el('b', null, `${label}${risk.score != null ? ` · score ${risk.score}/100` : ''}`),
        (risk.reasons || []).length ? el('ul', { class: 'small' }, risk.reasons.map((r) => txt('li', r))) : el('div', { class: 'small' }, 'No risk signals so far.'))),
      el('div', { class: 'grid', style: 'grid-template-columns:repeat(4,minmax(0,1fr));gap:8px' }, stat('Orders', fmtNum(c.orders)), stat('Delivered', fmtNum(c.delivered)), stat('Returned', fmtNum(c.returned)), stat('Revenue', fmtMoney0(c.revenue, cur()))),
      el('div', { class: 'card flush' }, el('div', { class: 'card-head' }, el('h3', null, 'Order history'), el('span', { class: 'sub' }, `${orders.length} order${orders.length === 1 ? '' : 's'}`)),
        orders.length ? el('div', { class: 'table-wrap' }, el('table', null, el('thead', null, el('tr', null, ['Order', 'Product', 'Total', 'Status', 'When'].map((h, i) => el('th', { class: i === 2 ? 'r' : '' }, h)))), tb)) : emptyState('No orders', '', null, 'box')));
  }
  load();
  return d;
}

function openBlockModal(c, onDone) {
  const reason = el('textarea', { dir: 'auto', maxlength: 500, rows: 3, placeholder: 'e.g. refused 3 parcels in a row', 'aria-label': 'Reason for blocking' });
  const go = button('Block this phone', { kind: 'danger', type: 'submit' });
  const form = el('form', { class: 'stack', novalidate: true }, el('p', { class: 'muted' }, `Orders from ${c.phone_masked || 'this phone'} will be flagged as blocked. You can still contact them, but you will be warned.`), field('Reason', reason, 'Required — helps you remember why'), el('div', { class: 'row end' }, button('Cancel', { onClick: () => m.close() }), go));
  const m = openModal('Block customer', form);
  form.addEventListener('submit', async (e) => {
    e.preventDefault(); const r = reason.value.trim();
    if (!r) { toast('Please give a reason.', 'error'); reason.focus(); return; }
    await withLoading(go, async () => { try { await api.blockCustomer(c.phone_key, r); toast('Customer blocked', 'success', 2000); m.close(); await onDone(); } catch (err) { toast(errorText(err), 'error'); } }, 'Blocking…');
  });
}

export function mount(root) {
  let alive = true, offset = 0, token = 0, page = { items: [], total: 0 };
  const f = { q: '', risk: '' };
  const search = el('input', { type: 'search', dir: 'auto', class: 'grow', placeholder: 'Search name, phone or city…', 'aria-label': 'Search customers' });
  const riskSel = selectEl([['', 'All risk levels'], ['low', 'Low'], ['medium', 'Medium'], ['high', 'High'], ['blocked', 'Blocked']], ''); riskSel.setAttribute('aria-label', 'Filter by risk'); riskSel.style.width = 'auto';
  const tbody = el('tbody'); const pager = el('div', { class: 'pager' }); const notices = el('div');
  const cols = ['Customer', 'Phone', 'City', 'Orders', 'Delivered', 'Returned', 'Revenue', 'Risk', 'Last order'];
  const table = el('table', { class: 'otable' }, el('thead', null, el('tr', null, cols.map((c, i) => el('th', { class: i >= 3 && i <= 6 ? 'r' : '' }, c)))), tbody);
  const card = el('div', { class: 'card flush' }, el('div', { class: 'toolbar' }, search, riskSel), el('div', { class: 'table-scroll' }, table), pager);
  root.append(el('div', { class: 'page-head' }, el('div', null, el('h2', null, 'Customers'), el('div', { class: 'muted' }, 'Everyone who ordered, grouped by phone. Spot repeat buyers and risky or fake orders early.'))), notices, card);
  const run = debounce(() => { f.q = search.value.trim(); offset = 0; load(); }, 300);
  search.addEventListener('input', run); riskSel.addEventListener('change', () => { f.risk = riskSel.value; offset = 0; load(); });

  function render() {
    tbody.replaceChildren();
    if (!page.items.length) { tbody.append(el('tr', null, el('td', { colspan: cols.length }, f.q || f.risk ? emptyState('No customers match', 'Try another search or risk level.', button('Clear filters', { onClick: () => { search.value = ''; riskSel.value = ''; f.q = f.risk = ''; load(); } }), 'search') : emptyState('No customers yet', 'Customers appear once you import or receive orders.', el('a', { class: 'btn primary', href: '#/orders' }, 'Go to Orders'), 'users')))); }
    page.items.forEach((c) => {
      const open = () => openCustomerDrawer(c.phone_key, { onChange: () => load(true) });
      tbody.append(el('tr', { class: 'click', tabindex: 0, 'aria-label': `Customer ${c.name || c.phone_masked}`, onClick: open, onKeydown: (e) => { if (e.key === 'Enter') open(); } },
        el('td', { class: 'wrap' }, txt('span', c.name || '—', 'cust-name')), el('td', { class: 'num small muted' }, c.phone_masked || ''), txt('td', c.city || ''),
        el('td', { class: 'r num' }, fmtNum(c.orders)), el('td', { class: 'r num' }, fmtNum(c.delivered)), el('td', { class: `r num ${c.returned ? 'neg' : ''}` }, fmtNum(c.returned)), el('td', { class: 'r num' }, fmtMoney0(c.revenue, cur())),
        el('td', null, riskPill(c.risk, { showLow: true }) || '—'), el('td', { class: 'small muted' }, relTime(c.last_order_at))));
    });
    const from = page.total ? offset + 1 : 0, to = Math.min(offset + PAGE, page.total);
    pager.replaceChildren(el('span', { class: 'small muted', style: 'margin-right:auto' }, `${from}–${to} of ${fmtNum(page.total)}`),
      button('← Prev', { sm: true, disabled: offset === 0, onClick: () => { offset = Math.max(0, offset - PAGE); load(); } }), button('Next →', { sm: true, disabled: offset + PAGE >= page.total, onClick: () => { offset += PAGE; load(); } }));
  }
  async function load(quiet) {
    const my = ++token;
    if (!quiet) tbody.replaceChildren(...[1, 2, 3, 4, 5].map(() => el('tr', null, el('td', { colspan: cols.length }, el('div', { class: 'skel', style: 'width:80%' })))));
    try { const p = await api.customers({ q: f.q, risk: f.risk, limit: PAGE, offset }); if (!alive || my !== token) return; page = p; notices.replaceChildren(); card.classList.remove('hidden'); render(); }
    catch (e) { if (!alive || my !== token) return; notices.replaceChildren(loadErrorNotice(e, 'Customers', '/customers'), e.status === 404 ? null : button('Retry', { onClick: () => load() })); card.classList.add('hidden'); }
  }
  load();
  return () => { alive = false; };
}

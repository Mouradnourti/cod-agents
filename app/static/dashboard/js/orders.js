// Orders page: funnel, filterable table, WhatsApp click-to-chat, paste-reply, work-the-queue, CSV import/export, order drawer.
import { api, errorText } from './api.js';
import { state, emitState, refreshOrderBadge } from './state.js';
import { el, txt, field, selectEl, button, withLoading, toast, skeleton, emptyState, pill, fmtMoney, fmtPct, fmtNum, fmtDateTime, timeAgo, relTime, clear,
  ORDER_STATUSES, orderStatusLabel, orderStatusKind, orderStatusPill, colorClass, LANGUAGES, languageLabel, openModal, confirmDialog, openDrawer, closeDrawer, copyText,
  isWaUrl, waDigits, waLink, normalizePhone, waOpenStart, waOpenFinish, waOpenAbort, toCsv, downloadFile, slug, kpiTile, loadErrorNotice, notice } from './ui.js';
import { confidenceBar, INTENT_KIND } from './results.js';
import { openImportWizard } from './importer.js';
import { openRunDrawer } from './drawer.js';
import { icon, riskPill, dupChip, popMenu, RISK } from './ui.js';

const PAGE = 50;
const waCache = new Map(); // order id -> normalised digits learned from a contact URL
const defaultCc = () => (state.config && state.config.default_phone_country_code) || '212';
let productsCache = [];
async function loadProducts() { try { const l = await api.products(); productsCache = Array.isArray(l) ? l : (l.items || []); } catch { productsCache = []; } return productsCache; }
const bumpBadge = () => { refreshOrderBadge(); };

/* ---------- WhatsApp contact (never sends anything: opens the owner's own WhatsApp with text pre-filled) ---------- */
function popupBlockedModal(url) {
  const a = el('a', { class: 'btn primary', href: url, target: '_blank', rel: 'noopener noreferrer' }, 'Open WhatsApp');
  openModal('Popup blocked', el('div', { class: 'stack' }, el('p', null, 'Your browser blocked the new tab. Click the button to open the chat.'), el('div', null, a)));
}
// Contacts the customer: POST /contact, open the wa.me link (in the pre-opened tab `w`), update the local order. Returns the response or null.
export const CONTACT_KINDS = [['confirmation', 'Confirmation'], ['followup', 'Follow-up'], ['shipped', 'Shipped'], ['delivery_day', 'Delivery day'], ['review_request', 'Review request']];
export const defaultKind = (o) => (o.follow_up_due ? 'followup' : 'confirmation');
export async function contactOrder(order, w = waOpenStart(), kind = 'confirmation') {
  try {
    const r = await api.contactOrder(order.id, kind);
    if (!isWaUrl(r.whatsapp_url)) { waOpenAbort(w); toast('The server returned a link that is not a WhatsApp link, so it was not opened.', 'error'); return null; }
    const d = waDigits(r.whatsapp_url); if (d) waCache.set(order.id, d);
    order.last_contact_at = new Date().toISOString();
    if (kind === 'confirmation' || kind === 'followup') { order.contact_attempts = (order.contact_attempts || 0) + 1; order.follow_up_due = false; if (order.status === 'new') order.status = 'awaiting_reply'; }
    order.conversation = [...(order.conversation || []), { role: 'agent', text: r.message, at: order.last_contact_at }];
    bumpBadge();
    if (r.warning) {
      const ok = await confirmDialog('Check before you message this customer', String(r.warning), { confirmLabel: 'Open WhatsApp anyway' });
      if (!ok) { waOpenAbort(w); toast('WhatsApp was not opened. The message is already logged on the order.', '', 3500); return null; }
    }
    if (!waOpenFinish(w, r.whatsapp_url)) popupBlockedModal(r.whatsapp_url);
    return r;
  } catch (e) { waOpenAbort(w); toast(errorText(e), 'error'); return null; }
}


/* ---------- conversation bubbles ---------- */
function conversationNode(conv) {
  const box = el('div', { class: 'conv', tabindex: 0, 'aria-label': 'Conversation so far' });
  if (!(conv || []).length) box.append(el('div', { class: 'small muted' }, 'No messages yet. Use WhatsApp to send the confirmation message, then paste the customer’s reply here.'));
  (conv || []).forEach((t) => box.append(el('div', { class: `bubble ${t.role === 'agent' ? 'out' : 'in'}`, style: t.role === 'agent' ? 'width:auto' : '' },
    el('div', { class: 'who' }, t.role === 'agent' ? 'You / agent' : 'Customer', t.at ? el('span', { class: 'when' }, timeAgo(t.at)) : null), txt('div', t.text))));
  setTimeout(() => { box.scrollTop = box.scrollHeight; }, 0);
  return box;
}

/* ---------- Paste reply modal ---------- */
export function openReplyModal(order, { onUpdated } = {}) {
  let o = order;
  const holder = el('div'); const paintConv = () => holder.replaceChildren(conversationNode(o.conversation));
  const ta = el('textarea', { dir: 'auto', maxlength: 2000, rows: 4, placeholder: 'Paste what the customer wrote on WhatsApp…', 'aria-label': 'Customer reply' });
  const counter = el('span', { class: 'small faint' }, '0 / 2000'); ta.addEventListener('input', () => { counter.textContent = `${ta.value.length} / 2000`; });
  const go = button('Analyse reply →', { kind: 'primary' });
  const out = el('div', { 'aria-live': 'polite' });
  const node = el('div', { class: 'stack' },
    el('div', { class: 'row between' }, el('div', null, el('b', { dir: 'auto', text: o.customer_name }), el('span', { class: 'muted small' }, ` · #${o.external_id} · ${o.phone_masked || ''}`)), orderStatusPill(o.status)),
    holder, field('Customer’s reply', ta), el('div', { class: 'row between' }, counter, go), out);
  const m = openModal(`Paste reply · #${o.external_id}`, node, { wide: true }); paintConv();
  go.addEventListener('click', async () => {
    const msg = ta.value.trim();
    if (!msg) { toast('Paste the customer’s reply first.', 'error'); ta.focus(); return; }
    if (msg.length > 2000) { toast('The reply must be 2000 characters or fewer.', 'error'); return; }
    const prev = o.status;
    await withLoading(go, async () => {
      clear(out).append(skeleton(3));
      try {
        const r = await api.replyOrder(o.id, { customer_message: msg });
        o = r.order || o; if (onUpdated) onUpdated(o); bumpBadge(); paintConv(); ta.value = ''; counter.textContent = '0 / 2000';
        out.replaceChildren(resultCard(r, prev));
      } catch (e) { out.replaceChildren(notice('Could not analyse the reply', errorText(e), 'error')); }
    }, 'Analysing…');
  });
  function resultCard(r, prev) {
    const res = (r.run && r.run.result) || {}; const draft = res.draft_reply || '';
    const digits = waCache.get(o.id) || normalizePhone(o.phone, defaultCc());
    const changed = prev !== o.status;
    const box = el('div', { class: 'result-box' });
    box.append(el('div', { class: 'row' }, pill(res.intent || 'unknown', INTENT_KIND[res.intent] || ''), res.detected_language ? pill(res.detected_language) : null,
      res.needs_human_review ? pill('needs your review', 'amber') : pill('no review needed', 'green'),
      el('span', { class: 'small muted' }, changed ? 'Status:' : 'Status unchanged:'), changed ? orderStatusPill(prev) : null, changed ? '→' : null, orderStatusPill(o.status)),
    confidenceBar(res.confidence, state.config && state.config.order_confidence_threshold));
    if (draft) {
      box.append(el('div', { class: 'chat' }, el('div', { class: 'bubble out' }, el('div', { class: 'who' }, 'Suggested reply'), txt('div', draft))),
        el('div', { class: 'row' }, button('Copy reply', { sm: true, onClick: () => copyText(draft) }),
          button('Open WhatsApp with this reply', { kind: 'primary', sm: true, disabled: !digits, title: digits ? '' : 'This phone number can’t be used for WhatsApp', onClick: () => { if (digits) { const u = waLink(digits, draft); if (isWaUrl(u)) window.open(u, '_blank', 'noopener'); } } })));
    }
    if ((res.review_reasons || []).length) { const ul = el('ul', { class: 'ul small' }); res.review_reasons.forEach((x) => ul.append(txt('li', x))); box.append(ul); }
    if (res.needs_human_review) box.append(el('div', { class: 'notice', style: 'margin:0' }, el('div', null, el('strong', null, 'Waiting for your review'),
      el('span', null, `The order stays “${orderStatusLabel(o.status)}” until you approve this reply in the Inbox. `), el('a', { href: '#/inbox', onClick: () => { state.inboxSelect = r.run && r.run.run_id; m.close(); } }, 'Open in WhatsApp Inbox →'))));
    return box;
  }
  return m;
}

/* ---------- Order drawer ---------- */
const customerKey = (o) => normalizePhone(o.phone, defaultCc()) || String(o.phone || '').replace(/\D/g, '');
export function riskBox(o) {
  const r = o.risk; if (!r) return null;
  const [label] = RISK[r.level] || ['Risk'];
  const reasons = r.reasons || [];
  return el('div', { class: `risk-box ${r.level}` }, icon(r.level === 'low' ? 'check' : 'shield', 20), el('div', { style: 'flex:1;min-width:0' },
    el('div', { class: 'row between' }, el('b', null, `${label}${r.score != null ? ` · ${r.score}/100` : ''}`),
      button('View customer', { sm: true, onClick: async () => { const m = await import('./customers.js'); m.openCustomerDrawer(customerKey(o)); } })),
    el('div', { class: 'small' }, `${r.orders || 0} other order${r.orders === 1 ? '' : 's'} · ${r.delivered || 0} delivered · ${r.returned || 0} returned · ${r.cancelled || 0} cancelled · ${r.no_answer || 0} no answer`),
    reasons.length ? el('ul', { class: 'small' }, reasons.map((x) => txt('li', x))) : null));
}
export function openOrderDrawer(order, { onChange, focus } = {}) {
  let o = order; let changed = false; let didFocus = false;
  const body = el('div', { class: 'stack' });
  const d = openDrawer(`Order #${o.external_id}`, body, { onClose: () => { if (changed && onChange) onChange(); } });
  const numOrNull = (v) => { const s = String(v ?? '').trim().replace(',', '.'); if (s === '') return null; const n = Number(s); return Number.isFinite(n) && n >= 0 ? n : NaN; };
  const paint = () => {
    d.setTitle(`Order #${o.external_id}`);
    const f = {
      status: selectEl(ORDER_STATUSES.map(([v, l]) => [v, l]), o.status), language: selectEl([['', 'Shop default'], ...LANGUAGES], o.language || ''),
      product: selectEl([['', '— none —'], ...productsCache.map((p) => [p.id, p.name])], o.product_id || ''),
      phone: el('input', { type: 'text', value: o.phone || '' }), city: el('input', { type: 'text', dir: 'auto', value: o.city || '' }),
      address: el('input', { type: 'text', dir: 'auto', value: o.address || '' }), notes: el('textarea', { dir: 'auto' }),
    };
    f.notes.value = o.notes || '';
    const save = button('Save changes', { kind: 'primary', type: 'submit' });
    const form = el('form', { class: 'card stack', novalidate: true },
      el('div', { class: 'card-head', style: 'margin:0' }, el('h3', null, 'Order details')),
      el('div', { class: 'form-grid' }, field('Status', f.status), field('Message language', f.language), field('Product', f.product, 'Links this order to a product in the pipeline'), field('Phone', f.phone),
        field('City', f.city), field('Address', f.address), field('Notes', f.notes, null, 'full')), el('div', { class: 'row end' }, save));
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const next = { status: f.status.value, language: f.language.value || null, product_id: f.product.value || null, phone: f.phone.value.trim(), city: f.city.value.trim(), address: f.address.value.trim() || null, notes: f.notes.value.trim() || null };
      if (!next.phone || !next.city) { toast('Phone and city can’t be empty.', 'error'); return; }
      const diff = {}; Object.keys(next).forEach((k) => { if (String(next[k] ?? '') !== String(o[k] ?? '')) diff[k] = next[k]; });
      if (!Object.keys(diff).length) { toast('Nothing changed.', '', 1800); return; }
      await withLoading(save, async () => {
        try { o = { ...o, ...(await api.updateOrder(o.id, diff)) }; changed = true; bumpBadge(); toast('Saved', 'success', 2000); paint(); } catch (err) { toast(errorText(err), 'error'); }
      }, 'Saving…');
    });
    /* shipping */
    const sf = {
      courier: el('input', { type: 'text', dir: 'auto', maxlength: 80, placeholder: 'Amana, Aramex, CTM…', value: o.courier || '' }),
      tracking: el('input', { type: 'text', dir: 'auto', maxlength: 120, placeholder: 'Tracking number', value: o.tracking_number || '' }),
      cost: el('input', { type: 'number', min: 0, step: '0.01', placeholder: 'Default from Settings', value: o.shipping_cost ?? '' }),
    };
    const shipSave = button('Save shipping', { kind: 'primary', type: 'submit' });
    const ts = (label, v) => [el('dt', null, label), el('dd', null, v ? fmtDateTime(v) : '—')];
    const shipForm = el('form', { class: 'card stack', id: 'ship-sec', novalidate: true },
      el('div', { class: 'card-head', style: 'margin:0' }, el('h3', null, 'Shipping'), el('span', { class: 'sub' }, 'Used for profit: shipping cost per shipped order')),
      el('div', { class: 'form-grid three' }, field('Courier', sf.courier), field('Tracking number', sf.tracking), field('Shipping cost', sf.cost, 'Leave empty to use the default')),
      el('dl', { class: 'kv' }, ts('Shipped', o.shipped_at), ts('Delivered', o.delivered_at), ts('Returned', o.returned_at)),
      el('div', { class: 'row end' }, shipSave));
    shipForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const cost = numOrNull(sf.cost.value); if (Number.isNaN(cost)) { toast('Shipping cost must be a number ≥ 0.', 'error'); sf.cost.focus(); return; }
      const next = { courier: sf.courier.value.trim() || null, tracking_number: sf.tracking.value.trim() || null, shipping_cost: cost };
      const diff = {}; Object.keys(next).forEach((k) => { if (String(next[k] ?? '') !== String(o[k] ?? '')) diff[k] = next[k]; });
      if (!Object.keys(diff).length) { toast('Nothing changed.', '', 1800); return; }
      await withLoading(shipSave, async () => {
        try { o = { ...o, ...(await api.updateOrder(o.id, diff)) }; changed = true; toast('Shipping saved', 'success', 2000); paint(); } catch (err) { toast(errorText(err), 'error'); }
      }, 'Saving…');
    });
    const msgBtn = button('Message', { onClick: (e) => { const b = e.currentTarget; popMenu(b, CONTACT_KINDS.map(([k, l]) => ({ label: l, onClick: async () => { const r = await contactOrder(o, waOpenStart(), k); if (r) { changed = true; paint(); } } }))); } });
    msgBtn.append(icon('chevronDown', 14));
    const actions = el('div', { class: 'row' },
      button('WhatsApp', { kind: 'primary', onClick: async (e) => { const b = e.currentTarget; b.disabled = true; const r = await contactOrder(o, waOpenStart(), defaultKind(o)); b.disabled = false; if (r) { changed = true; paint(); } } }),
      msgBtn,
      button('Paste reply', { onClick: () => openReplyModal(o, { onUpdated: (n) => { o = { ...o, ...n }; changed = true; paint(); } }) }),
      o.last_run_id ? button('View last agent run', { onClick: () => openRunDrawer(o.last_run_id, { onChange: () => {} }) }) : null,
      button('Delete', { kind: 'danger', onClick: async () => {
        if (!(await confirmDialog('Delete this order?', `Order #${o.external_id} for ${o.customer_name} will be permanently removed.`, { confirmLabel: 'Delete order', danger: true }))) return;
        try { await api.deleteOrder(o.id); toast('Order deleted', 'success', 2000); changed = true; bumpBadge(); d.close(); } catch (err) { toast(errorText(err), 'error'); }
      } }));
    body.replaceChildren(
      el('div', { class: 'row' }, orderStatusPill(o.status), riskPill(o.risk, { showLow: true }), o.duplicate_of ? dupChip(o.duplicate_of) : null, o.follow_up_due ? el('span', { class: 'clock' }, icon('clock', 13), 'Follow-up due') : null,
        o.whatsapp_ready === false ? pill('phone not usable for WhatsApp', 'amber') : null, el('span', { class: 'small muted' }, `${o.contact_attempts || 0} contact attempt${o.contact_attempts === 1 ? '' : 's'} · last ${relTime(o.last_contact_at)}`)),
      riskBox(o),
      actions,
      el('div', { class: 'card' }, el('dl', { class: 'kv' },
        el('dt', null, 'Customer'), txt('dd', o.customer_name), el('dt', null, 'Phone'), el('dd', null, o.phone_masked || '—'), el('dt', null, 'Product'), txt('dd', o.product_name),
        el('dt', null, 'Quantity'), el('dd', null, String(o.quantity)), el('dt', null, 'Total'), el('dd', null, el('b', { class: 'num' }, fmtMoney(o.total_price, o.currency))),
        el('dt', null, 'Ordered'), el('dd', null, fmtDateTime(o.ordered_at || o.created_at)))),
      shipForm, form,
      el('div', { class: 'card stack sm' }, el('h3', null, 'Conversation'), conversationNode(o.conversation)));
    if (focus === 'shipping' && !didFocus) { didFocus = true; setTimeout(() => { shipForm.scrollIntoView({ block: 'center', behavior: 'smooth' }); sf.courier.focus({ preventScroll: true }); }, 60); }
  };
  loadProducts().then(paint); paint();
  return d;
}
// Used by the Inbox: runs only carry the order UUID, and there is no GET /orders/{id}, so search by order number and match the id.
export async function openOrderById(id, externalId, opts) {
  try {
    const page = await api.orders({ q: externalId || '', limit: 20 });
    const o = (page.items || []).find((x) => x.id === id) || (page.items || []).find((x) => x.external_id === externalId);
    if (!o) { toast('Could not find that order — it may have been deleted.', 'error'); return; }
    openOrderDrawer(o, opts);
  } catch (e) { toast(errorText(e), 'error'); }
}

/* ---------- Page ---------- */
const EXPORT_HEAD = ['external_id', 'customer_name', 'phone', 'product_name', 'quantity', 'total_price', 'currency', 'city', 'address', 'status', 'contact_attempts', 'last_contact_at', 'ordered_at', 'language', 'courier', 'tracking_number', 'shipping_cost', 'shipped_at', 'delivered_at', 'returned_at', 'notes'];

export function mount(root) {
  let alive = true, page = { items: [], total: 0, limit: PAGE, offset: 0 }, stats = null, token = 0, statsDays = 30, searchTimer = null, queue = null, queueBar = null;
  const of = state.ordersFilter || {};
  const f = { status: of.status || '', product_id: of.product_id || '', q: '', follow_up_due: !!of.follow_up_due, risk: of.risk || '', has_duplicate: !!of.has_duplicate }; state.ordersFilter = null;
  const qparams = (extra) => ({ status: f.status, product_id: f.product_id, q: f.q, follow_up_due: f.follow_up_due ? 'true' : '', risk: f.risk, has_duplicate: f.has_duplicate ? 'true' : '', ...extra });
  const anyFilter = () => !!(f.status || f.q || f.product_id || f.follow_up_due || f.risk || f.has_duplicate);
  const sel = new Set(); let offset = 0;

  const queueBtn = button('Work the queue', { kind: 'primary', title: 'Open WhatsApp for each new order, one after another' });
  const importBtn = button('Import CSV', { onClick: () => openImportWizard({ defaultCurrency: state.config && state.config.default_currency, onDone: refreshAll }) });
  const exportBtn = button('Export view (CSV)', { onClick: exportCsv });
  const notices = el('div'); const funnelCard = el('div', { class: 'card stack' }); const tableCard = el('div', { class: 'card flush' });
  const head = el('div', { class: 'page-head' }, el('div', null, el('h2', null, 'Orders'), el('div', { class: 'muted small' }, 'Confirm every order on WhatsApp, track it to delivery.')), el('div', { class: 'actions' }, queueBtn, importBtn, exportBtn));
  root.append(head, notices, funnelCard, el('div', { style: 'height:16px' }), tableCard);

  /* --- toolbar --- */
  const tabs = el('div', { class: 'tabs', role: 'tablist', style: 'padding:0;border:0;flex-wrap:wrap' });
  const search = el('input', { type: 'search', placeholder: 'Search order #, customer, phone, city…', 'aria-label': 'Search orders', dir: 'auto', class: 'grow' });
  const prodSel = el('select', { 'aria-label': 'Filter by product', style: 'max-width:220px;width:auto' });
  const paintTabs = () => tabs.replaceChildren(...[['', 'All'], ...ORDER_STATUSES.map(([v, l]) => [v, l])].map(([v, l]) => el('button', { type: 'button', role: 'tab', 'aria-selected': String(f.status === v), onClick: () => { f.status = v; offset = 0; sel.clear(); paintTabs(); paintFunnel(); load(); } }, l)));
  const paintProducts = () => { prodSel.replaceChildren(el('option', { value: '' }, 'All products'), ...productsCache.map((p) => el('option', { value: p.id, selected: p.id === f.product_id }, p.name))); prodSel.value = f.product_id; };
  prodSel.addEventListener('change', () => { f.product_id = prodSel.value; offset = 0; sel.clear(); load(); });
  search.addEventListener('input', () => { clearTimeout(searchTimer); searchTimer = setTimeout(() => { f.q = search.value.trim(); offset = 0; sel.clear(); load(); }, 300); });
  const bulk = el('div', { class: 'bulk-bar hidden' });
  const tbody = el('tbody'); const selAll = el('input', { type: 'checkbox', 'aria-label': 'Select all orders on this page' });
  selAll.addEventListener('change', () => { page.items.forEach((o) => (selAll.checked ? sel.add(o.id) : sel.delete(o.id))); renderRows(); });
  const cols = ['Order #', 'Customer', 'Product', 'Qty', 'Total', 'City', 'Status', 'Tries', 'Last contact', 'Actions'];
  const table = el('table', { class: 'otable' }, el('thead', null, el('tr', null, el('th', { class: 'chk' }, selAll), cols.map((c, i) => el('th', { class: i === 3 || i === 4 ? 'r' : '' }, c)))), tbody);
  const scroller = el('div', { class: 'table-scroll', tabindex: -1 }, table);
  const pager = el('div', { class: 'pager' });
  const keys = el('div', { class: 'hint-bar', style: 'padding:8px 16px;border-top:1px solid var(--border)' }, 'Keyboard: ', el('kbd', null, '↑'), ' ', el('kbd', null, '↓'), ' move · ', el('kbd', null, 'Enter'), ' open · ', el('kbd', null, 'W'), ' WhatsApp · ', el('kbd', null, 'R'), ' paste reply · ', el('kbd', null, 'X'), ' select');
  const chipsBox = el('div', { class: 'fchips', role: 'group', 'aria-label': 'Quick filters' });
  const reload = () => { offset = 0; sel.clear(); paintChips(); load(); };
  function paintChips() {
    const mk = (label, on, ic, fn) => el('button', { type: 'button', class: 'fchip', 'aria-pressed': String(on), onClick: fn }, icon(ic, 13), label);
    const risky = el('button', { type: 'button', class: 'fchip', 'aria-pressed': String(!!f.risk), 'aria-haspopup': 'menu', onClick: (e) => popMenu(e.currentTarget, [['', 'Any risk'], ['medium', 'Medium risk'], ['high', 'High risk'], ['blocked', 'Blocked phones']].map(([v, l]) => ({ label: l, onClick: () => { f.risk = v; reload(); } }))) }, icon('shield', 13), f.risk ? `Risky: ${f.risk}` : 'Risky');
    chipsBox.replaceChildren(mk('Follow-up due', f.follow_up_due, 'clock', () => { f.follow_up_due = !f.follow_up_due; reload(); }), risky, mk('Duplicates', f.has_duplicate, 'copy', () => { f.has_duplicate = !f.has_duplicate; reload(); }));
  }
  tableCard.append(el('div', { class: 'toolbar' }, tabs, search, prodSel), el('div', { class: 'toolbar sub' }, chipsBox), bulk, scroller, pager, keys);
  paintTabs(); paintChips();

  /* --- data --- */
  async function loadStats() {
    try { stats = await api.orderStats(statsDays); } catch (e) { if (!alive) return; stats = null; if (e.status === 404) { funnelCard.replaceChildren(); return; } }
    if (!alive) return; if (stats) { state.ordersPending = (stats.pending_contact || 0) + (stats.awaiting_reply || 0); emitState(); }
    paintFunnel();
  }
  async function load(silent) {
    const my = ++token;
    if (!silent) { tbody.replaceChildren(...[1, 2, 3, 4, 5].map(() => el('tr', null, el('td', { colspan: cols.length + 1 }, el('div', { class: 'skel', style: 'width:80%' }))))); }
    table.setAttribute('aria-busy', 'true');
    try {
      const p = await api.orders(qparams({ limit: PAGE, offset })); if (!alive || my !== token) return;
      page = p; table.setAttribute('aria-busy', 'false'); notices.replaceChildren();
      // an out-of-range page (e.g. after deleting rows) falls back to the last real one
      if (!p.items.length && p.total > 0 && offset > 0) { offset = Math.max(0, (Math.ceil(p.total / PAGE) - 1) * PAGE); load(); return; }
      renderRows(); renderPager();
    } catch (e) {
      if (!alive || my !== token) return;
      table.setAttribute('aria-busy', 'false'); tbody.replaceChildren(); page = { items: [], total: 0, limit: PAGE, offset: 0 };
      notices.replaceChildren(...[loadErrorNotice(e, 'Orders', '/orders'), e.status === 404 ? null : button('Retry', { onClick: () => load() })].filter(Boolean));
      funnelCard.replaceChildren(); tableCard.classList.add('hidden'); [queueBtn, importBtn, exportBtn].forEach((b) => { b.disabled = true; });
    }
  }
  const refreshAll = () => { loadStats(); load(true); };

  /* --- funnel --- */
  function paintFunnel() {
    if (!stats) { funnelCard.replaceChildren(); return; }
    const by = stats.by_status || {}; const cur = stats.currency || (state.config && state.config.default_currency) || 'MAD';
    const steps = ORDER_STATUSES.map(([v, l, k], i) => el('button', { type: 'button', class: `f-step ${colorClass(k)} ${i > 4 ? 'minor' : ''}`, 'aria-pressed': String(f.status === v), 'aria-label': `${l}: ${by[v] || 0}. Filter orders by this status.`,
      onClick: () => { f.status = f.status === v ? '' : v; offset = 0; sel.clear(); paintTabs(); paintFunnel(); load(); } }, el('span', { class: 'n' }, fmtNum(by[v] || 0)), el('span', { class: 'l' }, l)));
    const totalN = ORDER_STATUSES.reduce((a, [v]) => a + (by[v] || 0), 0) || 1;
    const bar = el('div', { class: 'stackbar', role: 'img', 'aria-label': 'Orders by status' }, ORDER_STATUSES.filter(([v]) => by[v]).map(([v, l, k]) => el('span', { class: colorClass(k), style: `flex:${by[v]} 1 0`, title: `${l}: ${by[v]} (${Math.round((by[v] / totalN) * 100)}%)` })));
    const picker = selectEl([['7', 'Last 7 days'], ['30', 'Last 30 days'], ['90', 'Last 90 days']], String(statsDays)); picker.setAttribute('aria-label', 'Funnel period'); picker.style.width = 'auto';
    picker.addEventListener('change', () => { statsDays = Number(picker.value); loadStats(); });
    funnelCard.replaceChildren(el('div', { class: 'row between' }, el('h3', null, 'Order funnel'), picker), el('div', { class: 'funnel' }, steps), bar,
      el('div', { class: 'grid', style: 'grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px' },
        kpiTile('Confirmation rate', fmtPct(stats.confirmation_rate), 'confirmed or beyond'), kpiTile('Delivery rate', fmtPct(stats.delivery_rate), 'delivered vs returned'),
        kpiTile('Delivered revenue', fmtMoney(stats.delivered_revenue || 0, cur), `${fmtNum(stats.total)} orders`)));
    for (const k of funnelCard.querySelectorAll('.kpi')) k.classList.add('tile-sm');
    queueBtn.title = `Open WhatsApp for each new order, one after another (${stats.pending_contact || 0} to contact)`;
  }

  /* --- table --- */
  function rowFor(o) {
    const open = () => openOrderDrawer(o, { onChange: refreshAll });
    const statusSel = selectEl(ORDER_STATUSES.map(([v, l]) => [v, l]), o.status); statusSel.className = `status-select ${colorClass(orderStatusKind(o.status))}`; statusSel.setAttribute('aria-label', `Status for order ${o.external_id}`);
    statusSel.addEventListener('change', async () => {
      const prev = o.status, next = statusSel.value; statusSel.disabled = true;
      try { Object.assign(o, await api.updateOrder(o.id, { status: next })); if (f.status && f.status !== o.status) { page.items = page.items.filter((x) => x !== o); page.total = Math.max(0, page.total - 1); } bumpBadge(); loadStats(); renderRows(o.id); renderPager(); }
      catch (e) { statusSel.value = prev; statusSel.disabled = false; toast(errorText(e), 'error'); }
    });
    const check = el('input', { type: 'checkbox', checked: sel.has(o.id), 'aria-label': `Select order ${o.external_id}` });
    check.addEventListener('change', () => { if (check.checked) sel.add(o.id); else sel.delete(o.id); tr.classList.toggle('sel', check.checked); paintBulk(); });
    const wa = button('WhatsApp', { sm: true, kind: 'primary', title: o.whatsapp_ready === false ? 'This phone number can’t be used for WhatsApp' : 'Open WhatsApp with the confirmation message' });
    wa.disabled = o.whatsapp_ready === false;
    wa.addEventListener('click', () => doContact(o, wa, defaultKind(o)));
    const more = el('button', { class: 'btn sm icon-btn', type: 'button', 'aria-haspopup': 'menu', 'aria-label': `Other messages for order ${o.external_id}`, title: 'Confirmation, follow-up, shipped, delivery day, review request', style: 'width:28px', onClick: () => popMenu(more, CONTACT_KINDS.map(([k, l]) => ({ label: l, disabled: o.whatsapp_ready === false, onClick: () => doContact(o, wa, k) }))) }, icon('chevronDown', 14));
    const reply = button('Reply', { sm: true, title: 'Paste the customer’s reply (R)', onClick: () => openReplyModal(o, { onUpdated: (n) => { Object.assign(o, n); renderRows(o.id); loadStats(); } }) });
    const tr = el('tr', { class: `click ${sel.has(o.id) ? 'sel' : ''}`, tabindex: 0, dataset: { id: o.id }, 'aria-label': `Order ${o.external_id}, ${o.customer_name}, ${orderStatusLabel(o.status)}` },
      el('td', { class: 'chk' }, check), el('td', null, el('span', { class: 'ext', dir: 'auto', text: `#${o.external_id}` })),
      el('td', { class: 'wrap' }, el('div', { class: 'cust-line' }, txt('span', o.customer_name), riskPill(o.risk)), el('div', { class: 'small faint' }, o.phone_masked || ''), o.duplicate_of ? el('div', { style: 'margin-top:2px' }, dupChip(o.duplicate_of)) : null),
      el('td', { class: 'wrap' }, txt('div', o.product_name)), el('td', { class: 'r num' }, String(o.quantity)), el('td', { class: 'r num' }, fmtMoney(o.total_price, o.currency)),
      txt('td', o.city), el('td', null, statusSel), el('td', { class: 'num' }, String(o.contact_attempts || 0)), el('td', { class: 'small muted' }, relTime(o.last_contact_at), o.follow_up_due ? el('div', { class: 'clock', title: 'No reply yet — time to follow up' }, icon('clock', 13), 'Follow up') : null),
      el('td', null, el('div', { class: 'row-actions' }, wa, more, reply)));
    tr.addEventListener('click', (e) => { if (e.target.closest('button,select,input,a')) return; open(); });
    tr.addEventListener('keydown', (e) => {
      if (e.target !== tr || e.ctrlKey || e.metaKey || e.altKey) return;
      const k = e.key.toLowerCase();
      if (k === 'enter') { e.preventDefault(); open(); }
      else if (k === 'arrowdown' || k === 'arrowup') { e.preventDefault(); const n = k === 'arrowdown' ? tr.nextElementSibling : tr.previousElementSibling; if (n) n.focus(); }
      else if (k === 'w' && !wa.disabled) { e.preventDefault(); doContact(o, wa, defaultKind(o)); }
      else if (k === 'r') { e.preventDefault(); reply.click(); }
      else if (k === 'x' || k === ' ') { e.preventDefault(); check.checked = !check.checked; check.dispatchEvent(new Event('change')); }
    });
    return tr;
  }
  async function doContact(o, btn, kind = 'confirmation') {
    btn.disabled = true; const w = waOpenStart(); const r = await contactOrder(o, w, kind); btn.disabled = o.whatsapp_ready === false;
    if (r) { toast(`WhatsApp opened for #${o.external_id} — ${(CONTACT_KINDS.find((c) => c[0] === kind) || [0, 'message'])[1].toLowerCase()} pre-filled`, 'success', 2500); renderRows(o.id); loadStats(); }
  }
  function renderRows(focusId) {
    const active = focusId || (document.activeElement && document.activeElement.closest && document.activeElement.closest('tr[data-id]') ? document.activeElement.closest('tr[data-id]').dataset.id : null);
    tbody.replaceChildren();
    if (!page.items.length) {
      tbody.append(el('tr', null, el('td', { colspan: cols.length + 1 }, anyFilter()
        ? emptyState('No orders match these filters', 'Try another status or clear the search.', button('Clear filters', { onClick: () => { f.status = f.q = f.product_id = f.risk = ''; f.follow_up_due = f.has_duplicate = false; paintChips(); search.value = ''; paintProducts(); paintTabs(); paintFunnel(); offset = 0; load(); } }), '⌕')
        : emptyState('No orders yet', 'Import your store’s CSV export to get started.', button('Import CSV', { kind: 'primary', onClick: () => importBtn.click() }), '▤'))));
    } else page.items.forEach((o) => tbody.append(rowFor(o)));
    selAll.checked = page.items.length > 0 && page.items.every((o) => sel.has(o.id)); paintBulk();
    if (active) { const n = tbody.querySelector(`tr[data-id="${CSS.escape(active)}"]`); if (n) n.focus({ preventScroll: true }); }
  }
  function renderPager() {
    const from = page.total ? offset + 1 : 0, to = Math.min(offset + PAGE, page.total);
    pager.replaceChildren(el('span', { class: 'small muted', style: 'margin-right:auto' }, `${from}–${to} of ${fmtNum(page.total)}`),
      button('← Prev', { sm: true, disabled: offset === 0, onClick: () => { offset = Math.max(0, offset - PAGE); load(); scroller.scrollTop = 0; } }),
      button('Next →', { sm: true, disabled: offset + PAGE >= page.total, onClick: () => { offset += PAGE; load(); scroller.scrollTop = 0; } }));
  }
  function paintBulk() {
    const n = sel.size; bulk.classList.toggle('hidden', !n); if (!n) return;
    const s = selectEl([['', 'Change status to…'], ...ORDER_STATUSES.map(([v, l]) => [v, l])], ''); s.setAttribute('aria-label', 'New status for selected orders'); s.style.width = 'auto';
    const apply = button('Apply', { kind: 'primary', sm: true });
    async function bulkUpdate(body) { // POST /orders/bulk in chunks of 500; falls back to per-order PATCH on older backends
      const ids = [...sel]; let updated = 0;
      try { for (let i = 0; i < ids.length; i += 500) { const r = await api.bulkOrders({ ...body, ids: ids.slice(i, i + 500) }); updated += (r && r.updated != null) ? r.updated : ids.slice(i, i + 500).length; } }
      catch (e) {
        if (e.status !== 404 && e.status !== 405) throw e;
        const patch = {}; if (body.status) patch.status = body.status; if (body.courier) patch.courier = body.courier;
        updated = 0; await Promise.all(ids.map((id) => api.updateOrder(id, { ...patch, ...(body.tracking_prefix ? { tracking_number: `${body.tracking_prefix}${(page.items.find((o) => o.id === id) || {}).external_id || ''}` } : {}) }).then(() => { updated++; }).catch(() => {}))); 
      }
      return { updated, total: ids.length };
    }
    apply.addEventListener('click', async () => {
      if (!s.value) { toast('Choose a status first.', 'error'); s.focus(); return; }
      const status = s.value;
      await withLoading(apply, async () => {
        try { const r = await bulkUpdate({ status }); toast(r.updated < r.total ? `${r.updated} updated, ${r.total - r.updated} failed` : `${r.total} order${r.total === 1 ? '' : 's'} set to ${orderStatusLabel(status)}`, r.updated < r.total ? 'error' : 'success', 3000); }
        catch (e) { toast(errorText(e), 'error'); }
      }, 'Updating…');
      sel.clear(); bumpBadge(); refreshAll();
    });
    const ship = button('Mark shipped…', { sm: true, onClick: () => openShipModal() });
    const exp = button('Export selected', { sm: true, onClick: () => { const rows = page.items.filter((o) => sel.has(o.id)); if (!rows.length) return; downloadFile(`orders-selected-${new Date().toISOString().slice(0, 10)}.csv`, toCsv(EXPORT_HEAD, rows.map((o) => EXPORT_HEAD.map((k) => o[k])))); toast(`Exported ${rows.length} order${rows.length === 1 ? '' : 's'}`, 'success', 2500); } });
    function openShipModal() {
      const courier = el('input', { type: 'text', dir: 'auto', maxlength: 80, placeholder: 'Amana, Aramex, CTM…', list: 'courier-list' });
      const prefix = el('input', { type: 'text', maxlength: 40, placeholder: 'e.g. AMN-' });
      const dl = el('datalist', { id: 'courier-list' }, ['Amana', 'Aramex', 'CTM', 'Jibli', 'Sendit', 'Ozone'].map((c) => el('option', { value: c })));
      const go = button(`Mark ${n} shipped`, { kind: 'primary', type: 'submit' });
      const form = el('form', { class: 'stack', novalidate: true }, field('Courier', courier, 'Saved on every selected order'), field('Tracking prefix (optional)', prefix, 'Each tracking number becomes the prefix + the order number'), dl,
        el('div', { class: 'row end' }, button('Cancel', { onClick: () => m.close() }), go));
      const m = openModal('Mark orders as shipped', form);
      form.addEventListener('submit', async (e) => {
        e.preventDefault(); const body = { status: 'shipped' };
        if (courier.value.trim()) body.courier = courier.value.trim(); if (prefix.value.trim()) body.tracking_prefix = prefix.value.trim();
        await withLoading(go, async () => {
          try { const r = await bulkUpdate(body); toast(`${r.updated} order${r.updated === 1 ? '' : 's'} marked shipped`, r.updated ? 'success' : 'error', 3000); m.close(); sel.clear(); bumpBadge(); refreshAll(); }
          catch (err) { toast(errorText(err), 'error'); }
        }, 'Updating…');
      });
    }
    bulk.replaceChildren(el('b', null, `${n} selected`), ship, s, apply, exp, button('Clear', { kind: 'ghost', sm: true, onClick: () => { sel.clear(); renderRows(); } }));
  }

  /* --- export --- */
  async function exportCsv() {
    await withLoading(exportBtn, async () => {
      let items = [];
      try { let off = 0; for (;;) { const p = await api.orders(qparams({ limit: 100, offset: off })); items = items.concat(p.items || []); off += 100; if (off >= p.total || !(p.items || []).length || off >= 5000) break; } }
      catch { items = page.items; toast('Exported the rows on screen only (could not fetch all pages).', '', 4000); }
      if (!items.length) { toast('Nothing to export for this view.', '', 2500); return; }
      downloadFile(`orders-${f.status || 'all'}-${new Date().toISOString().slice(0, 10)}.csv`, toCsv(EXPORT_HEAD, items.map((o) => EXPORT_HEAD.map((k) => o[k]))));
      toast(`Exported ${items.length} order${items.length === 1 ? '' : 's'}`, 'success', 2500);
    }, 'Exporting…');
  }

  /* --- work the queue --- */
  async function fetchNew() {
    let all = [], off = 0;
    for (let i = 0; i < 10; i++) { const p = await api.orders({ status: 'new', product_id: f.product_id, limit: PAGE, offset: off }); all = all.concat(p.items || []); off += PAGE; if (off >= p.total || !(p.items || []).length) break; }
    return all;
  }
  function paintQueue() {
    if (!queue) return; if (!queueBar) { queueBar = el('div', { class: 'queue-bar', role: 'region', 'aria-label': 'Work the queue' }); document.body.append(queueBar); }
    const q = queue; const done = q.idx >= q.list.length; const nxt = q.list[q.idx];
    const pct = q.list.length ? Math.round((q.idx / q.list.length) * 100) : 100;
    const nextBtn = button(done ? 'Done' : `Open WhatsApp for next →`, { kind: 'primary', onClick: done ? stopQueue : () => queueNext(nextBtn) });
    queueBar.replaceChildren(...[el('div', { class: 'prog', 'aria-live': 'polite' }, el('b', null, done ? 'Queue complete' : `Contacted ${q.contacted} · ${q.list.length - q.idx} left`),
      el('div', { class: 'small muted' }, done ? `${q.contacted} contacted${q.skipped ? `, ${q.skipped} skipped (no usable phone or error)` : ''}.` : [`Next: `, el('b', { dir: 'auto', text: nxt.customer_name }), ` · #${nxt.external_id} · ${nxt.city}`]),
      el('div', { class: 'track', role: 'progressbar', 'aria-valuemin': 0, 'aria-valuemax': q.list.length, 'aria-valuenow': q.idx }, el('div', { style: `width:${pct}%` }))),
    done ? null : button('Skip', { onClick: () => { q.skipped++; q.idx++; paintQueue(); } }), nextBtn, done ? null : button('Stop', { kind: 'ghost', onClick: stopQueue })].filter(Boolean));
    if (!done) nextBtn.focus();
  }
  function stopQueue() { queue = null; if (queueBar) { queueBar.remove(); queueBar = null; } refreshAll(); }
  async function queueNext(btn, w = waOpenStart()) {
    const q = queue; if (!q) { waOpenAbort(w); return; }
    while (q.idx < q.list.length && q.list[q.idx].whatsapp_ready === false) { q.skipped++; q.idx++; }
    if (q.idx >= q.list.length) { waOpenAbort(w); paintQueue(); return; }
    const o = q.list[q.idx]; if (btn) btn.disabled = true;
    const r = await contactOrder(o, w); q.idx++; if (r) q.contacted++; else q.skipped++;
    paintQueue(); load(true); loadStats();
  }
  queueBtn.addEventListener('click', async () => {
    if (queue) { paintQueue(); return; }
    const w = waOpenStart();
    await withLoading(queueBtn, async () => {
      try {
        const list = await fetchNew();
        if (!list.length) { waOpenAbort(w); toast('No new orders to contact — you’re all caught up.', 'success'); return; }
        queue = { list, idx: 0, contacted: 0, skipped: 0 }; await queueNext(null, w);
      } catch (e) { waOpenAbort(w); toast(errorText(e), 'error'); }
    }, 'Loading queue…');
  });

  (async () => {
    paintProducts(); loadStats(); load(); await loadProducts(); if (alive) paintProducts();
  })();
  search.value = '';
  return () => { alive = false; clearTimeout(searchTimer); if (queueBar) queueBar.remove(); queue = null; };
}

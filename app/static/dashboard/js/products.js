// Products page: pipeline kanban (Idea -> Testing -> Scaling -> Paused -> Killed), product drawer, new-product modal.
import { api, errorText } from './api.js';
import { state } from './state.js';
import { el, txt, field, labelled, chipInput, selectEl, button, withLoading, toast, skeleton, emptyState, pill, fmtMoney, fmtPct, fmtNum, STAGES, stageLabel, stageKind, colorClass,
  openModal, confirmDialog, popMenu, openDrawer, miniStat, kpiTile, loadErrorNotice, timeAgo, statusPill, typeChip, notice, clear } from './ui.js';
import { openRunDrawer } from './drawer.js';
import { VERDICT } from './results.js';

const STAGE_HINT = {
  idea: 'Park product ideas here, then research them.', testing: 'Products with test ads running.',
  scaling: 'Winners that deserve more budget.', paused: 'Parked for now.', killed: "Didn't work — keep it for the learnings.",
};
const numOrNull = (v) => { const s = String(v ?? '').trim().replace(',', '.'); if (s === '') return null; const n = Number(s); return Number.isFinite(n) ? n : NaN; };
const defaultCurrency = () => (state.config && state.config.default_currency) || 'MAD';

/* ---------- cross-page jumps (prefill + link by product_id) ---------- */
export function goResearch(p) {
  state.researchPrefill = { product_id: p.id, query: p.name, markets: p.target_markets || [], notes: p.notes || '' };
  location.hash = '#/research';
}
export function goAds(p) {
  state.adPrefill = { product_id: p.id, product_name: p.name, description: p.notes || p.niche || '', price: p.selling_price, currency: p.currency, market: (p.target_markets || [])[0] };
  location.hash = '#/ads';
}
export function goOrders(p) { state.ordersFilter = { product_id: p.id }; location.hash = '#/orders'; }

/* ---------- shared form pieces ---------- */
function productForm(p) {
  const f = {
    name: el('input', { type: 'text', required: true, maxlength: 200, dir: 'auto', placeholder: 'LED galaxy projector', value: p.name || '' }),
    niche: el('input', { type: 'text', maxlength: 200, dir: 'auto', placeholder: 'Home decor, gadgets…', value: p.niche || '' }),
    stage: selectEl(STAGES.map(([v, l]) => [v, l]), p.stage || 'idea'),
    markets: chipInput({ placeholder: 'MA, KE, SN…', transform: (s) => s.trim().toUpperCase(), validate: (s) => /^[A-Z]{2}$/.test(s), label: 'Target market code' }),
    price: el('input', { type: 'number', min: 0, step: '0.01', placeholder: '199', value: p.selling_price ?? '' }),
    cost: el('input', { type: 'number', min: 0, step: '0.01', placeholder: '60', value: p.cost_price ?? '' }),
    ship: el('input', { type: 'number', min: 0, step: '0.01', placeholder: 'Default', value: p.shipping_cost ?? '' }),
    ret: el('input', { type: 'number', min: 0, step: '0.01', placeholder: 'Default', value: p.return_cost ?? '' }),
    currency: el('input', { type: 'text', maxlength: 8, placeholder: 'MAD', style: 'text-transform:uppercase', value: p.currency || defaultCurrency() }),
    notes: el('textarea', { dir: 'auto', placeholder: 'Supplier, angle, links, anything worth remembering…' }),
  };
  f.markets.set(p.target_markets || []); f.notes.value = p.notes || '';
  const margin = el('div', { class: 'small muted', 'aria-live': 'polite' });
  const paintMargin = () => {
    const s = numOrNull(f.price.value), c = numOrNull(f.cost.value);
    if (s != null && c != null && !Number.isNaN(s) && !Number.isNaN(c)) margin.textContent = `Margin ${fmtMoney(s - c, f.currency.value.trim().toUpperCase() || undefined)}${c > 0 ? ` · ×${(s / c).toFixed(2)} of landed cost` : ''}`;
    else margin.textContent = 'Enter selling price and landed cost to see the margin.';
  };
  [f.price, f.cost, f.currency].forEach((i) => i.addEventListener('input', paintMargin)); paintMargin();
  const grid = el('div', { class: 'form-grid' },
    field('Name', f.name, null, 'full'), field('Niche', f.niche), field('Stage', f.stage),
    labelled('Target markets', f.markets.node, 'Two-letter country codes — press Enter or comma to add', 'full'),
    field('Selling price', f.price), field('Landed cost', f.cost, 'Product + shipping to the customer'), field('Currency', f.currency), el('div', { class: 'field' }, margin),
    field('Shipping cost', f.ship, 'Courier fee per shipped order. Empty = default from Settings'), field('Return cost', f.ret, 'Extra cost per returned order. Empty = default'),
    field('Notes', f.notes, null, 'full'));
  // Validated values ready to send; returns null (after toasting) when invalid.
  const read = () => {
    const name = f.name.value.trim(); const price = numOrNull(f.price.value), cost = numOrNull(f.cost.value);
    const currency = f.currency.value.trim().toUpperCase();
    if (!name) { toast('Give the product a name.', 'error'); f.name.focus(); return null; }
    if (Number.isNaN(price) || (price != null && price < 0)) { toast('Selling price must be a number ≥ 0.', 'error'); f.price.focus(); return null; }
    if (Number.isNaN(cost) || (cost != null && cost < 0)) { toast('Landed cost must be a number ≥ 0.', 'error'); f.cost.focus(); return null; }
    const ship = numOrNull(f.ship.value), ret = numOrNull(f.ret.value);
    if (Number.isNaN(ship) || (ship != null && ship < 0)) { toast('Shipping cost must be a number ≥ 0.', 'error'); f.ship.focus(); return null; }
    if (Number.isNaN(ret) || (ret != null && ret < 0)) { toast('Return cost must be a number ≥ 0.', 'error'); f.ret.focus(); return null; }
    if (!/^[A-Z]{3}$/.test(currency)) { toast('Currency must be a 3-letter code, e.g. MAD.', 'error'); f.currency.focus(); return null; }
    return { name, niche: f.niche.value.trim() || null, stage: f.stage.value, target_markets: f.markets.get(), selling_price: price, cost_price: cost, shipping_cost: ship, return_cost: ret, currency, notes: f.notes.value.trim() || null };
  };
  return { grid, read, f };
}

/* ---------- New product modal ---------- */
export function openProductModal({ stage = 'idea', prefill = {}, onCreated } = {}) {
  const form = productForm({ stage, ...prefill });
  const submit = button('Create product', { kind: 'primary', type: 'submit' });
  const node = el('form', { class: 'stack', novalidate: true }, form.grid, el('div', { class: 'row end' }, button('Cancel', { onClick: () => m.close() }), submit));
  const m = openModal('New product', node);
  node.addEventListener('submit', async (e) => {
    e.preventDefault();
    const body = form.read(); if (!body) return;
    await withLoading(submit, async () => {
      try { const created = await api.createProduct(body); toast('Product created', 'success', 2500); m.close(); onCreated && onCreated(created); }
      catch (err) { toast(errorText(err), 'error'); }
    }, 'Creating…');
  });
  return m;
}

/* ---------- Product drawer ---------- */
export function openProductDrawer(product, { onChange } = {}) {
  let p = product; let changed = false;
  const body = el('div', { class: 'stack' });
  const d = openDrawer(p.name || 'Product', body, { onClose: () => { if (changed && onChange) onChange(); } });
  const form = productForm(p);
  const save = button('Save changes', { kind: 'primary', type: 'submit' });
  const s = p.summary || {};
  const kpis = el('div', { class: 'grid', style: 'grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px' },
    ...[['Research runs', fmtNum(s.research_runs)], ['Latest score', s.latest_score == null ? '—' : `${s.latest_score}${s.latest_recommendation ? ` · ${(VERDICT[s.latest_recommendation] || {}).label || s.latest_recommendation}` : ''}`],
      ['Ad copy runs', fmtNum(s.ad_copy_runs)], ['Orders', fmtNum(s.orders)], ['Confirmed', fmtNum(s.confirmed_orders)], ['Delivered', fmtNum(s.delivered_orders)],
      ['Confirmation rate', fmtPct(s.confirmation_rate)], ['Delivery rate', fmtPct(s.delivery_rate)], ['Delivered revenue', fmtMoney(s.delivered_revenue || 0, p.currency)]]
      .map(([l, v]) => el('div', { class: 'card kpi tile-sm', style: 'padding:12px' }, el('div', { class: 'k-label' }, l), el('div', { class: 'k-value' }, v))));
  const runs = el('div', { class: 'card flush' }, el('div', { class: 'card-head' }, el('h3', null, 'Linked runs')), el('div', { style: 'padding:16px' }, skeleton(3)));

  const edit = el('form', { class: 'card stack', novalidate: true }, form.grid, el('div', { class: 'row between' },
    button('Delete product', { kind: 'danger', onClick: async () => {
      if (!(await confirmDialog('Delete this product?', `"${p.name}" will be removed. Its orders are kept (they just lose the product link). This cannot be undone.`, { confirmLabel: 'Delete product', danger: true }))) return;
      try { await api.deleteProduct(p.id); toast('Product deleted', 'success', 2500); changed = true; d.close(); } catch (err) { toast(errorText(err), 'error'); }
    } }), save));
  edit.addEventListener('submit', async (e) => {
    e.preventDefault();
    const v = form.read(); if (!v) return;
    const diff = {};
    Object.keys(v).forEach((k) => { const a = k === 'target_markets' ? (p[k] || []).join(',') : (p[k] ?? null); const b = k === 'target_markets' ? v[k].join(',') : v[k]; if (String(a ?? '') !== String(b ?? '')) diff[k] = v[k]; });
    if (!Object.keys(diff).length) { toast('Nothing changed.', '', 1800); return; }
    await withLoading(save, async () => {
      try { const updated = await api.updateProduct(p.id, diff); p = { ...p, ...updated, summary: updated.summary || p.summary }; changed = true; d.setTitle(p.name); toast('Saved', 'success', 2000); }
      catch (err) { toast(errorText(err), 'error'); }
    }, 'Saving…');
  });

  body.append(
    el('div', { class: 'row' }, pill(stageLabel(p.stage), stageKind(p.stage)), p.margin != null ? pill(`Margin ${fmtMoney(p.margin, p.currency)}${p.margin_multiple ? ` · ×${Number(p.margin_multiple).toFixed(2)}` : ''}`, 'green') : null),
    el('div', { class: 'row' },
      button('Research this product', { kind: 'primary', onClick: () => { d.close(); goResearch(p); } }), button('Write ads', { onClick: () => { d.close(); goAds(p); } }), button('See orders', { onClick: () => { d.close(); goOrders(p); } })),
    kpis, edit, runs);

  api.productRuns(p.id, { limit: 10 }).then((page) => {
    const items = page.items || [];
    const list = el('div');
    items.forEach((r) => list.append(el('button', { type: 'button', class: 'q-item', onClick: () => openRunDrawer(r.run_id, { summary: r, onChange: () => {} }) },
      el('div', { class: 'row between' }, txt('b', r.headline || r.request_type), statusPill(r.status)), el('div', { class: 'row small faint' }, typeChip(r.request_type), timeAgo(r.created_at)))));
    runs.replaceChildren(el('div', { class: 'card-head' }, el('h3', null, 'Linked runs'), el('span', { class: 'small muted' }, `${page.total ?? items.length} total`)),
      items.length ? list : emptyState('No runs linked yet', 'Research or write ads for this product and the runs will show up here.'));
  }).catch((err) => {
    runs.replaceChildren(el('div', { class: 'card-head' }, el('h3', null, 'Linked runs')), el('div', { style: 'padding:16px' }, loadErrorNotice(err, 'Linked runs', '/products/{id}/runs')));
  });
  return d;
}

/* ---------- Board ---------- */
function verdictPill(p) {
  const s = p.summary || {}; if (s.latest_score == null) return null;
  const v = VERDICT[s.latest_recommendation];
  return pill(`${s.latest_score}${v ? ` · ${v.label}` : ''}`, v ? v.kind : '');
}

export function mount(root) {
  let alive = true, products = [], dragId = null, loaded = false;
  const board = el('div', { class: 'board' });
  const top = el('div', { class: 'page-head' }, el('div', null, el('h2', null, 'Product pipeline'), el('div', { class: 'muted small', id: 'prod-sub' }, 'Drag cards between columns — or use the ⋯ menu on a card to move it with the keyboard.')),
    el('div', { class: 'actions' }, button('+ New product', { kind: 'primary', onClick: () => openProductModal({ onCreated: load }) })));
  const banner = el('div');
  root.append(top, banner, board);
  const dropLine = el('div', { class: 'drop-line', 'aria-hidden': 'true' });

  const byStage = (stage) => products.filter((p) => p.stage === stage).sort((a, b) => (a.position ?? 0) - (b.position ?? 0));

  async function load() {
    if (!loaded) { clear(board).append(...STAGES.map(() => el('div', { class: 'kcol' }, el('div', { style: 'padding:12px' }, skeleton(3))))); }
    try {
      const list = await api.products(); if (!alive) return;
      products = Array.isArray(list) ? list : (list.items || []); loaded = true; banner.replaceChildren();
      render();
    } catch (e) {
      if (!alive) return; loaded = true; products = [];
      clear(board); banner.replaceChildren(loadErrorNotice(e, 'Products', '/products'), button('Retry', { onClick: load }));
    }
  }

  function indexFromY(body, y) {
    const cards = [...body.querySelectorAll('.kcard:not(.dragging)')];
    let i = 0; for (const c of cards) { const r = c.getBoundingClientRect(); if (y > r.top + r.height / 2) i++; else break; }
    return i;
  }
  function clearDrag() { dropLine.remove(); board.querySelectorAll('.kcol.over').forEach((c) => c.classList.remove('over')); board.querySelectorAll('.kcard.dragging').forEach((c) => c.classList.remove('dragging')); dragId = null; }

  async function move(id, stage, index) {
    const p = products.find((x) => x.id === id); if (!p) return;
    const prev = p.stage; const before = byStage(prev).indexOf(p);
    const col = byStage(stage).filter((x) => x.id !== id);
    const idx = Math.max(0, Math.min(index, col.length));
    if (prev === stage && before === idx) return;
    col.splice(idx, 0, p);
    const patches = [];
    col.forEach((x, i) => {
      if (x === p) patches.push([x.id, { stage, position: i }]);
      else if ((x.position ?? -1) !== i) patches.push([x.id, { position: i }]);
      x.position = i;
    });
    p.stage = stage; render(id);
    try { await Promise.all(patches.map(([pid, b]) => api.updateProduct(pid, b))); if (prev !== stage) toast(`Moved "${p.name}" to ${stageLabel(stage)}`, 'success', 2000); }
    catch (e) { toast(`Could not save the move: ${errorText(e)}`, 'error'); load(); }
  }

  function card(p) {
    const s = p.summary || {};
    const menuBtn = el('button', { type: 'button', class: 'menu-btn-card', 'aria-label': `Move ${p.name} to another stage`, 'aria-haspopup': 'menu', 'aria-expanded': 'false', title: 'Move to…' }, '⋯');
    menuBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      popMenu(menuBtn, [{ label: 'Open details', onClick: () => open(p) }, ...STAGES.filter(([v]) => v !== p.stage).map(([v, l, k]) => ({ label: `Move to ${l}`, dot: k, onClick: () => move(p.id, v, byStage(v).length) }))]);
    });
    const c = el('div', { class: `kcard ${colorClass(stageKind(p.stage))}`, tabindex: 0, draggable: 'true', role: 'button', dataset: { id: p.id }, 'aria-label': `${p.name}, ${stageLabel(p.stage)}. Press Enter to open, Alt plus arrow keys to change stage.` },
      menuBtn, txt('h3', p.name), p.niche ? txt('div', p.niche, 'niche') : null,
      el('div', { class: 'row', style: 'gap:6px' }, verdictPill(p)),
      el('div', { class: 'money' }, el('b', { class: 'num' }, p.selling_price != null ? fmtMoney(p.selling_price, p.currency) : 'No price'),
        p.margin != null ? el('span', { class: 'muted small num' }, `margin ${fmtMoney(p.margin, p.currency)}${p.margin_multiple ? ` · ×${Number(p.margin_multiple).toFixed(1)}` : ''}`) : null),
      el('div', { class: 'mini-stats' }, miniStat('orders', fmtNum(s.orders || 0)), miniStat('delivered', fmtNum(s.delivered_orders || 0)), miniStat('confirmed', fmtPct(s.confirmation_rate))));
    c.addEventListener('click', () => open(p));
    c.addEventListener('keydown', (e) => {
      if (e.target !== c) return;
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(p); }
      else if (e.altKey && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) {
        e.preventDefault(); const i = STAGES.findIndex(([v]) => v === p.stage); const n = STAGES[i + (e.key === 'ArrowRight' ? 1 : -1)];
        if (n) move(p.id, n[0], byStage(n[0]).length);
      }
    });
    c.addEventListener('dragstart', (e) => { dragId = p.id; e.dataTransfer.effectAllowed = 'move'; try { e.dataTransfer.setData('text/plain', p.id); } catch { /* ignore */ } setTimeout(() => c.classList.add('dragging'), 0); });
    c.addEventListener('dragend', clearDrag);
    return c;
  }
  const open = (p) => openProductDrawer(p, { onChange: load });

  function render(focusId) {
    const prevScroll = board.scrollLeft;
    board.replaceChildren();
    STAGES.forEach(([stage, label, kind]) => {
      const items = byStage(stage);
      const bodyNode = el('div', { class: 'kcol-body', role: 'list', 'aria-label': `${label} products` });
      if (items.length) items.forEach((p) => bodyNode.append(card(p))); else bodyNode.append(el('div', { class: 'kempty' }, STAGE_HINT[stage], el('div', null, 'Drop a card here.')));
      const col = el('section', { class: `kcol ${colorClass(kind)}`, dataset: { stage }, 'aria-label': label },
        el('div', { class: 'kcol-head' }, el('span', { class: 'dot', 'aria-hidden': 'true' }), el('h3', null, label), el('span', { class: 'count', 'aria-label': `${items.length} products` }, String(items.length)),
          el('button', { type: 'button', class: 'add', 'aria-label': `Add product to ${label}`, title: `Add to ${label}`, onClick: () => openProductModal({ stage, onCreated: load }) }, '+')), bodyNode);
      col.addEventListener('dragover', (e) => {
        if (!dragId) return; e.preventDefault(); e.dataTransfer.dropEffect = 'move'; col.classList.add('over');
        const idx = indexFromY(bodyNode, e.clientY); const cards = [...bodyNode.querySelectorAll('.kcard:not(.dragging)')];
        if (cards[idx]) bodyNode.insertBefore(dropLine, cards[idx]); else bodyNode.append(dropLine);
      });
      col.addEventListener('dragleave', (e) => { if (!col.contains(e.relatedTarget)) { col.classList.remove('over'); dropLine.remove(); } });
      col.addEventListener('drop', (e) => { if (!dragId) return; e.preventDefault(); const id = dragId; const idx = indexFromY(bodyNode, e.clientY); clearDrag(); move(id, stage, idx); });
      board.append(col);
    });
    board.scrollLeft = prevScroll;
    const sub = document.getElementById('prod-sub');
    if (sub) sub.textContent = products.length ? `${products.length} product${products.length === 1 ? '' : 's'} — drag cards between columns, or use the ⋯ menu on a card to move it with the keyboard.` : 'No products yet — add your first one to start tracking the pipeline.';
    if (focusId) { const n = board.querySelector(`.kcard[data-id="${CSS.escape(focusId)}"]`); if (n) n.focus({ preventScroll: true }); }
  }

  load();
  return () => { alive = false; clearDrag(); };
}

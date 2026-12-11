// Command palette (Ctrl/Cmd+K), global search via /search, keyboard shortcuts sheet, "g then letter" navigation.
import { api, errorText } from './api.js';
import { state } from './state.js';
import { el, txt, icon, openModal, toast, debounce } from './ui.js';

let closeFn = null;
export function closePalette() { if (closeFn) closeFn(true); }

const G_KEYS = { t: 'today', o: 'orders', p: 'products', f: 'profit', c: 'customers', i: 'inbox' };
const SHORTCUTS = [
  [['Ctrl', 'K'], 'Open search / command palette'], [['?'], 'Show this shortcuts sheet'],
  [['g', 't'], 'Go to Today'], [['g', 'o'], 'Go to Orders'], [['g', 'p'], 'Go to Products'], [['g', 'f'], 'Go to Profit'], [['g', 'c'], 'Go to Customers'], [['g', 'i'], 'Go to Inbox'],
  [['↑', '↓'], 'Move in lists and the palette'], [['Enter'], 'Open the selected item'], [['Esc'], 'Close palette, drawer or dialog'],
  [['W'], 'Orders table: open WhatsApp'], [['R'], 'Orders table: paste reply'], [['X'], 'Orders table: select row'],
];

export function openShortcuts() {
  const grid = el('div', { class: 'sc-grid' }, SHORTCUTS.map(([keys, label]) => el('div', { class: 'sc-row' }, el('span', null, label),
    el('span', { class: 'keys' }, keys.flatMap((k, i) => (i ? [el('span', { class: 'faint small' }, 'then'), el('kbd', null, k)] : [el('kbd', null, k)]))))));
  return openModal('Keyboard shortcuts', grid, { wide: true });
}

const isTyping = (t) => t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));

export function initPalette({ routes, go, toggleTheme, toggleSidebar }) {
  let root = null, input = null, list = null, items = [], sel = 0, opener = null, tok = 0, lastResults = null, status = '';

  const navCommands = routes.map((r) => ({ group: 'Go to', title: `Go to ${r.label}`, sub: r.group, icon: r.icon, run: () => go(r.id) }));
  const actions = [
    { group: 'Actions', title: 'Import orders', sub: 'CSV wizard', icon: 'upload', run: async () => { const m = await import('./importer.js'); m.openImportWizard({ defaultCurrency: state.config && state.config.default_currency, onDone: () => { if (location.hash.startsWith('#/orders')) location.reload(); } }); } },
    { group: 'Actions', title: 'Add ad spend', sub: 'Profit page', icon: 'plus', run: () => { state.focusAdSpend = true; if (location.hash.startsWith('#/profit')) window.dispatchEvent(new Event('cod:adspend')); else go('profit'); } },
    { group: 'Actions', title: 'New product', sub: 'Products pipeline', icon: 'products', run: async () => { const m = await import('./products.js'); m.openProductModal({ onCreated: () => go('products') }); } },
    { group: 'Actions', title: 'Toggle theme', sub: 'Light / dark', icon: 'moon', run: toggleTheme },
    { group: 'Actions', title: 'Collapse or expand sidebar', sub: 'Layout', icon: 'panel', run: toggleSidebar },
    { group: 'Actions', title: 'Keyboard shortcuts', sub: '?', icon: 'keyboard', run: openShortcuts },
  ];
  const allCommands = [...navCommands, ...actions];

  function resultItems(r) {
    const out = [];
    (r.orders || []).forEach((o) => out.push({ group: 'Orders', title: `#${o.external_id} · ${o.customer_name}`, sub: `${o.product_name} · ${o.city} · ${o.status}`, icon: 'orders', dirTitle: true,
      run: async () => { const m = await import('./orders.js'); m.openOrderDrawer(o, { onChange: () => {} }); } }));
    (r.products || []).forEach((p) => out.push({ group: 'Products', title: p.name, sub: `${p.stage}${p.niche ? ` · ${p.niche}` : ''}`, icon: 'products', dirTitle: true,
      run: async () => { const m = await import('./products.js'); m.openProductDrawer(p, { onChange: () => {} }); } }));
    (r.customers || []).forEach((c) => out.push({ group: 'Customers', title: c.name || c.phone_masked, sub: `${c.phone_masked} · ${c.orders} orders · ${c.risk ? c.risk.level : ''}`, icon: 'customers', dirTitle: true,
      run: async () => { const m = await import('./customers.js'); m.openCustomerDrawer(c.phone_key); } }));
    (r.runs || []).forEach((u) => out.push({ group: 'Runs', title: u.headline || u.request_type, sub: `${u.request_type} · ${u.status}`, icon: 'logs', dirTitle: true,
      run: async () => { const m = await import('./drawer.js'); m.openRunDrawer(u.run_id, { summary: u }); } }));
    return out;
  }

  function paint() {
    const q = input.value.trim().toLowerCase();
    const cmds = q ? allCommands.filter((c) => `${c.title} ${c.sub}`.toLowerCase().includes(q)) : allCommands;
    items = [...(q.length >= 2 && lastResults ? resultItems(lastResults) : []), ...cmds.slice(0, q ? 6 : 99)];
    sel = Math.min(sel, Math.max(0, items.length - 1));
    list.replaceChildren();
    let g = null; let idx = 0;
    items.forEach((it, i) => {
      if (it.group !== g) { g = it.group; list.append(el('div', { class: 'pal-group', role: 'presentation' }, g)); }
      const row = el('button', { type: 'button', class: 'pal-item', role: 'option', id: `pal-opt-${i}`, 'aria-selected': String(i === sel), tabindex: -1 },
        el('span', { class: 'p-ico' }, icon(it.icon, 16)), el('span', { class: 'p-main' }, it.dirTitle ? txt('div', it.title, 'p-t') : el('div', { class: 'p-t' }, it.title), it.sub ? txt('div', it.sub, 'p-s') : null));
      row.addEventListener('mousemove', () => { if (sel !== i) { sel = i; mark(); } });
      row.addEventListener('click', () => choose(i));
      list.append(row); idx++;
    });
    if (!items.length) list.append(el('div', { class: 'pal-empty' }, status || (q.length >= 2 ? 'No matches.' : 'No commands match.')));
    else if (status) list.append(el('div', { class: 'pal-empty' }, status));
    input.setAttribute('aria-activedescendant', items.length ? `pal-opt-${sel}` : '');
  }
  function mark() {
    list.querySelectorAll('.pal-item').forEach((n, i) => n.setAttribute('aria-selected', String(i === sel)));
    const cur = list.querySelector(`#pal-opt-${sel}`); if (cur) cur.scrollIntoView({ block: 'nearest' });
    input.setAttribute('aria-activedescendant', `pal-opt-${sel}`);
  }
  function choose(i) { const it = items[i]; if (!it) return; close(true); Promise.resolve(it.run()).catch((e) => toast(errorText(e), 'error')); }

  const runSearch = debounce(async () => {
    const q = input.value.trim(); const my = ++tok;
    if (q.length < 2) { lastResults = null; status = ''; paint(); return; }
    status = 'Searching…'; paint();
    try { const r = await api.search(q); if (my !== tok || !root) return; lastResults = r; status = ''; sel = 0; paint(); }
    catch (e) { if (my !== tok || !root) return; lastResults = null; status = e.status === 404 ? 'Global search is not available yet on this server — commands still work.' : errorText(e); paint(); }
  }, 220);

  function open() {
    if (root) return;
    opener = document.activeElement; lastResults = null; status = ''; sel = 0;
    input = el('input', { type: 'text', placeholder: 'Search orders, products, customers, runs — or type a command…', role: 'combobox', 'aria-expanded': 'true', 'aria-controls': 'pal-list', 'aria-autocomplete': 'list', 'aria-label': 'Search or run a command', autocomplete: 'off', spellcheck: 'false' });
    list = el('div', { class: 'pal-list', id: 'pal-list', role: 'listbox', 'aria-label': 'Results' });
    const box = el('div', { class: 'pal', role: 'dialog', 'aria-modal': 'true', 'aria-label': 'Command palette' },
      el('div', { class: 'pal-input' }, icon('search', 18), input, el('kbd', null, 'Esc')), list,
      el('div', { class: 'pal-foot' }, el('span', null, el('kbd', null, '↑'), ' ', el('kbd', null, '↓'), ' navigate'), el('span', null, el('kbd', null, 'Enter'), ' open'), el('span', null, el('kbd', null, 'Esc'), ' close')));
    root = el('div', { class: 'pal-scrim' }, box);
    root.addEventListener('mousedown', (e) => { if (e.target === root) close(); });
    input.addEventListener('input', () => { sel = 0; paint(); runSearch(); });
    input.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown') { e.preventDefault(); if (items.length) { sel = (sel + 1) % items.length; mark(); } }
      else if (e.key === 'ArrowUp') { e.preventDefault(); if (items.length) { sel = (sel - 1 + items.length) % items.length; mark(); } }
      else if (e.key === 'Enter') { e.preventDefault(); choose(sel); }
      else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
      else if (e.key === 'Tab') e.preventDefault();
    });
    document.body.append(root); paint(); input.focus();
  }
  function close(silent) {
    if (!root) return; tok++; root.remove(); root = null;
    if (!silent && opener && opener.focus && document.contains(opener)) { try { opener.focus(); } catch { /* ignore */ } }
    closeFn = null;
  }
  closeFn = null;
  const origOpen = open;
  const openWrapped = () => { origOpen(); closeFn = close; };

  let gPending = null;
  document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === 'k') { e.preventDefault(); if (root) close(); else openWrapped(); return; }
    if (e.ctrlKey || e.metaKey || e.altKey || isTyping(e.target) || root) return;
    if (document.getElementById('modal-root') && document.querySelector('.modal-scrim')) return;
    if (e.key === '?') { e.preventDefault(); openShortcuts(); return; }
    if (gPending) {
      clearTimeout(gPending); gPending = null;
      const dest = G_KEYS[e.key.toLowerCase()];
      if (dest) { e.preventDefault(); go(dest); }
      return;
    }
    if (e.key === 'g') { gPending = setTimeout(() => { gPending = null; }, 1200); }
  });
  return { open: openWrapped, close };
}

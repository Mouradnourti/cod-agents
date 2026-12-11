// DOM helpers, formatting, toast, modal/drawer, icons. Charts live in charts.js. Never uses innerHTML — all data goes through textContent.
const SVG_NS = 'http://www.w3.org/2000/svg';

function applyAttrs(node, attrs) {
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === false || v == null) continue;
    if (k === 'class') node.className = v;
    else if (k === 'text') node.textContent = v;
    else if (k === 'dataset') Object.assign(node.dataset, v);
    else if (k.startsWith('on') && typeof v === 'function') node.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === 'value') node.value = v;
    else if (k === 'checked' || k === 'disabled' || k === 'selected' || k === 'open') node[k] = !!v;
    else node.setAttribute(k, v === true ? '' : String(v));
  }
}
function append(node, children) {
  for (const c of children) {
    if (c == null || c === false) continue;
    if (Array.isArray(c)) append(node, c);
    else node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
}
export function el(tag, attrs, ...children) {
  const n = document.createElement(tag);
  applyAttrs(n, attrs); append(n, children); return n;
}
export function svg(tag, attrs, ...children) {
  const n = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v != null) n.setAttribute(k, String(v));
  append(n, children); return n;
}
export function clear(node) { node.replaceChildren(); return node; }
// Untrusted text element: dir=auto so Arabic / mixed text renders correctly.
export function txt(tag, text, cls) { return el(tag, { class: cls, dir: 'auto', text: text == null ? '' : String(text) }); }

/* ---------- icons (stroke paths, 24x24) ---------- */
export const ICONS = {
  today: 'M12 3v2M12 19v2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M3 12h2M19 12h2M5.6 18.4L7 17M17 7l1.4-1.4M12 8a4 4 0 100 8 4 4 0 000-8z',
  overview: 'M3 12l9-9 9 9M5 10v10h5v-6h4v6h5V10',
  products: 'M21 8l-9-5-9 5v8l9 5 9-5V8zM3 8l9 5 9-5M12 13v8',
  orders: 'M9 4h6a1 1 0 011 1v1H8V5a1 1 0 011-1zM6 6h12v15H6zM9 12h6M9 16h4',
  research: 'M11 4a7 7 0 100 14 7 7 0 000-14zM21 21l-5-5',
  ads: 'M4 4h16v12H8l-4 4V4z',
  inbox: 'M4 4h16v16H4zM4 14h5l1 3h4l1-3h5',
  campaigns: 'M4 20V10M10 20V4M16 20v-8M22 20H2',
  logs: 'M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01',
  settings: 'M12 15a3 3 0 100-6 3 3 0 000 6zM19 12a7 7 0 00-.1-1.2l2-1.5-2-3.4-2.3 1a7 7 0 00-2-1.2L14.2 3h-4l-.4 2.7a7 7 0 00-2 1.2l-2.3-1-2 3.4 2 1.5A7 7 0 005 12c0 .4 0 .8.1 1.2l-2 1.5 2 3.4 2.3-1a7 7 0 002 1.2l.4 2.7h4l.4-2.7a7 7 0 002-1.2l2.3 1 2-3.4-2-1.5c.1-.4.1-.8.1-1.2z',
  profit: 'M3 17l6-6 4 4 8-8M15 7h6v6',
  customers: 'M16 11a4 4 0 100-8 4 4 0 000 8zM3 21v-1a6 6 0 016-6h2a6 6 0 016 6v1M20 8h2M21 7v2',
  search: 'M11 4a7 7 0 100 14 7 7 0 000-14zM21 21l-5-5',
  more: 'M5 12h.01M12 12h.01M19 12h.01',
  sun: 'M12 3v2M12 19v2M4.2 4.2l1.4 1.4M18.4 18.4l1.4 1.4M3 12h2M19 12h2M4.2 19.8l1.4-1.4M18.4 5.6l1.4-1.4M12 8a4 4 0 100 8 4 4 0 000-8z',
  moon: 'M21 12.8A9 9 0 1111.2 3a7 7 0 009.8 9.8z',
  chevronLeft: 'M15 6l-6 6 6 6',
  chevronDown: 'M6 9l6 6 6-6',
  chevronRight: 'M9 6l6 6-6 6',
  clock: 'M12 7v5l3 2M12 3a9 9 0 100 18 9 9 0 000-18z',
  alert: 'M12 9v4M12 17h.01M10.3 3.9L2.4 18a2 2 0 001.7 3h15.8a2 2 0 001.7-3L13.7 3.9a2 2 0 00-3.4 0z',
  shield: 'M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6l8-3z',
  check: 'M5 12l5 5 9-10',
  x: 'M6 6l12 12M18 6L6 18',
  plus: 'M12 5v14M5 12h14',
  truck: 'M3 7h11v9H3zM14 10h4l3 3v3h-7zM7 19a2 2 0 100-4 2 2 0 000 4zM17 19a2 2 0 100-4 2 2 0 000 4z',
  chat: 'M4 5h16v11H9l-5 4V5z',
  copy: 'M9 9h11v11H9zM5 15V4h11',
  external: 'M14 4h6v6M20 4l-9 9M18 14v6H4V6h6',
  download: 'M12 4v12M7 11l5 5 5-5M4 20h16',
  upload: 'M12 16V4M7 9l5-5 5 5M4 20h16',
  keyboard: 'M3 6h18v12H3zM7 10h.01M11 10h.01M15 10h.01M7 14h10',
  panel: 'M4 4h16v16H4zM9 4v16',
  trash: 'M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13',
};
export function icon(name, size = 18) {
  return svg('svg', { class: 'ico', viewBox: '0 0 24 24', width: size, height: size, 'aria-hidden': 'true', focusable: 'false' }, svg('path', { d: ICONS[name] || ICONS.more }));
}

/* ---------- formatting ---------- */
// The interface is in English, so dates and numbers use one English locale
// instead of the browser's (a French browser showed "vendredi 11 décembre").
export const LOCALE = 'en-GB';
export function fmtMoney(v, currency) {
  if (v == null || Number.isNaN(Number(v))) return '—';
  try {
    return new Intl.NumberFormat(LOCALE, { style: 'currency', currency: currency || 'USD', maximumFractionDigits: 2 }).format(v);
  } catch { return `${Number(v).toFixed(2)} ${currency || ''}`.trim(); }
}
// whole-unit money for dense tables (keeps the currency symbol)
export function fmtMoney0(v, currency) {
  if (v == null || Number.isNaN(Number(v))) return '—';
  try { return new Intl.NumberFormat(LOCALE, { style: 'currency', currency: currency || 'USD', maximumFractionDigits: 0 }).format(v); }
  catch { return `${Math.round(Number(v))} ${currency || ''}`.trim(); }
}
export function fmtNum(v, digits = 0) {
  if (v == null || Number.isNaN(Number(v))) return '—';
  return new Intl.NumberFormat(LOCALE, { maximumFractionDigits: digits }).format(v);
}
// ratio 0..1 -> "12.3%"
export function fmtPct(v) {
  if (v == null || Number.isNaN(Number(v))) return '—';
  return `${(Number(v) * 100).toFixed(1)}%`;
}
export function parseDate(s) {
  if (!s) return null;
  const str = typeof s === 'string' && !/[zZ]|[+-]\d\d:?\d\d$/.test(s) && s.includes('T') ? `${s}Z` : s;
  const d = new Date(str); return Number.isNaN(d.getTime()) ? null : d;
}
export function timeAgo(s) {
  const d = parseDate(s); if (!d) return '—';
  const sec = Math.round((Date.now() - d.getTime()) / 1000);
  if (sec < 45) return 'just now';
  const m = Math.round(sec / 60); if (m < 60) return `${m} min ago`;
  const h = Math.round(m / 60); if (h < 24) return `${h} h ago`;
  const days = Math.round(h / 24); if (days < 30) return `${days} d ago`;
  return d.toLocaleDateString(LOCALE);
}
export function fmtDateTime(s) { const d = parseDate(s); return d ? d.toLocaleString(LOCALE) : '—'; }
export function fmtDuration(ms) {
  if (ms == null) return '—';
  return ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`;
}
export function maskPhone(p) {
  const s = String(p || '').replace(/\D/g, '');
  return s.length >= 4 ? `••••${s.slice(-4)}` : '••••';
}
export function pretty(obj) { try { return JSON.stringify(obj, null, 2); } catch { return String(obj); } }

export const TYPE_LABEL = {
  new_product: 'Product research', generate_ad_copy: 'Ad copy',
  handle_whatsapp_message: 'WhatsApp', analyze_campaign: 'Campaign',
};
export function statusKind(s) {
  return ({ succeeded: 'green', reviewed: 'green', needs_review: 'amber', failed: 'red', error: 'red', running: 'blue', queued: 'blue' })[s] || '';
}
export function statusLabel(s) { return String(s || 'unknown').replace(/_/g, ' '); }

/* ---------- small components ---------- */
export function pill(text, kind = '', extra = '') { return el('span', { class: `pill ${kind} ${extra}`.trim(), text }); }
export function statusPill(s) { return pill(statusLabel(s), statusKind(s)); }
export function typeChip(t) { return pill(TYPE_LABEL[t] || t || '—', 'accent'); }
export function spinner() { return el('span', { class: 'spinner', 'aria-hidden': 'true' }); }

export function skeleton(lines = 3) {
  const b = el('div', { class: 'skel-block', 'aria-busy': 'true', 'aria-label': 'Loading' });
  for (let i = 0; i < lines; i++) b.append(el('div', { class: 'skel', style: `width:${60 + ((i * 17) % 40)}%` }));
  return b;
}
const ILLUS = {
  spark: 'M32 8l4 14 14 4-14 4-4 14-4-14-14-4 14-4zM50 8v8M46 12h8',
  search: 'M28 14a14 14 0 100 28 14 14 0 000-28zM38 38l12 12',
  box: 'M10 22l22-12 22 12v22L32 56 10 44zM10 22l22 12 22-12M32 34v22',
  inbox: 'M10 12h44v40H10zM10 36h14l3 7h10l3-7h14',
  chart: 'M10 52h44M16 44V30M28 44V18M40 44V34M52 44V24',
  check: 'M32 8a24 24 0 100 48 24 24 0 000-48zM21 33l8 8 15-17',
  users: 'M24 28a9 9 0 100-18 9 9 0 000 18zM8 54v-3a12 12 0 0112-12h8a12 12 0 0112 12v3M44 24a7 7 0 100-14M52 52v-2a10 10 0 00-8-10',
};
const ILLUS_ALIAS = { '⌕': 'search', '▤': 'box', '✦': 'spark' };
export function illustration(name = 'spark') {
  const d = ILLUS[ILLUS_ALIAS[name] || name] || ILLUS.spark;
  return svg('svg', { class: 'illus', viewBox: '0 0 64 64', width: 72, height: 72, 'aria-hidden': 'true', focusable: 'false' },
    svg('circle', { class: 'illus-bg', cx: 32, cy: 32, r: 30 }), svg('path', { class: 'illus-fg', d }));
}
export function emptyState(title, hint, actionNode, icon = 'spark') {
  return el('div', { class: 'empty' }, illustration(icon), el('strong', null, title),
    hint ? el('div', { class: 'e-hint' }, hint) : null, actionNode || null);
}
export function notice(title, msg, kind = '') {
  return el('div', { class: `notice ${kind}`, role: kind === 'error' ? 'alert' : 'note' }, el('div', null, el('strong', null, title), msg ? el('span', null, msg) : null));
}

// Button with a loading state: setLoading(true) disables it and shows a spinner.
export function button(label, { kind = '', onClick, type = 'button', sm = false, title, disabled = false } = {}) {
  const b = el('button', { class: `btn ${kind} ${sm ? 'sm' : ''}`.trim(), type, title: title || undefined, disabled });
  b.append(...[].concat(label));
  if (onClick) b.addEventListener('click', onClick);
  b.setLoading = (on, text) => {
    b.disabled = on;
    if (on) { if (!b._kids) b._kids = [...b.childNodes]; b.replaceChildren(spinner(), text || b._kids.map((n) => n.textContent).join('')); }
    else if (b._kids) { b.replaceChildren(...b._kids); b._kids = null; }
  };
  return b;
}
export async function withLoading(btn, fn, loadingText) {
  btn.setLoading(true, loadingText);
  try { return await fn(); } finally { btn.setLoading(false); }
}

export function field(label, input, hint, cls = '') {
  const id = input.id || `f${Math.random().toString(36).slice(2, 9)}`;
  if (!input.id && 'id' in input) input.id = id;
  return el('div', { class: `field ${cls}`.trim() }, el('label', { for: input.id || id }, label), input, hint ? el('div', { class: 'hint' }, hint) : null);
}
export function labelled(label, node, hint, cls = '') {
  return el('div', { class: `field ${cls}`.trim(), role: 'group' }, el('div', { class: 'label' }, label), node, hint ? el('div', { class: 'hint' }, hint) : null);
}

// Chip input (e.g. country codes). Returns {node, get(), set(arr)}.
export function chipInput({ placeholder = '', transform = (s) => s.trim(), validate = () => true, label = 'Add item' } = {}) {
  let items = [];
  const input = el('input', { type: 'text', placeholder, 'aria-label': label });
  const box = el('div', { class: 'chip-input' }, input);
  const render = () => {
    box.querySelectorAll('.chip').forEach((c) => c.remove());
    items.forEach((it, i) => box.insertBefore(el('span', { class: 'chip' }, it,
      el('button', { type: 'button', 'aria-label': `Remove ${it}`, onClick: () => { items.splice(i, 1); render(); } }, '×')), input));
  };
  const commit = () => {
    input.value.split(/[,\s]+/).map(transform).filter(Boolean).forEach((v) => { if (validate(v) && !items.includes(v)) items.push(v); });
    input.value = ''; render();
  };
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ',' || e.key === ' ') { e.preventDefault(); commit(); }
    else if (e.key === 'Backspace' && !input.value && items.length) { items.pop(); render(); }
  });
  input.addEventListener('blur', commit);
  box.addEventListener('click', () => input.focus());
  return { node: box, input, get: () => { commit(); return [...items]; }, set: (a) => { items = [...a]; render(); } };
}

// Editable list of text items (benefits).
export function listInput({ placeholder = '', addLabel = 'Add' } = {}) {
  const wrap = el('div', { class: 'list-edit' });
  const rows = el('div', { class: 'list-edit' });
  const addRow = (v = '') => {
    const inp = el('input', { type: 'text', placeholder, dir: 'auto', 'aria-label': placeholder || 'Item', value: v });
    const row = el('div', { class: 'item' }, inp, el('button', { class: 'btn ghost icon-btn', type: 'button', 'aria-label': 'Remove', onClick: () => { if (rows.children.length > 1) row.remove(); else inp.value = ''; } }, '×'));
    rows.append(row); return inp;
  };
  addRow();
  wrap.append(rows, el('div', null, el('button', { class: 'btn sm', type: 'button', onClick: () => addRow().focus() }, `+ ${addLabel}`)));
  return { node: wrap, get: () => [...rows.querySelectorAll('input')].map((i) => i.value.trim()).filter(Boolean),
    set: (arr) => { rows.replaceChildren(); (arr.length ? arr : ['']).forEach((v) => addRow(v)); } };
}

export function segmented(options, value, onChange) {
  const node = el('div', { class: 'seg', role: 'group' });
  let cur = value;
  const paint = () => node.querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.v === String(cur))));
  options.forEach(([v, label]) => node.append(el('button', { type: 'button', dataset: { v }, onClick: () => { cur = v; paint(); onChange && onChange(v); } }, label)));
  paint();
  return { node, get: () => cur };
}

export function selectEl(options, value) {
  const s = el('select');
  options.forEach(([v, label]) => s.append(el('option', { value: v, selected: v === value }, label ?? v)));
  return s;
}

/* ---------- toast ---------- */
export function toast(message, kind = '', ms = 5000) {
  const root = document.getElementById('toasts'); if (!root) return;
  const t = el('div', { class: `toast ${kind}` }, el('span', { class: 'toast-msg', dir: 'auto', text: message }),
    el('button', { type: 'button', 'aria-label': 'Dismiss' }, '×'));
  root.append(t);
  const bye = () => { t.classList.add('out'); setTimeout(() => t.remove(), 180); };
  t.querySelector('button').onclick = bye;
  if (ms) setTimeout(bye, kind === 'error' ? Math.max(ms, 8000) : ms);
}

/* ---------- clipboard ---------- */
export async function copyText(text) {
  try { await navigator.clipboard.writeText(text); toast('Copied to clipboard', 'success', 2000); return true; }
  catch {
    try {
      const ta = el('textarea', { style: 'position:fixed;opacity:0' }); ta.value = text; document.body.append(ta); ta.select();
      document.execCommand('copy'); ta.remove(); toast('Copied to clipboard', 'success', 2000); return true;
    } catch { toast('Could not copy — select the text manually', 'error'); return false; }
  }
}
export function copyBtn(getText, label = 'Copy') {
  return button(label, { sm: true, onClick: () => copyText(typeof getText === 'function' ? getText() : getText) });
}

/* ---------- JSON viewer ---------- */
export function jsonBlock(title, obj, open = false) {
  return el('details', { class: 'raw', open }, el('summary', null, title), el('pre', { class: 'json', text: pretty(obj) }));
}

export function safeUrl(u) { return typeof u === 'string' && /^https?:\/\//i.test(u.trim()); }
export function link(url, label) {
  if (!safeUrl(url)) return txt('span', label || url);
  return el('a', { href: url.trim(), target: '_blank', rel: 'noopener noreferrer', dir: 'auto', text: label || url });
}

/* ---------- drawer ---------- */
let drawerOpener = null;
export function openDrawer(title, bodyNode, { onClose } = {}) {
  closeDrawer(true);
  drawerOpener = document.activeElement;
  const root = document.getElementById('drawer-root');
  const close = () => { closeDrawer(); onClose && onClose(); };
  const scrim = el('div', { class: 'scrim', onClick: close });
  const head = el('div', { class: 'drawer-head' }, el('h2', { id: 'drawer-title' }, title), el('button', { class: 'btn ghost icon-btn', type: 'button', 'aria-label': 'Close', onClick: close }, '×'));
  const body = el('div', { class: 'drawer-body' }, bodyNode);
  const drawer = el('aside', { class: 'drawer', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'drawer-title' }, head, body);
  const onKey = (e) => { if (e.key === 'Escape') close(); };
  document.addEventListener('keydown', onKey);
  root._cleanup = () => document.removeEventListener('keydown', onKey);
  root.append(scrim, drawer);
  drawer.querySelector('button').focus();
  return { body, setTitle: (t) => { head.firstChild.textContent = t; }, close };
}
export function closeDrawer(silent) {
  const root = document.getElementById('drawer-root'); if (!root) return;
  if (root._cleanup) { root._cleanup(); root._cleanup = null; }
  if (silent) root.replaceChildren();
  else { const nodes = [...root.children]; nodes.forEach((n) => n.classList.add('closing')); setTimeout(() => nodes.forEach((n) => n.remove()), 170); }
  if (!silent && drawerOpener && drawerOpener.focus) { try { drawerOpener.focus(); } catch { /* ignore */ } }
}

export function setBusy(node, on) { node.setAttribute('aria-busy', String(on)); }

/* =====================================================================
   v0.3 shared: order statuses, product stages, modal, menu, CSV/file helpers
   ===================================================================== */
// [value, label, colour kind]. Kinds map to .pill.<kind> and .c-<kind> so colours stay identical everywhere.
export const ORDER_STATUSES = [
  ['new', 'New', 'blue'], ['awaiting_reply', 'Awaiting reply', 'amber'], ['confirmed', 'Confirmed', 'teal'], ['shipped', 'Shipped', 'accent'],
  ['delivered', 'Delivered', 'green'], ['cancelled', 'Cancelled', 'red'], ['no_answer', 'No answer', ''], ['returned', 'Returned', 'pink'],
];
const OS = Object.fromEntries(ORDER_STATUSES.map(([k, l, c]) => [k, { label: l, kind: c }]));
export const orderStatusLabel = (s) => (OS[s] ? OS[s].label : statusLabel(s));
export const orderStatusKind = (s) => (OS[s] ? OS[s].kind : '');
export const orderStatusPill = (s) => pill(orderStatusLabel(s), orderStatusKind(s));
export const STAGES = [['idea', 'Idea', 'blue'], ['testing', 'Testing', 'amber'], ['scaling', 'Scaling', 'green'], ['paused', 'Paused', ''], ['killed', 'Killed', 'red']];
export const stageLabel = (s) => (STAGES.find((x) => x[0] === s) || [s, statusLabel(s)])[1];
export const stageKind = (s) => (STAGES.find((x) => x[0] === s) || [])[2] || '';
export const colorClass = (kind) => `c-${kind || 'gray'}`;
export const LANGUAGES = [['darija_latin', 'Darija (Latin)'], ['darija_arabic', 'Darija (Arabic script)'], ['french', 'French'], ['english', 'English'], ['swahili', 'Swahili'], ['arabic', 'Arabic']];
export const languageLabel = (l) => (LANGUAGES.find((x) => x[0] === l) || [l, l || '—'])[1];

export function debounce(fn, ms = 250) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; }
export function slug(s) { return String(s || 'file').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 60) || 'file'; }

/* ---------- phones / WhatsApp ---------- */
// Mirrors the backend rules (strip punctuation, +CC / 00CC / national 0). Returns digits or null.
export function normalizePhone(raw, countryCode = '212') {
  let s = String(raw || '').replace(/[\s\-().]/g, '');
  if (s.startsWith('+')) s = s.slice(1); else if (s.startsWith('00')) s = s.slice(2); else if (s.startsWith('0')) s = `${countryCode}${s.slice(1)}`;
  s = s.replace(/\D/g, '');
  return s.length >= 8 && s.length <= 15 ? s : null;
}
export const WA_PREFIX = 'https://wa.me/';
export const isWaUrl = (u) => typeof u === 'string' && u.startsWith(WA_PREFIX);
export const waDigits = (u) => (isWaUrl(u) ? (u.slice(WA_PREFIX.length).split('?')[0] || null) : null);
export const waLink = (digits, text) => `${WA_PREFIX}${digits}?text=${encodeURIComponent(text)}`;
// Open WhatsApp after an async call without tripping popup blockers: open a blank tab synchronously
// (inside the click), then point it at the wa.me URL — or close it if the URL is not a wa.me link.
export function waOpenStart() { const w = window.open('about:blank', '_blank'); if (w) { try { w.opener = null; } catch { /* ignore */ } } return w; }
export function waOpenFinish(w, url) {
  if (!isWaUrl(url)) { if (w) { try { w.close(); } catch { /* ignore */ } } return false; }
  if (w) { try { w.location.href = url; return true; } catch { /* fall through */ } }
  return !!window.open(url, '_blank', 'noopener');
}
export function waOpenAbort(w) { if (w) { try { w.close(); } catch { /* ignore */ } } }

/* ---------- files ---------- */
export function csvCell(v) {
  let s = v == null ? '' : String(v);
  if (/^[=@]/.test(s) || (/^[+-]/.test(s) && !/^[+-]?[\d\s().-]+$/.test(s))) s = `'${s}`; // neutralise spreadsheet formulas
  return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}
export function toCsv(headers, rows) { return `${[headers.map(csvCell).join(','), ...rows.map((r) => r.map(csvCell).join(','))].join('\r\n')}\r\n`; }
export function downloadFile(filename, text, mime = 'text/csv;charset=utf-8') {
  const blob = new Blob([mime.startsWith('text/csv') ? `﻿${text}` : text], { type: mime });
  const a = el('a', { href: URL.createObjectURL(blob), download: filename });
  document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

/* ---------- modal dialog (stackable, focus-trapped, Esc closes the top one) ---------- */
const modalStack = []; let modalKeys = false;
function installModalKeys() {
  if (modalKeys) return; modalKeys = true;
  document.addEventListener('keydown', (e) => {
    const top = modalStack[modalStack.length - 1]; if (!top) return;
    if (e.key === 'Escape') { e.stopPropagation(); e.preventDefault(); top.close(); }
    else if (e.key === 'Tab') {
      const f = [...top.node.querySelectorAll('a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])')].filter((n) => n.offsetParent !== null);
      if (!f.length) return;
      const first = f[0], last = f[f.length - 1];
      if (!top.node.contains(document.activeElement)) { e.preventDefault(); first.focus(); }
      else if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  }, true);
}
export function closeAllModals() { [...modalStack].reverse().forEach((m) => m.close(true)); }
export function openModal(title, bodyNode, { wide = false, onClose } = {}) {
  installModalKeys();
  const root = document.getElementById('modal-root') || document.body;
  const opener = document.activeElement;
  const titleId = `mt${Math.random().toString(36).slice(2, 8)}`;
  const h = el('h2', { id: titleId, text: title });
  const body = el('div', { class: 'modal-body' }, bodyNode);
  const node = el('div', { class: `modal ${wide ? 'wide' : ''}`.trim(), role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': titleId },
    el('div', { class: 'modal-head' }, h, el('button', { class: 'btn ghost icon-btn', type: 'button', 'aria-label': 'Close', onClick: () => close() }, '×')), body);
  const scrim = el('div', { class: 'modal-scrim' }, node);
  scrim.addEventListener('mousedown', (e) => { if (e.target === scrim) close(); });
  let closed = false;
  const entry = { node, close: (silent) => close(silent) };
  function close(silent) {
    if (closed) return; closed = true;
    const i = modalStack.indexOf(entry); if (i >= 0) modalStack.splice(i, 1);
    if (silent) scrim.remove(); else { scrim.classList.add('closing'); setTimeout(() => scrim.remove(), 150); }
    if (!silent && opener && opener.focus && document.contains(opener)) { try { opener.focus(); } catch { /* ignore */ } }
    if (onClose) onClose();
  }
  modalStack.push(entry); root.append(scrim);
  const first = node.querySelector('[autofocus]') || node.querySelector('input:not([type=file]),select,textarea') || node.querySelector('.modal-body button') || node.querySelector('button');
  if (first) first.focus();
  return { body, close, node, setTitle: (t) => { h.textContent = t; } };
}
export function confirmDialog(title, message, { confirmLabel = 'Confirm', danger = false } = {}) {
  return new Promise((resolve) => {
    let done = false; let m;
    const finish = (v) => { if (done) return; done = true; if (m) m.close(); resolve(v); };
    const ok = button(confirmLabel, { kind: danger ? 'danger' : 'primary', onClick: () => finish(true) });
    const cancel = button('Cancel', { onClick: () => finish(false) });
    m = openModal(title, el('div', { class: 'stack' }, txt('p', message), el('div', { class: 'row end' }, cancel, ok)), { onClose: () => { if (!done) { done = true; resolve(false); } } });
    (danger ? cancel : ok).focus();
  });
}

/* ---------- popup menu (keyboard accessible) ---------- */
let closeMenu = null;
export function popMenu(anchor, items) {
  if (closeMenu) closeMenu();
  const menu = el('div', { class: 'pop-menu', role: 'menu' });
  const btns = items.map((it) => el('button', { type: 'button', role: 'menuitem', class: `pop-item ${it.kind || ''}`.trim(), disabled: !!it.disabled, onClick: () => { close(); it.onClick && it.onClick(); } },
    it.dot != null ? el('span', { class: `dot ${colorClass(it.dot)}`, 'aria-hidden': 'true' }) : null, it.label));
  menu.append(...btns);
  document.body.append(menu);
  const r = anchor.getBoundingClientRect(); const mw = menu.offsetWidth, mh = menu.offsetHeight;
  menu.style.left = `${Math.max(8, Math.min(r.left, window.innerWidth - mw - 8))}px`;
  menu.style.top = `${r.bottom + 4 + mh > window.innerHeight && r.top - mh - 4 > 0 ? r.top - mh - 4 : r.bottom + 4}px`;
  anchor.setAttribute('aria-expanded', 'true');
  const enabled = () => btns.filter((b) => !b.disabled);
  const onKey = (e) => {
    const list = enabled(); const i = list.indexOf(document.activeElement);
    if (e.key === 'ArrowDown') { e.preventDefault(); list[(i + 1) % list.length].focus(); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); list[(i - 1 + list.length) % list.length].focus(); }
    else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(true); }
    else if (e.key === 'Tab') close();
  };
  const onDown = (e) => { if (!menu.contains(e.target) && e.target !== anchor) close(); };
  function close(refocus) {
    document.removeEventListener('keydown', onKey, true); document.removeEventListener('pointerdown', onDown, true);
    window.removeEventListener('scroll', close, true); window.removeEventListener('resize', close);
    menu.remove(); anchor.setAttribute('aria-expanded', 'false'); closeMenu = null;
    if (refocus === true && document.contains(anchor)) anchor.focus();
  }
  document.addEventListener('keydown', onKey, true); document.addEventListener('pointerdown', onDown, true);
  window.addEventListener('scroll', close, true); window.addEventListener('resize', close);
  closeMenu = close;
  const first = enabled()[0]; if (first) first.focus();
  return close;
}

/* ---------- misc small components ---------- */
export function relTime(s) { return s ? timeAgo(s) : 'never'; }
export function miniStat(label, value) { return el('div', { class: 'mini-stat' }, el('b', { class: 'num' }, value), el('span', null, label)); }
// KPI tile. opts: {delta: number ratio (+0.12 = +12%), deltaGood: 'up'|'down', spark: svg node, tone: 'good'|'bad'|''}
export function kpiTile(label, value, sub, onClick, opts = {}) {
  const { delta, deltaGood = 'up', spark, tone = '' } = opts;
  let d = null;
  if (delta != null && Number.isFinite(delta)) {
    const good = deltaGood === 'up' ? delta >= 0 : delta <= 0;
    d = el('span', { class: `delta ${delta === 0 ? '' : good ? 'good' : 'bad'}` }, `${delta > 0 ? '▲' : delta < 0 ? '▼' : '•'} ${Math.abs(delta * 100).toFixed(1)}%`);
  }
  return el(onClick ? 'button' : 'div', { class: `card kpi ${tone ? `tone-${tone}` : ''}`.trim(), type: onClick ? 'button' : undefined, onClick },
    el('div', { class: 'k-label' }, label), el('div', { class: 'k-main' }, el('div', { class: 'k-value' }, value), spark || null),
    el('div', { class: 'k-sub' }, d, sub || (d ? null : ' ')));
}
/* ---------- risk / duplicate helpers ---------- */
export const RISK = { low: ['Low risk', 'green'], medium: ['Medium risk', 'amber'], high: ['High risk', 'red'], blocked: ['Blocked', 'red'] };
export function riskPill(risk, { showLow = false } = {}) {
  if (!risk || !RISK[risk.level]) return null;
  if (risk.level === 'low' && !(showLow || (risk.delivered > 0))) return null;
  const [label, kind] = RISK[risk.level];
  const text = risk.level === 'low' ? 'Trusted' : label;
  const p = el('span', { class: `pill ${kind} risk-pill`, tabindex: 0, role: 'note' }, icon(risk.level === 'low' ? 'check' : 'shield', 12), text);
  attachTip(p, () => [label + (risk.score != null ? ` · score ${risk.score}` : ''), ...(risk.reasons || [])].join('\n'));
  return p;
}
export function dupChip(orderRef) {
  if (!orderRef) return null;
  return el('span', { class: 'chip-warn', title: 'Same phone and product within 48 hours' }, icon('copy', 12), `Possible duplicate of #${orderRef}`);
}

/* ---------- tooltip (hover / focus / tap) ---------- */
let tipEl = null;
export function attachTip(node, getText) {
  const show = () => {
    const text = getText(); if (!text) return;
    if (!tipEl) { tipEl = el('div', { class: 'tooltip', role: 'tooltip' }); document.body.append(tipEl); }
    tipEl.replaceChildren(...String(text).split('\n').map((line, i) => el('div', { class: i === 0 ? 'tip-head' : '', dir: 'auto', text: line })));
    tipEl.classList.add('on');
    const r = node.getBoundingClientRect(); const w = tipEl.offsetWidth, h = tipEl.offsetHeight;
    tipEl.style.left = `${Math.max(8, Math.min(r.left + r.width / 2 - w / 2, window.innerWidth - w - 8))}px`;
    tipEl.style.top = `${r.top - h - 8 < 8 ? r.bottom + 8 : r.top - h - 8}px`;
  };
  const hide = () => { if (tipEl) tipEl.classList.remove('on'); };
  node.addEventListener('mouseenter', show); node.addEventListener('mouseleave', hide);
  node.addEventListener('focus', show); node.addEventListener('blur', hide);
  node.addEventListener('click', (e) => { e.stopPropagation(); if (tipEl && tipEl.classList.contains('on')) hide(); else show(); });
  node.addEventListener('keydown', (e) => { if (e.key === 'Escape') hide(); });
  return node;
}
/* ---------- tabs (accessible tablist; arrows move) ---------- */
export function tabsEl(items, value, onChange, { cls = 'tabs' } = {}) {
  const node = el('div', { class: cls, role: 'tablist' }); let cur = value;
  const btns = items.map(([v, label]) => el('button', { type: 'button', role: 'tab', id: `tab-${v}`, dataset: { v }, onClick: () => select(v, true) }, label));
  const paint = () => btns.forEach((b) => { const on = b.dataset.v === cur; b.setAttribute('aria-selected', String(on)); b.tabIndex = on ? 0 : -1; });
  function select(v, user) { cur = v; paint(); if (user && onChange) onChange(v); }
  node.addEventListener('keydown', (e) => {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
    const i = btns.indexOf(document.activeElement); if (i < 0) return; e.preventDefault();
    const n = btns[(i + (e.key === 'ArrowRight' ? 1 : -1) + btns.length) % btns.length]; n.focus(); select(n.dataset.v, true);
  });
  node.append(...btns); paint();
  return { node, select: (v) => select(v, false), get: () => cur };
}
// Friendly notice for features the connected backend does not have yet (HTTP 404) or other load errors.
export function loadErrorNotice(e, what, path) {
  return e && e.status === 404
    ? notice(`${what} are not available yet`, `This server does not provide ${path} yet — update the backend to use this page.`)
    : notice(`Could not load ${what.toLowerCase()}`, (e && e.message) || String(e), 'error');
}

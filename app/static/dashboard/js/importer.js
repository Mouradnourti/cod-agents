// Orders CSV import wizard: file -> column mapping -> preview -> import -> result.
import { api, errorText } from './api.js';
import { parseCsv } from './campaigns.js';
import { el, txt, button, withLoading, toast, pill, selectEl, openModal, notice, downloadFile, toCsv, fmtNum, fmtMoney, ORDER_STATUSES, spinner, LOCALE } from './ui.js';

// target field -> [label, required, candidate header names (normalised: lowercase, no accents, words separated by spaces)]
export const FIELDS = [
  ['external_id', 'Order number', true, ['order id', 'order number', 'order no', 'order', 'commande', 'numero', 'num commande', 'n commande', 'numero commande', 'reference', 'ref', 'id']],
  ['customer_name', 'Customer name', true, ['customer name', 'customer', 'client', 'nom client', 'nom', 'name', 'full name', 'nom complet', 'client name']],
  ['phone', 'Phone', true, ['phone', 'telephone', 'tel', 'mobile', 'gsm', 'whatsapp', 'phone number', 'numero de telephone', 'tel client']],
  ['product_name', 'Product', true, ['product name', 'product', 'produit', 'nom produit', 'item', 'article', 'lineitem name', 'designation']],
  ['quantity', 'Quantity', false, ['quantity', 'qty', 'quantite', 'qte', 'nombre']],
  ['total_price', 'Total price', true, ['total price', 'total', 'price', 'prix', 'prix total', 'montant', 'amount', 'montant total', 'prix cod']],
  ['currency', 'Currency', false, ['currency', 'devise', 'monnaie']],
  ['city', 'City', true, ['city', 'ville', 'town', 'ville livraison']],
  ['address', 'Address', false, ['address', 'adresse', 'adresse livraison', 'shipping address']],
  ['status', 'Status', false, ['status', 'statut', 'etat', 'order status']],
  ['ordered_at', 'Order date', false, ['order date', 'date commande', 'date', 'created at', 'date de commande', 'ordered at']],
];
const REQUIRED = FIELDS.filter((f) => f[2]).map((f) => f[0]);
const STATUS_SET = new Set(ORDER_STATUSES.map(([v]) => v));
const CHUNK = 500;

const norm = (s) => String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();

// Guess which file header feeds each target field. Exact matches first, then "contains" for longer candidates.
export function guessMapping(headers, fields = FIELDS) {
  const nh = headers.map(norm); const used = new Set(); const map = {};
  const take = (field, test) => {
    if (map[field] != null) return;
    const cands = fields.find((f) => f[0] === field)[3].concat(norm(field));
    for (const c of cands) { const i = nh.findIndex((h, idx) => !used.has(idx) && h && test(h, c)); if (i >= 0) { map[field] = i; used.add(i); return; } }
  };
  fields.forEach(([k]) => take(k, (h, c) => h === c));
  fields.forEach(([k]) => take(k, (h, c) => c.length > 4 && h.includes(c)));
  return map;
}

function parseNumber(v) {
  let s = String(v ?? '').trim(); if (!s) return null;
  s = s.replace(/[^\d.,-]/g, '');
  if (s.includes(',') && s.includes('.')) s = s.lastIndexOf(',') > s.lastIndexOf('.') ? s.replace(/\./g, '').replace(',', '.') : s.replace(/,/g, '');
  else if (s.includes(',')) s = /,\d{1,2}$/.test(s) ? s.replace(',', '.') : s.replace(/,/g, '');
  const n = Number(s); return Number.isFinite(n) ? n : null;
}
function parseDateIso(v) { const s = String(v || '').trim(); if (!s) return null; const d = new Date(s); return Number.isNaN(d.getTime()) ? null : d.toISOString(); }
const STATUS_SYNONYMS = { nouveau: 'new', nouvelle: 'new', pending: 'new', en_attente: 'awaiting_reply', attente: 'awaiting_reply', confirme: 'confirmed', confirmee: 'confirmed', valide: 'confirmed',
  expedie: 'shipped', expediee: 'shipped', en_cours: 'shipped', livre: 'delivered', livree: 'delivered', annule: 'cancelled', annulee: 'cancelled', canceled: 'cancelled',
  pas_de_reponse: 'no_answer', injoignable: 'no_answer', retourne: 'returned', retournee: 'returned', retour: 'returned' };
function normStatus(v) { const s = norm(v).replace(/ /g, '_'); return STATUS_SET.has(s) ? s : (STATUS_SYNONYMS[s] || null); }

// Convert raw table rows to OrderImportRow objects using the mapping. Returns {rows, lines, skipped, statusIgnored}.
export function buildRows(table, mapping, defaultCurrency) {
  const rows = [], lines = [], skipped = []; let statusIgnored = 0;
  table.slice(1).forEach((cells, i) => {
    const line = i + 2; const get = (k) => (mapping[k] == null ? '' : String(cells[mapping[k]] ?? '').trim());
    const o = { external_id: get('external_id'), customer_name: get('customer_name'), phone: get('phone'), product_name: get('product_name'), city: get('city') };
    const price = parseNumber(get('total_price')); const qty = get('quantity') ? parseInt(get('quantity'), 10) : 1;
    const miss = REQUIRED.filter((k) => k !== 'total_price' && !o[k]); if (price == null || price < 0) miss.push('total_price');
    if (miss.length) { skipped.push({ row: line, external_id: o.external_id || null, message: `Missing or invalid: ${miss.join(', ')}` }); return; }
    o.total_price = price; o.quantity = Number.isInteger(qty) && qty > 0 ? qty : 1;
    const cur = get('currency').toUpperCase(); if (/^[A-Z]{3}$/.test(cur)) o.currency = cur; else if (defaultCurrency) o.currency = defaultCurrency;
    if (get('address')) o.address = get('address');
    if (get('status')) { const st = normStatus(get('status')); if (st) o.status = st; else statusIgnored++; }
    const at = parseDateIso(get('ordered_at')); if (at) o.ordered_at = at;
    rows.push(o); lines.push(line);
  });
  return { rows, lines, skipped, statusIgnored };
}

export function downloadOrdersTemplate() {
  const h = FIELDS.map((f) => f[0]);
  downloadFile('orders-template.csv', toCsv(h, [
    ['1001', 'Sara El Idrissi', '0612345678', 'LED galaxy projector', 1, 199, 'MAD', 'Casablanca', '12 rue des Orangers', 'new', '2026-11-28'],
    ['1002', 'Youssef Amrani', '+212600112233', 'LED galaxy projector', 2, 349, 'MAD', 'Rabat', '', '', '2026-11-28'],
  ]));
}

// Delimiter sniffing for French/EU exports (semicolon or tab) — first physical line, outside quotes.
function sniffDelimiter(text) {
  const first = text.replace(/^﻿/, '').split(/\r?\n/, 1)[0] || ''; let q = false; const c = { ',': 0, ';': 0, '\t': 0 };
  for (const ch of first) { if (ch === '"') q = !q; else if (!q && ch in c) c[ch]++; }
  return Object.entries(c).sort((a, b) => b[1] - a[1])[0][1] ? Object.entries(c).sort((a, b) => b[1] - a[1])[0][0] : ',';
}

export function openImportWizard({ defaultCurrency, onDone } = {}) {
  let step = 1, fileName = '', table = [], headers = [], mapping = {}, delim = ',', updateExisting = true, built = null, result = null;
  const root = el('div', { class: 'stack' });
  const m = openModal('Import orders from CSV', root, { wide: true, onClose: () => { if (result && onDone) onDone(); } });

  const stepper = () => el('div', { class: 'steps', 'aria-label': 'Import steps' }, ...['Choose file', 'Map columns', 'Preview & import', 'Result'].map((l, i) =>
    el('span', { class: step === i + 1 ? 'on' : step > i + 1 ? 'done' : '', 'aria-current': step === i + 1 ? 'step' : undefined }, el('b', null, step > i + 1 ? '✓' : String(i + 1)), l)));
  const draw = (...nodes) => root.replaceChildren(stepper(), ...nodes.filter(Boolean));

  /* step 1 — file */
  function stepFile(err) {
    const input = el('input', { type: 'file', accept: '.csv,.tsv,.txt,text/csv', class: 'sr-only', tabindex: -1, 'aria-label': 'Choose a CSV file' });
    const zone = el('div', { class: 'dropzone', role: 'button', tabindex: 0, 'aria-label': 'Choose or drop a CSV file' }, el('div', { class: 'e-ico', 'aria-hidden': 'true', style: 'width:48px;height:48px;border-radius:50%;background:var(--accent-soft);color:var(--accent);display:grid;place-items:center;font-size:22px' }, '⇪'),
      el('strong', null, 'Drop your orders CSV here, or click to choose'), el('span', { class: 'small' }, 'Any column names work — you map them in the next step. Comma, semicolon or tab separated, up to 5 MB.'), input);
    const pick = () => input.click();
    zone.addEventListener('click', (e) => { if (e.target !== input) pick(); });
    zone.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(); } });
    ['dragenter', 'dragover'].forEach((ev) => zone.addEventListener(ev, (e) => { e.preventDefault(); zone.classList.add('over'); }));
    ['dragleave', 'drop'].forEach((ev) => zone.addEventListener(ev, (e) => { e.preventDefault(); zone.classList.remove('over'); }));
    zone.addEventListener('drop', (e) => { const f = e.dataTransfer && e.dataTransfer.files[0]; if (f) readFile(f); });
    input.addEventListener('change', () => { if (input.files[0]) readFile(input.files[0]); });
    draw(err ? notice('Could not use that file', err, 'error') : null, zone,
      el('div', { class: 'row between' }, el('span', { class: 'small muted' }, 'No file handy? Start from the template — it uses our own column names.'), button('Download CSV template', { kind: 'ghost', onClick: downloadOrdersTemplate })));
  }
  async function readFile(f) {
    if (f.size > 5 * 1024 * 1024) { stepFile('Please keep CSV files under 5 MB.'); return; }
    const text = await f.text(); delim = sniffDelimiter(text);
    const t = parseCsv(text, delim);
    if (t.length < 2) { stepFile(t.length ? 'The file has a header row but no orders.' : 'The file is empty.'); return; }
    fileName = f.name; table = t; headers = t[0].map((h, i) => (h.trim() ? h.trim() : `Column ${i + 1}`)); mapping = guessMapping(headers); step = 2; stepMap();
  }

  /* step 2 — mapping */
  function stepMap() {
    const selects = {};
    const grid = el('div', { class: 'map-grid' });
    FIELDS.forEach(([k, label, req]) => {
      const s = selectEl([['', '— not mapped —'], ...headers.map((h, i) => [String(i), h])], mapping[k] != null ? String(mapping[k]) : '');
      s.addEventListener('change', () => { if (s.value === '') delete mapping[k]; else mapping[k] = Number(s.value); paintPreview(); });
      selects[k] = s;
      const id = `map-${k}`; s.id = id;
      grid.append(el('div', { class: 'field' }, el('label', { for: id }, label, req ? el('span', { class: 'req', 'aria-label': ' required' }, ' *') : null), s));
    });
    const status = el('div', { 'aria-live': 'polite' });
    const previewBox = el('div', { class: 'preview-wrap' });
    const next = button('Review import →', { kind: 'primary' });
    const upd = el('input', { type: 'checkbox', checked: updateExisting }); upd.addEventListener('change', () => { updateExisting = upd.checked; });
    function paintPreview() {
      const missing = REQUIRED.filter((k) => mapping[k] == null);
      built = buildRows(table, mapping, defaultCurrency);
      status.replaceChildren(missing.length
        ? notice('Map the required columns', `Still needed: ${missing.map((k) => FIELDS.find((f) => f[0] === k)[1]).join(', ')}.`)
        : el('div', { class: 'row' }, pill(`${built.rows.length} of ${table.length - 1} rows ready`, built.rows.length ? 'green' : 'red'), built.skipped.length ? pill(`${built.skipped.length} will be skipped (missing data)`, 'amber') : null,
          built.statusIgnored ? pill(`${built.statusIgnored} unrecognised status value(s) ignored`, 'amber') : null));
      next.disabled = missing.length > 0 || !built.rows.length;
      const cols = FIELDS.filter(([k]) => mapping[k] != null);
      const tb = el('tbody');
      built.rows.slice(0, 5).forEach((r) => tb.append(el('tr', null, cols.map(([k]) => el('td', { dir: 'auto', class: k === 'total_price' || k === 'quantity' ? 'num' : '' }, k === 'total_price' ? fmtMoney(r[k], r.currency || defaultCurrency || 'MAD') : k === 'ordered_at' && r[k] ? new Date(r[k]).toLocaleDateString(LOCALE) : String(r[k] ?? ''))))));
      previewBox.replaceChildren(cols.length ? el('table', null, el('thead', null, el('tr', null, cols.map(([, l]) => el('th', null, l)))), tb) : el('div', { class: 'muted', style: 'padding:16px' }, 'Map at least one column to preview rows.'));
    }
    next.addEventListener('click', () => { step = 3; stepConfirm(); });
    draw(el('div', { class: 'row between' }, el('div', null, el('b', { dir: 'auto', text: fileName }), el('span', { class: 'muted small' }, ` · ${table.length - 1} rows · ${headers.length} columns`)),
      button('Choose another file', { kind: 'ghost', sm: true, onClick: () => { step = 1; stepFile(); } })),
      el('p', { class: 'muted small' }, 'We guessed the mapping from your column names. Check each field and adjust if needed. Fields marked * are required.'), grid, status,
      el('h3', null, 'Preview (first 5 mapped rows)'), previewBox,
      el('div', { class: 'row between' }, el('label', { class: 'switch' }, upd, 'Update orders that already exist (matched by order number)'), next));
    paintPreview();
  }

  /* step 3 — confirm */
  function stepConfirm() {
    const go = button(`Import ${fmtNum(built.rows.length)} order${built.rows.length === 1 ? '' : 's'}`, { kind: 'primary' });
    go.addEventListener('click', () => withLoading(go, run, 'Importing…'));
    draw(el('div', { class: 'stat-tiles' }, tile('Rows in file', table.length - 1), tile('Ready to import', built.rows.length), tile('Skipped (missing data)', built.skipped.length), tile('Existing orders', updateExisting ? 'updated' : 'left as is')),
      built.skipped.length ? notice('Some rows will be skipped', `${built.skipped.length} row(s) lack a required value. They are listed in the result.`) : null,
      el('div', { class: 'row end' }, button('← Back', { onClick: () => { step = 2; stepMap(); } }), go));
  }
  const tile = (l, v) => el('div', { class: 'card kpi tile-sm', style: 'padding:12px' }, el('div', { class: 'k-label' }, l), el('div', { class: 'k-value' }, typeof v === 'number' ? fmtNum(v) : String(v)));

  async function run() {
    const total = { created: 0, updated: 0, skipped: 0, errors: [] };
    try {
      for (let off = 0; off < built.rows.length; off += CHUNK) {
        const slice = built.rows.slice(off, off + CHUNK);
        const r = await api.importOrders({ rows: slice, update_existing: updateExisting });
        total.created += r.created || 0; total.updated += r.updated || 0; total.skipped += r.skipped || 0;
        (r.errors || []).forEach((e) => total.errors.push({ ...e, row: built.lines[off + (e.row || 1) - 1] || e.row }));
      }
    } catch (e) {
      toast(errorText(e), 'error');
      if (!total.created && !total.updated) return;
    }
    total.skipped += built.skipped.length; total.errors = [...built.skipped, ...total.errors];
    result = total; step = 4; stepResult();
  }

  /* step 4 — result */
  function stepResult() {
    const r = result;
    const list = el('tbody');
    r.errors.forEach((e) => list.append(el('tr', null, el('td', { class: 'num' }, String(e.row ?? '—')), el('td', { class: 'ext', dir: 'auto' }, e.external_id || '—'), txt('td', e.message))));
    draw(r.created || r.updated ? notice('Import finished', `${r.created} created, ${r.updated} updated.`, 'info') : notice('Nothing was imported', 'Check the errors below and try again.', 'error'),
      el('div', { class: 'stat-tiles' }, tile('Created', r.created), tile('Updated', r.updated), tile('Skipped', r.skipped), tile('Errors', r.errors.length)),
      r.errors.length ? el('div', null, el('h3', { style: 'margin-bottom:8px' }, 'Rows with problems'), el('div', { class: 'err-list' }, el('table', null, el('thead', null, el('tr', null, el('th', null, 'File line'), el('th', null, 'Order #'), el('th', null, 'Problem'))), list))) : null,
      el('div', { class: 'row end' }, button('Import another file', { onClick: () => { step = 1; stepFile(); } }), button('Done', { kind: 'primary', onClick: () => m.close() })));
  }

  stepFile();
  return m;
}

/* =====================================================================
   Generic mapped CSV import (used by Profit -> ad spend). Same flow as the orders wizard:
   choose file -> map columns -> preview + import -> result.
   cfg: {title, fields:[[key,label,required,[candidate headers]]], buildRows(table, mapping), submit(rows)->{created,updated,skipped,errors},
         templateName, templateHeaders, templateRows, onDone, chunk}
   ===================================================================== */
export function openMappedImport(cfg) {
  const fields = cfg.fields; const required = fields.filter((f) => f[2]).map((f) => f[0]);
  let step = 1, fileName = '', table = [], headers = [], mapping = {}, built = null, result = null;
  const root = el('div', { class: 'stack' });
  const m = openModal(cfg.title, root, { wide: true, onClose: () => { if (result && cfg.onDone) cfg.onDone(); } });
  const stepper = () => el('div', { class: 'steps', 'aria-label': 'Import steps' }, ...['Choose file', 'Map columns & import', 'Result'].map((l, i) =>
    el('span', { class: step === i + 1 ? 'on' : step > i + 1 ? 'done' : '', 'aria-current': step === i + 1 ? 'step' : undefined }, el('b', null, step > i + 1 ? '✓' : String(i + 1)), l)));
  const draw = (...nodes) => root.replaceChildren(stepper(), ...nodes.filter(Boolean));
  const tile = (l, v) => el('div', { class: 'card kpi tile-sm', style: 'padding:12px' }, el('div', { class: 'k-label' }, l), el('div', { class: 'k-value' }, typeof v === 'number' ? fmtNum(v) : String(v)));

  function stepFile(err) {
    const input = el('input', { type: 'file', accept: '.csv,.tsv,.txt,text/csv', class: 'sr-only', tabindex: -1, 'aria-label': 'Choose a CSV file' });
    const zone = el('div', { class: 'dropzone', role: 'button', tabindex: 0, 'aria-label': 'Choose or drop a CSV file' }, el('div', { class: 'e-ico', 'aria-hidden': 'true' }, '⇪'),
      el('strong', null, 'Drop your CSV here, or click to choose'), el('span', { class: 'small' }, 'Any column names work — you map them next. Comma, semicolon or tab separated.'), input);
    zone.addEventListener('click', (e) => { if (e.target !== input) input.click(); });
    zone.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); input.click(); } });
    ['dragenter', 'dragover'].forEach((ev) => zone.addEventListener(ev, (e) => { e.preventDefault(); zone.classList.add('over'); }));
    ['dragleave', 'drop'].forEach((ev) => zone.addEventListener(ev, (e) => { e.preventDefault(); zone.classList.remove('over'); }));
    zone.addEventListener('drop', (e) => { const f = e.dataTransfer && e.dataTransfer.files[0]; if (f) readFile(f); });
    input.addEventListener('change', () => { if (input.files[0]) readFile(input.files[0]); });
    draw(err ? notice('Could not use that file', err, 'error') : null, zone,
      el('div', { class: 'row between' }, el('span', { class: 'small muted' }, 'No file handy? Start from the template.'), button('Download CSV template', { kind: 'ghost', onClick: () => downloadFile(cfg.templateName || 'template.csv', toCsv(cfg.templateHeaders, cfg.templateRows || [])) })));
  }
  async function readFile(f) {
    if (f.size > 5 * 1024 * 1024) { stepFile('Please keep CSV files under 5 MB.'); return; }
    const text = await f.text(); const t = parseCsv(text, sniffDelimiter(text));
    if (t.length < 2) { stepFile(t.length ? 'The file has a header row but no data.' : 'The file is empty.'); return; }
    fileName = f.name; table = t; headers = t[0].map((h, i) => (h.trim() ? h.trim() : `Column ${i + 1}`)); mapping = guessMapping(headers, fields); step = 2; stepMap();
  }
  function stepMap() {
    const grid = el('div', { class: 'map-grid' });
    fields.forEach(([k, label, req]) => {
      const s = selectEl([['', '— not mapped —'], ...headers.map((h, i) => [String(i), h])], mapping[k] != null ? String(mapping[k]) : ''); s.id = `gmap-${k}`;
      s.addEventListener('change', () => { if (s.value === '') delete mapping[k]; else mapping[k] = Number(s.value); paintPreview(); });
      grid.append(el('div', { class: 'field' }, el('label', { for: s.id }, label, req ? el('span', { class: 'req', 'aria-label': ' required' }, ' *') : null), s));
    });
    const status = el('div', { 'aria-live': 'polite' }); const previewBox = el('div', { class: 'preview-wrap' }); const go = button('Import', { kind: 'primary' });
    function paintPreview() {
      const missing = required.filter((k) => mapping[k] == null); built = cfg.buildRows(table, mapping);
      status.replaceChildren(missing.length ? notice('Map the required columns', `Still needed: ${missing.map((k) => fields.find((f) => f[0] === k)[1]).join(', ')}.`)
        : el('div', { class: 'row' }, pill(`${built.rows.length} of ${table.length - 1} rows ready`, built.rows.length ? 'green' : 'red'), built.skipped.length ? pill(`${built.skipped.length} will be skipped`, 'amber') : null));
      go.disabled = missing.length > 0 || !built.rows.length; go.replaceChildren(`Import ${fmtNum(built.rows.length)} row${built.rows.length === 1 ? '' : 's'}`);
      const cols = fields.filter(([k]) => mapping[k] != null); const tb = el('tbody');
      built.rows.slice(0, 5).forEach((r) => tb.append(el('tr', null, cols.map(([k]) => el('td', { dir: 'auto', class: k === 'amount' ? 'num r' : '' }, String(r[k] ?? ''))))));
      previewBox.replaceChildren(cols.length ? el('table', null, el('thead', null, el('tr', null, cols.map(([, l]) => el('th', null, l)))), tb) : el('div', { class: 'muted', style: 'padding:16px' }, 'Map at least one column to preview rows.'));
    }
    go.addEventListener('click', () => withLoading(go, run, 'Importing…'));
    draw(el('div', { class: 'row between' }, el('div', null, el('b', { dir: 'auto', text: fileName }), el('span', { class: 'muted small' }, ` · ${table.length - 1} rows`)), button('Choose another file', { kind: 'ghost', sm: true, onClick: () => { step = 1; stepFile(); } })),
      el('p', { class: 'muted small' }, 'We guessed the mapping from your column names. Fields marked * are required.'), grid, status, el('h3', null, 'Preview (first 5 mapped rows)'), previewBox, el('div', { class: 'row end' }, go));
    paintPreview();
  }
  async function run() {
    const total = { created: 0, updated: 0, skipped: 0, errors: [] }; const size = cfg.chunk || 500;
    try {
      for (let off = 0; off < built.rows.length; off += size) {
        const r = (await cfg.submit(built.rows.slice(off, off + size))) || {};
        total.created += r.created || 0; total.updated += r.updated || 0; total.skipped += r.skipped || 0;
        (r.errors || []).forEach((e) => total.errors.push({ ...e, row: built.lines[off + (e.row || 1) - 1] || e.row }));
      }
    } catch (e) { toast(errorText(e), 'error'); if (!total.created && !total.updated) return; }
    total.skipped += built.skipped.length; total.errors = [...built.skipped, ...total.errors]; result = total; step = 3; stepResult();
  }
  function stepResult() {
    const r = result; const list = el('tbody');
    r.errors.forEach((e) => list.append(el('tr', null, el('td', { class: 'num' }, String(e.row ?? '—')), txt('td', e.message || e.error || 'Invalid row'))));
    draw(r.created || r.updated ? notice('Import finished', `${r.created} created, ${r.updated} updated.`, 'info') : notice('Nothing was imported', 'Check the errors below and try again.', 'error'),
      el('div', { class: 'stat-tiles' }, tile('Created', r.created), tile('Updated', r.updated), tile('Skipped', r.skipped), tile('Errors', r.errors.length)),
      r.errors.length ? el('div', { class: 'err-list' }, el('table', null, el('thead', null, el('tr', null, el('th', null, 'File line'), el('th', null, 'Problem'))), list)) : null,
      el('div', { class: 'row end' }, button('Import another file', { onClick: () => { step = 1; stepFile(); } }), button('Done', { kind: 'primary', onClick: () => m.close() })));
  }
  stepFile();
  return m;
}
export { parseNumber };

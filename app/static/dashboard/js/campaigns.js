import { api, pollRun, errorText } from './api.js';
import { el, txt, field, button, withLoading, toast, skeleton, emptyState, notice, selectEl, clear, pill } from './ui.js';
import { renderCampaign } from './results.js';

export const HEADERS = ['date', 'platform', 'campaign_id', 'ad_id', 'ad_name', 'hook', 'angle', 'spend', 'impressions', 'clicks', 'orders', 'confirmed_orders', 'delivered_orders', 'revenue_delivered', 'currency'];
const INTS = ['impressions', 'clicks', 'orders', 'confirmed_orders', 'delivered_orders'];
const FLOATS = ['spend', 'revenue_delivered'];

// Small RFC-4180-ish parser: quoted fields, "" escapes, CRLF/LF, newlines inside quotes.
export function parseCsv(text, delim = ',') {
  const rows = []; let row = [], cur = '', q = false;
  const s = text.replace(/^﻿/, '');
  for (let i = 0; i < s.length; i++) {
    const c = s[i];
    if (q) { if (c === '"') { if (s[i + 1] === '"') { cur += '"'; i++; } else q = false; } else cur += c; }
    else if (c === '"') q = true;
    else if (c === delim) { row.push(cur); cur = ''; }
    else if (c === '\n' || c === '\r') { if (c === '\r' && s[i + 1] === '\n') i++; row.push(cur); cur = ''; if (row.some((x) => x.trim() !== '')) rows.push(row); row = []; }
    else cur += c;
  }
  row.push(cur); if (row.some((x) => x.trim() !== '')) rows.push(row);
  return rows;
}

export function csvToRows(text) {
  const table = parseCsv(text);
  if (!table.length) return { rows: [], errors: ['The file is empty.'], total: 0 };
  const head = table[0].map((h) => h.trim().toLowerCase().replace(/\s+/g, '_'));
  const missing = HEADERS.filter((h) => h !== 'currency' && !head.includes(h));
  if (missing.length) return { rows: [], errors: [`Missing column(s): ${missing.join(', ')}`], total: table.length - 1 };
  const rows = [], errors = [];
  table.slice(1).forEach((cells, i) => {
    const line = i + 2, o = {}; const errs = [];
    head.forEach((h, j) => { if (HEADERS.includes(h)) o[h] = (cells[j] ?? '').trim(); });
    if (!/^\d{4}-\d{2}-\d{2}$/.test(o.date || '')) errs.push('date must be YYYY-MM-DD');
    o.platform = (o.platform || '').toLowerCase(); if (!['meta', 'tiktok'].includes(o.platform)) errs.push('platform must be meta or tiktok');
    ['campaign_id', 'ad_id', 'ad_name', 'hook', 'angle'].forEach((k) => { if (!o[k]) errs.push(`${k} is required`); });
    INTS.forEach((k) => { const v = Number(o[k]); if (o[k] === '' || !Number.isInteger(v) || v < 0) errs.push(`${k} must be a whole number ≥ 0`); else o[k] = v; });
    FLOATS.forEach((k) => { const v = Number(o[k]); if (o[k] === '' || Number.isNaN(v) || v < 0) errs.push(`${k} must be a number ≥ 0`); else o[k] = v; });
    o.currency = (o.currency || 'USD').toUpperCase();
    if (errs.length) errors.push(`Row ${line}: ${errs.join('; ')}`); else rows.push(o);
  });
  return { rows, errors, total: table.length - 1 };
}

function downloadTemplate() {
  const sample = ['2026-11-28', 'meta', 'meta-cmp-01', 'M-101', 'Galaxy demo (Meta)', '"Your room becomes a galaxy, in 5 minutes"', 'demonstration', '39.50', '8800', '262', '11', '9', '6', '138.00', 'USD'];
  const blob = new Blob([`${HEADERS.join(',')}\r\n${sample.join(',')}\r\n`], { type: 'text/csv' });
  const a = el('a', { href: URL.createObjectURL(blob), download: 'ad-performance-template.csv' });
  document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

export function mount(root) {
  let alive = true, uploaded = null;
  const platform = selectEl([['', 'All platforms'], ['meta', 'Meta'], ['tiktok', 'TikTok']], '');
  const target = el('input', { type: 'number', min: 0, step: '0.01', placeholder: 'e.g. 8.00' });
  const from = el('input', { type: 'date' }), to = el('input', { type: 'date' });
  const file = el('input', { type: 'file', accept: '.csv,text/csv', class: 'sr-only', id: 'csv-file', tabindex: -1 });
  const fileInfo = el('div');
  const sampleBtn = button('Analyze sample data', { kind: 'primary' });
  const uploadBtn = button('Upload CSV', { onClick: () => file.click() });
  const analyzeUpload = button('Analyze uploaded rows', { kind: 'primary' }); analyzeUpload.classList.add('hidden');
  const out = el('div');

  const base = () => ({ platform: platform.value || null, target_cost_per_delivered: target.value ? Number(target.value) : null, date_from: from.value || null, date_to: to.value || null });
  async function run(btn, body) {
    await withLoading(btn, async () => {
      clear(out).append(el('div', { class: 'card stack' }, el('div', { class: 'progress' }, el('div')), skeleton(6)));
      try {
        const { data, status } = await api.analyze({ ...base(), ...body });
        let result = data.result;
        if (status === 202 || !result) { const f = await pollRun(data.run_id); if (f.status === 'failed') throw new Error(f.error || 'Run failed'); result = f.result; }
        if (!alive) return; clear(out).append(renderCampaign(result)); toast('Analysis complete', 'success', 2500);
      } catch (err) { if (!alive) return; clear(out).append(notice('Analysis failed', errorText(err), 'error')); toast(errorText(err), 'error'); }
    }, 'Analyzing…');
  }
  sampleBtn.onclick = () => run(sampleBtn, { source: 'mock' });
  analyzeUpload.onclick = () => { if (uploaded?.rows.length) run(analyzeUpload, { source: 'inline', rows: uploaded.rows }); };

  file.addEventListener('change', async () => {
    const f = file.files[0]; if (!f) return;
    clear(fileInfo);
    if (f.size > 5 * 1024 * 1024) { fileInfo.append(notice('File too large', 'Please keep CSV files under 5 MB.', 'error')); return; }
    const res = csvToRows(await f.text()); uploaded = res;
    const box = el('div', { class: 'stack sm' }, el('div', { class: 'row' }, el('b', { dir: 'auto', text: f.name }), pill(`${res.rows.length} valid of ${res.total} rows`, res.rows.length ? 'green' : 'red'), res.errors.length && res.rows.length ? pill(`${res.errors.length} skipped`, 'amber') : null));
    if (res.errors.length) { const ul = el('ul', { class: 'ul small' }); res.errors.slice(0, 20).forEach((x) => ul.append(txt('li', x))); if (res.errors.length > 20) ul.append(el('li', null, `…and ${res.errors.length - 20} more`)); box.append(el('div', { class: 'notice error' }, ul)); }
    fileInfo.append(box);
    analyzeUpload.classList.toggle('hidden', !res.rows.length);
    file.value = '';
  });

  root.append(el('div', { class: 'stack' },
    el('div', { class: 'card stack' },
      el('div', { class: 'row' }, sampleBtn, uploadBtn, file, button('Download CSV template', { kind: 'ghost', onClick: downloadTemplate })),
      el('div', { class: 'form-grid', style: 'grid-template-columns:repeat(auto-fit,minmax(160px,1fr))' }, field('Platform', platform), field('Target cost per delivered', target), field('From', from), field('To', to)),
      fileInfo, el('div', null, analyzeUpload)),
    out));
  out.append(emptyState('No analysis yet', 'Analyze the sample data or upload your own ad performance CSV.'));
  return () => { alive = false; };
}

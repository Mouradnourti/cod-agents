// Profit: P&L per product after ads, shipping and returns, daily chart, ad spend entry + CSV import.
import { api, errorText } from './api.js';
import { state } from './state.js';
import { el, txt, icon, field, selectEl, segmented, button, withLoading, toast, skeleton, emptyState, notice, pill, attachTip, confirmDialog, downloadFile, toCsv,
  fmtMoney, fmtMoney0, fmtNum, fmtPct, stageKind, stageLabel, kpiTile, loadErrorNotice, statusLabel } from './ui.js';
import { lineChart, waterfall, sparkline, cpoGauge } from './charts.js';
import { openMappedImport, parseNumber } from './importer.js';

const VERDICT = { scale: ['Scale', 'green'], watch: ['Watch', 'blue'], fix: ['Fix', 'amber'], kill: ['Kill', 'red'], not_enough_data: ['Not enough data', ''] };
const PLATFORMS = [['facebook', 'Facebook'], ['instagram', 'Instagram'], ['tiktok', 'TikTok'], ['snapchat', 'Snapchat'], ['google', 'Google'], ['other', 'Other']];
const PLATFORM_SYN = { fb: 'facebook', meta: 'facebook', 'facebook ads': 'facebook', ig: 'instagram', insta: 'instagram', tt: 'tiktok', 'tik tok': 'tiktok', 'tiktok ads': 'tiktok', snap: 'snapchat', 'google ads': 'google', adwords: 'google' };
const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };

function parseDay(v) {
  const s = String(v || '').trim(); if (!s) return null;
  const dm = s.match(/^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$/); // day first (Morocco / France)
  if (dm) return `${dm[3]}-${dm[2].padStart(2, '0')}-${dm[1].padStart(2, '0')}`;
  if (/^\d{4}-\d{2}-\d{2}/.test(s)) return s.slice(0, 10);
  const d = new Date(s); return Number.isNaN(d.getTime()) ? null : d.toISOString().slice(0, 10);
}
const SPEND_FIELDS = [
  ['date', 'Date', true, ['date', 'day', 'jour', 'date depense', 'reporting starts']],
  ['product', 'Product', true, ['product', 'product name', 'produit', 'campaign', 'campaign name', 'campagne', 'ad set name']],
  ['platform', 'Platform', true, ['platform', 'plateforme', 'channel', 'source', 'network', 'canal']],
  ['amount', 'Amount', true, ['amount', 'amount spent', 'spend', 'spent', 'cost', 'depense', 'montant', 'budget', 'cout']],
  ['note', 'Note', false, ['note', 'notes', 'comment', 'commentaire']],
];
function buildSpendRows(table, mapping) {
  const rows = [], lines = [], skipped = [];
  table.slice(1).forEach((cells, i) => {
    const line = i + 2; const get = (k) => (mapping[k] == null ? '' : String(cells[mapping[k]] ?? '').trim());
    const date = parseDay(get('date')); const product = get('product'); const amount = parseNumber(get('amount'));
    const rawPl = get('platform').toLowerCase(); const platform = PLATFORM_SYN[rawPl] || (PLATFORMS.some(([v]) => v === rawPl) ? rawPl : (rawPl ? 'other' : ''));
    const miss = []; if (!date) miss.push('date'); if (!product) miss.push('product'); if (!platform) miss.push('platform'); if (amount == null || amount < 0) miss.push('amount');
    if (miss.length) { skipped.push({ row: line, message: `Missing or invalid: ${miss.join(', ')}` }); return; }
    const r = { date, product, platform, amount }; if (get('note')) r.note = get('note');
    rows.push(r); lines.push(line);
  });
  return { rows, lines, skipped };
}

export function mount(root) {
  let alive = true, days = 30, productId = '', profit = null, products = [], spend = [], token = 0;
  const cur = () => (profit && profit.currency) || (state.config && state.config.default_currency) || 'MAD';
  const money = (v) => fmtMoney(v, cur()); const money0 = (v) => fmtMoney0(v, cur());
  const pname = (id) => { const p = products.find((x) => x.id === id); return p ? p.name : '—'; };

  const periodSeg = segmented([['7', '7 days'], ['14', '14 days'], ['30', '30 days'], ['90', '90 days']], '30', (v) => { days = Number(v); load(); });
  const prodSel = el('select', { 'aria-label': 'Filter by product' });
  prodSel.addEventListener('change', () => { productId = prodSel.value; load(); });
  const head = el('div', { class: 'page-head' }, el('div', null, el('h2', null, 'Profit'), el('div', { class: 'muted' }, 'What you really keep per delivered order, after ads, shipping and returns.')),
    el('div', { class: 'actions' }, prodSel, periodSeg.node));
  const notices = el('div'); const banner = el('div'); const kpis = el('div', { class: 'grid kpis six' });
  const chartCard = el('div', { class: 'card' }); const tableCard = el('div', { class: 'card flush' }); const spendCard = el('div', { class: 'card flush', id: 'adspend' });
  root.append(head, notices, banner, kpis, el('div', { class: 'gap-s' }), chartCard, el('div', { class: 'gap-s' }), tableCard, el('div', { class: 'gap-s' }), spendCard);

  const paintProductSelect = () => { prodSel.replaceChildren(el('option', { value: '' }, 'All products'), ...products.map((p) => el('option', { value: p.id }, p.name))); prodSel.value = productId; };

  /* ---------- KPIs + chart ---------- */
  function paintKpis() {
    const t = profit.totals || {}; const d = profit.daily || [];
    const sp = (key, color) => (d.length > 1 ? sparkline(d.map((x) => x[key]), { color }) : null);
    kpis.replaceChildren(
      kpiTile('Revenue', money0(t.revenue), `${fmtNum(t.delivered)} delivered`, null, { spark: sp('revenue', 'var(--chart-2)') }),
      kpiTile('Ad spend', money0(t.spend), `${fmtNum(t.orders)} orders`, null, { spark: sp('spend', 'var(--chart-3)') }),
      kpiTile('Profit', money0(t.profit), t.profit_per_delivered != null ? `${money(t.profit_per_delivered)} per delivered` : 'no deliveries yet', null, { tone: t.profit > 0 ? 'good' : t.profit < 0 ? 'bad' : '', spark: sp('profit', t.profit < 0 ? 'var(--red)' : 'var(--green)') }),
      kpiTile('ROAS', t.roas == null ? '—' : `${t.roas.toFixed(2)}×`, 'revenue per 1 spent'),
      kpiTile('Cost / delivered', t.cpd == null ? '—' : money(t.cpd), t.cpo != null ? `${money(t.cpo)} per order` : ''),
      kpiTile('Margin', t.margin_percent == null ? '—' : `${Number(t.margin_percent).toFixed(1)}%`, 'profit ÷ revenue', null, { tone: t.margin_percent > 0 ? 'good' : t.margin_percent < 0 ? 'bad' : '' }));
  }
  function paintChart() {
    const d = profit.daily || [];
    chartCard.replaceChildren(el('div', { class: 'card-head' }, el('h3', null, 'Daily revenue, spend and profit'), el('div', { class: 'legend' },
      [['Revenue', 'var(--chart-2)'], ['Spend', 'var(--chart-3)'], ['Profit', 'var(--chart-1)']].map(([l, c]) => el('span', null, el('i', { style: `width:10px;height:3px;border-radius:2px;background:${c};display:inline-block` }), l)))),
      d.length ? lineChart(d.map((x) => x.date.slice(5)), [{ name: 'Revenue', values: d.map((x) => x.revenue), color: 'var(--chart-2)' }, { name: 'Spend', values: d.map((x) => x.spend), color: 'var(--chart-3)' }, { name: 'Profit', values: d.map((x) => x.profit), color: 'var(--chart-1)' }], { format: money0, height: 260 })
        : emptyState('No data in this period', 'Add ad spend and import orders to see the daily trend.', null, 'chart'));
  }

  /* ---------- missing cost banner ---------- */
  function paintBanner() {
    const ids = profit.missing_cost_products || [];
    if (!ids.length) { banner.replaceChildren(); return; }
    const rows = ids.map((id) => {
      const input = el('input', { type: 'number', min: 0, step: '0.01', placeholder: 'Cost', 'aria-label': `Cost price for ${pname(id)}` });
      const b = button('Set cost', { sm: true, kind: 'primary' });
      b.addEventListener('click', () => {
        const n = parseNumber(input.value); if (n == null || n < 0) { toast('Enter a cost price ≥ 0.', 'error'); input.focus(); return; }
        withLoading(b, async () => { try { await api.updateProduct(id, { cost_price: n }); toast('Cost saved', 'success', 2000); await load(true); } catch (e) { toast(errorText(e), 'error'); } }, 'Saving…');
      });
      input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); b.click(); } });
      return el('div', { class: 'cost-fix' }, txt('b', pname(id)), input, b);
    });
    banner.replaceChildren(el('div', { class: 'banner', role: 'alert' }, icon('alert', 18), el('div', { class: 'b-body' },
      el('div', null, el('b', null, 'Profit is overstated: '), `${ids.length} product${ids.length === 1 ? ' has' : 's have'} no cost price, so their cost of goods counts as zero.`), rows)), el('div', { class: 'gap-s' }));
  }

  /* ---------- P&L table ---------- */
  const COLS = [['Product', ''], ['Spend', 'r'], ['Orders', 'r'], ['Conf. rate', 'r'], ['Delivered', 'r'], ['Deliv. rate', 'r'], ['Revenue', 'r'], ['COGS', 'r'], ['Shipping', 'r'], ['Returns', 'r'], ['Profit', 'r'], ['ROAS', 'r'], ['CPO', 'r'], ['CPO vs break-even', ''], ['Verdict', '']];
  function verdictPill(r) {
    const [label, kind] = VERDICT[r.verdict] || [statusLabel(r.verdict), ''];
    const b = el('button', { type: 'button', class: `pill ${kind}`, 'aria-label': `Verdict ${label}. ${r.verdict_reason || ''}` }, label);
    attachTip(b, () => `${label}\n${r.verdict_reason || ''}`); return b;
  }
  function cells(r, total) {
    const cnt = (n) => el('td', { class: 'r num' }, fmtNum(n));
    const neg = (n) => el('td', { class: 'r num faint' }, n ? `−${money0(n)}` : money0(0));
    return [
      el('td', { class: 'r num' }, money0(r.spend)), cnt(r.orders), el('td', { class: 'r num' }, fmtPct(r.confirmation_rate)), cnt(r.delivered), el('td', { class: 'r num' }, fmtPct(r.delivery_rate)),
      el('td', { class: 'r num' }, money0(r.revenue)), neg(r.cogs), neg(r.shipping_costs), neg(r.return_costs),
      el('td', { class: `r num ${r.profit > 0 ? 'pos' : r.profit < 0 ? 'neg' : ''}` }, el('b', null, money0(r.profit))),
      el('td', { class: 'r num' }, r.roas == null ? '—' : `${r.roas.toFixed(2)}×`), el('td', { class: 'r num' }, r.cpo == null ? '—' : money(r.cpo)),
      el('td', { style: 'min-width:150px' }, cpoGauge(r.cpo, r.breakeven_cpo, { format: (v) => fmtNum(v, 1) })),
      el('td', null, total ? el('span', { class: 'faint' }, '—') : verdictPill(r))];
  }
  function waterfallFor(r) {
    const steps = [{ label: 'Revenue', value: r.revenue, total: true }, { label: 'COGS', value: -r.cogs }, { label: 'Shipping', value: -r.shipping_costs }, { label: 'Returns', value: -r.return_costs },
      { label: 'COD fees', value: -(r.cod_fees || 0) }, { label: 'Ads', value: -r.spend }, { label: 'Profit', value: r.profit, total: true }];
    return el('div', { class: 'grid split-r' }, el('div', null, el('div', { class: 'small faint', style: 'margin-bottom:8px' }, 'From revenue to profit'), waterfall(steps, { format: money0, height: 250 })),
      el('div', { class: 'stack sm' }, el('h3', null, 'Unit economics'), el('dl', { class: 'kv' },
        el('dt', null, 'Profit / delivered'), el('dd', { class: 'num' }, r.profit_per_delivered == null ? '—' : money(r.profit_per_delivered)),
        el('dt', null, 'Break-even CPO'), el('dd', { class: 'num' }, r.breakeven_cpo == null ? '—' : money(r.breakeven_cpo)),
        el('dt', null, 'Actual CPO'), el('dd', { class: 'num' }, r.cpo == null ? '—' : money(r.cpo)),
        el('dt', null, 'Cost / delivered'), el('dd', { class: 'num' }, r.cpd == null ? '—' : money(r.cpd)),
        el('dt', null, 'Margin'), el('dd', { class: 'num' }, r.margin_percent == null ? '—' : `${Number(r.margin_percent).toFixed(1)}%`),
        el('dt', null, 'Returned'), el('dd', { class: 'num' }, `${fmtNum(r.returned)} of ${fmtNum(r.shipped)} shipped`)),
      r.verdict_reason ? el('div', { class: 'notice info', style: 'margin:0' }, el('div', null, el('strong', null, (VERDICT[r.verdict] || [r.verdict])[0]), r.verdict_reason)) : null));
  }
  function paintTable() {
    const rows = profit.products || []; const tbody = el('tbody');
    rows.forEach((r) => {
      let exp = null;
      const tr = el('tr', { class: 'prow', tabindex: 0, 'aria-expanded': 'false', 'aria-label': `${r.product_name}: profit ${money0(r.profit)}. Press Enter to expand.` });
      const toggle = () => {
        if (exp) { exp.remove(); exp = null; tr.classList.remove('open'); tr.setAttribute('aria-expanded', 'false'); return; }
        const inner = waterfallFor(r); const wrapW = tableCard.querySelector('.table-wrap'); inner.style.cssText = `position:sticky;left:20px;width:${Math.max(320, (wrapW ? wrapW.clientWidth : 800) - 40)}px`;
        exp = el('tr', { class: 'expand' }, el('td', { colspan: COLS.length }, inner)); tr.after(exp); tr.classList.add('open'); tr.setAttribute('aria-expanded', 'true');
      };
      tr.append(el('td', { class: 'stick' }, el('span', { class: 'exp-btn' }, icon('chevronRight', 14), txt('span', r.product_name), r.stage ? pill(stageLabel(r.stage), stageKind(r.stage)) : null)), ...cells(r, false));
      tr.addEventListener('click', (e) => { if (e.target.closest('button')) return; toggle(); });
      tr.addEventListener('keydown', (e) => { if (e.target === tr && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); toggle(); } });
      tbody.append(tr);
    });
    if (profit.totals && rows.length > 1) tbody.append(el('tr', { class: 'total' }, el('td', { class: 'stick' }, 'All products'), ...cells(profit.totals, true)));
    tableCard.replaceChildren(el('div', { class: 'card-head' }, el('h3', null, 'Product P&L'), el('span', { class: 'sub' }, 'Click a row for the waterfall')),
      rows.length ? el('div', { class: 'table-wrap' }, el('table', { class: 'ptable' }, el('thead', null, el('tr', null, COLS.map(([c, a], i) => el('th', { class: `${a} ${i === 0 ? 'stick' : ''}`.trim() }, c)))), tbody))
        : emptyState('No products with orders or spend yet', 'Import orders and add ad spend to see profit per product.', el('a', { class: 'btn primary', href: '#/orders' }, 'Go to Orders'), 'chart'));
  }

  /* ---------- ad spend ---------- */
  const f = { date: el('input', { type: 'date', value: today(), 'aria-label': 'Date' }), product: el('select', { 'aria-label': 'Product' }), platform: selectEl(PLATFORMS, 'facebook'),
    amount: el('input', { type: 'number', min: 0, step: '0.01', placeholder: '0.00', 'aria-label': 'Amount' }), note: el('input', { type: 'text', maxlength: 200, dir: 'auto', placeholder: 'Optional', 'aria-label': 'Note' }) };
  const addBtn = button('Add spend', { kind: 'primary', type: 'submit' });
  const addForm = el('form', { class: 'ad-form', novalidate: true }, field('Date', f.date), field('Product', f.product), field('Platform', f.platform), field(`Amount`, f.amount), field('Note', f.note), addBtn);
  addForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const amount = parseNumber(f.amount.value);
    if (!f.date.value) { toast('Pick a date.', 'error'); f.date.focus(); return; }
    if (!f.product.value) { toast('Choose a product.', 'error'); f.product.focus(); return; }
    if (amount == null || amount < 0) { toast('Enter an amount ≥ 0.', 'error'); f.amount.focus(); return; }
    await withLoading(addBtn, async () => {
      try { await api.putAdSpend({ date: f.date.value, product_id: f.product.value, platform: f.platform.value, amount, note: f.note.value.trim() || undefined }); toast('Ad spend saved', 'success', 2000); f.amount.value = ''; f.note.value = ''; await load(true); }
      catch (err) { toast(errorText(err), 'error'); }
    }, 'Saving…');
  });
  const spendBody = el('div');
  const importBtn = button([icon('upload', 14), 'Import CSV'], { sm: true, onClick: () => openMappedImport({
    title: 'Import ad spend from CSV', fields: SPEND_FIELDS, buildRows: buildSpendRows, submit: (rows) => api.importAdSpend({ rows }), onDone: () => load(true),
    templateName: 'ad-spend-template.csv', templateHeaders: ['date', 'product', 'platform', 'amount', 'note'],
    templateRows: [[today(), products[0] ? products[0].name : 'LED galaxy projector', 'facebook', 120, ''], [today(), products[0] ? products[0].name : 'LED galaxy projector', 'tiktok', 80, 'test creative']] }) });
  const tplBtn = button([icon('download', 14), 'Template'], { sm: true, onClick: () => downloadFile('ad-spend-template.csv', toCsv(['date', 'product', 'platform', 'amount', 'note'], [[today(), products[0] ? products[0].name : 'LED galaxy projector', 'facebook', 120, '']])) });
  function paintSpend() {
    f.product.replaceChildren(el('option', { value: '' }, 'Choose…'), ...products.map((p) => el('option', { value: p.id }, p.name)));
    if (productId) f.product.value = productId;
    const list = [...spend].sort((a, b) => String(b.date).localeCompare(String(a.date)) || String(a.platform).localeCompare(String(b.platform))).slice(0, 20);
    const tb = el('tbody');
    list.forEach((s) => {
      const amt = el('input', { type: 'number', min: 0, step: '0.01', value: s.amount, 'aria-label': `Amount for ${pname(s.product_id)} on ${s.date}` });
      amt.addEventListener('change', async () => {
        const n = parseNumber(amt.value); if (n == null || n < 0) { toast('Amount must be ≥ 0.', 'error'); amt.value = s.amount; return; }
        amt.disabled = true;
        try { await api.putAdSpend({ date: s.date, product_id: s.product_id, platform: s.platform, amount: n, note: s.note || undefined }); s.amount = n; toast('Updated', 'success', 1500); await load(true); }
        catch (e) { toast(errorText(e), 'error'); amt.value = s.amount; amt.disabled = false; }
      });
      const del = el('button', { class: 'btn ghost icon-btn sm', type: 'button', 'aria-label': `Delete spend entry for ${pname(s.product_id)} on ${s.date}`, onClick: async () => {
        if (!(await confirmDialog('Delete this spend entry?', `${s.date} · ${pname(s.product_id)} · ${s.platform} · ${money(s.amount)}`, { confirmLabel: 'Delete', danger: true }))) return;
        try { await api.deleteAdSpend(s.id); toast('Deleted', 'success', 1500); await load(true); } catch (e) { toast(errorText(e), 'error'); }
      } }, icon('trash', 15));
      tb.append(el('tr', null, el('td', { class: 'num' }, s.date), txt('td', pname(s.product_id)), el('td', null, pill((PLATFORMS.find((p) => p[0] === s.platform) || [0, s.platform])[1])), el('td', { class: 'r' }, amt), txt('td', s.note || '', 'muted'), el('td', null, del)));
    });
    spendBody.replaceChildren(list.length ? el('div', { class: 'table-wrap ad-table' }, el('table', null, el('thead', null, el('tr', null, ['Date', 'Product', 'Platform', 'Amount', 'Note', ''].map((h, i) => el('th', { class: i === 3 ? 'r' : '' }, h)))), tb))
      : emptyState('No ad spend in this period', 'Add what you spent on ads each day — profit needs it.', null, 'chart'));
  }
  spendCard.append(el('div', { class: 'card-head' }, el('div', null, el('h3', null, 'Ad spend'), el('div', { class: 'sub' }, 'Writing the same day, product and platform again overwrites it')), el('div', { class: 'row' }, tplBtn, importBtn)),
    el('div', { class: 'card-body', style: 'padding-top:0;border-bottom:1px solid var(--border)' }, addForm), spendBody);
  const focusAdd = () => { spendCard.scrollIntoView({ behavior: 'smooth', block: 'start' }); setTimeout(() => (f.product.value ? f.amount : f.product).focus({ preventScroll: true }), 250); };
  window.addEventListener('cod:adspend', focusAdd);

  /* ---------- load ---------- */
  async function load(quiet) {
    const my = ++token;
    if (!quiet) { kpis.replaceChildren(...[1, 2, 3, 4, 5, 6].map(() => el('div', { class: 'card' }, skeleton(2)))); chartCard.replaceChildren(skeleton(6)); tableCard.replaceChildren(el('div', { class: 'card-body' }, skeleton(5))); }
    const [pr, pl, sp] = await Promise.allSettled([api.profit({ days, product_id: productId }), api.products(), api.adSpend({ days, product_id: productId })]);
    if (!alive || my !== token) return;
    if (pl.status === 'fulfilled') { products = Array.isArray(pl.value) ? pl.value : (pl.value.items || []); paintProductSelect(); }
    spend = sp.status === 'fulfilled' ? (Array.isArray(sp.value) ? sp.value : (sp.value.items || [])) : [];
    notices.replaceChildren();
    if (pr.status === 'rejected') {
      profit = null; kpis.replaceChildren(); banner.replaceChildren(); chartCard.replaceChildren(); tableCard.replaceChildren();
      notices.replaceChildren(loadErrorNotice(pr.reason, 'Profit figures', '/analytics/profit'), pr.reason && pr.reason.status === 404 ? null : button('Retry', { onClick: () => load() }));
      paintSpend(); return;
    }
    profit = pr.value; paintBanner(); paintKpis(); paintChart(); paintTable(); paintSpend();
    if (sp.status === 'rejected' && sp.reason && sp.reason.status !== 404) toast(`Ad spend list: ${errorText(sp.reason)}`, 'error');
  }
  load().then(() => { if (state.focusAdSpend) { state.focusAdSpend = false; focusAdd(); } });
  return () => { alive = false; window.removeEventListener('cod:adspend', focusAdd); };
}

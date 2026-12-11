// Result renderers shared by the agent pages and the run drawer.
import { el, txt, pill, link, safeUrl, fmtMoney, fmtNum, fmtPct, copyBtn, button, emptyState, statusPill, downloadFile, toCsv, slug } from './ui.js';
import { scoreRing, hBars } from './charts.js';

export function detectKind(r) {
  if (!r || typeof r !== 'object') return null;
  if ('product_score' in r) return 'product';
  if ('hooks' in r && 'script' in r) return 'ad';
  if ('draft_reply' in r) return 'order';
  if ('ad_metrics' in r) return 'campaign';
  return null;
}

export function renderResult(r, opts = {}) {
  switch (detectKind(r)) {
    case 'product': return renderProduct(r, opts);
    case 'ad': return renderAdCopy(r, opts);
    case 'order': return renderOrder(r, opts);
    case 'campaign': return renderCampaign(r, opts);
    default: return null;
  }
}

/* ---------- Product research ---------- */
export const VERDICT = {
  go: { label: 'GO', kind: 'green', color: 'var(--green)', note: 'Strong signals — launch it.' },
  test_small: { label: 'TEST SMALL', kind: 'amber', color: 'var(--amber)', note: 'Promising — validate with a small budget.' },
  no_go: { label: 'NO GO', kind: 'red', color: 'var(--red)', note: 'Weak signals — skip for now.' },
};
export function verdictOf(r) {
  const s = Number(r.product_score);
  if (VERDICT[r.recommendation]) return VERDICT[r.recommendation];
  return s >= 70 ? VERDICT.go : s >= 50 ? VERDICT.test_small : VERDICT.no_go;
}
const STRENGTH = { high: 'green', medium: 'amber', low: '' };

export function renderProduct(r, { onWriteAds, onSaveProduct } = {}) {
  const v = verdictOf(r);
  const root = el('div', { class: 'stack' });
  root.append(el('div', { class: 'card' },
    el('div', { class: 'verdict' }, scoreRing(Number(r.product_score) || 0, v.color),
      el('div', { class: 'stack sm', style: 'flex:1;min-width:200px' },
        el('div', { class: 'row' }, pill(v.label, v.kind), el('span', { class: 'muted small' }, v.note)),
        txt('h2', r.product_name),
        r.price_range ? el('div', { class: 'muted' }, 'Market price ', el('b', { class: 'num' }, `${fmtMoney(r.price_range.min, r.price_range.currency)} – ${fmtMoney(r.price_range.max, r.price_range.currency)}`)) : null,
        r.suggested_price ? el('div', null, 'Suggested price ', el('b', { class: 'num' }, fmtMoney(r.suggested_price.amount, r.suggested_price.currency))) : null,
        onWriteAds || onSaveProduct ? el('div', { class: 'row' }, onWriteAds ? button('Write ads for this product →', { kind: 'primary', onClick: () => onWriteAds(r) }) : null,
          onSaveProduct ? button('Save as product', { onClick: (e) => onSaveProduct(r, e.currentTarget) }) : null) : null)),
  ));
  root.append(el('div', { class: 'card' }, el('div', { class: 'card-head' }, el('h3', null, 'Reasoning')), txt('p', r.reasoning)));
  const sig = el('div', { class: 'card' }, el('div', { class: 'card-head' }, el('h3', null, 'Demand signals')));
  (r.demand_signals || []).forEach((s) => {
    sig.append(el('div', { class: 'signal' }, pill(s.strength, STRENGTH[s.strength] || ''), el('div', { style: 'min-width:0;flex:1' }, txt('div', s.signal), s.source_url ? el('div', { class: 'small' }, link(s.source_url)) : null)));
  });
  if (!(r.demand_signals || []).length) sig.append(el('div', { class: 'muted' }, 'No signals reported.'));
  root.append(sig);
  const mk = el('div', { class: 'card' }, el('div', { class: 'card-head' }, el('h3', null, 'Suggested markets')));
  (r.suggested_markets || []).forEach((m) => mk.append(el('div', { class: 'signal' }, pill(String(m.country_code || '').toUpperCase(), 'accent'), txt('div', m.rationale))));
  if (!(r.suggested_markets || []).length) mk.append(el('div', { class: 'muted' }, 'None suggested.'));
  root.append(mk);
  const rk = el('div', { class: 'card' }, el('div', { class: 'card-head' }, el('h3', null, 'Risks')));
  const ul = el('ul', { class: 'ul' }); (r.risks || []).forEach((x) => ul.append(txt('li', x)));
  rk.append((r.risks || []).length ? ul : el('div', { class: 'muted' }, 'No risks listed.'));
  root.append(rk);
  const src = el('div', { class: 'card sources' }, el('div', { class: 'card-head' }, el('h3', null, 'Sources')));
  (r.sources || []).forEach((s) => src.append(el('div', { class: 'small', style: 'margin-bottom:8px' }, safeUrl(s.url) ? link(s.url, s.title || s.url) : txt('span', `${s.title || ''} ${s.url || ''}`))));
  if (!(r.sources || []).length) src.append(el('div', { class: 'muted' }, 'No sources cited.'));
  root.append(src);
  return root;
}

/* ---------- Ad copy ---------- */
export function adScriptText(r) {
  const lines = [`LANGUAGE: ${r.language}`, '', 'HOOKS'];
  (r.hooks || []).forEach((h, i) => lines.push(`${i + 1}. [${h.angle}] ${h.text}`, `   Visual: ${h.visual_direction}`));
  lines.push('', `SCRIPT (${r.script?.format || '9:16'}, ${r.script?.total_duration_seconds}s)`);
  (r.script?.scenes || []).forEach((s, i) => {
    lines.push(`Scene ${i + 1} (${s.start_s}-${s.end_s}s)`, `  Visual: ${s.visual}`, `  Voiceover: ${s.voiceover}`);
    if (s.on_screen_text) lines.push(`  On-screen: ${s.on_screen_text}`);
  });
  lines.push('', `CTA: ${r.cta}`, '', `CAPTION: ${r.caption}`);
  return lines.join('\n');
}

export function renderAdCopy(r) {
  const root = el('div', { class: 'stack' });
  const hooks = el('div', { class: 'hooks' });
  (r.hooks || []).forEach((h) => hooks.append(el('div', { class: 'hook-card' },
    el('div', { class: 'row between' }, pill(String(h.angle).replace(/_/g, ' '), 'accent'), copyBtn(h.text)),
    txt('div', h.text, 'txt'), txt('div', h.visual_direction, 'vis'))));
  root.append(el('div', { class: 'card' }, el('div', { class: 'card-head' }, el('h3', null, 'Hooks'), pill(r.language || '', '')), hooks));

  const scenes = r.script?.scenes || [];
  let idx = 0;
  const screen = el('div', { class: 'screen' });
  const prev = el('button', { type: 'button', 'aria-label': 'Previous scene' }, '‹');
  const next = el('button', { type: 'button', 'aria-label': 'Next scene' }, '›');
  const stepLabel = el('span');
  const list = el('div', { class: 'scene-list' });
  const paint = () => {
    const s = scenes[idx]; screen.replaceChildren();
    if (s) {
      screen.append(el('div', { class: 'time' }, `${s.start_s}s – ${s.end_s}s`), txt('div', s.visual, 'vis'),
        s.on_screen_text ? txt('div', s.on_screen_text, 'ost') : el('div'), txt('div', s.voiceover, 'vo'));
    }
    stepLabel.textContent = scenes.length ? `Scene ${idx + 1} / ${scenes.length}` : 'No scenes';
    prev.disabled = idx === 0; next.disabled = idx >= scenes.length - 1;
    [...list.children].forEach((c, i) => c.classList.toggle('active', i === idx));
  };
  prev.onclick = () => { idx = Math.max(0, idx - 1); paint(); };
  next.onclick = () => { idx = Math.min(scenes.length - 1, idx + 1); paint(); };
  scenes.forEach((s, i) => list.append(el('button', { type: 'button', class: 'scene', onClick: () => { idx = i; paint(); } },
    el('div', { class: 'row between' }, el('b', { class: 'num' }, `${s.start_s}–${s.end_s}s`), el('span', { class: 'faint small' }, `Scene ${i + 1}`)),
    txt('div', s.voiceover), el('div', { class: 'small muted' }, 'Visual: ', txt('span', s.visual)), s.on_screen_text ? el('div', { class: 'small' }, 'On screen: ', txt('b', s.on_screen_text)) : null)));
  const phone = el('div', { class: 'phone', 'aria-label': '9:16 preview' }, el('div', { class: 'notch' }), screen, el('div', { class: 'stepper' }, prev, stepLabel, next));
  paint();
  root.append(el('div', { class: 'card' }, el('div', { class: 'card-head' }, el('h3', null, `Video script · ${r.script?.total_duration_seconds ?? '?'} s · 9:16`)),
    el('div', { class: 'ad-layout' }, phone, list)));

  root.append(el('div', { class: 'grid two' },
    el('div', { class: 'card' }, el('div', { class: 'card-head' }, el('h3', null, 'Call to action'), copyBtn(r.cta)), txt('p', r.cta)),
    el('div', { class: 'card' }, el('div', { class: 'card-head' }, el('h3', null, 'Caption'), copyBtn(r.caption)), txt('p', r.caption))));
  root.append(el('div', { class: 'row' }, copyBtn(() => adScriptText(r), 'Copy full script'),
    button('Download script (.txt)', { sm: true, onClick: () => downloadFile(`ad-script-${slug(r.product_name || r.hooks?.[0]?.text || r.language)}.txt`, adScriptText(r), 'text/plain;charset=utf-8') })));
  return root;
}

/* ---------- Order confirmation result (compact) ---------- */
export function confidenceBar(conf, threshold) {
  const pct = Math.max(0, Math.min(1, Number(conf) || 0)) * 100;
  const bar = el('div', { class: 'conf', role: 'img', 'aria-label': `Confidence ${pct.toFixed(1)}%${threshold != null ? `, review threshold ${(threshold * 100).toFixed(0)}%` : ''}` },
    el('div', { class: 'fill', style: `width:${pct}%` }));
  if (threshold != null) bar.append(el('div', { class: 'mark', style: `left:${threshold * 100}%`, title: `Review threshold ${(threshold * 100).toFixed(0)}%` }));
  return el('div', null, bar, el('div', { class: 'row between small muted' }, el('span', null, `Confidence ${pct.toFixed(1)}%`), threshold != null ? el('span', null, `threshold ${(threshold * 100).toFixed(0)}%`) : null));
}
export const INTENT_KIND = { confirm: 'green', cancel: 'red', question: 'blue', unclear: 'amber' };

export function renderOrder(r, { threshold } = {}) {
  const root = el('div', { class: 'card stack' });
  root.append(el('div', { class: 'row' }, pill(r.intent, INTENT_KIND[r.intent] || ''), pill(r.detected_language || '?', ''),
    r.needs_human_review ? pill('needs human review', 'amber') : pill('no review needed', 'green'), r.auto_sent ? pill('auto-sent', 'blue') : null,
    el('span', { class: 'muted small' }, `Order ${r.order_id}`)));
  root.append(confidenceBar(r.confidence, threshold));
  root.append(el('div', { class: 'chat' }, el('div', { class: 'bubble out' }, el('div', { class: 'who' }, 'AI draft reply'), txt('div', r.draft_reply))));
  if ((r.review_reasons || []).length) {
    const ul = el('ul', { class: 'ul' }); r.review_reasons.forEach((x) => ul.append(txt('li', x)));
    root.append(el('div', null, el('h3', { style: 'margin-bottom:8px' }, 'Review reasons'), ul));
  }
  root.append(el('div', null, el('h3', { style: 'margin-bottom:4px' }, 'Reasoning'), txt('p', r.reasoning, 'muted')));
  return root;
}

/* ---------- Campaign analysis ---------- */
const SEV_CLASS = { pause: 'sev-pause', reduce: 'sev-reduce', watch: 'sev-watch' };

function tile(label, value, sub) {
  return el('div', { class: 'card kpi tile-sm' }, el('div', { class: 'k-label' }, label), el('div', { class: 'k-value' }, value), sub ? el('div', { class: 'k-sub' }, sub) : null);
}

export function renderCampaign(r) {
  const cur = r.totals?.currency && r.totals.currency !== 'MIXED' ? r.totals.currency : null;
  const money = (v) => (cur ? fmtMoney(v, cur) : v == null ? '—' : fmtNum(v, 2));
  const t = r.totals || {};
  const root = el('div', { class: 'stack' });
  root.append(el('div', { class: 'muted small' }, `Period ${r.period_start} → ${r.period_end}`, r.target_cost_per_delivered != null ? ` · target cost per delivered ${money(r.target_cost_per_delivered)}` : '', t.currency === 'MIXED' ? ' · mixed currencies' : ''));
  root.append(el('div', { class: 'grid kpis six' },
    tile('Spend', money(t.spend)), tile('Orders', fmtNum(t.orders)), tile('Delivered', fmtNum(t.delivered_orders)),
    tile('Cost / delivered', money(t.cost_per_delivered)), tile('ROAS', t.roas == null ? '—' : `${t.roas.toFixed(2)}×`), tile('Confirmation rate', fmtPct(t.confirmation_rate))));

  if (r.summary) root.append(el('div', { class: 'card' }, el('div', { class: 'card-head' }, el('h3', null, 'Summary')), txt('p', r.summary)));

  const callouts = el('div', { class: 'grid two' });
  if (r.winning_hook) callouts.append(el('div', { class: 'callout win' }, el('div', { class: 'small muted' }, '🏆 Winning hook'), txt('b', r.winning_hook.name), txt('p', r.winning_hook.rationale, 'small')));
  if (r.winning_angle) callouts.append(el('div', { class: 'callout win' }, el('div', { class: 'small muted' }, '🏆 Winning angle'), txt('b', r.winning_angle.name), txt('p', r.winning_angle.rationale, 'small')));
  if (callouts.children.length) root.append(callouts);

  // Ads table (sortable)
  const flags = new Map((r.underperformers || []).map((f) => [f.ad_id, f]));
  const cols = [
    ['ad_name', 'Ad', false, (a) => a.ad_name], ['platform', 'Platform', false, (a) => a.platform], ['spend', 'Spend', true, (a) => money(a.spend)],
    ['orders', 'Orders', true, (a) => fmtNum(a.orders)], ['delivered_orders', 'Delivered', true, (a) => fmtNum(a.delivered_orders)],
    ['cost_per_delivered', 'Cost / deliv.', true, (a) => money(a.cost_per_delivered)], ['roas', 'ROAS', true, (a) => (a.roas == null ? '—' : `${a.roas.toFixed(2)}×`)],
    ['confirmation_rate', 'Confirm %', true, (a) => fmtPct(a.confirmation_rate)],
  ];
  let sortKey = 'spend', dir = -1; const open = new Set();
  const tbody = el('tbody'); const thead = el('tr');
  const paint = () => {
    const ads = [...(r.ad_metrics || [])].sort((a, b) => {
      const x = a[sortKey], y = b[sortKey];
      if (x == null && y == null) return 0; if (x == null) return 1; if (y == null) return -1;
      return (typeof x === 'string' ? x.localeCompare(y) : x - y) * dir;
    });
    tbody.replaceChildren();
    ads.forEach((a) => {
      const f = flags.get(a.ad_id);
      const tr = el('tr', { class: 'click', tabindex: 0, 'aria-expanded': String(open.has(a.ad_id)), onClick: () => { open.has(a.ad_id) ? open.delete(a.ad_id) : open.add(a.ad_id); paint(); },
        onKeydown: (e) => { if (e.key === 'Enter') e.currentTarget.click(); } });
      cols.forEach(([k, , num, fn], i) => {
        const td = el('td', { class: num ? 'r num' : '' });
        if (i === 0) { td.append(txt('b', a.ad_name), el('div', { class: 'small faint' }, txt('span', a.hook), ' · ', a.angle)); if (f) td.append(' ', pill(f.severity, '', SEV_CLASS[f.severity])); }
        else td.append(fn(a));
        tr.append(td);
      });
      tbody.append(tr);
      if (f && open.has(a.ad_id)) {
        const ul = el('ul', { class: 'ul' }); f.reasons.forEach((x) => ul.append(txt('li', x)));
        tbody.append(el('tr', null, el('td', { colspan: cols.length, style: 'background:var(--surface-2)' }, ul)));
      }
    });
    thead.querySelectorAll('th').forEach((th) => th.setAttribute('aria-sort', th.dataset.k === sortKey ? (dir > 0 ? 'ascending' : 'descending') : 'none'));
  };
  cols.forEach(([k, label, num]) => thead.append(el('th', { class: `sortable ${num ? 'r' : ''}`, dataset: { k }, 'aria-sort': 'none' }, el('button', { type: 'button', onClick: () => { dir = sortKey === k ? -dir : (num ? -1 : 1); sortKey = k; paint(); } }, label))));
  paint();
  const exportAds = () => {
    const keys = []; (r.ad_metrics || []).forEach((a) => Object.keys(a).forEach((k) => { if (!keys.includes(k) && (a[k] == null || typeof a[k] !== 'object')) keys.push(k); }));
    downloadFile(`ad-metrics-${r.period_start || 'start'}_${r.period_end || 'end'}.csv`, toCsv([...keys, 'flag', 'flag_reasons'], (r.ad_metrics || []).map((a) => { const f = flags.get(a.ad_id); return [...keys.map((k) => a[k]), f ? f.severity : '', f ? (f.reasons || []).join(' | ') : '']; })));
  };
  root.append(el('div', { class: 'card flush' }, el('div', { class: 'card-head' }, el('h3', null, 'Ads'), el('div', { class: 'row' }, el('span', { class: 'small muted' }, 'Click a flagged row for reasons'), button('Download per-ad metrics (.csv)', { sm: true, onClick: exportAds }))),
    el('div', { class: 'table-wrap' }, el('table', null, el('thead', null, thead), tbody))));

  const grp = (title, arr) => {
    const items = (arr || []).filter((g) => g.cost_per_delivered != null).map((g) => ({ label: g.name, value: g.cost_per_delivered }));
    return el('div', { class: 'card' }, el('div', { class: 'card-head' }, el('h3', null, title)),
      items.length ? hBars(items, { format: money }) : el('div', { class: 'muted' }, 'No delivered orders yet.'));
  };
  root.append(el('div', { class: 'grid two' }, grp('Cost per delivered by hook', r.hook_metrics), grp('Cost per delivered by angle', r.angle_metrics)));

  const nameOf = (id) => (r.ad_metrics || []).find((a) => a.ad_id === id)?.ad_name || id;
  const moves = el('div', { class: 'stack sm' });
  (r.budget_reallocation || []).forEach((m) => moves.append(el('div', { class: 'move' }, el('div', { style: 'flex:1;min-width:0' },
    el('div', { class: 'row' }, txt('b', m.from_ad_id ? nameOf(m.from_ad_id) : 'New budget'), '→', txt('b', nameOf(m.to_ad_id)), pill(`${Number(m.percent_of_from_budget).toFixed(0)}%`, 'accent')),
    txt('div', m.rationale, 'small muted')))));
  root.append(el('div', { class: 'card' }, el('div', { class: 'card-head' }, el('h3', null, 'Budget moves')), (r.budget_reallocation || []).length ? moves : el('div', { class: 'muted' }, 'No budget moves suggested.')));

  const rec = el('ul', { class: 'checklist' });
  (r.recommendations || []).forEach((x) => rec.append(el('li', null, el('label', null, el('input', { type: 'checkbox' }), txt('span', x)))));
  root.append(el('div', { class: 'card' }, el('div', { class: 'card-head' }, el('h3', null, 'Recommendations')), (r.recommendations || []).length ? rec : el('div', { class: 'muted' }, 'None.')));
  return root;
}

export function noResult() { return emptyState('No result yet', 'Fill in the form and run the agent.'); }
export { statusPill };

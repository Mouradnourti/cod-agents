// SVG / DOM charts. Theme colours come from CSS variables so light and dark both work.
// Every chart redraws at its real pixel width (ResizeObserver) so text stays crisp. Never uses innerHTML.
import { el, svg, txt, fmtNum } from './ui.js';

export const SERIES = ['var(--chart-1)', 'var(--chart-2)', 'var(--chart-3)', 'var(--chart-4)', 'var(--chart-5)'];

function niceStep(raw) {
  const p = 10 ** Math.floor(Math.log10(raw || 1)); const n = raw / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p;
}
// returns {lo, hi, ticks[]} covering [min,max] (always includes 0)
function niceScale(min, max, count = 4) {
  min = Math.min(0, min); max = Math.max(0, max);
  if (min === max) max = 1;
  const step = niceStep((max - min) / count);
  const lo = Math.floor(min / step) * step; const hi = Math.ceil(max / step) * step;
  const ticks = []; for (let v = lo; v <= hi + step / 2; v += step) ticks.push(Math.abs(v) < step / 1e6 ? 0 : v);
  return { lo, hi, ticks };
}
const compact = (v) => {
  const a = Math.abs(v);
  if (a >= 1e6) return `${+(v / 1e6).toFixed(1)}M`;
  if (a >= 1e4) return `${+(v / 1e3).toFixed(0)}k`;
  if (a >= 1e3) return `${+(v / 1e3).toFixed(1)}k`;
  return String(+v.toFixed(a < 10 ? 2 : 1));
};

// Wrapper that (re)draws `draw(width, height, helpers)` whenever its width changes.
function chartBox(height, draw, label) {
  const wrap = el('div', { class: 'chart-wrap', style: `height:${height}px`, role: 'img', 'aria-label': label || 'Chart' });
  const tip = el('div', { class: 'chart-tip', 'aria-hidden': 'true' });
  let w = 0;
  const showTip = (x, y, head, rows) => {
    tip.replaceChildren(head ? el('div', { class: 'tip-head', text: head }) : null,
      ...rows.map((r) => el('div', { class: 'tip-row' }, r.color ? el('i', { style: `background:${r.color}` }) : null, el('span', { class: 'tip-l', text: r.label }), el('b', { class: 'num', text: r.value }))));
    tip.classList.add('on');
    const tw = tip.offsetWidth, th = tip.offsetHeight;
    const left = x + 14 + tw > w ? x - tw - 14 : x + 14;
    tip.style.left = `${Math.max(0, left)}px`; tip.style.top = `${Math.max(0, Math.min(y - th / 2, height - th))}px`;
  };
  const hideTip = () => tip.classList.remove('on');
  const render = () => {
    const nw = Math.floor(wrap.clientWidth); if (!nw || nw === w) return; w = nw;
    const s = draw(nw, height, { showTip, hideTip });
    wrap.replaceChildren(s, tip);
  };
  if ('ResizeObserver' in window) new ResizeObserver(render).observe(wrap); else setTimeout(render, 0);
  return wrap;
}
const axisText = (x, y, text, anchor = 'middle') => svg('text', { class: 'ax', x, y, 'text-anchor': anchor }, text);
const labelEvery = (n, w, per = 52) => Math.max(1, Math.ceil(n / Math.max(1, Math.floor(w / per))));

/* ---------------- line / area ---------------- */
// labels: x categories; series: [{name, values, color?, dashed?}]
export function lineChart(labels, series, { height = 240, format = (v) => fmtNum(v), area = false, ariaLabel } = {}) {
  series = series.map((s, i) => ({ ...s, color: s.color || SERIES[i % SERIES.length] }));
  return chartBox(height, (W, H, { showTip, hideTip }) => {
    const all = series.flatMap((s) => s.values.map((v) => Number(v) || 0));
    const sc = niceScale(Math.min(...all, 0), Math.max(...all, 0));
    const fmtTick = (v) => compact(v);
    const pl = 8 + Math.max(...sc.ticks.map((t) => fmtTick(t).length)) * 6.4, pr = 12, pt = 10, pb = 24;
    const iw = W - pl - pr, ih = H - pt - pb, n = labels.length;
    const X = (i) => pl + (n <= 1 ? iw / 2 : (iw * i) / (n - 1)); const Y = (v) => pt + ih * (1 - (v - sc.lo) / (sc.hi - sc.lo));
    const s = svg('svg', { class: 'chart', width: W, height: H, viewBox: `0 0 ${W} ${H}` });
    sc.ticks.forEach((t) => { const y = Y(t); s.append(svg('line', { class: t === 0 ? 'grid-line zero' : 'grid-line', x1: pl, x2: W - pr, y1: y, y2: y }), axisText(pl - 6, y + 4, fmtTick(t), 'end')); });
    const ev = labelEvery(n, iw); labels.forEach((l, i) => { if (i % ev === 0 || i === n - 1 && ev === 1) s.append(axisText(X(i), H - 6, l, n > 1 && i === 0 ? 'start' : 'middle')); });
    series.forEach((se) => {
      const pts = se.values.map((v, i) => `${X(i).toFixed(1)},${Y(Number(v) || 0).toFixed(1)}`);
      if (area) s.append(svg('path', { class: 'area', d: `M${X(0)},${Y(0)} L${pts.join(' L')} L${X(n - 1)},${Y(0)}Z`, fill: se.color, opacity: 0.12 }));
      s.append(svg('polyline', { class: 'line', points: pts.join(' '), stroke: se.color, 'stroke-dasharray': se.dashed ? '4 4' : null }));
    });
    const cross = svg('line', { class: 'crosshair', y1: pt, y2: H - pb, x1: 0, x2: 0, opacity: 0 });
    const dots = series.map((se) => svg('circle', { class: 'dot-pt', r: 4, fill: se.color, opacity: 0 }));
    s.append(cross, ...dots);
    let cur = -1;
    const at = (i) => {
      i = Math.max(0, Math.min(n - 1, i)); cur = i; const x = X(i);
      cross.setAttribute('x1', x); cross.setAttribute('x2', x); cross.setAttribute('opacity', 1);
      dots.forEach((d, k) => { d.setAttribute('cx', x); d.setAttribute('cy', Y(Number(series[k].values[i]) || 0)); d.setAttribute('opacity', 1); });
      showTip(x, pt + ih / 2, labels[i], series.map((se) => ({ color: se.color, label: se.name, value: format(Number(se.values[i]) || 0) })));
    };
    const leave = () => { cur = -1; cross.setAttribute('opacity', 0); dots.forEach((d) => d.setAttribute('opacity', 0)); hideTip(); };
    s.addEventListener('pointermove', (e) => { const r = s.getBoundingClientRect(); at(Math.round(((e.clientX - r.left - pl) / iw) * (n - 1))); });
    s.addEventListener('pointerleave', leave);
    s.setAttribute('tabindex', 0);
    s.setAttribute('aria-label', ariaLabel || `Line chart: ${series.map((x) => x.name).join(', ')} over ${n} points. Use arrow keys to read values.`);
    s.addEventListener('keydown', (e) => { if (e.key === 'ArrowRight') { e.preventDefault(); at(cur + 1); } else if (e.key === 'ArrowLeft') { e.preventDefault(); at(cur < 0 ? n - 1 : cur - 1); } else if (e.key === 'Escape' || e.key === 'Tab') leave(); });
    s.addEventListener('blur', leave);
    return s;
  }, ariaLabel);
}
export const areaChart = (labels, series, opts = {}) => lineChart(labels, series, { ...opts, area: true });

/* ---------------- bars ---------------- */
// data: [{label, value}] -> vertical bars with hover tooltip
export function barChart(data, { height = 200, format = (v) => fmtNum(v), color } = {}) {
  return chartBox(height, (W, H, { showTip, hideTip }) => {
    const sc = niceScale(0, Math.max(0, ...data.map((d) => d.value)));
    const pl = 8 + Math.max(...sc.ticks.map((t) => compact(t).length)) * 6.4, pr = 8, pt = 10, pb = 24;
    const iw = W - pl - pr, ih = H - pt - pb; const Y = (v) => pt + ih * (1 - (v - sc.lo) / (sc.hi - sc.lo));
    const s = svg('svg', { class: 'chart', width: W, height: H, viewBox: `0 0 ${W} ${H}` });
    sc.ticks.forEach((t) => { const y = Y(t); s.append(svg('line', { class: 'grid-line', x1: pl, x2: W - pr, y1: y, y2: y }), axisText(pl - 6, y + 4, compact(t), 'end')); });
    const slot = iw / Math.max(1, data.length); const bw = Math.max(2, Math.min(40, slot * 0.62)); const ev = labelEvery(data.length, iw, 44);
    data.forEach((d, i) => {
      const x = pl + slot * i + (slot - bw) / 2; const y = Y(d.value); const h = Math.max(Y(0) - y, d.value > 0 ? 1 : 0);
      const r = svg('rect', { class: 'bar', x, y, width: bw, height: h, rx: Math.min(4, bw / 2) });
      if (color) r.setAttribute('fill', color);
      const hit = svg('rect', { class: 'hit', x: pl + slot * i, y: pt, width: slot, height: ih, fill: 'transparent' });
      hit.addEventListener('pointerenter', () => { r.classList.add('hot'); showTip(x + bw / 2, y, d.label, [{ label: 'Value', value: format(d.value) }]); });
      hit.addEventListener('pointerleave', () => { r.classList.remove('hot'); hideTip(); });
      s.append(r, hit);
      if (i % ev === 0) s.append(axisText(x + bw / 2, H - 6, d.label));
    });
    return s;
  }, `Bar chart: ${data.map((d) => `${d.label} ${format(d.value)}`).join(', ')}`);
}

// labels: x; series: [{name, values, color?}] stacked bars
export function stackedBars(labels, series, { height = 220, format = (v) => fmtNum(v) } = {}) {
  series = series.map((s, i) => ({ ...s, color: s.color || SERIES[i % SERIES.length] }));
  return chartBox(height, (W, H, { showTip, hideTip }) => {
    const totals = labels.map((_, i) => series.reduce((a, s) => a + (Number(s.values[i]) || 0), 0));
    const sc = niceScale(0, Math.max(0, ...totals));
    const pl = 8 + Math.max(...sc.ticks.map((t) => compact(t).length)) * 6.4, pr = 8, pt = 10, pb = 24;
    const iw = W - pl - pr, ih = H - pt - pb; const Y = (v) => pt + ih * (1 - (v - sc.lo) / (sc.hi - sc.lo));
    const s = svg('svg', { class: 'chart', width: W, height: H, viewBox: `0 0 ${W} ${H}` });
    sc.ticks.forEach((t) => { s.append(svg('line', { class: 'grid-line', x1: pl, x2: W - pr, y1: Y(t), y2: Y(t) }), axisText(pl - 6, Y(t) + 4, compact(t), 'end')); });
    const slot = iw / Math.max(1, labels.length); const bw = Math.max(2, Math.min(40, slot * 0.62)); const ev = labelEvery(labels.length, iw, 44);
    labels.forEach((l, i) => {
      const x = pl + slot * i + (slot - bw) / 2; let acc = 0; const g = svg('g');
      series.forEach((se) => { const v = Number(se.values[i]) || 0; if (v <= 0) return; const y1 = Y(acc + v), y0 = Y(acc); acc += v; g.append(svg('rect', { class: 'bar', x, y: y1, width: bw, height: Math.max(1, y0 - y1), fill: se.color })); });
      const hit = svg('rect', { x: pl + slot * i, y: pt, width: slot, height: ih, fill: 'transparent' });
      hit.addEventListener('pointerenter', () => showTip(x + bw / 2, Y(totals[i]), l, [...series.map((se) => ({ color: se.color, label: se.name, value: format(Number(se.values[i]) || 0) })), { label: 'Total', value: format(totals[i]) }]));
      hit.addEventListener('pointerleave', hideTip);
      s.append(g, hit); if (i % ev === 0) s.append(axisText(x + bw / 2, H - 6, l));
    });
    return s;
  }, `Stacked bar chart of ${series.map((x) => x.name).join(', ')}`);
}

/* ---------------- waterfall: revenue -> costs -> profit ---------------- */
// steps: [{label, value, total?:true}] — non-total values are signed deltas (costs negative)
export function waterfall(steps, { height = 240, format = (v) => fmtNum(v) } = {}) {
  return chartBox(height, (W, H, { showTip, hideTip }) => {
    let run = 0; const bars = steps.map((st) => {
      if (st.total) { const from = 0; const to = st.value; run = st.value; return { ...st, from, to }; }
      const from = run; run += st.value; return { ...st, from, to: run };
    });
    const sc = niceScale(Math.min(0, ...bars.map((b) => Math.min(b.from, b.to))), Math.max(0, ...bars.map((b) => Math.max(b.from, b.to))));
    const pl = 8 + Math.max(...sc.ticks.map((t) => compact(t).length)) * 6.4, pr = 8, pt = 22, pb = 24;
    const iw = W - pl - pr, ih = H - pt - pb; const Y = (v) => pt + ih * (1 - (v - sc.lo) / (sc.hi - sc.lo));
    const s = svg('svg', { class: 'chart', width: W, height: H, viewBox: `0 0 ${W} ${H}` });
    sc.ticks.forEach((t) => { s.append(svg('line', { class: t === 0 ? 'grid-line zero' : 'grid-line', x1: pl, x2: W - pr, y1: Y(t), y2: Y(t) }), axisText(pl - 6, Y(t) + 4, compact(t), 'end')); });
    const slot = iw / bars.length; const bw = Math.max(8, Math.min(56, slot * 0.66));
    bars.forEach((b, i) => {
      const x = pl + slot * i + (slot - bw) / 2; const top = Y(Math.max(b.from, b.to)), bot = Y(Math.min(b.from, b.to));
      const cls = b.total ? (b.value >= 0 ? (i === bars.length - 1 ? 'wf-pos' : 'wf-total') : 'wf-neg') : (b.value < 0 ? 'wf-neg' : 'wf-pos');
      const r = svg('rect', { class: `bar ${cls}`, x, y: top, width: bw, height: Math.max(2, bot - top), rx: 3 });
      r.append(svg('title', null, `${b.label}: ${format(b.value)}`));
      s.append(r);
      if (i < bars.length - 1) s.append(svg('line', { class: 'wf-link', x1: x + bw, x2: x + slot, y1: Y(b.to), y2: Y(b.to) }));
      s.append(svg('text', { class: 'ax val', x: x + bw / 2, y: top - 5, 'text-anchor': 'middle' }, `${!b.total && b.value > 0 ? '+' : ''}${compact(b.value)}`));
      s.append(axisText(x + bw / 2, H - 6, b.label));
    });
    return s;
  }, `Waterfall: ${steps.map((b) => `${b.label} ${format(b.value)}`).join(', ')}`);
}

/* ---------------- sparkline ---------------- */
export function sparkline(values, { width = 84, height = 28, color = 'var(--accent)', area = true } = {}) {
  const v = (values || []).map((x) => Number(x) || 0);
  const s = svg('svg', { class: 'spark', width, height, viewBox: `0 0 ${width} ${height}`, 'aria-hidden': 'true', focusable: 'false' });
  if (v.length < 2) return s;
  const min = Math.min(...v), max = Math.max(...v); const span = max - min || 1; const p = 3;
  const X = (i) => p + ((width - 2 * p) * i) / (v.length - 1); const Y = (x) => height - p - ((height - 2 * p) * (x - min)) / span;
  const pts = v.map((x, i) => `${X(i).toFixed(1)},${Y(x).toFixed(1)}`);
  if (area) s.append(svg('path', { d: `M${X(0)},${height - p} L${pts.join(' L')} L${X(v.length - 1)},${height - p}Z`, fill: color, opacity: 0.14 }));
  s.append(svg('polyline', { points: pts.join(' '), fill: 'none', stroke: color, 'stroke-width': 1.8, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }),
    svg('circle', { cx: X(v.length - 1), cy: Y(v[v.length - 1]), r: 2.6, fill: color }));
  return s;
}

/* ---------------- donut ---------------- */
// items: [{label, value, color?}]
export function donut(items, { size = 160, format = (v) => fmtNum(v), centerLabel = 'Total' } = {}) {
  items = items.map((d, i) => ({ ...d, color: d.color || SERIES[i % SERIES.length] }));
  const total = items.reduce((a, d) => a + d.value, 0);
  const r = size / 2 - 12, c = 2 * Math.PI * r;
  const center = el('div', { class: 'donut-c' }, el('b', { class: 'num' }, format(total)), el('span', null, centerLabel));
  const s = svg('svg', { viewBox: `0 0 ${size} ${size}`, width: size, height: size, role: 'img', 'aria-label': `Donut chart: ${items.map((d) => `${d.label} ${format(d.value)}`).join(', ')}` },
    svg('circle', { cx: size / 2, cy: size / 2, r, fill: 'none', stroke: 'var(--surface-2)', 'stroke-width': 16 }));
  let off = 0;
  items.forEach((d) => {
    if (!total || d.value <= 0) return;
    const len = (d.value / total) * c;
    const seg = svg('circle', { class: 'seg', cx: size / 2, cy: size / 2, r, fill: 'none', stroke: d.color, 'stroke-width': 16, 'stroke-dasharray': `${Math.max(0, len - 2)} ${c}`, 'stroke-dashoffset': -off, transform: `rotate(-90 ${size / 2} ${size / 2})` });
    seg.append(svg('title', null, `${d.label}: ${format(d.value)} (${Math.round((d.value / total) * 100)}%)`));
    seg.addEventListener('pointerenter', () => { center.firstChild.textContent = format(d.value); center.lastChild.textContent = d.label; });
    seg.addEventListener('pointerleave', () => { center.firstChild.textContent = format(total); center.lastChild.textContent = centerLabel; });
    s.append(seg); off += len;
  });
  const legend = el('ul', { class: 'legend-list' }, items.map((d) => el('li', null, el('i', { style: `background:${d.color}` }), txt('span', d.label, 'lbl'), el('b', { class: 'num' }, format(d.value)))));
  return el('div', { class: 'donut' }, el('div', { class: 'donut-ring', style: `width:${size}px;height:${size}px` }, s, center), legend);
}

/* ---------------- funnel ---------------- */
// steps: [{label, value, color?}] -> horizontal funnel with step conversion
export function funnelChart(steps, { format = (v) => fmtNum(v) } = {}) {
  const top = Math.max(1, steps[0] ? steps[0].value : 1);
  const box = el('div', { class: 'funnel-chart' });
  steps.forEach((st, i) => {
    const prev = i ? steps[i - 1].value : null;
    box.append(el('div', { class: 'fn-row' }, txt('span', st.label, 'fn-l'),
      el('div', { class: 'fn-track' }, el('div', { class: 'fn-fill', style: `width:${Math.max(2, (st.value / top) * 100)}%;${st.color ? `background:${st.color}` : ''}` })),
      el('b', { class: 'num fn-v' }, format(st.value)), el('span', { class: 'num small faint fn-p' }, prev ? `${Math.round((st.value / Math.max(1, prev)) * 100)}%` : '')));
  });
  return box;
}

/* ---------------- horizontal bars (DOM) ---------------- */
export function hBars(items, { format = (v) => fmtNum(v), color } = {}) {
  const max = Math.max(0, ...items.map((d) => d.value)) || 1;
  const box = el('div', { class: 'hbars' });
  items.forEach((d) => {
    const fill = el('div', { class: 'fill', style: `width:${Math.max(2, (d.value / max) * 100)}%;${d.color || color ? `background:${d.color || color}` : ''}` });
    const row = el('div', { class: 'hbar' }, txt('span', d.label, 'lbl'), el('div', { class: 'track' }, fill), el('span', { class: 'num small' }, format(d.value)));
    row.firstChild.title = d.label; box.append(row);
  });
  return box;
}

/* ---------------- CPO vs break-even gauge (DOM) ---------------- */
export function cpoGauge(actual, breakeven, { format = (v) => fmtNum(v, 1) } = {}) {
  if (breakeven == null && actual == null) return el('span', { class: 'faint' }, '—');
  const be = breakeven == null ? null : Math.max(0, breakeven); const ac = actual == null ? null : Math.max(0, actual);
  const max = Math.max(ac || 0, be || 0, 1) * 1.25;
  const good = ac != null && be != null && ac <= be;
  const g = el('div', { class: `gauge ${ac == null || be == null ? '' : good ? 'good' : 'bad'}`, role: 'img', 'aria-label': `CPO ${ac == null ? 'n/a' : format(ac)}, break-even ${be == null ? 'n/a' : format(be)}` },
    el('div', { class: 'g-track' }, ac != null ? el('div', { class: 'g-fill', style: `width:${Math.min(100, (ac / max) * 100)}%` }) : null, be != null ? el('div', { class: 'g-mark', style: `left:${Math.min(100, (be / max) * 100)}%` }) : null),
    el('div', { class: 'g-lbl num' }, `${ac == null ? '—' : format(ac)} / ${be == null ? '—' : format(be)}`));
  g.title = `Actual cost per order vs break-even (${be == null ? 'n/a' : format(be)})`;
  return g;
}

/* ---------------- score ring 0..100 ---------------- */
export function scoreRing(score, color) {
  const r = 52, c = 2 * Math.PI * r, pct = Math.max(0, Math.min(100, score)) / 100;
  const s = svg('svg', { viewBox: '0 0 120 120', 'aria-hidden': 'true' },
    svg('circle', { cx: 60, cy: 60, r, fill: 'none', stroke: 'var(--surface-2)', 'stroke-width': 12 }),
    svg('circle', { cx: 60, cy: 60, r, fill: 'none', stroke: color, 'stroke-width': 12, 'stroke-linecap': 'round', 'stroke-dasharray': `${c * pct} ${c}` }));
  return el('div', { class: 'ring', role: 'img', 'aria-label': `Score ${score} out of 100` }, s, el('div', { class: 'ring-n' }, el('div', null, String(score), el('small', null, '/ 100'))));
}

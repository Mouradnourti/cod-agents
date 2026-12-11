// Run drawer (slide-over): status, result, raw JSON, audit timeline, resume.
import { api, errorText } from './api.js';
import { state } from './state.js';
import { el, txt, openDrawer, skeleton, statusPill, typeChip, pill, fmtDateTime, fmtDuration, fmtNum, jsonBlock, toast, button, withLoading, notice, statusKind } from './ui.js';
import { renderResult, detectKind } from './results.js';

function timelineCard(log) {
  const err = log.status !== 'succeeded' && log.status !== 'success' && log.status !== 'ok' && (log.error || /fail|error/i.test(log.status));
  const reasoning = log.reasoning || '';
  const card = el('div', { class: `tl-card ${err ? 'error' : ''}` });
  card.append(el('div', { class: 'row between' }, el('b', null, `${log.agent_name} · ${log.node_name}`), pill(log.status, statusKind(log.status) || (err ? 'red' : 'green'))));
  card.append(el('div', { class: 'small muted row' }, el('span', null, fmtDateTime(log.created_at)), el('span', null, `⏱ ${fmtDuration(log.duration_ms)}`),
    log.model ? el('span', null, log.model) : null,
    log.input_tokens != null || log.output_tokens != null ? el('span', { class: 'num' }, `${fmtNum(log.input_tokens)} in / ${fmtNum(log.output_tokens)} out tokens`) : null));
  if (log.error) card.append(txt('div', log.error, 'small'));
  if (reasoning) {
    const p = txt('p', reasoning.length > 220 ? `${reasoning.slice(0, 220)}…` : reasoning, 'small');
    card.append(p);
    if (reasoning.length > 220) {
      let open = false;
      const b = el('button', { class: 'btn ghost sm', type: 'button' }, 'more');
      b.onclick = () => { open = !open; p.textContent = open ? reasoning : `${reasoning.slice(0, 220)}…`; b.textContent = open ? 'less' : 'more'; };
      card.append(b);
    }
  }
  return card;
}

export function openRunDrawer(runId, { summary, onChange } = {}) {
  const body = el('div', { class: 'stack' }, skeleton(4), skeleton(6));
  const d = openDrawer('Run details', body, { onClose: onChange });

  const load = async () => {
    const [runRes, logRes] = await Promise.allSettled([api.run(runId), api.logs({ run_id: runId, limit: 200 })]);
    body.replaceChildren();
    if (runRes.status === 'rejected') {
      body.append(notice('Could not load this run', errorText(runRes.reason), 'error'));
      return;
    }
    const run = runRes.value;
    const result = run.result;
    const kind = detectKind(result);
    const type = summary?.request_type;
    d.setTitle(summary?.headline || ({ product: 'Product research', ad: 'Ad copy', order: 'WhatsApp reply', campaign: 'Campaign analysis' }[kind]) || 'Run details');

    const head = el('div', { class: 'card' }, el('div', { class: 'row', style: 'margin-bottom:12px' }, statusPill(run.status), type ? typeChip(type) : null,
      run.review_status ? pill(`review: ${run.review_status}`, run.review_status === 'approved' ? 'green' : 'red') : null),
      el('dl', { class: 'kv' },
        el('dt', null, 'Run ID'), el('dd', { class: 'small', style: 'font-family:var(--mono)' }, String(run.run_id)),
        summary?.created_at ? [el('dt', null, 'Created'), el('dd', null, fmtDateTime(summary.created_at))] : null,
        summary?.updated_at ? [el('dt', null, 'Updated'), el('dd', null, fmtDateTime(summary.updated_at))] : null));
    body.append(head);
    if (run.error) body.append(notice('This run failed', run.error, 'error'));
    if (run.status === 'failed' || run.status === 'running' || run.status === 'queued') {
      const rb = button('Resume run', { kind: 'primary', onClick: () => withLoading(rb, async () => {
        try { await api.resume(runId); toast('Run resumed', 'success'); await load(); onChange && onChange(); } catch (e) { toast(errorText(e), 'error'); }
      }, 'Resuming…') });
      body.append(el('div', null, rb));
    }
    if (result && kind) body.append(renderResult(result, { threshold: state.config?.order_confidence_threshold }));
    if (run.review) body.append(jsonBlock('Human review', run.review));
    if (result) body.append(jsonBlock('Raw output (JSON)', result));
    // input: first audit entry that carries one
    const logs = logRes.status === 'fulfilled' ? [...logRes.value.items].sort((a, b) => (a.created_at < b.created_at ? -1 : a.created_at > b.created_at ? 1 : a.id - b.id)) : [];
    const withInput = logs.find((l) => l.input != null);
    const rawInput = run.input != null ? run.input : withInput?.input;
    if (rawInput != null) body.append(jsonBlock('Raw input (JSON)', rawInput));

    const tl = el('div', { class: 'card' }, el('div', { class: 'card-head' }, el('h3', null, 'Audit timeline'), el('span', { class: 'small muted' }, `${logs.length} step${logs.length === 1 ? '' : 's'}`)));
    if (logRes.status === 'rejected') tl.append(notice('Audit log unavailable', errorText(logRes.reason), 'error'));
    else if (!logs.length) tl.append(el('div', { class: 'muted' }, 'No audit entries for this run.'));
    else tl.append(el('div', { class: 'timeline' }, logs.map(timelineCard)));
    body.append(tl);
  };
  load();
  return d;
}

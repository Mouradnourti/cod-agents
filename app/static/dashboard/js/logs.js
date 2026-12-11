import { api, errorText } from './api.js';
import { el, txt, field, button, skeleton, emptyState, notice, pill, statusKind, fmtDateTime, fmtDuration, fmtNum, jsonBlock, selectEl, clear } from './ui.js';
import { openRunDrawer } from './drawer.js';

const PAGE = 25;
const toIso = (v) => (v ? new Date(v).toISOString() : '');

export function mount(root) {
  let alive = true, offset = 0; const open = new Set();
  const agent = el('input', { type: 'text', placeholder: 'e.g. product_research' });
  const status = selectEl([['', 'Any status'], ['succeeded', 'succeeded'], ['failed', 'failed'], ['started', 'started']], '');
  const runId = el('input', { type: 'text', placeholder: 'run UUID', style: 'min-width:260px' });
  const since = el('input', { type: 'datetime-local' }), until = el('input', { type: 'datetime-local' });
  const apply = button('Apply filters', { kind: 'primary', type: 'submit' });
  const reset = button('Reset', { kind: 'ghost', onClick: () => { [agent, runId, since, until].forEach((i) => { i.value = ''; }); status.value = ''; offset = 0; load(); } });
  const filters = el('form', { class: 'card filters', onSubmit: (e) => { e.preventDefault(); offset = 0; load(); } },
    field('Agent', agent), field('Status', status), field('Run ID', runId), field('Since', since), field('Until', until), apply, reset);
  const table = el('div', { class: 'card flush' });

  async function load() {
    table.replaceChildren(el('div', { style: 'padding:20px' }, skeleton(6)));
    const rid = runId.value.trim();
    if (rid && !/^[0-9a-f-]{32,36}$/i.test(rid)) { table.replaceChildren(el('div', { style: 'padding:20px' }, notice('Invalid run ID', 'A run ID is a UUID like 3f2b…-….', 'error'))); return; }
    try {
      const page = await api.logs({ agent_name: agent.value.trim(), status: status.value, run_id: rid, since: toIso(since.value), until: toIso(until.value), limit: PAGE, offset }); if (!alive) return;
      const tbody = el('tbody');
      page.items.forEach((l) => {
        const isOpen = open.has(l.id);
        tbody.append(el('tr', { class: 'click', tabindex: 0, 'aria-expanded': String(isOpen), onClick: () => { isOpen ? open.delete(l.id) : open.add(l.id); load(); }, onKeydown: (e) => { if (e.key === 'Enter') e.currentTarget.click(); } },
          el('td', { class: 'small', style: 'white-space:nowrap' }, fmtDateTime(l.created_at)), el('td', null, `${l.agent_name} · ${l.node_name}`), el('td', null, pill(l.status, statusKind(l.status))),
          el('td', { class: 'small' }, l.run_id ? el('button', { class: 'btn ghost sm', type: 'button', style: 'font-family:var(--mono)', onClick: (e) => { e.stopPropagation(); openRunDrawer(l.run_id); }, title: l.run_id }, String(l.run_id).slice(0, 8)) : '—'),
          el('td', { class: 'small muted' }, l.model || '—'), el('td', { class: 'r num small' }, l.input_tokens != null || l.output_tokens != null ? `${fmtNum(l.input_tokens)} / ${fmtNum(l.output_tokens)}` : '—'), el('td', { class: 'r num small' }, fmtDuration(l.duration_ms))));
        if (isOpen) tbody.append(el('tr', null, el('td', { colspan: 7, style: 'background:var(--surface-2)' }, el('div', { class: 'stack sm' },
          l.error ? notice('Error', l.error, 'error') : null, l.reasoning ? el('div', null, el('b', { class: 'small' }, 'Reasoning'), txt('p', l.reasoning, 'small')) : null,
          jsonBlock('Input', l.input, true), jsonBlock('Output', l.output, false)))));
      });
      const from = page.total ? offset + 1 : 0, upto = Math.min(offset + PAGE, page.total);
      table.replaceChildren(el('div', { class: 'card-head' }, el('h3', null, 'Audit entries'), el('span', { class: 'small muted' }, `${page.total} total`)),
        page.items.length ? el('div', { class: 'table-wrap' }, el('table', null, el('thead', null, el('tr', null, ['When', 'Agent · node', 'Status', 'Run', 'Model', 'Tokens in/out', 'Duration'].map((h, i) => el('th', { class: i > 4 ? 'r' : '' }, h)))), tbody))
          : emptyState('No log entries', 'Nothing matches these filters yet.'),
        el('div', { class: 'pager' }, el('span', { class: 'small muted' }, `${from}–${upto} of ${page.total}`),
          button('‹ Prev', { sm: true, onClick: () => { offset = Math.max(0, offset - PAGE); load(); } }), button('Next ›', { sm: true, onClick: () => { offset += PAGE; load(); } })));
      const [prev, next] = table.querySelectorAll('.pager button'); prev.disabled = offset === 0; next.disabled = offset + PAGE >= page.total;
    } catch (e) {
      if (!alive) return;
      table.replaceChildren(el('div', { style: 'padding:20px' }, notice(e.status === 0 ? 'Server unreachable' : 'Could not load the activity log', errorText(e), 'error'), button('Retry', { onClick: load })));
    }
  }
  root.append(el('div', { class: 'stack' }, filters, table));
  load();
  return () => { alive = false; };
}

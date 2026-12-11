import { api, pollRun, errorText } from './api.js';
import { state } from './state.js';
import { el, txt, field, selectEl, labelled, chipInput, button, withLoading, toast, skeleton, emptyState, notice, statusPill, timeAgo, pill, clear } from './ui.js';
import { renderProduct, verdictOf } from './results.js';

export function mount(root) {
  let alive = true;
  const query = el('input', { type: 'text', placeholder: 'e.g. LED galaxy projector', required: true, minlength: 2, maxlength: 200, dir: 'auto' });
  const markets = chipInput({ placeholder: 'MA, KE, SN…', transform: (s) => s.trim().toUpperCase(), validate: (s) => /^[A-Z]{2}$/.test(s), label: 'Target market code' });
  const notes = el('textarea', { placeholder: 'Anything the agent should consider (budget, competitors, audience)…', dir: 'auto' });
  const asyncBox = el('input', { type: 'checkbox' });
  const productSel = selectEl([['', '— none (standalone research) —']], '');
  let products = [];
  const fillProducts = (keep) => { productSel.replaceChildren(el('option', { value: '' }, '— none (standalone research) —'), ...products.map((p) => el('option', { value: p.id }, p.name))); productSel.value = keep || ''; };
  const prefill = state.researchPrefill; state.researchPrefill = null;
  if (prefill) { query.value = prefill.query || ''; markets.set(prefill.markets || []); notes.value = prefill.notes || ''; }
  api.products().then((l) => { if (!alive) return; products = Array.isArray(l) ? l : (l.items || []); fillProducts(prefill && prefill.product_id); productField.classList.toggle('hidden', !products.length); }).catch(() => {});
  const productField = field('Product (optional)', productSel, 'Link this research to a product so its score shows up on the pipeline board', 'full'); productField.classList.add('hidden');
  const submit = button('Research product', { kind: 'primary', type: 'submit' });
  const out = el('div');
  const recent = el('div', { class: 'card flush' });

  const form = el('form', { class: 'card stack', novalidate: true },
    el('div', { class: 'form-grid' },
      field('Product or niche', query, '2–200 characters', 'full'), productField,
      labelled('Target markets', markets.node, 'Two-letter country codes — press Enter or comma to add', 'full'),
      field('Notes (optional)', notes, null, 'full')),
    el('div', { class: 'row between' }, el('label', { class: 'switch' }, asyncBox, 'Run in background'), submit));
  const linked = () => products.find((p) => p.id === productSel.value) || null;

  const showResult = (res) => {
    const hadProduct = !!productSel.value;
    clear(out).append(renderProduct(res, { onWriteAds: (r) => {
      // The reasoning is the agent's scoring rationale, not a product description,
      // so the ad description is left for the user to write.
      state.adPrefill = { product_name: r.product_name, description: '', price: r.suggested_price?.amount, currency: r.suggested_price?.currency, market: r.suggested_markets?.[0]?.country_code, product_id: productSel.value || undefined };
      location.hash = '#/ads';
    }, onSaveProduct: hadProduct ? null : async (r, btn) => {
      btn.disabled = true;
      try {
        const body = { name: r.product_name, stage: 'idea', target_markets: (r.suggested_markets || []).map((m) => String(m.country_code || '').toUpperCase()).filter((c) => /^[A-Z]{2}$/.test(c)) };
        if (r.suggested_price?.amount != null) { body.selling_price = r.suggested_price.amount; body.currency = r.suggested_price.currency; }
        const created = await api.createProduct(body);
        products.push(created); fillProducts(productSel.value); productField.classList.remove('hidden');
        btn.replaceWith(el('a', { class: 'btn sm', href: '#/products' }, 'Saved — view in Products →')); toast('Saved to Products (stage: Idea)', 'success', 3000);
      } catch (err) { btn.disabled = false; toast(errorText(err), 'error'); }
    } }));
  };

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const q = query.value.trim();
    if (q.length < 2) { toast('Enter at least 2 characters for the product or niche.', 'error'); query.focus(); return; }
    const body = { query: q, target_markets: markets.get(), notes: notes.value.trim() || null, async_mode: asyncBox.checked };
    await withLoading(submit, async () => {
      clear(out).append(el('div', { class: 'card stack' }, el('div', { class: 'row' }, el('b', null, asyncBox.checked ? 'Queued — waiting for the worker…' : 'Researching the market…'), el('span', { class: 'muted small' }, 'this can take a minute')), el('div', { class: 'progress' }, el('div')), skeleton(4)));
      try {
        const { data, status } = await api.research(body, { product_id: productSel.value || undefined });
        let result = data.result;
        if (status === 202 || (asyncBox.checked && !result)) {
          const final = await pollRun(data.run_id, { onTick: (r) => { if (alive) out.querySelector('b').textContent = `Status: ${r.status.replace(/_/g, ' ')}…`; } });
          if (final.status === 'failed') throw new Error(final.error || 'The run failed.');
          result = final.result;
        }
        if (!alive) return;
        showResult(result); toast('Research complete', 'success', 2500); loadRecent();
      } catch (err) {
        if (!alive) return;
        clear(out).append(notice('Research failed', errorText(err), 'error')); toast(errorText(err), 'error');
      }
    }, 'Researching…');
  });

  async function loadRecent() {
    recent.replaceChildren(el('div', { class: 'card-head' }, el('h3', null, 'Recent research')), el('div', { style: 'padding:16px' }, skeleton(4)));
    try {
      const p = await api.runs({ request_type: 'new_product', limit: 12 }); if (!alive) return;
      const list = el('div');
      p.items.forEach((r) => list.append(el('button', { class: 'q-item', type: 'button', onClick: async () => {
        clear(out).append(el('div', { class: 'card' }, skeleton(5)));
        try { const run = await api.run(r.run_id); if (run.result) showResult(run.result); else clear(out).append(notice('No result stored', run.error || `Run is ${run.status}.`, run.error ? 'error' : '')); }
        catch (err) { clear(out).append(notice('Could not load run', errorText(err), 'error')); }
      } }, el('div', { class: 'row between' }, el('b', { class: 'trunc', dir: 'auto', style: 'overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:230px', text: r.headline }), statusPill(r.status)), el('span', { class: 'small faint' }, timeAgo(r.created_at)))));
      recent.replaceChildren(el('div', { class: 'card-head' }, el('h3', null, 'Recent research')), p.items.length ? list : emptyState('Nothing yet', 'Your research runs will be listed here.'));
    } catch (err) {
      if (!alive) return;
      recent.replaceChildren(el('div', { class: 'card-head' }, el('h3', null, 'Recent research')), el('div', { style: 'padding:16px' }, notice(err.status === 404 ? 'History unavailable' : 'Could not load history', err.status === 404 ? 'The server does not provide /agents/runs yet.' : errorText(err), err.status === 404 ? '' : 'error')));
    }
  }
  out.append(emptyState('No result yet', 'Enter a product and run the research agent to get a go / no-go verdict.'));
  root.append(el('div', { class: 'grid split-r' }, el('div', { class: 'stack' }, form, out), recent));
  loadRecent();
  return () => { alive = false; };
}

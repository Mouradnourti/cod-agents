import { api, errorText } from './api.js';
import { state } from './state.js';
import { el, field, labelled, listInput, button, withLoading, toast, skeleton, emptyState, notice, selectEl, segmented, clear } from './ui.js';
import { renderAdCopy } from './results.js';

const LANGS = ['Darija', 'French', 'Arabic', 'English', 'Swahili', 'Spanish'];

export function mount(root) {
  let alive = true;
  const name = el('input', { type: 'text', required: true, dir: 'auto', placeholder: 'LED galaxy projector' });
  const desc = el('textarea', { required: true, dir: 'auto', placeholder: 'What is it and why do people want it?' });
  const benefits = listInput({ placeholder: 'A key benefit', addLabel: 'Add benefit' });
  const price = el('input', { type: 'number', min: 0, step: '0.01', placeholder: '199' });
  const currency = el('input', { type: 'text', maxlength: 3, placeholder: 'MAD', style: 'text-transform:uppercase' });
  const market = el('input', { type: 'text', maxlength: 2, placeholder: 'MA', style: 'text-transform:uppercase' });
  const langSel = selectEl([...LANGS.map((l) => [l, l]), ['__other', 'Other…']], 'Darija');
  const langOther = el('input', { type: 'text', placeholder: 'Language name', class: 'hidden', dir: 'auto' });
  langSel.addEventListener('change', () => { langOther.classList.toggle('hidden', langSel.value !== '__other'); if (langSel.value === '__other') langOther.focus(); });
  const style = segmented([['latin', 'Latin (Arabizi)'], ['native', 'Native script']], 'latin');
  const tone = el('input', { type: 'text', value: 'ugc_casual', dir: 'auto' });
  const offer = el('input', { type: 'text', placeholder: 'Free delivery + pay on delivery', dir: 'auto' });
  const len = el('input', { type: 'range', min: 15, max: 60, step: 1, value: 30 });
  const lenOut = el('b', { class: 'num' }, '30 s');
  len.addEventListener('input', () => { lenOut.textContent = `${len.value} s`; });
  const submit = button('Generate ad copy', { kind: 'primary', type: 'submit' });
  const out = el('div');
  const productSel = selectEl([['', '— none —']], '');
  const productField = field('Product (optional)', productSel, 'Link these ads to a product in your pipeline', 'full'); productField.classList.add('hidden');

  const prefill = state.adPrefill;
  if (prefill) {
    name.value = prefill.product_name || ''; desc.value = prefill.description || '';
    if (prefill.price != null) price.value = prefill.price; if (prefill.currency) currency.value = prefill.currency;
    if (prefill.market) market.value = prefill.market;
    state.adPrefill = null;
  }
  api.products().then((l) => {
    if (!alive) return; const products = Array.isArray(l) ? l : (l.items || []); if (!products.length) return;
    productSel.replaceChildren(el('option', { value: '' }, '— none —'), ...products.map((p) => el('option', { value: p.id }, p.name)));
    productSel.value = (prefill && prefill.product_id) || ''; productField.classList.remove('hidden');
  }).catch(() => {});

  const form = el('form', { class: 'card stack', novalidate: true },
    el('div', { class: 'form-grid' },
      productField, field('Product name', name), field('Target market (2-letter code)', market),
      field('Description', desc, null, 'full'),
      labelled('Key benefits', benefits.node, 'At least one', 'full'),
      field('Price', price), field('Currency', currency),
      labelled('Language', el('div', { class: 'stack sm' }, langSel, langOther)),
      labelled('Script style', style.node, 'latin = Arabizi for Darija'),
      field('Tone', tone), field('Offer (optional)', offer),
      labelled('Video length', el('div', null, len, el('div', { class: 'row between small muted' }, el('span', null, '15 s'), lenOut, el('span', null, '60 s'))), null, 'full')),
    el('div', null, submit));

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const language = langSel.value === '__other' ? langOther.value.trim() : langSel.value;
    const b = benefits.get();
    const mk = market.value.trim().toUpperCase();
    const problems = [];
    if (!name.value.trim()) problems.push('product name'); if (!desc.value.trim()) problems.push('description');
    if (!b.length) problems.push('at least one benefit'); if (!/^[A-Z]{2}$/.test(mk)) problems.push('a 2-letter market code'); if (language.length < 2) problems.push('language');
    if (price.value && !/^[A-Za-z]{3}$/.test(currency.value.trim())) problems.push('a 3-letter currency code for the price');
    if (problems.length) { toast(`Please provide: ${problems.join(', ')}.`, 'error'); return; }
    const body = { product_name: name.value.trim(), product_description: desc.value.trim(), key_benefits: b, target_market: mk, language, script_style: style.get(),
      tone: tone.value.trim() || 'ugc_casual', offer: offer.value.trim() || null, video_length_seconds: Number(len.value),
      price: price.value ? { amount: Number(price.value), currency: currency.value.trim().toUpperCase() } : null };
    await withLoading(submit, async () => {
      clear(out).append(el('div', { class: 'card stack' }, el('div', { class: 'progress' }, el('div')), skeleton(5)));
      try {
        const { data } = await api.adCopy(body, { product_id: productSel.value || undefined }); if (!alive) return;
        clear(out).append(renderAdCopy(data.result)); toast('Ad copy ready', 'success', 2500);
      } catch (err) { if (!alive) return; clear(out).append(notice('Generation failed', errorText(err), 'error')); toast(errorText(err), 'error'); }
    }, 'Writing…');
  });
  out.append(emptyState('No ads yet', 'Describe a product to get hooks, a 9:16 video script, CTA and caption.'));
  root.append(el('div', { class: 'stack' }, form, out));
  return () => { alive = false; };
}

// Settings: Business (runtime-editable), Message templates (editor + live preview), System (read-only config).
import { api, errorText } from './api.js';
import { state } from './state.js';
import { el, txt, icon, field, selectEl, pill, notice, skeleton, button, withLoading, toast, copyBtn, tabsEl, confirmDialog, debounce, loadErrorNotice, LANGUAGES, languageLabel } from './ui.js';

function kv(rows) {
  const dl = el('dl', { class: 'kv' });
  rows.forEach(([k, v]) => dl.append(el('dt', null, k), el('dd', null, v)));
  return dl;
}
const onoff = (b) => pill(b ? 'on' : 'off', b ? 'green' : '');

/* ------------------------------------------------------------ Business */
const BIZ_FIELDS = [
  // [key, label, type, help, extra]
  ['shop_name', 'Shop name', 'text', 'Shown in customer messages as {shop}.'],
  ['currency', 'Currency', 'text', '3-letter code, e.g. MAD. Used in messages and profit.', { maxlength: 8 }],
  ['phone_country_code', 'Phone country code', 'text', 'Digits only, e.g. 212. Used to turn local numbers (06…) into WhatsApp numbers.', { maxlength: 4 }],
  ['default_language', 'Default message language', 'lang', 'Used when an order has no language of its own.'],
  ['followup_after_hours', 'Follow up after (hours)', 'int', 'No reply after this long and the order shows up as a follow-up. 1 to 168.', { min: 1, max: 168 }],
  ['max_contact_attempts', 'Max contact attempts', 'int', 'After this many messages, Today suggests marking the order “No answer”. 1 to 10.', { min: 1, max: 10 }],
  ['default_shipping_cost', 'Default shipping cost', 'num', 'What you pay the courier per shipped order. Orders and products can override it.', { min: 0 }],
  ['default_return_cost', 'Default return cost', 'num', 'Extra cost for each returned order (return shipping, repackaging…).', { min: 0 }],
  ['cod_fee_percent', 'Courier COD fee (%)', 'num', 'Courier’s cash-on-delivery fee as a percentage of delivered revenue. 0 if none.', { min: 0, max: 100 }],
  ['ship_reminder_hours', 'Ship reminder (hours)', 'int', 'A confirmed order that is still not shipped after this long appears in Today.', { min: 1, max: 720 }],
  ['risk_block_returns', 'Auto-flag after returns', 'int', 'This many returned or refused orders flags a phone number as high risk.', { min: 1, max: 20 }],
];

function businessTab(panel, isAlive) {
  panel.replaceChildren(el('div', { class: 'card' }, skeleton(6)));
  api.businessSettings().then((s) => {
    if (!isAlive()) return;
    const inputs = {};
    const grid = el('div', { class: 'set-grid' });
    BIZ_FIELDS.forEach(([k, label, type, help, extra = {}]) => {
      let inp;
      if (type === 'lang') inp = selectEl(LANGUAGES, s[k] || 'darija_latin');
      else if (type === 'text') inp = el('input', { type: 'text', dir: 'auto', value: s[k] ?? '', maxlength: extra.maxlength || 80 });
      else inp = el('input', { type: 'number', value: s[k] ?? '', min: extra.min, max: extra.max, step: type === 'int' ? '1' : '0.01' });
      inputs[k] = inp; grid.append(field(label, inp, help));
    });
    const save = button('Save settings', { kind: 'primary', type: 'submit' });
    const form = el('form', { class: 'card stack', novalidate: true }, el('div', { class: 'card-head', style: 'margin:0' }, el('div', null, el('h3', null, 'Business settings'), el('div', { class: 'sub' }, 'Changes apply immediately. No restart needed.'))), grid, el('div', { class: 'row end' }, save));
    form.addEventListener('submit', async (e) => {
      e.preventDefault(); const body = {};
      for (const [k, label, type, , extra = {}] of BIZ_FIELDS) {
        const raw = inputs[k].value.trim(); let v = raw;
        if (type === 'int' || type === 'num') {
          v = Number(raw.replace(',', '.'));
          if (raw === '' || !Number.isFinite(v) || (extra.min != null && v < extra.min) || (extra.max != null && v > extra.max) || (type === 'int' && !Number.isInteger(v))) { toast(`${label}: enter a ${type === 'int' ? 'whole ' : ''}number${extra.min != null ? ` from ${extra.min}` : ''}${extra.max != null ? ` to ${extra.max}` : ''}.`, 'error'); inputs[k].focus(); return; }
        } else if (!raw) { toast(`${label} can’t be empty.`, 'error'); inputs[k].focus(); return; }
        if (k === 'currency') v = String(v).toUpperCase();
        if (String(v) !== String(s[k] ?? '')) body[k] = v;
      }
      if (!Object.keys(body).length) { toast('Nothing changed.', '', 1800); return; }
      await withLoading(save, async () => { try { Object.assign(s, await api.saveBusinessSettings(body)); toast('Settings saved', 'success', 2200); } catch (err) { toast(errorText(err), 'error'); } }, 'Saving…');
    });
    panel.replaceChildren(form);
  }).catch((e) => { if (isAlive()) panel.replaceChildren(loadErrorNotice(e, 'Business settings', '/settings/business')); });
}

/* ------------------------------------------------------------ Templates */
const KINDS = [['confirmation', 'Confirmation'], ['followup', 'Follow-up'], ['shipped', 'Shipped'], ['delivery_day', 'Delivery day'], ['review_request', 'Review request']];
const LANG_SHORT = { darija_latin: 'DL', darija_arabic: 'DA', french: 'FR', english: 'EN', swahili: 'SW', arabic: 'AR' };
const PLACEHOLDERS = ['first_name', 'customer_name', 'product', 'quantity', 'total', 'currency', 'city', 'shop', 'order_id', 'courier', 'tracking_number'];

function templatesTab(panel, isAlive) {
  panel.replaceChildren(el('div', { class: 'card' }, skeleton(6)));
  let list = []; let kind = 'confirmation', lang = 'darija_latin';
  const keyOf = (k, l) => `${k}|${l}`;
  const get = (k, l) => list.find((t) => t.kind === k && t.language === l);

  const gridBox = el('div', { class: 'tpl-grid', role: 'group', 'aria-label': 'Template picker: kind by language' });
  const editor = el('div', { class: 'card stack' });
  panel.replaceChildren(el('div', { class: 'tpl-layout' }, el('div', { class: 'card stack sm' }, el('h3', null, 'Templates'), el('div', { class: 'small faint' }, 'Pick a kind and language. A dot marks a template you customised.'), gridBox,
    el('div', { class: 'small faint' }, LANGUAGES.map(([v, l]) => `${LANG_SHORT[v]} = ${l}`).join(' · '))), editor));

  function paintGrid() {
    gridBox.replaceChildren(el('span'), ...LANGUAGES.map(([v, l]) => el('span', { class: 'h', title: l }, LANG_SHORT[v])));
    KINDS.forEach(([k, kl]) => {
      gridBox.append(el('span', { class: 'rk' }, kl));
      LANGUAGES.forEach(([v, l]) => {
        const t = get(k, v); const custom = t && !t.is_default;
        gridBox.append(el('button', { type: 'button', class: 'tpl-cell', 'aria-pressed': String(k === kind && v === lang), 'aria-label': `${kl}, ${l}${custom ? ', customised' : ''}`, title: `${kl} · ${l}${custom ? ' (customised)' : ''}`, onClick: () => { kind = k; lang = v; paintGrid(); paintEditor(); } }, custom ? el('span', { class: 'cm' }) : null));
      });
    });
  }

  let previewTok = 0;
  function paintEditor() {
    const t = get(kind, lang); const kl = (KINDS.find((x) => x[0] === kind) || [0, kind])[1];
    if (!t) { editor.replaceChildren(notice('Template not found', `${kl} · ${languageLabel(lang)} is not in the list the server returned.`)); return; }
    const ta = el('textarea', { dir: 'auto', maxlength: 1000, rows: 7, 'aria-label': 'Template body' }); ta.value = t.body || '';
    const count = el('span', { class: 'small faint num' });
    const preview = el('div', { class: 'preview-bubble', dir: 'auto', 'aria-live': 'polite' }, 'Preview appears here…');
    const save = button('Save template', { kind: 'primary' }); const reset = button('Reset to default', { kind: 'ghost', disabled: !!t.is_default });
    const chips = el('div', { class: 'ph-chips' }, PLACEHOLDERS.map((p) => el('button', { type: 'button', class: 'ph-chip', title: `Insert {${p}}`, onClick: () => {
      const a = ta.selectionStart ?? ta.value.length, b = ta.selectionEnd ?? a; const ins = `{${p}}`;
      ta.setRangeText(ins, a, b, 'end'); ta.focus(); ta.dispatchEvent(new Event('input'));
    } }, `{${p}}`)));
    const dirty = () => ta.value !== (t.body || '');
    const paintState = () => { count.textContent = `${ta.value.length} / 1000`; save.disabled = !ta.value.trim() || !dirty(); };
    const doPreview = debounce(async () => {
      const my = ++previewTok;
      try { const r = await api.previewTemplate({ kind, language: lang, body: ta.value }); if (my !== previewTok || !isAlive()) return; preview.className = 'preview-bubble'; preview.textContent = r.text; }
      catch (e) { if (my !== previewTok || !isAlive()) return; preview.className = 'preview-bubble err'; preview.textContent = e.status === 404 ? 'Live preview is not available on this server yet.' : errorText(e); }
    }, 400);
    ta.addEventListener('input', () => { paintState(); doPreview(); }); paintState(); doPreview();
    save.addEventListener('click', () => withLoading(save, async () => {
      try { await api.saveTemplate(kind, lang, ta.value.trim()); toast('Template saved', 'success', 2000); await reload(); } catch (e) { toast(errorText(e), 'error'); }
    }, 'Saving…'));
    reset.addEventListener('click', async () => {
      if (!(await confirmDialog('Reset to default?', `Your custom ${kl} message in ${languageLabel(lang)} will be replaced by the built-in text.`, { confirmLabel: 'Reset' }))) return;
      await withLoading(reset, async () => { try { await api.resetTemplate(kind, lang); toast('Template reset', 'success', 2000); await reload(); } catch (e) { toast(errorText(e), 'error'); } });
    });
    editor.replaceChildren(el('div', { class: 'row between' }, el('div', null, el('h3', null, `${kl} · ${languageLabel(lang)}`)), t.is_default ? pill('Default text') : pill('Customised', 'amber')),
      el('div', { class: 'field' }, el('label', { for: 'tpl-body' }, 'Message'), (ta.id = 'tpl-body', ta), el('div', { class: 'row between' }, el('span', { class: 'hint' }, 'Placeholders in {braces} are filled from the order. Unknown ones are rejected.'), count)),
      el('div', { class: 'field' }, el('div', { class: 'label' }, 'Insert placeholder'), chips),
      el('div', { class: 'field' }, el('div', { class: 'label' }, 'Live preview (sample order)'), preview),
      el('div', { class: 'row end' }, reset, save));
  }
  async function reload() { try { list = await api.templates(); if (!isAlive()) return; paintGrid(); paintEditor(); } catch (e) { toast(errorText(e), 'error'); } }
  api.templates().then((l) => { if (!isAlive()) return; list = Array.isArray(l) ? l : (l.items || []); paintGrid(); paintEditor(); })
    .catch((e) => { if (isAlive()) panel.replaceChildren(loadErrorNotice(e, 'Message templates', '/settings/templates')); });
}

/* ------------------------------------------------------------ System */
function systemTab(panel, isAlive) {
  const cfgCard = el('div', { class: 'card' }, el('div', { class: 'card-head' }, el('h3', null, 'Server configuration')), skeleton(6));
  const healthCard = el('div', { class: 'card' }, el('div', { class: 'card-head' }, el('h3', null, 'Health')), skeleton(3));
  const env = '# .env\nANTHROPIC_API_KEY=sk-ant-...\n# optional, cheaper model:\nANTHROPIC_MODEL=claude-sonnet-5-5';
  const how = el('div', { class: 'card stack' }, el('h3', null, 'How to go live'),
    el('ol', { class: 'ul', style: 'padding-left:20px' },
      el('li', null, 'Open the ', el('code', null, '.env'), ' file in the project folder and add your Anthropic key.'),
      el('li', null, 'Optionally pick a cheaper model with ', el('code', null, 'ANTHROPIC_MODEL=claude-sonnet-5-5'), '.'),
      el('li', null, 'Restart the server with ', el('code', null, 'start.bat'), ' — the badge at the top turns green: LIVE.')),
    el('div', { class: 'codebox' }, env), el('div', null, copyBtn(env, 'Copy example')),
    el('h3', null, 'What the toggles mean'),
    el('dl', { class: 'kv' },
      el('dt', null, 'Auto-send'), el('dd', null, 'WHATSAPP_AUTO_SEND — when on, confident replies are sent without a human. Keep off until you trust the agent.'),
      el('dt', null, 'Confidence threshold'), el('dd', null, 'Replies below this confidence always go to the review inbox.'),
      el('dt', null, 'Auto-handle cancel'), el('dd', null, 'When off, any cancellation request is routed to a human instead of being processed automatically.')));
  panel.replaceChildren(el('div', { class: 'grid two' }, cfgCard, el('div', { class: 'stack' }, healthCard, how)));
  api.config().then((c) => {
    if (!isAlive()) return;
    cfgCard.replaceChildren(el('div', { class: 'card-head' }, el('h3', null, 'Server configuration')), kv([
      ['Version', c.version], ['Mode', pill(c.demo_mode ? 'Demo' : 'Live', c.demo_mode ? 'amber' : 'green')], ['LLM', c.llm_kind === 'fake' ? 'Sample answers (no API key)' : 'Real Claude'],
      ['Model', c.model || '—'], ['WhatsApp auto-send', onoff(c.whatsapp_auto_send)], ['Order confidence threshold', c.order_confidence_threshold != null ? `${(c.order_confidence_threshold * 100).toFixed(0)}%` : '—'],
      ['Auto-handle cancel', onoff(c.order_auto_handle_cancel)]]));
  }).catch((e) => { if (isAlive()) cfgCard.replaceChildren(el('div', { class: 'card-head' }, el('h3', null, 'Server configuration')), notice(e.status === 404 ? 'Configuration not available yet' : 'Could not load configuration', e.status === 404 ? 'The server does not provide /agents/config yet — update the backend.' : errorText(e), e.status === 404 ? '' : 'error')); });
  api.health().then((h) => {
    if (!isAlive()) return;
    healthCard.replaceChildren(el('div', { class: 'card-head' }, el('h3', null, 'Health')), kv(Object.entries(h || {}).map(([k, v]) => [k, typeof v === 'object' ? JSON.stringify(v) : String(v)])));
  }).catch((e) => { if (isAlive()) healthCard.replaceChildren(el('div', { class: 'card-head' }, el('h3', null, 'Health')), notice('Health check failed', errorText(e), 'error')); });
}

export function mount(root) {
  let alive = true; const isAlive = () => alive;
  const TAB_DEFS = [['business', 'Business', businessTab], ['templates', 'Message templates', templatesTab], ['system', 'System', systemTab]];
  const panel = el('div', { role: 'tabpanel', id: 'settings-panel', tabindex: 0 });
  const show = (id) => { const d = TAB_DEFS.find((x) => x[0] === id); panel.setAttribute('aria-labelledby', `tab-${id}`); d[2](panel, isAlive); };
  const tabs = tabsEl(TAB_DEFS.map(([v, l]) => [v, l]), 'business', show, { cls: 'stabs' });
  tabs.node.setAttribute('aria-label', 'Settings sections');
  root.append(el('div', { class: 'page-head' }, el('div', null, el('h2', null, 'Settings'), el('div', { class: 'muted' }, 'Your business rules, customer message templates and server status.'))), tabs.node, panel);
  show('business');
  return () => { alive = false; };
}

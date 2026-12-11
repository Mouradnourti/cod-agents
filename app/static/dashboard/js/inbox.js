import { api, errorText } from './api.js';
import { state, emitState } from './state.js';
import { el, txt, field, button, withLoading, toast, skeleton, emptyState, notice, pill, statusPill, timeAgo, maskPhone, fmtMoney, clear, statusKind } from './ui.js';
import { renderOrder, confidenceBar, INTENT_KIND } from './results.js';
import { openOrderById } from './orders.js';

const SAMPLES = [
  { label: 'Darija confirm', msg: 'ah safi, mrhba, confirmi liya talab dyali w 3tiw lblasa 3la 9bl ma yji livreur' },
  { label: 'French question', msg: 'Bonjour, est-ce que la livraison est gratuite et combien de jours ça prend ?' },
  { label: 'Cancel', msg: "Je n'en veux plus, annulez ma commande s'il vous plaît." },
  { label: 'Unclear', msg: 'hmm ok... mais demain peut-être?? ou pas' },
];

// Find the original customer message / order in the run's audit input (shape may be nested).
function findInput(o, depth = 0) {
  if (!o || typeof o !== 'object' || depth > 3) return null;
  if (typeof o.customer_message === 'string') return o;
  for (const v of Object.values(o)) { const f = findInput(v, depth + 1); if (f) return f; }
  return null;
}

export function mount(root) {
  let alive = true, tab = 'needs_review', selected = state.inboxSelect || null, composerRun = null; state.inboxSelect = null;
  const queue = el('div', { class: 'card flush' });
  const detail = el('div', { class: 'stack' });
  const composerBody = el('div', { class: 'stack' });

  /* ----- composer ----- */
  const f = {
    order_id: el('input', { type: 'text', value: 'ORD-1042' }), customer_name: el('input', { type: 'text', value: 'Youssef Amrani', dir: 'auto' }),
    phone: el('input', { type: 'text', value: '+212600112233' }), product_name: el('input', { type: 'text', value: 'LED galaxy projector', dir: 'auto' }),
    quantity: el('input', { type: 'number', min: 1, value: 1 }), amount: el('input', { type: 'number', min: 0, step: '0.01', value: 199 }),
    currency: el('input', { type: 'text', value: 'MAD', maxlength: 3 }), city: el('input', { type: 'text', value: 'Casablanca', dir: 'auto' }),
    address: el('input', { type: 'text', placeholder: 'optional', dir: 'auto' }),
    message: el('textarea', { dir: 'auto', placeholder: 'Customer message…' }),
    history: el('textarea', { dir: 'auto', placeholder: 'agent: Bonjour, confirmez-vous votre commande ?\ncustomer: …' }),
  };
  const send = button('Run agent on this message', { kind: 'primary', type: 'submit' });
  const result = el('div');
  const samples = el('div', { class: 'row' }, el('span', { class: 'small muted' }, 'Samples:'), ...SAMPLES.map((s) => button(s.label, { sm: true, onClick: () => { f.message.value = s.msg; f.message.focus(); } })));
  const cform = el('form', { class: 'stack', novalidate: true },
    el('div', { class: 'form-grid' }, field('Order ID', f.order_id), field('Customer name', f.customer_name), field('Phone', f.phone), field('Product', f.product_name),
      field('Quantity', f.quantity), field('Total', f.amount), field('Currency', f.currency), field('City', f.city), field('Address', f.address, null, 'full')),
    samples, field('Customer message', f.message, null), field('Conversation history (optional)', f.history, 'One line per turn, prefixed with "agent:" or "customer:"'), el('div', null, send));
  cform.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!f.message.value.trim()) { toast('Write or pick a customer message first.', 'error'); return; }
    const history = f.history.value.split('\n').map((l) => l.trim()).filter(Boolean).map((l) => {
      const m = /^(agent|customer)\s*:\s*(.*)$/i.exec(l); return m ? { role: m[1].toLowerCase(), text: m[2] } : { role: 'customer', text: l };
    }).filter((t) => t.text);
    const body = { customer_message: f.message.value.trim(), conversation_history: history,
      order: { order_id: f.order_id.value.trim(), customer_name: f.customer_name.value.trim(), phone: f.phone.value.trim(), product_name: f.product_name.value.trim(),
        quantity: Number(f.quantity.value) || 1, total_price: { amount: Number(f.amount.value) || 0, currency: f.currency.value.trim().toUpperCase() },
        delivery_city: f.city.value.trim(), delivery_address: f.address.value.trim() || null } };
    await withLoading(send, async () => {
      clear(result).append(skeleton(4));
      try {
        const { data } = await api.handleMessage(body); if (!alive) return;
        composerRun = data.run_id;
        clear(result).append(renderOrder(data.result, { threshold: state.config?.order_confidence_threshold }),
          el('div', { style: 'margin-top:8px' }, data.status === 'needs_review' ? button('Open in review queue', { kind: 'primary', onClick: () => { tab = 'needs_review'; selected = data.run_id; loadQueue(); loadDetail(data.run_id); } }) : null));
        loadQueue();
      } catch (err) { if (!alive) return; clear(result).append(notice('Agent run failed', errorText(err), 'error')); toast(errorText(err), 'error'); }
    }, 'Running…');
  });
  composerBody.append(cform, result);
  const composer = el('details', { class: 'card' }, el('summary', { style: 'cursor:pointer;font-weight:600' }, 'Test a message'), el('div', { style: 'margin-top:16px' }, composerBody));

  /* ----- queue ----- */
  const tabs = el('div', { class: 'tabs', role: 'tablist' });
  const paintTabs = () => { tabs.replaceChildren(...[['needs_review', 'Needs review'], ['all', 'All'], ['reviewed', 'Reviewed']].map(([k, l]) => el('button', { type: 'button', role: 'tab', 'aria-selected': String(tab === k), onClick: () => { tab = k; loadQueue(); } }, l))); };
  async function loadQueue() {
    paintTabs();
    queue.replaceChildren(el('div', { class: 'card-head' }, el('h3', null, 'WhatsApp replies')), tabs, el('div', { style: 'padding:16px' }, skeleton(4)));
    const p = { request_type: 'handle_whatsapp_message', limit: 50 }; if (tab !== 'all') p.status = tab;
    try {
      const page = await api.runs(p); if (!alive) return;
      if (tab === 'needs_review') { state.reviewCount = page.total; emitState(); }
      const list = el('div', { class: 'queue' });
      page.items.forEach((r) => list.append(el('button', { type: 'button', class: `q-item ${selected === r.run_id ? 'active' : ''}`, onClick: () => { selected = r.run_id; loadQueue(); loadDetail(r.run_id); } },
        el('div', { class: 'row between' }, txt('b', r.headline || 'WhatsApp reply'), statusPill(r.status)), el('span', { class: 'small faint' }, `${timeAgo(r.created_at)}${r.review_status ? ` · ${r.review_status}` : ''}`))));
      queue.replaceChildren(el('div', { class: 'card-head' }, el('h3', null, 'WhatsApp replies'), el('span', { class: 'small muted' }, `${page.total} total`)), tabs,
        page.items.length ? list : emptyState(tab === 'needs_review' ? 'Inbox zero' : 'Nothing here yet', tab === 'needs_review' ? 'No replies are waiting for a human. Use "Test a message" to create one.' : 'Run a test message to see conversations.'));
    } catch (err) {
      if (!alive) return;
      queue.replaceChildren(el('div', { class: 'card-head' }, el('h3', null, 'WhatsApp replies')), tabs, el('div', { style: 'padding:16px' }, notice(err.status === 404 ? 'Review queue unavailable' : 'Could not load the queue', err.status === 404 ? 'The server does not provide /agents/runs yet.' : errorText(err), err.status === 404 ? '' : 'error')));
    }
  }

  /* ----- detail ----- */
  async function loadDetail(id) {
    clear(detail).append(el('div', { class: 'card' }, skeleton(8)));
    const [runR, logR] = await Promise.allSettled([api.run(id), api.logs({ run_id: id, limit: 200 })]);
    if (!alive || selected !== id) return;
    if (runR.status === 'rejected') { clear(detail).append(notice('Could not load this conversation', errorText(runR.reason), 'error')); return; }
    const run = runR.value, res = run.result || {};
    let input = run.input ? findInput(run.input) : null;
    if (!input && logR.status === 'fulfilled') for (const l of [...logR.value.items].reverse()) { input = findInput(l.input); if (input) break; }
    const order = input?.order;
    const threshold = state.config?.order_confidence_threshold;
    const canReview = run.status === 'needs_review';
    const card = el('div', { class: 'card stack' });
    card.append(el('div', { class: 'row between' }, el('div', { class: 'row' }, pill(res.intent || 'unknown', INTENT_KIND[res.intent] || ''), pill(res.detected_language || '?'), statusPill(run.status), run.review_status ? pill(run.review_status, run.review_status === 'approved' ? 'green' : 'red') : null), el('span', { class: 'small faint' }, `Order ${res.order_id || ''}`)));
    if (order) card.append(el('div', { class: 'order-card' }, el('div', { class: 'row between' }, el('b', null, `Order ${order.order_id}`), el('span', { class: 'small muted' }, `${maskPhone(order.phone)}`)),
      el('div', { class: 'small' }, txt('span', `${order.quantity} × ${order.product_name}`), ' · ', el('b', { class: 'num' }, fmtMoney(order.total_price?.amount, order.total_price?.currency)), ' · ', txt('span', order.delivery_city || ''), order.customer_name ? [' · ', txt('span', order.customer_name)] : null)));
    if (run.order_id) {
      const ext = res.order_id || order?.order_id || '';
      card.append(el('div', { class: 'row' }, button(`Order #${ext || 'details'} →`, { sm: true, onClick: () => openOrderById(run.order_id, ext, { onChange: () => {} }) }),
        canReview ? el('span', { class: 'small muted' }, 'Approving this reply will update the order’s status.') : null));
    }
    const chat = el('div', { class: 'chat' });
    (input?.conversation_history || []).forEach((t) => chat.append(el('div', { class: `bubble ${t.role === 'agent' ? 'out' : 'in'}`, style: t.role === 'agent' ? 'width:auto' : '' }, el('div', { class: 'who' }, t.role === 'agent' ? 'Agent' : 'Customer'), txt('div', t.text))));
    if (input?.customer_message) chat.append(el('div', { class: 'bubble in' }, el('div', { class: 'who' }, 'Customer'), txt('div', input.customer_message)));
    else chat.append(el('div', { class: 'small muted' }, 'Original customer message is not available for this run.'));
    const ta = el('textarea', { dir: 'auto', rows: 4, maxlength: 1000, disabled: !canReview, 'aria-label': 'Reply to send' }); ta.value = run.review?.final_reply || res.draft_reply || '';
    chat.append(el('div', { class: 'bubble out' }, el('div', { class: 'who' }, canReview ? 'AI draft — edit before sending' : 'Reply'), ta));
    card.append(chat, confidenceBar(res.confidence, threshold));
    if ((res.review_reasons || []).length) { const ul = el('ul', { class: 'ul' }); res.review_reasons.forEach((x) => ul.append(txt('li', x))); card.append(el('div', null, el('h3', { style: 'margin-bottom:8px' }, 'Why this needs review'), ul)); }
    if (res.reasoning) card.append(el('div', null, el('h3', { style: 'margin-bottom:4px' }, 'Agent reasoning'), txt('p', res.reasoning, 'small muted')));
    if (run.review) card.append(el('div', { class: 'small muted' }, `Reviewed ${timeAgo(run.review.reviewed_at)} — ${run.review.action}${run.review.note ? `: ${run.review.note}` : ''}`));
    if (canReview) {
      const note = el('input', { type: 'text', placeholder: 'Optional note for the audit log', dir: 'auto' });
      const approve = button('Approve & send (mock)', { kind: 'primary' }), reject = button('Reject', { kind: 'danger' });
      const act = (action, btn) => async () => {
        const reply = ta.value.trim();
        if (action === 'approve' && (reply.length < 1 || reply.length > 1000)) { toast('The reply must be 1–1000 characters.', 'error'); return; }
        const body = { action, note: note.value.trim() || null };
        if (action === 'approve' && reply !== (res.draft_reply || '').trim()) body.final_reply = reply;
        approve.disabled = reject.disabled = true;
        try {
          await withLoading(btn, async () => { await api.review(id, body); }, action === 'approve' ? 'Sending…' : 'Rejecting…');
          toast(action === 'approve' ? 'Approved — mock message "sent" (not real WhatsApp)' : 'Reply rejected — nothing sent', 'success');
          loadQueue(); loadDetail(id);
        } catch (err) { toast(errorText(err), 'error'); approve.disabled = reject.disabled = false; }
      };
      approve.onclick = act('approve', approve); reject.onclick = act('reject', reject);
      card.append(field('Reviewer note', note), el('div', { class: 'row' }, approve, reject), el('div', { class: 'hint' }, 'Mock send — not connected to WhatsApp yet. Approving records the reply and simulates delivery.'));
    }
    clear(detail).append(card);
  }

  root.append(el('div', { class: 'inbox' }, el('div', { class: 'stack' }, composer, queue), detail));
  detail.append(el('div', { class: 'card' }, emptyState('Select a conversation', 'Pick a reply from the queue to review the AI draft, edit it and approve or reject.')));
  loadQueue();
  if (selected) loadDetail(selected);
  return () => { alive = false; };
}

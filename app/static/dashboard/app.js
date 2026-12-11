// Entry point: shell (collapsible sidebar, tab bar), hash router, theme, mode badge, command palette.
import { api } from './js/api.js';
import { state, onState, emitState, refreshOrderBadge } from './js/state.js';
import { el, clear, skeleton, notice, icon, closeDrawer, closeAllModals } from './js/ui.js';
import { initPalette, closePalette } from './js/palette.js';

const ROUTES = [
  // [id, label, loader, group, icon]
  ['today', 'Today', () => import('./js/today.js'), 'Work', 'today'],
  ['orders', 'Orders', () => import('./js/orders.js'), 'Work', 'orders'],
  ['inbox', 'WhatsApp Inbox', () => import('./js/inbox.js'), 'Work', 'inbox'],
  ['customers', 'Customers', () => import('./js/customers.js'), 'Work', 'customers'],
  ['overview', 'Overview', () => import('./js/overview.js'), 'Grow', 'overview'],
  ['products', 'Products', () => import('./js/products.js'), 'Grow', 'products'],
  ['profit', 'Profit', () => import('./js/profit.js'), 'Grow', 'profit'],
  ['research', 'Product Research', () => import('./js/research.js'), 'Grow', 'research'],
  ['ads', 'Ad Studio', () => import('./js/ads.js'), 'Grow', 'ads'],
  ['campaigns', 'Campaigns', () => import('./js/campaigns.js'), 'Grow', 'campaigns'],
  ['logs', 'Activity Log', () => import('./js/logs.js'), 'System', 'logs'],
  ['settings', 'Settings', () => import('./js/settings.js'), 'System', 'settings'],
];
const TABS = ['today', 'orders', 'inbox', 'products'];
const DEFAULT_ROUTE = 'today';

const store = { get(k) { try { return localStorage.getItem(k); } catch { return null; } }, set(k, v) { try { localStorage.setItem(k, v); } catch { /* ignore */ } } };
const appEl = document.getElementById('app');

/* ---------- theme ---------- */
const mq = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
const themeBtn = document.getElementById('theme-btn');
const applyTheme = (t) => { document.documentElement.dataset.theme = t; themeBtn.replaceChildren(icon(t === 'dark' ? 'sun' : 'moon', 18)); };
applyTheme(store.get('cod-theme') || (mq && mq.matches ? 'dark' : 'light'));
if (mq && mq.addEventListener) mq.addEventListener('change', (e) => { if (!store.get('cod-theme')) applyTheme(e.matches ? 'dark' : 'light'); });
export function toggleTheme() { const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'; applyTheme(next); store.set('cod-theme', next); }
themeBtn.addEventListener('click', toggleTheme);

/* ---------- sidebar collapse ---------- */
const collapseBtn = document.getElementById('collapse-btn');
const setCollapsed = (on) => {
  appEl.classList.toggle('collapsed', on); collapseBtn.setAttribute('aria-pressed', String(on));
  const label = on ? 'Expand sidebar' : 'Collapse sidebar'; collapseBtn.setAttribute('aria-label', label); collapseBtn.title = label;
  store.set('cod-sidebar', on ? 'collapsed' : 'open');
};
collapseBtn.replaceChildren(icon('chevronLeft', 18));
setCollapsed(store.get('cod-sidebar') === 'collapsed');
export function toggleSidebar() { setCollapsed(!appEl.classList.contains('collapsed')); }
collapseBtn.addEventListener('click', toggleSidebar);
const setNavOpen = (on) => { appEl.classList.toggle('nav-open', on); };
document.getElementById('side-scrim').addEventListener('click', () => setNavOpen(false));
document.getElementById('search-btn').querySelector('.st-icon').replaceChildren(icon('search', 16));
document.getElementById('search-btn').addEventListener('click', () => initPaletteOpen());
document.getElementById('skip').addEventListener('click', (e) => { e.preventDefault(); document.getElementById('view').focus(); });

/* ---------- nav + tab bar ---------- */
const nav = document.getElementById('nav');
let lastGroup = null;
ROUTES.forEach(([id, label, , group, ico]) => {
  if (group !== lastGroup) { nav.append(el('div', { class: 'nav-label', role: 'presentation' }, group)); lastGroup = group; }
  const a = el('a', { href: `#/${id}`, dataset: { route: id, tip: label }, 'data-tip': label }, icon(ico, 18), el('span', { class: 'nav-text' }, label));
  if (id === 'inbox') a.append(el('span', { class: 'badge hidden', id: 'inbox-badge', title: 'Replies waiting for your review' }));
  if (id === 'orders') a.append(el('span', { class: 'badge hidden', id: 'orders-badge', title: 'Orders to contact or awaiting a reply' }));
  nav.append(a);
});
const tabbar = document.getElementById('tabbar');
TABS.forEach((id) => {
  const r = ROUTES.find((x) => x[0] === id);
  const a = el('a', { href: `#/${id}`, dataset: { route: id } }, icon(r[4], 22), r[1].replace('WhatsApp ', ''));
  if (id === 'inbox') a.append(el('span', { class: 'badge hidden', id: 'tab-inbox-badge' }));
  if (id === 'orders') a.append(el('span', { class: 'badge hidden', id: 'tab-orders-badge' }));
  tabbar.append(a);
});
tabbar.append(el('button', { type: 'button', id: 'more-btn', 'aria-label': 'More pages', onClick: () => setNavOpen(!appEl.classList.contains('nav-open')) }, icon('more', 22), 'More'));
onState(() => {
  const set = (ids, n) => ids.forEach((i) => { const b = document.getElementById(i); if (b) { b.textContent = n; b.classList.toggle('hidden', !n); } });
  set(['inbox-badge', 'tab-inbox-badge'], state.reviewCount);
  set(['orders-badge', 'tab-orders-badge'], state.ordersPending);
});

/* ---------- mode badge ---------- */
function paintBadge() {
  const b = document.getElementById('mode-badge'); const c = state.config;
  b.className = 'pill mode-badge';
  if (!c) { b.textContent = state.configError ? 'Status unknown' : 'Connecting…'; b.title = state.configError || 'Waiting for the server'; return; }
  if (c.llm_kind === 'fake') { b.textContent = 'DEMO · sample answers'; b.classList.add('amber'); b.title = 'Demo mode with canned sample answers. No AI key is configured, nothing costs money and no real messages are sent.'; }
  else if (c.demo_mode) { b.textContent = 'DEMO · real Claude'; b.classList.add('amber'); b.title = 'Demo mode using the real Claude model. Data is stored in memory / demo state; WhatsApp sending is mocked.'; }
  else { b.textContent = `LIVE · ${c.model || 'Claude'}`; b.classList.add('green'); b.title = 'Live mode: real model and database.'; }
}
async function loadConfig() {
  try { state.config = await api.config(); state.configError = null; }
  catch (e) { state.config = null; state.configError = e.status === 404 ? '/agents/config not available (older backend)' : e.message; }
  paintBadge();
  document.getElementById('side-foot').textContent = state.config ? `v${state.config.version}` : '';
}

/* ---------- router ---------- */
const view = document.getElementById('view');
let cleanup = null, token = 0;
export function go(id) { location.hash = `#/${id}`; }
async function route() {
  const id = (location.hash.replace(/^#\/?/, '').split('?')[0]) || DEFAULT_ROUTE;
  const entry = ROUTES.find((r) => r[0] === id) || ROUTES[0];
  const my = ++token;
  if (cleanup) { try { cleanup(); } catch { /* ignore */ } cleanup = null; }
  closeDrawer(true); closeAllModals(); closePalette(); setNavOpen(false);
  document.querySelectorAll('[data-route]').forEach((a) => { if (a.dataset.route === entry[0]) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current'); });
  document.getElementById('page-title').textContent = entry[1];
  document.title = `${entry[1]} · COD Agents`;
  clear(view).append(skeleton(4));
  try {
    const mod = await entry[2]();
    if (my !== token) return;
    clear(view);
    if (state.configError && state.config == null && entry[0] === 'overview') view.append(notice('Running without server configuration', `${state.configError}. Some information may be missing.`));
    view.style.animation = 'none'; void view.offsetWidth; view.style.animation = '';
    cleanup = mod.mount(view) || null;
    window.scrollTo(0, 0);
  } catch (e) {
    if (my !== token) return;
    clear(view).append(notice('This page failed to load', e.message, 'error'));
    console.error(e);
  }
}
window.addEventListener('hashchange', route);

const paletteApi = initPalette({ routes: ROUTES.map(([id, label, , group, ico]) => ({ id, label, group, icon: ico })), go, toggleTheme, toggleSidebar });
function initPaletteOpen() { paletteApi.open(); }

(async () => {
  await loadConfig();
  route();
  refreshOrderBadge();
  api.runs({ request_type: 'handle_whatsapp_message', status: 'needs_review', limit: 1 }).then((p) => { state.reviewCount = p.total; emitState(); }).catch(() => {});
})();

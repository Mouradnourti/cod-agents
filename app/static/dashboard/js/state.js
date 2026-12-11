// Shared app state (config from /agents/config, may be absent while backend is older).
import { api } from './api.js';
export const state = { config: null, configError: null, health: null, reviewCount: null, ordersPending: null,
  adPrefill: null, researchPrefill: null, ordersFilter: null, inboxSelect: null };
const listeners = new Set();
export function onState(fn) { listeners.add(fn); return () => listeners.delete(fn); }
export function emitState() { listeners.forEach((f) => f()); }
// Orders nav badge = pending_contact + awaiting_reply (best effort; silent on 404).
export async function refreshOrderBadge() {
  try { const s = await api.orderStats(30); state.ordersPending = (s.pending_contact || 0) + (s.awaiting_reply || 0); }
  catch { state.ordersPending = null; }
  emitState();
}

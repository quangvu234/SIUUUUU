import {el,toast} from './shell.js';

export const guard = action => async (...args) => { try { await action(...args); } catch (error) { toast(error.message); } };
export function day(value, withTime = false) {
  const d = new Date(value);
  if (!value || Number.isNaN(d.getTime())) return '—';
  return d.toLocaleString('vi-VN', withTime ? {day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit'} : {day: '2-digit', month: '2-digit', year: 'numeric'});
}
export function empty(text) { return el('p', 'empty', text); }

/**
 * bannerStack.js — which of the top notices is on screen.
 *
 * Three notices can apply at once (no model key, papers missing from the
 * library, papers missing metadata). Stacked, they pushed every page down by
 * three rows. Only one row is shown now, and it says how many others are
 * waiting, so nothing is hidden without a count.
 *
 * Pure: no DOM. main.js applies the result.
 */

/** Most urgent first: a missing model key blocks work, the others do not. */
export const BANNER_ORDER = ['no-key-banner', 'citations-banner', 'metadata-banner'];

/**
 * @param {Iterable<string>} wanted  ids of the notices that currently apply
 * @param {number} cursor  how many times the reader asked for the next one
 * @returns {{shown: string|null, others: number, moreLabel: string}}
 *   `shown` is null when no notice applies. `moreLabel` is empty when the
 *   shown notice is the only one. Never throws.
 */
export function bannerStack(wanted, cursor = 0) {
  let set;
  try { set = new Set(wanted || []); } catch { set = new Set(); }
  const ids = BANNER_ORDER.filter((id) => set.has(id));
  if (ids.length === 0) return { shown: null, others: 0, moreLabel: '' };
  const n = ids.length;
  const step = Number.isFinite(Number(cursor)) ? Math.trunc(Number(cursor)) : 0;
  const shown = ids[((step % n) + n) % n];
  const others = n - 1;
  const moreLabel = others === 0
    ? ''
    : `${others} more notice${others === 1 ? '' : 's'}`;
  return { shown, others, moreLabel };
}

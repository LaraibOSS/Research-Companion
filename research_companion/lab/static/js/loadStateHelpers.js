/**
 * loadStateHelpers.js — what a page shows when its data could not be fetched.
 *
 * Pure and DOM-free so it is node-testable. A view keeps the error from its
 * fetch and renders this block INSTEAD of its empty state: "no gaps" and "the
 * gaps request failed" are different facts, and only one of them is about the
 * researcher's library.
 */

import { escapeHtml } from './format.js';

/** The reason, in words a researcher can act on. Empty when there is none. */
function _reason(error) {
  const msg = error && typeof error.message === 'string' ? error.message.trim() : '';
  if (!msg) return '';
  // fetch() rejects with a TypeError when nothing answered at all.
  if (error instanceof TypeError || /failed to fetch|networkerror|load failed/i.test(msg)) {
    return 'the Lab server did not answer';
  }
  return msg;
}

/**
 * @param {{what: string, error: any, stale?: boolean}} o
 *   what  — the thing that failed, as the start of a sentence ("Your gaps").
 *   stale — true when older data is still on screen.
 */
export function loadErrorText({ what, error, stale = false }) {
  const reason = _reason(error);
  const because = reason ? ` (${reason})` : '';
  if (stale) {
    return `${what} could not be refreshed${because}. What is shown may be out of date.`;
  }
  return `${what} could not be loaded${because}. `
    + 'Nothing is shown because the request failed, not because there is nothing to show.';
}

/**
 * The error block with a retry button (`.load-retry-btn`), or '' when there is
 * no error. Pass `failed: false` to state that explicitly.
 * @param {{what: string, error: any, stale?: boolean, note?: string, failed?: boolean}|null} o
 */
export function loadErrorHtml(o) {
  if (!o || o.failed === false) return '';
  const { stale = false, note = '' } = o;
  return `<div class="load-error${stale ? ' load-error--stale' : ''}" role="alert">
      <span class="load-error-text">${escapeHtml(loadErrorText(o))}${note ? ` ${escapeHtml(note)}` : ''}</span>
      <button type="button" class="btn btn-secondary btn-sm load-retry-btn">Try again</button>
    </div>`;
}

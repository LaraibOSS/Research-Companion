/**
 * focusTrap.js — keep keyboard focus inside an open dialog.
 *
 * The dialogs here say aria-modal="true", which tells a screen reader the
 * page behind is unavailable. Nothing enforced that: Tab walked out of the
 * dialog into the page behind it, and closing a dialog left focus nowhere.
 *
 *   const release = trapFocus(dialogEl, { initial: inputEl });
 *   ...
 *   release();   // on close: stops trapping and returns focus to where it was
 *
 * `tabTarget` and `isStrayFocus` are the pure decisions and are what the
 * tests cover.
 */

const _FOCUSABLE = [
  'a[href]', 'button:not([disabled])', 'input:not([disabled]):not([type="hidden"])',
  'select:not([disabled])', 'textarea:not([disabled])', '[tabindex]:not([tabindex="-1"])',
].join(',');

/**
 * Where Tab should go, given `count` focusable elements and the index of
 * the focused one (-1 when focus is not on any of them).
 *
 * @returns {number|null} the index to focus, or null to let the browser move
 *   focus normally. -1 means there is nothing to focus: stay on the dialog.
 */
export function tabTarget(count, current, backwards) {
  const n = Number.isInteger(count) && count > 0 ? count : 0;
  if (n === 0) return -1;
  const i = Number.isInteger(current) ? current : -1;
  if (i < 0 || i >= n) return backwards ? n - 1 : 0;
  if (backwards && i === 0) return n - 1;
  if (!backwards && i === n - 1) return 0;
  return null;
}

function _visible(el) {
  // offsetParent is null for display:none (and for position:fixed, which a
  // control inside a dialog is not). Hidden controls must not take a turn.
  return !!(el.offsetParent !== null || el.getClientRects().length);
}

/** The controls inside *container* that Tab can reach, in document order. */
export function focusableIn(container) {
  if (!container || typeof container.querySelectorAll !== 'function') return [];
  return [...container.querySelectorAll(_FOCUSABLE)].filter(_visible);
}

/**
 * Make Tab and Shift+Tab wrap inside *container*. Does not move focus: for a
 * panel that manages where focus starts and returns by itself.
 *
 * @returns {() => void} stop wrapping. Never throws.
 */
export function keepTabInside(container) {
  if (!container || typeof container.addEventListener !== 'function') return () => {};
  const onKeydown = (e) => {
    if (e.key !== 'Tab') return;
    const items = focusableIn(container);
    const target = tabTarget(items.length, items.indexOf(document.activeElement), e.shiftKey);
    if (target === null) return;
    e.preventDefault();
    if (target === -1) {
      if (!container.hasAttribute('tabindex')) container.setAttribute('tabindex', '-1');
      container.focus();
    } else {
      items[target].focus();
    }
  };
  container.addEventListener('keydown', onKeydown);
  return () => container.removeEventListener('keydown', onKeydown);
}

/**
 * Whether focus that has just landed somewhere must be brought back.
 *
 * Focus inside the panel is fine. So is focus inside another dialog: a
 * confirmation opened from the panel sits outside it and must keep focus.
 * Anything else is the page behind.
 */
export function isStrayFocus(insidePanel, insideOtherDialog) {
  return !insidePanel && !insideOtherDialog;
}

/**
 * Bring focus back when it lands outside *container*, for a panel with an
 * embedded frame. Wrapping Tab on keydown cannot hold such a panel: a key
 * pressed inside the frame is never seen here, so Tab on the frame's last
 * control walked out into the page behind. This watches where focus lands
 * instead, and leaves Tab inside the panel and the frame to the browser.
 *
 * @param {HTMLElement} container
 * @param {() => boolean} [isActive]  checked on every focus change; a panel
 *   that is mounted once and shown and hidden passes its own open flag
 * @returns {() => void} stop watching. Never throws.
 */
export function keepFocusInside(container, isActive = () => true) {
  if (!container || typeof container.contains !== 'function' || typeof document === 'undefined') return () => {};
  const onFocusIn = (e) => {
    let active = false;
    try { active = !!isActive(); } catch { active = false; }
    const target = e.target;
    if (!active || !target || typeof target.closest !== 'function') return;
    const dialog = target.closest('[aria-modal="true"], [role="dialog"], [role="alertdialog"]');
    if (!isStrayFocus(container.contains(target), !!dialog && dialog !== container)) return;
    const first = focusableIn(container)[0];
    if (first) {
      first.focus();
    } else {
      if (!container.hasAttribute('tabindex')) container.setAttribute('tabindex', '-1');
      container.focus();
    }
  };
  document.addEventListener('focusin', onFocusIn);
  return () => document.removeEventListener('focusin', onFocusIn);
}

/**
 * Trap Tab inside *container* and move focus into it.
 *
 * @param {HTMLElement} container  the dialog element
 * @param {{initial?: HTMLElement|null}} [opts]  what to focus first. Without
 *   it the first control is focused. If focus is already inside, it is left
 *   where it is.
 * @returns {() => void} release: stop trapping and return focus to the
 *   element that had it before, if that element is still on the page.
 *   Safe to call more than once. Never throws.
 */
export function trapFocus(container, opts = {}) {
  if (!container || typeof container.addEventListener !== 'function') return () => {};
  const before = document.activeElement;
  const stopKeeping = keepTabInside(container);

  if (!container.contains(document.activeElement)) {
    const first = (opts && opts.initial) || focusableIn(container)[0];
    if (first && typeof first.focus === 'function') {
      first.focus();
    } else {
      if (!container.hasAttribute('tabindex')) container.setAttribute('tabindex', '-1');
      container.focus();
    }
  }

  let released = false;
  return () => {
    if (released) return;
    released = true;
    stopKeeping();
    if (before && typeof before.focus === 'function' && document.contains(before)) {
      before.focus();
    }
  };
}

/**
 * agentIcons.js — one small line drawing for each agent on the Agents page,
 * so a card can be found by shape as well as by name. The drawings are fixed
 * strings written here; nothing from a paper or the server goes into them.
 *
 * An agent this file does not know gets the plain "agent" drawing, never a
 * drawing that belongs to another agent.
 */

const _svg = (body) =>
  `<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">${body}</svg>`;

const ICONS = {
  // Reader: an open book
  ingest: '<path d="M9 4.5C7.5 3.4 5.2 3 2.5 3.2v10.3c2.7-.2 5 .2 6.5 1.3 1.5-1.1 3.8-1.5 6.5-1.3V3.2c-2.7-.2-5 .2-6.5 1.3z"/><path d="M9 4.5v10.3"/>',
  // Literature scout: a magnifier
  priorart: '<circle cx="7.8" cy="7.8" r="4.8"/><path d="M11.4 11.4L15.5 15.5"/>',
  // Reference checker: a linked pair
  citation: '<path d="M7.5 10.5a3 3 0 0 0 4.2 0l2.5-2.5a3 3 0 0 0-4.2-4.2l-.9.9"/><path d="M10.5 7.5a3 3 0 0 0-4.2 0l-2.5 2.5a3 3 0 0 0 4.2 4.2l.9-.9"/>',
  // Statistics checker: bars
  statsoundness: '<path d="M3 15V9.5M7 15V5.5M11 15v-7M15 15V3"/>',
  // Results checker: a table with a tick
  results: '<rect x="2.5" y="3" width="13" height="12" rx="1.5"/><path d="M2.5 7h13M7 7v8"/><path d="M9.8 11.2l1.4 1.4 2.4-2.8"/>',
  // Overlap checker: two overlapping sheets
  overlap: '<rect x="2.5" y="2.5" width="9" height="9" rx="1.5"/><rect x="6.5" y="6.5" width="9" height="9" rx="1.5"/>',
  // Venue rules checker: a ruler
  compliance: '<rect x="2" y="6" width="14" height="6" rx="1"/><path d="M5 6v2.5M8 6v3.5M11 6v2.5M14 6v3.5"/>',
  // Reproducibility checker: a loop
  reproducibility: '<path d="M14.5 9a5.5 5.5 0 0 1-9.7 3.5"/><path d="M3.5 9a5.5 5.5 0 0 1 9.7-3.5"/><path d="M13.5 2.5v3h-3M4.5 15.5v-3h3"/>',
  // Declarations checker: a shield
  ethics: '<path d="M9 2.5l5.5 2v4.3c0 3.2-2.2 5.6-5.5 6.7-3.3-1.1-5.5-3.5-5.5-6.7V4.5L9 2.5z"/><path d="M6.8 9l1.6 1.6 2.9-3.2"/>',
  // Novelty assessor: a four-point star
  novelty: '<path d="M9 2.5l1.7 4.8 4.8 1.7-4.8 1.7L9 15.5l-1.7-4.8-4.8-1.7 4.8-1.7L9 2.5z"/>',
  // Citation stance reader: for and against
  citation_polarity: '<path d="M2.5 6.5h5M5 4v5"/><path d="M10.5 12h5"/><path d="M13 3.5L5 14.5"/>',
  // Theme mapper: a branching tree
  taxonomy: '<rect x="6.5" y="2" width="5" height="3.5" rx="1"/><rect x="2" y="12.5" width="5" height="3.5" rx="1"/><rect x="11" y="12.5" width="5" height="3.5" rx="1"/><path d="M9 5.5V9M4.5 12.5V9h9v3.5"/>',
  // Benchmark finder: a target
  benchmark: '<circle cx="9" cy="9" r="6.5"/><circle cx="9" cy="9" r="3.3"/><circle cx="9" cy="9" r=".6" fill="currentColor"/>',
  // Venue fit assessor: a map pin
  venuefit: '<path d="M9 16s5-4.7 5-8.5a5 5 0 0 0-10 0C4 11.3 9 16 9 16z"/><circle cx="9" cy="7.5" r="1.8"/>',
  // Problem statement refiner: a crosshair
  problem: '<circle cx="9" cy="9" r="5"/><path d="M9 1.5v3M9 13.5v3M1.5 9h3M13.5 9h3"/>',
  // New work watcher: a radar sweep
  tracker: '<path d="M9 9l4.5-4.5"/><path d="M15.5 9A6.5 6.5 0 1 1 9 2.5"/><path d="M12.5 9A3.5 3.5 0 1 1 9 5.5"/>',
  // Confidence scorer: a gauge
  confidence: '<path d="M2.5 12.5a6.5 6.5 0 0 1 13 0"/><path d="M9 12.5l3-4.5"/><circle cx="9" cy="12.5" r=".7" fill="currentColor"/>',
  // Triage: a sorted list
  severity: '<path d="M3 4.5h12M3 9h8M3 13.5h4"/><path d="M13.5 11v4.5M11.8 13.8l1.7 1.7 1.7-1.7"/>',
  // Rebuttal drafter: a reply arrow
  rebuttal: '<path d="M7 4.5L2.5 8.5 7 12.5"/><path d="M2.5 8.5h7.5a5 5 0 0 1 5 5v1"/>',
};

const FALLBACK = '<circle cx="9" cy="6" r="2.5"/><path d="M4 15c0-2.8 2.2-4.5 5-4.5s5 1.7 5 4.5"/>';

/** Names this file has a drawing for (used by the tests). */
export const KNOWN_AGENT_ICONS = Object.freeze(Object.keys(ICONS));

/**
 * @param {string} name — the agent's internal name, e.g. 'citation'
 * @returns {string} an inline SVG (a fixed string, safe to place in markup)
 */
export function agentIcon(name) {
  return _svg(Object.prototype.hasOwnProperty.call(ICONS, name) ? ICONS[name] : FALLBACK);
}

// Pure logic for the Agents page. The fixture is the real catalogue, generated
// by `research-companion agents --json` (see scripts/generate_agents_fixture.py),
// not hand-written rows.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const here = path.dirname(fileURLToPath(import.meta.url));
const {
  costLabel, expandSelection, groupByStage, lastResultLabel, needPhrase, refusalReasons, selectionSummary,
} = await import('../../research_companion/lab/static/js/agentsHelpers.js');

const AGENTS = JSON.parse(readFileSync(path.join(here, 'fixtures_agents.json'), 'utf8')).agents;
const titleOf = (name) => AGENTS.find((a) => a.name === name).title;

test('groups follow the stage order and lose no agent', () => {
  const groups = groupByStage(AGENTS);
  assert.deepEqual(groups.map((g) => g.stage),
    ['prepare', 'check', 'position', 'prioritise', 'respond']);
  assert.equal(groups.reduce((n, g) => n + g.agents.length, 0), AGENTS.length);
  assert.equal(groups[1].heading, 'Check the paper');
});

test('dependencies are added and named', () => {
  const s = selectionSummary(AGENTS, ['novelty'], { paperId: 'p', modelConfigured: true });
  assert.ok(s.willRun.includes('ingest') && s.willRun.includes('priorart'));
  assert.deepEqual([...s.added].sort(), [titleOf('ingest'), titleOf('priorart')].sort());
  assert.equal(s.usesModel, true);
  assert.match(s.costLine, /paid/);
  assert.equal(s.canRun, true);
});

test('a free selection says it is free', () => {
  const s = selectionSummary(AGENTS, ['statsoundness'], { paperId: 'p', modelConfigured: false });
  assert.equal(s.usesModel, false);
  assert.equal(s.canRun, true);
  assert.match(s.costLine, /^Free/);
});

test('every blocker is listed before the click', () => {
  const s = selectionSummary(AGENTS, ['novelty', 'compliance', 'problem'],
    { paperId: '', modelConfigured: false, inputs: {} });
  assert.equal(s.canRun, false);
  const text = s.blockers.join(' ');
  assert.match(text, /Choose a paper/);
  assert.match(text, /needs a venue/);
  assert.match(text, /needs a problem statement/);
  assert.match(text, /no model is set up/);
});

test('supplied inputs clear their blockers', () => {
  const s = selectionSummary(AGENTS, ['compliance', 'problem'], {
    paperId: 'p', modelConfigured: true,
    inputs: { venue: 'neurips', problem_statement: 'We study X.' },
  });
  assert.deepEqual(s.blockers, []);
  assert.deepEqual([...s.needs].sort(), ['problem statement', 'venue']);
});

// No agent in the real catalogue is command-line only any more (the rebuttal
// drafter was, until the Lab could take reviewer comments). The block must
// still work for the next one, so this uses a made-up agent.
test('an agent only the command line can run is blocked, not silently dropped', () => {
  const cliOnly = { name: 'x', title: 'X agent', cost: 'free', needs: [],
    depends_on: [], runnable_here: false };
  const s = selectionSummary([cliOnly], ['x'], { paperId: 'p' });
  assert.equal(s.canRun, false);
  assert.match(s.blockers.join(' '), /command line/);
});

test('the rebuttal drafter asks for reviewer comments, with no stray article', () => {
  const blocked = selectionSummary(AGENTS, ['rebuttal'], { paperId: 'p', modelConfigured: true });
  assert.ok(blocked.blockers.includes('Rebuttal drafter needs reviewer comments.'));
  assert.doesNotMatch(blocked.blockers.join(' '), /command line/);
  const ready = selectionSummary(AGENTS, ['rebuttal'],
    { paperId: 'p', modelConfigured: true, inputs: { reviews_text: 'Reviewer 1: ...' } });
  assert.equal(ready.canRun, true);
  assert.equal(ready.usesModel, true);
  assert.equal(ready.costLine, 'Makes paid calls to your model provider.');
});

test('needPhrase: an article for a singular need, none for a plural one', () => {
  assert.equal(needPhrase('venue'), 'a venue');
  assert.equal(needPhrase('results folder'), 'a results folder');
  assert.equal(needPhrase('reviewer comments'), 'reviewer comments');
});

test('an empty selection cannot run', () => {
  assert.equal(selectionSummary(AGENTS, [], { paperId: 'p' }).canRun, false);
});

test('expandSelection ignores unknown names', () => {
  assert.deepEqual([...expandSelection(AGENTS, ['nope'])], []);
});

test('an unknown cost is never shown as free', () => {
  assert.equal(costLabel('free').text, 'Free');
  assert.equal(costLabel('model').tone, 'warn');
  assert.notEqual(costLabel('mystery').text, 'Free');
});

test('last results', () => {
  assert.equal(lastResultLabel(undefined).text, 'Not run yet');
  // Was 'ok': every finished check was green, problems or not. The server
  // now sends the tone; without one, a finished check is neutral, never green.
  assert.equal(lastResultLabel({ state: 'done' }).tone, 'info');
  const failed = lastResultLabel({ state: 'failed', error: ' timed out ' });
  assert.equal(failed.tone, 'fail');
  assert.equal(failed.detail, 'timed out');
});

test('a refusal lists every reason the server gave', () => {
  const err = new Error('x');
  err.detail = { problems: ['a', 'b'] };
  assert.deepEqual(refusalReasons(err), ['a', 'b']);
  assert.deepEqual(refusalReasons(new Error('plain')), ['plain']);
  assert.equal(refusalReasons(null).length, 1);
});

test('a finished agent shows what it found, not just "Done"', () => {
  assert.equal(lastResultLabel({ state: 'done', headline: '3 found, 0 not found, of 3 references.' }).text,
    '3 found, 0 not found, of 3 references.');
  assert.equal(lastResultLabel({ state: 'done', headline: null }).text, 'Done');
});

test('a finished check takes its colour from the server', () => {
  for (const tone of ['ok', 'warn', 'fail', 'info']) {
    assert.equal(lastResultLabel({ state: 'done', tone }).tone, tone);
  }
});

test('an unknown tone on a finished check is neutral, never green', () => {
  assert.equal(lastResultLabel({ state: 'done', tone: 'sparkly' }).tone, 'info');
  assert.equal(lastResultLabel({ state: 'done', tone: null }).tone, 'info');
});

// The results checker reads a folder the researcher names. Without the
// folder the run is blocked with a plain reason; with it, it is a free run.
test('the results checker asks for a results folder and is free', () => {
  const blocked = selectionSummary(AGENTS, ['results'], { paperId: 'p' });
  assert.ok(blocked.needs.includes('results folder'));
  assert.ok(blocked.blockers.includes('Results checker needs a results folder.'));
  assert.equal(blocked.canRun, false);

  const ready = selectionSummary(AGENTS, ['results'],
    { paperId: 'p', inputs: { results_folder: 'C:/runs' } });
  assert.deepEqual(ready.blockers, []);
  assert.equal(ready.canRun, true);
  assert.equal(ready.usesModel, false);
  assert.equal(ready.usesNetwork, false);
});

// ---------------------------------------------------------------------------
// Correcting the split of reviewer comments before a paid run
// ---------------------------------------------------------------------------

const {
  concernsFromSplit, setConcernText, removeConcern, mergeConcernUp,
  addConcernAfter, sendableConcerns, concernsLine,
} = await import('../../research_companion/lab/static/js/agentsHelpers.js');

const SPLIT = [
  { reviewer: 'R1', text: 'The baselines are weak.' },
  { reviewer: 'R1', text: 'In particular no tuned transformer is compared.' },
  { reviewer: 'R2', text: 'Figure 3 has no error bars.' },
];

test('concernsFromSplit keeps reviewer and text and drops anything unreadable', () => {
  assert.deepEqual(concernsFromSplit([...SPLIT, null, 'x']), SPLIT);
  assert.deepEqual(concernsFromSplit(undefined), []);
  assert.deepEqual(concernsFromSplit([{ text: 'No reviewer given.' }]),
    [{ reviewer: 'R1', text: 'No reviewer given.' }]);
});

test('mergeConcernUp joins a concern onto the one above and keeps its reviewer', () => {
  assert.deepEqual(mergeConcernUp(SPLIT, 1), [
    { reviewer: 'R1', text: 'The baselines are weak. In particular no tuned transformer is compared.' },
    { reviewer: 'R2', text: 'Figure 3 has no error bars.' },
  ]);
  assert.deepEqual(mergeConcernUp(SPLIT, 0), SPLIT, 'the first concern has nothing above it');
  assert.equal(SPLIT.length, 3, 'the list given is not changed');
});

test('removeConcern, setConcernText and addConcernAfter return new lists', () => {
  assert.deepEqual(removeConcern(SPLIT, 0).map((c) => c.reviewer), ['R1', 'R2']);
  assert.equal(setConcernText(SPLIT, 2, 'Edited.')[2].text, 'Edited.');
  assert.equal(SPLIT[2].text, 'Figure 3 has no error bars.');
  const added = addConcernAfter(SPLIT, 2);
  assert.deepEqual(added[3], { reviewer: 'R2', text: '' });
});

test('sendableConcerns trims and leaves blank concerns out', () => {
  const list = [...SPLIT, { reviewer: 'R2', text: '   ' }, { reviewer: 'R3', text: '  Typo on page 2. ' }];
  assert.deepEqual(sendableConcerns(list).map((c) => c.text),
    ['The baselines are weak.', 'In particular no tuned transformer is compared.',
     'Figure 3 has no error bars.', 'Typo on page 2.']);
});

test('concernsLine states the count and the model calls it costs', () => {
  assert.equal(concernsLine(SPLIT), '3 concerns will each get a reply: 6 model calls.');
  assert.equal(concernsLine([SPLIT[0]]), '1 concern will each get a reply: 2 model calls.');
  assert.equal(concernsLine([{ reviewer: 'R1', text: ' ' }]),
    'No concerns left, so there is nothing to reply to.');
});

// --- a free agent that needs a paid one to run first --------------------------------
//
// Row shapes are what GET /api/agents returns (agents.catalog.catalog()).

const { agentCost } = await import('../../research_companion/lab/static/js/agentsHelpers.js');

test('a free agent that runs after a paid one is not badged Free', () => {
  const cost = agentCost({ cost: 'free', runs_after_paid: ['Novelty assessor'], runs_after_online: ['Reference checker'] });
  assert.equal(cost.text, 'Needs a paid check');
  assert.equal(cost.tone, 'warn');
  assert.equal(cost.hint,
    'Free itself, but it runs after Novelty assessor, which makes paid calls to your model provider.');
});

test('a free agent that runs after an online one is badged as going online', () => {
  const cost = agentCost({ cost: 'free', runs_after_paid: [], runs_after_online: ['Literature scout'] });
  assert.equal(cost.text, 'Free, online');
  assert.match(cost.hint, /after Literature scout/);
});

test('an agent with nothing costly before it keeps its own badge', () => {
  assert.equal(agentCost({ cost: 'free', runs_after_paid: [], runs_after_online: [] }).text, 'Free');
  assert.equal(agentCost({ cost: 'model', runs_after_paid: ['Novelty assessor'] }).text, 'Uses your model');
  assert.equal(agentCost({ cost: 'network' }).text, 'Free, online');
});

test('an agent row from an older server, or no row, never reads as free by accident', () => {
  assert.equal(agentCost({ cost: 'free' }).text, 'Free');
  assert.equal(agentCost(null).text, 'Cost unknown');
  assert.equal(agentCost({ cost: 'something-new', runs_after_paid: [] }).text, 'Cost unknown');
});

test('several paid prerequisites are all named', () => {
  const cost = agentCost({ cost: 'free', runs_after_paid: ['A', 'B', 'C'] });
  assert.match(cost.hint, /after A, B and C, which/);
});

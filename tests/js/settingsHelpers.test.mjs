/**
 * settingsHelpers.test.mjs — Unit tests for settingsHelpers.js pure functions.
 * Run: node --test tests/js/settingsHelpers.test.mjs
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, '..', '..');
const { buildSettingsPatch, validateSettings, providerFields, isHttpUrlOrEmpty } = await import(
  pathToFileURL(path.join(repoRoot, 'research_companion', 'lab', 'static', 'js', 'settingsHelpers.js')).href
);

// ---- buildSettingsPatch ----

test('buildSettingsPatch returns empty object when nothing changed', () => {
  const original = { provider: 'anthropic', model: 'claude-3-5-sonnet', theme: 'dark', accent: 'blue', density: 'comfortable', k_sections: 6, char_budget: 8000 };
  const formState = { ...original, anthropic_api_key: '', openai_api_key: '', hf_token: '' };
  const patch = buildSettingsPatch(formState, original);
  assert.deepEqual(patch, {});
});

test('buildSettingsPatch includes only changed non-secret fields', () => {
  const original = { provider: 'anthropic', theme: 'dark', accent: 'blue', density: 'comfortable', k_sections: 6, char_budget: 8000 };
  const formState = { provider: 'openai', theme: 'dark', accent: 'blue', density: 'comfortable', k_sections: 6, char_budget: 8000, anthropic_api_key: '', openai_api_key: '', hf_token: '' };
  const patch = buildSettingsPatch(formState, original);
  assert.equal(patch.provider, 'openai');
  assert.ok(!('theme' in patch), 'unchanged theme should not be in patch');
});

test('buildSettingsPatch omits empty-string secret fields', () => {
  const original = { provider: 'anthropic' };
  const formState = { provider: 'anthropic', anthropic_api_key: '', openai_api_key: '', hf_token: '' };
  const patch = buildSettingsPatch(formState, original);
  assert.ok(!('keys' in patch), 'empty secrets should not produce a keys block');
});

test('buildSettingsPatch includes non-empty secret fields in keys block', () => {
  const original = { provider: 'anthropic' };
  const formState = { provider: 'anthropic', anthropic_api_key: 'sk-abc123', openai_api_key: '', hf_token: '' };
  const patch = buildSettingsPatch(formState, original);
  assert.ok('keys' in patch, 'keys block should exist');
  assert.equal(patch.keys.anthropic_api_key, 'sk-abc123');
  assert.ok(!('openai_api_key' in patch.keys), 'empty openai key should not appear');
});

test('buildSettingsPatch includes explicit null for clear action', () => {
  // formState encodes "clear this key" as the special sentinel null
  const original = { provider: 'anthropic' };
  const formState = { provider: 'anthropic', anthropic_api_key: null, openai_api_key: '', hf_token: '' };
  const patch = buildSettingsPatch(formState, original);
  assert.ok('keys' in patch, 'keys block should exist for explicit null');
  assert.strictEqual(patch.keys.anthropic_api_key, null);
});

test('buildSettingsPatch detects theme change', () => {
  const original = { theme: 'dark', accent: 'blue', density: 'comfortable' };
  const formState = { theme: 'light', accent: 'blue', density: 'comfortable', anthropic_api_key: '', openai_api_key: '', hf_token: '' };
  const patch = buildSettingsPatch(formState, original);
  assert.equal(patch.theme, 'light');
  assert.ok(!('accent' in patch));
  assert.ok(!('density' in patch));
});

// ---- validateSettings ----

test('validateSettings returns [] for valid patch', () => {
  const errors = validateSettings({ k_sections: 10, char_budget: 5000 });
  assert.deepEqual(errors, []);
});

test('validateSettings catches k_sections below 1', () => {
  const errors = validateSettings({ k_sections: 0 });
  assert.ok(errors.length > 0, 'should have error');
  assert.ok(errors[0].includes('k_sections'));
});

test('validateSettings catches k_sections above 20', () => {
  const errors = validateSettings({ k_sections: 21 });
  assert.ok(errors.length > 0);
  assert.ok(errors[0].includes('k_sections'));
});

test('validateSettings catches char_budget below 1000', () => {
  const errors = validateSettings({ char_budget: 500 });
  assert.ok(errors.length > 0);
  assert.ok(errors[0].includes('char_budget'));
});

test('validateSettings catches char_budget above 50000', () => {
  const errors = validateSettings({ char_budget: 60000 });
  assert.ok(errors.length > 0);
  assert.ok(errors[0].includes('char_budget'));
});

test('validateSettings returns [] for empty patch', () => {
  const errors = validateSettings({});
  assert.deepEqual(errors, []);
});

test('buildSettingsPatch carries downloads_dir', () => {
  // Spec 7.6: one setting, detected, shown, EDITABLE. Missing from
  // REGULAR_FIELDS it was silently dropped from every PUT.
  const patch = buildSettingsPatch(
    { downloads_dir: 'D:/Downloads', anthropic_api_key: '', openai_api_key: '', hf_token: '' },
    { downloads_dir: '' });
  assert.deepEqual(patch, { downloads_dir: 'D:/Downloads' });
});

test('buildSettingsPatch carries the self-hosted model fields', () => {
  // Missing from REGULAR_FIELDS/SECRET_FIELDS, they would be dropped from every PUT.
  const patch = buildSettingsPatch(
    { provider: 'ollama', model: 'llama3.1:8b', base_url: 'http://localhost:8000/v1',
      ollama_url: 'http://gpu:11434', ollama_num_ctx: 32768,
      openai_compatible_api_key: 'sk-local', anthropic_api_key: '', openai_api_key: '', hf_token: '' },
    { provider: 'anthropic', model: null, base_url: '', ollama_url: '', ollama_num_ctx: 16384 });
  assert.deepEqual(patch, {
    provider: 'ollama', model: 'llama3.1:8b', base_url: 'http://localhost:8000/v1',
    ollama_url: 'http://gpu:11434', ollama_num_ctx: 32768,
    keys: { openai_compatible_api_key: 'sk-local' },
  });
});

test('buildSettingsPatch omits an empty optional server key', () => {
  const patch = buildSettingsPatch(
    { provider: 'openai_compatible', openai_compatible_api_key: '' },
    { provider: 'openai_compatible' });
  assert.deepEqual(patch, {});
});

test('providerFields shows only what each provider uses', () => {
  assert.deepEqual(providerFields('anthropic'), {
    anthropicKey: true, openaiKey: false, baseUrl: false, compatKey: false,
    ollamaUrl: false, ollamaNumCtx: false, modelRequired: false });
  assert.equal(providerFields('openai').openaiKey, true);
  const ollama = providerFields('ollama');
  assert.ok(ollama.ollamaUrl && ollama.ollamaNumCtx && ollama.modelRequired);
  assert.ok(!ollama.anthropicKey && !ollama.openaiKey && !ollama.compatKey);
  const compat = providerFields('openai_compatible');
  assert.ok(compat.baseUrl && compat.compatKey && compat.modelRequired && !compat.ollamaUrl);
});

test('validateSettings checks the context length and URLs', () => {
  assert.deepEqual(validateSettings({ ollama_num_ctx: 16384, ollama_url: '', base_url: 'https://x/v1' }), []);
  assert.equal(validateSettings({ ollama_num_ctx: 1024 }).length, 1);
  assert.equal(validateSettings({ ollama_num_ctx: 4096.5 }).length, 1);
  assert.equal(validateSettings({ base_url: 'localhost:8000' }).length, 1);
  assert.equal(validateSettings({ ollama_url: 'ftp://h' }).length, 1);
  assert.ok(isHttpUrlOrEmpty('') && !isHttpUrlOrEmpty('http://'));
});

test('buildSettingsPatch sends a typed OpenAlex key in the keys block', () => {
  const original = { provider: 'anthropic' };
  const formState = { provider: 'anthropic', anthropic_api_key: '', openai_api_key: '', hf_token: '', openalex_api_key: 'oa-key' };
  const patch = buildSettingsPatch(formState, original);
  assert.deepEqual(patch.keys, { openalex_api_key: 'oa-key' });
});

test('buildSettingsPatch leaves a blank OpenAlex key alone', () => {
  const original = { provider: 'anthropic' };
  const formState = { provider: 'anthropic', anthropic_api_key: '', openai_api_key: '', hf_token: '', openalex_api_key: '' };
  assert.deepEqual(buildSettingsPatch(formState, original), {});
});

test('buildSettingsPatch sends a typed Semantic Scholar key in the keys block', () => {
  const original = { provider: 'anthropic' };
  const formState = { provider: 'anthropic', openalex_api_key: '', s2_api_key: 's2-key' };
  assert.deepEqual(buildSettingsPatch(formState, original).keys, { s2_api_key: 's2-key' });
});

test('buildSettingsPatch leaves a blank Semantic Scholar key alone', () => {
  const original = { provider: 'anthropic' };
  const formState = { provider: 'anthropic', openalex_api_key: '', s2_api_key: '' };
  assert.deepEqual(buildSettingsPatch(formState, original), {});
});

test('buildSettingsPatch sends a typed NCBI key in the keys block', () => {
  const original = { provider: 'anthropic' };
  const formState = { provider: 'anthropic', ncbi_api_key: 'ncbi-key' };
  assert.deepEqual(buildSettingsPatch(formState, original).keys, { ncbi_api_key: 'ncbi-key' });
});

test('buildSettingsPatch leaves a blank NCBI key alone', () => {
  const original = { provider: 'anthropic' };
  const formState = { provider: 'anthropic', ncbi_api_key: '' };
  assert.deepEqual(buildSettingsPatch(formState, original), {});
});

// The reworded-passage (paraphrase) overlap check had no control in Settings:
// it could only be switched on by editing the settings file by hand.
test('the reworded-passage threshold is saved when it changes', () => {
  assert.deepEqual(
    buildSettingsPatch({ semantic_overlap_threshold: 0.9 }, { semantic_overlap_threshold: 0.83 }),
    { semantic_overlap_threshold: 0.9 });
  assert.deepEqual(
    buildSettingsPatch({ semantic_overlap_threshold: 0.83 }, { semantic_overlap_threshold: 0.83 }),
    {});
});

test('the reworded-passage threshold must be a number from 0 to 1', () => {
  assert.deepEqual(validateSettings({ semantic_overlap_threshold: 0.83 }), []);
  assert.deepEqual(validateSettings({ semantic_overlap_threshold: 0 }), []);
  assert.deepEqual(validateSettings({ semantic_overlap_threshold: 1 }), []);
  assert.deepEqual(validateSettings({ semantic_overlap_threshold: 1.5 }),
    ['Similarity threshold must be a number between 0 and 1 (got 1.5)']);
  assert.equal(validateSettings({ semantic_overlap_threshold: -0.1 }).length, 1);
  assert.equal(validateSettings({ semantic_overlap_threshold: NaN }).length, 1);
});

// The remaining settings with no control: the embedding model, the
// command-line readiness summary, and the paid tools other programs may call.
test('the cost cap for other programs must be a number from 0 to 100', () => {
  assert.deepEqual(validateSettings({ mcp_cost_cap_usd: 1 }), []);
  assert.deepEqual(validateSettings({ mcp_cost_cap_usd: 0 }), []);
  assert.deepEqual(validateSettings({ mcp_cost_cap_usd: 100 }), []);
  assert.deepEqual(validateSettings({ mcp_cost_cap_usd: 150 }),
    ['Cost cap must be a number between 0 and 100 (got 150)']);
  assert.equal(validateSettings({ mcp_cost_cap_usd: -1 }).length, 1);
  assert.equal(validateSettings({ mcp_cost_cap_usd: NaN }).length, 1);
});

test('the cost cap and the embedding model are saved when they change', () => {
  assert.deepEqual(
    buildSettingsPatch({ mcp_cost_cap_usd: 2.5, embed_model: 'org/model' },
      { mcp_cost_cap_usd: 1, embed_model: 'sentence-transformers/all-MiniLM-L6-v2' }),
    { mcp_cost_cap_usd: 2.5, embed_model: 'org/model' });
  assert.deepEqual(
    buildSettingsPatch({ mcp_cost_cap_usd: 1 }, { mcp_cost_cap_usd: 1 }), {});
});

// Open models and Gemini work through the OpenAI-compatible provider. The
// presets only fill the address, so each must be one the provider accepts.
test('every preset has an address the settings check accepts', async () => {
  const H = await import('../../research_companion/lab/static/js/settingsHelpers.js');
  assert.ok(H.COMPATIBLE_PRESETS.length >= 4);
  const keys = new Set();
  for (const p of H.COMPATIBLE_PRESETS) {
    assert.ok(p.label && p.hint, p.key);
    assert.ok(!keys.has(p.key), `duplicate preset ${p.key}`);
    keys.add(p.key);
    const u = new URL(p.url);
    assert.ok(u.protocol === 'https:' || u.hostname === 'localhost', `${p.key} must be https or local`);
    assert.deepEqual(H.validateSettings({ provider: 'openai_compatible', model: 'm', base_url: p.url }), [], p.key);
  }
  assert.equal(H.compatiblePreset('gemini').url, 'https://generativelanguage.googleapis.com/v1beta/openai/');
  assert.equal(H.compatiblePreset('nope'), null);
});

test('a local preset says no key is needed and a hosted one says which key', async () => {
  const H = await import('../../research_companion/lab/static/js/settingsHelpers.js');
  assert.match(H.compatiblePreset('lmstudio').hint, /No key needed/);
  assert.match(H.compatiblePreset('gemini').hint, /Gemini API key/);
});

// Matching passages by meaning: the box must never read as "ready" when
// nothing can embed a question, and every count carries its denominator.
test('meaningModel: off says words only and offers no button', async () => {
  const { meaningModel } = await import('../../research_companion/lab/static/js/settingsHelpers.js');
  const m = meaningModel({ enabled: false, backend: 'none', with_text: 4, ready: 0, not_ready: 4 }, null);
  assert.deepEqual(m, { lines: ['Passages are matched by their words only.'], button: '' });
  assert.deepEqual(meaningModel(null, null), { lines: [], button: '' });
});

test('meaningModel: counts ready papers of those with text and offers to prepare the rest', async () => {
  const { meaningModel } = await import('../../research_companion/lab/static/js/settingsHelpers.js');
  const m = meaningModel({ enabled: true, backend: 'local', model: 'm/x', with_text: 16, ready: 12,
    not_ready: 4, no_text: 1 }, null);
  assert.equal(m.lines[0], '12 of 16 papers are ready for the model m/x.');
  assert.match(m.lines[1], /other 4 are matched by words only until prepared/);
  assert.match(m.lines[2], /1 more has details only and cannot be matched/);
  assert.equal(m.button, 'Prepare 4 papers');
  const done = meaningModel({ enabled: true, backend: 'local', model: 'm/x', with_text: 1, ready: 1, not_ready: 0 }, null);
  assert.equal(done.button, '');
  assert.equal(done.lines[0], '1 of 1 paper is ready for the model m/x.');
});

test('meaningModel: a run that did nothing is not reported as a run; failures are counted', async () => {
  const { meaningModel } = await import('../../research_companion/lab/static/js/settingsHelpers.js');
  const st = { enabled: true, backend: 'local', model: 'm', with_text: 3, ready: 2, not_ready: 1 };
  const none = meaningModel(st, { ran: false, reason: 'No embedding model can be loaded.' });
  assert.equal(none.lines[0], 'Nothing was prepared. No embedding model can be loaded.');
  const some = meaningModel(st, { ran: true, asked: 3, embedded: 2, failed: [{ paper_id: 'p', reason: 'out of memory' }] });
  assert.equal(some.lines[0], 'Prepared 2 of 3 papers.');
  assert.match(some.lines[1], /1 could not be prepared\. The first reason given: out of memory/);
  assert.equal(some.button, 'Prepare 1 paper');
});

test('meaningModel: says when passages go to the remote service', async () => {
  const { meaningModel } = await import('../../research_companion/lab/static/js/settingsHelpers.js');
  const m = meaningModel({ enabled: true, backend: 'remote', model: 'm', with_text: 2, ready: 2, not_ready: 0 }, null);
  assert.match(m.lines.join(' '), /sent to the Hugging Face service with your token/);
});

test('meaningModel: ready papers with a model that failed to load are words only, with the reason', async () => {
  const { meaningModel } = await import('../../research_companion/lab/static/js/settingsHelpers.js');
  const m = meaningModel({ backend: 'local', enabled: true, with_text: 16, ready: 16, not_ready: 0, model: 'm',
    model_state: 'failed', reason: 'The embedding model m could not be loaded on this machine. The loader said: X' });
  assert.ok(m.lines.some(l => /The loader said: X Until it loads, passages are matched by their words only\./.test(l)));
});

test('meaningModel: a model never loaded is not presented as known to work', async () => {
  const { meaningModel } = await import('../../research_companion/lab/static/js/settingsHelpers.js');
  const m = meaningModel({ backend: 'local', enabled: true, with_text: 2, ready: 2, not_ready: 0, model: 'm', model_state: 'not_tried' });
  assert.ok(m.lines.some(l => /not yet known that it can be/.test(l)));
  const ok = meaningModel({ backend: 'local', enabled: true, with_text: 2, ready: 2, not_ready: 0, model: 'm', model_state: 'loaded' });
  assert.equal(ok.lines.length, 1);
});

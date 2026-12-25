/**
 * settingsHelpers.js — Pure helpers for the Settings view.
 *
 * buildSettingsPatch: compute minimal PUT body from form state vs. original.
 * validateSettings: client-side validation mirroring server rules.
 *
 * No DOM access — node-testable.
 * W3-F1.
 */

/** Fields treated as secrets (live in keys block of PUT body). */
const SECRET_FIELDS = ['anthropic_api_key', 'openai_api_key', 'openai_compatible_api_key', 'hf_token', 'openalex_api_key', 's2_api_key', 'ncbi_api_key'];

/**
 * Non-secret fields that can appear at the top level of a PUT body.
 * A field missing here is silently dropped from every save.
 */
const REGULAR_FIELDS = [
  'provider', 'model', 'theme', 'accent', 'density', 'k_sections', 'char_budget', 'embed_model',
  'contact_email', 'downloads_dir', 'base_url', 'ollama_url', 'ollama_num_ctx',
  'semantic_overlap_threshold', 'mcp_cost_cap_usd',
];

/** Ollama context-length bounds, mirroring settings.py. */
export const OLLAMA_NUM_CTX_MIN = 2048;
export const OLLAMA_NUM_CTX_MAX = 1048576;

/**
 * Which Model Provider fields the Settings card shows for a provider.
 * Hosted providers show their own key; the self-hosted ones show their
 * server fields and require a model name (they have no default model).
 *
 * @param {string} provider
 * @returns {{anthropicKey:boolean, openaiKey:boolean, baseUrl:boolean,
 *            compatKey:boolean, ollamaUrl:boolean, ollamaNumCtx:boolean,
 *            modelRequired:boolean}}
 */
export function providerFields(provider) {
  return {
    anthropicKey: provider === 'anthropic' || !provider,
    openaiKey: provider === 'openai',
    baseUrl: provider === 'openai_compatible',
    compatKey: provider === 'openai_compatible',
    ollamaUrl: provider === 'ollama',
    ollamaNumCtx: provider === 'ollama',
    modelRequired: provider === 'ollama' || provider === 'openai_compatible',
  };
}

/**
 * Services that speak the OpenAI chat API, so they work through the
 * "OpenAI-compatible server" provider with only an address and a key. Each
 * preset fills the Server URL; the model name and key stay the user's to
 * type, because both change and neither is known here.
 */
export const COMPATIBLE_PRESETS = Object.freeze([
  { key: 'gemini', label: 'Google Gemini', url: 'https://generativelanguage.googleapis.com/v1beta/openai/',
    hint: 'Needs a Gemini API key from Google AI Studio. Type the model name as Google lists it.' },
  { key: 'groq', label: 'Groq', url: 'https://api.groq.com/openai/v1',
    hint: 'Hosted open models (Llama, Gemma, Qwen). Needs a Groq API key.' },
  { key: 'openrouter', label: 'OpenRouter', url: 'https://openrouter.ai/api/v1',
    hint: 'One key for many open and closed models. Needs an OpenRouter API key.' },
  { key: 'together', label: 'Together AI', url: 'https://api.together.xyz/v1',
    hint: 'Hosted open models. Needs a Together API key.' },
  { key: 'lmstudio', label: 'LM Studio (this computer)', url: 'http://localhost:1234/v1',
    hint: 'Runs on this computer. Start the local server in LM Studio first. No key needed.' },
]);

/** The preset with this key, or null. */
export function compatiblePreset(key) {
  return COMPATIBLE_PRESETS.find(p => p.key === key) || null;
}

/** "" or an http(s) URL with a host — the same rule settings.py enforces. */
export function isHttpUrlOrEmpty(value) {
  if (value === '' || value === null || value === undefined) return true;
  try {
    const u = new URL(String(value));
    return (u.protocol === 'http:' || u.protocol === 'https:') && !!u.host;
  } catch {
    return false;
  }
}

/**
 * Build a minimal PUT /api/settings body from form state compared to original.
 *
 * Rules:
 * - Only include regular fields that changed vs. original.
 * - Secret fields: include in `keys` block ONLY if non-empty string OR explicit null.
 * - Empty string for a secret field -> omit entirely (server rejects "").
 * - null for a secret field -> include as null (server deletes the key).
 *
 * @param {object} formState  — { provider, model, theme, accent, density, k_sections, char_budget, contact_email, anthropic_api_key, openai_api_key, hf_token }
 * @param {object} original   — the last GET /api/settings result (same shape)
 * @returns {object}  — minimal PUT body; may be {} if nothing changed
 */
export function buildSettingsPatch(formState, original) {
  const patch = {};

  // Regular (non-secret) fields
  for (const field of REGULAR_FIELDS) {
    if (!(field in formState)) continue;
    const newVal = formState[field];
    const oldVal = original[field];
    if (newVal !== oldVal) {
      patch[field] = newVal;
    }
  }

  // Secret fields -> keys block
  const keysBlock = {};
  for (const field of SECRET_FIELDS) {
    const val = formState[field];
    if (val === null) {
      // Explicit clear
      keysBlock[field] = null;
    } else if (typeof val === 'string' && val !== '') {
      // New/replacement value
      keysBlock[field] = val;
    }
    // Empty string -> omit
  }
  if (Object.keys(keysBlock).length > 0) {
    patch.keys = keysBlock;
  }

  return patch;
}

/**
 * Validate a settings patch against server-side rules.
 * Returns an array of human-readable error strings (empty = valid).
 *
 * @param {object} patch
 * @returns {string[]}
 */
export function validateSettings(patch) {
  const errors = [];

  if ('k_sections' in patch) {
    const v = patch.k_sections;
    if (typeof v !== 'number' || v < 1 || v > 20) {
      errors.push(`k_sections must be between 1 and 20 (got ${v})`);
    }
  }

  if ('char_budget' in patch) {
    const v = patch.char_budget;
    if (typeof v !== 'number' || v < 1000 || v > 50000) {
      errors.push(`char_budget must be between 1000 and 50000 (got ${v})`);
    }
  }

  if ('ollama_num_ctx' in patch) {
    const v = patch.ollama_num_ctx;
    if (!Number.isInteger(v) || v < OLLAMA_NUM_CTX_MIN || v > OLLAMA_NUM_CTX_MAX) {
      errors.push(`Context length must be a whole number between ${OLLAMA_NUM_CTX_MIN} and ${OLLAMA_NUM_CTX_MAX} (got ${v})`);
    }
  }

  if ('semantic_overlap_threshold' in patch) {
    const v = patch.semantic_overlap_threshold;
    if (typeof v !== 'number' || Number.isNaN(v) || v < 0 || v > 1) {
      errors.push(`Similarity threshold must be a number between 0 and 1 (got ${v})`);
    }
  }

  if ('mcp_cost_cap_usd' in patch) {
    const v = patch.mcp_cost_cap_usd;
    if (typeof v !== 'number' || Number.isNaN(v) || v < 0 || v > 100) {
      errors.push(`Cost cap must be a number between 0 and 100 (got ${v})`);
    }
  }

  for (const [field, label] of [['base_url', 'Server URL'], ['ollama_url', 'Ollama URL']]) {
    if (field in patch && !isHttpUrlOrEmpty(patch[field])) {
      errors.push(`${label} must start with http:// or https://`);
    }
  }

  return errors;
}

/**
 * Build a settings patch for the biomedical-connectors toggle.
 * @param {boolean} enabled
 * @returns {{connectors: string[]}}
 */
export function buildConnectorsPatch(enabled) {
  return { connectors: enabled ? ['europepmc', 'pubmed'] : [] };
}

/**
 * What the "Match passages by meaning" box says, and the label of its button.
 * `status` is GET /api/meaning/status; `result` is the answer of a Prepare
 * run, or null. `button` is '' when there is nothing to prepare.
 */
export function meaningModel(status, result) {
  const st = status && typeof status === 'object' ? status : null;
  if (!st) return { lines: [], button: '' };
  const n = (v) => (Number.isFinite(Number(v)) ? Number(v) : 0);
  const papers = (k) => `${k} ${k === 1 ? 'paper' : 'papers'}`;
  const lines = [];
  const ran = result && typeof result === 'object' ? result : null;
  if (ran && ran.ran === false) {
    // Nothing was attempted: say why, and do not report it as a run.
    lines.push(`Nothing was prepared. ${ran.reason || ''}`.trim());
  } else if (ran && ran.ran === true) {
    lines.push(`Prepared ${n(ran.embedded)} of ${papers(n(ran.asked))}.`);
    const failed = Array.isArray(ran.failed) ? ran.failed : [];
    if (failed.length) {
      lines.push(`${failed.length} could not be prepared. The first reason given: ${failed[0].reason || 'none'}`);
    }
  }
  if (st.backend === 'none' || st.enabled === false) {
    if (!(ran && ran.ran === false)) lines.push('Passages are matched by their words only.');
    return { lines, button: '' };
  }
  const withText = n(st.with_text);
  if (!withText) {
    lines.push('No paper in this research has text to match yet.');
    return { lines, button: '' };
  }
  lines.push(`${n(st.ready)} of ${papers(withText)} ${withText === 1 ? 'is' : 'are'} ready for the model ${st.model || ''}.`.replace(' .', '.'));
  const waiting = n(st.not_ready);
  if (waiting) {
    lines.push(`${waiting === 1 ? 'The other one is' : `The other ${waiting} are`} matched by words only until prepared.`);
  }
  if (n(st.no_text)) {
    lines.push(`${n(st.no_text)} more ${n(st.no_text) === 1 ? 'has' : 'have'} details only and cannot be matched.`);
  }
  if (st.model_state === 'failed') {
    // Ready vectors are not used when the question cannot be embedded.
    lines.push(`${st.reason || 'The model could not be loaded on this machine.'} Until it loads, passages are matched by their words only.`);
  } else if (st.model_state === 'not_tried') {
    lines.push('The model has not been loaded since the Lab started, so it is not yet known that it can be. '
      + 'The first question or Prepare loads it; if that fails, this box says why.');
  }
  if (st.backend === 'remote') {
    lines.push('Passages are sent to the Hugging Face service with your token, because the model on this machine is switched off.');
  }
  return { lines, button: waiting ? `Prepare ${papers(waiting)}` : '' };
}

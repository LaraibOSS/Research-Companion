/**
 * views/settings.js — Settings view (route /settings).
 * W3-F1.
 *
 * Sections:
 *  1. Model provider (provider, model, API keys)
 *  2. Semantic search (HF token)
 *  2c. Downloads folder (downloads_dir — the click-armed watcher)
 *  3. Appearance (theme, accent, density)
 *  4. Retrieval (k_sections, char_budget)
 *  5. About/Help (links, replay intro)
 *
 * Security: every server string through escapeHtml; secrets never rendered as
 * values; empty secret fields never sent (settingsHelpers.buildSettingsPatch).
 */

import * as api from '../api.js';
import * as store from '../store.js';
import { navigateBack } from '../router.js';
import { themeVars, applyTheme } from '../theme.js';
import {
  buildSettingsPatch, validateSettings, buildConnectorsPatch, providerFields,
  OLLAMA_NUM_CTX_MIN, OLLAMA_NUM_CTX_MAX, COMPATIBLE_PRESETS, compatiblePreset,
  meaningModel,
} from '../settingsHelpers.js';
import { PROVIDER_LABELS } from '../keyPromptHelpers.js';
import { showToast } from '../components/toast.js';
import { escapeHtml } from '../format.js';
import { tip } from '../glossary.js';

let _el = null;
let _settings = null; // last loaded settings snapshot
let _onKeydown = null; // Escape handler, removed on unmount

// ---------------------------------------------------------------------------
// mount / unmount
// ---------------------------------------------------------------------------

export function mount(el) {
  _el = el;
  _settings = null;
  el.innerHTML = `<div class="settings-view"><p class="muted" style="padding:var(--space-4)">Loading settings…</p></div>`;
  // Escape closes Settings, matching the drawer/modal convention.
  _onKeydown = (e) => { if (e.key === 'Escape') navigateBack(); };
  document.addEventListener('keydown', _onKeydown);
  _load();
}

export function unmount() {
  if (_onKeydown) {
    document.removeEventListener('keydown', _onKeydown);
    _onKeydown = null;
  }
  _el = null;
  _settings = null;
}

// ---------------------------------------------------------------------------
// Load
// ---------------------------------------------------------------------------

async function _load() {
  try {
    const settings = await api.getSettings();
    store.setSettings(settings);
    _settings = settings;
    if (_el) _render(settings);
  } catch (err) {
    if (_el) {
      _el.innerHTML = `<div class="settings-view"><p style="color:var(--color-fail);padding:var(--space-4)">Failed to load settings: ${escapeHtml(String(err.message || err))}</p></div>`;
    }
  }
}

// ---------------------------------------------------------------------------
// Render
// ---------------------------------------------------------------------------

function _render(s) {
  if (!_el) return;

  const keyInfo = s.keys || {};
  const anthropicInfo = keyInfo.anthropic_api_key || { set: false, masked: null };
  const openaiInfo    = keyInfo.openai_api_key    || { set: false, masked: null };
  const hfInfo        = keyInfo.hf_token          || { set: false, masked: null };
  const compatInfo    = keyInfo.openai_compatible_api_key || { set: false, masked: null };
  const openalexInfo  = keyInfo.openalex_api_key  || { set: false, masked: null };
  const s2Info        = keyInfo.s2_api_key        || { set: false, masked: null };
  const ncbiInfo      = keyInfo.ncbi_api_key      || { set: false, masked: null };
  const fields = providerFields(s.provider || 'anthropic');

  _el.innerHTML = `
<div class="settings-view">
  <div class="settings-header">
    <h1>Settings</h1>
    <button class="drawer-close settings-close" id="settings-close" aria-label="Close settings" title="Close">&times;</button>
  </div>

  <!-- 1. Model provider -->
  <div class="settings-card" id="sc-model">
    <div class="settings-card-title">Model Provider</div>
    <div class="settings-field">
      <label class="settings-label" for="s-provider">Provider</label>
      <select class="settings-select" id="s-provider">
        ${Object.entries(PROVIDER_LABELS).map(([value, label]) =>
          `<option value="${escapeHtml(value)}" ${s.provider === value ? 'selected' : ''}>${escapeHtml(label)}</option>`
        ).join('')}
      </select>
    </div>
    <div class="settings-field">
      <label class="settings-label" for="s-model" id="s-model-label">${fields.modelRequired ? 'Model name (required)' : 'Model name (optional override)'}</label>
      <input type="text" class="settings-input" id="s-model" value="${escapeHtml(s.model || '')}" placeholder="${escapeHtml(_modelPlaceholder(s.provider))}">
    </div>
    <div class="settings-field" data-provider-field="anthropicKey" ${fields.anthropicKey ? '' : 'hidden'}>
      <label class="settings-label">Anthropic API key</label>
      <input type="password" class="settings-input" id="s-anthropic-key" autocomplete="new-password"
        placeholder="${anthropicInfo.set ? 'Saved: ' + escapeHtml(anthropicInfo.masked || '****') + ' — type to replace' : 'sk-ant-…'}">
    </div>
    <div class="settings-field" data-provider-field="openaiKey" ${fields.openaiKey ? '' : 'hidden'}>
      <label class="settings-label">OpenAI API key</label>
      <input type="password" class="settings-input" id="s-openai-key" autocomplete="new-password"
        placeholder="${openaiInfo.set ? 'Saved: ' + escapeHtml(openaiInfo.masked || '****') + ' — type to replace' : 'sk-…'}">
    </div>
    <div class="settings-field" data-provider-field="baseUrl" ${fields.baseUrl ? '' : 'hidden'}>
      <label class="settings-label" for="s-base-url">Server URL</label>
      <input type="text" class="settings-input" id="s-base-url"
        value="${escapeHtml(s.base_url || '')}" placeholder="http://localhost:8000/v1">
      <div class="settings-presets" role="group" aria-label="Fill the address for a known service">
        ${COMPATIBLE_PRESETS.map(p => `<button type="button" class="btn btn-secondary btn-sm" data-preset="${escapeHtml(p.key)}">${escapeHtml(p.label)}</button>`).join('')}
      </div>
      <span class="settings-hint" id="s-preset-hint" role="status">Choose a service to fill its address,
        or type your own. Open models that run on this computer through Ollama (Gemma, Llama, Qwen,
        Mistral) use the Ollama provider instead.</span>
      <span class="settings-hint">The address of a server that speaks the OpenAI chat API
        (vLLM, LM Studio, llama.cpp server, a hosted gateway). Usually ends in <code>/v1</code>.
        Its price is not known here, so cost estimates read &ldquo;price not known&rdquo;.</span>
    </div>
    <div class="settings-field" data-provider-field="compatKey" ${fields.compatKey ? '' : 'hidden'}>
      <label class="settings-label">API key (optional)</label>
      <input type="password" class="settings-input" id="s-compat-key" autocomplete="new-password"
        placeholder="${compatInfo.set ? 'Saved: ' + escapeHtml(compatInfo.masked || '****') + ' — type to replace' : 'Leave blank if your server needs none'}">
    </div>
    <div class="settings-field" data-provider-field="ollamaUrl" ${fields.ollamaUrl ? '' : 'hidden'}>
      <label class="settings-label" for="s-ollama-url">Ollama URL</label>
      <input type="text" class="settings-input" id="s-ollama-url"
        value="${escapeHtml(s.ollama_url || '')}" placeholder="http://localhost:11434">
      <span class="settings-hint">Leave blank for Ollama on this machine. Runs locally: no key, no per-token cost.</span>
    </div>
    <div class="settings-field" data-provider-field="ollamaNumCtx" ${fields.ollamaNumCtx ? '' : 'hidden'}>
      <label class="settings-label" for="s-ollama-num-ctx">Context length (tokens)</label>
      <input type="number" class="settings-input" id="s-ollama-num-ctx"
        value="${escapeHtml(String(s.ollama_num_ctx || 16384))}" min="${OLLAMA_NUM_CTX_MIN}" max="${OLLAMA_NUM_CTX_MAX}" step="1024">
      <span class="settings-hint">How much text the model sees at once. Paper extraction needs
        about 14,000; requests that do not fit are refused with a message rather than silently cut.
        Must be within what your model supports. Default: 16384.</span>
    </div>
    <div class="settings-section-actions">
      <button class="btn btn-accent btn-sm" id="save-model">Save</button>
    </div>
  </div>

  <!-- 2. Semantic search -->
  <div class="settings-card" id="sc-search">
    <div class="settings-card-title">Semantic Search</div>
    <div class="settings-field">
      <label class="settings-label">Hugging Face token</label>
      <input type="password" class="settings-input" id="s-hf-token" autocomplete="new-password"
        placeholder="${hfInfo.set ? 'Saved: ' + escapeHtml(hfInfo.masked || '****') + ' — type to replace' : 'hf_…'}">
      <span class="settings-hint"${tip('hybrid')}>Optional. Enables hybrid semantic search; without it, keyword search (BM25) is used.</span>
    </div>
    <div class="settings-field">
      <label class="settings-label" for="s-embed-model">Embedding model</label>
      <input type="text" class="settings-input" id="s-embed-model"
        value="${escapeHtml(s.embed_model || '')}" placeholder="sentence-transformers/all-MiniLM-L6-v2">
      <span class="settings-hint">The model that turns passages into numbers for semantic search
        and for the reworded-passage check. Leave blank for the default. After a change, each
        paper is embedded again the next time it is searched.</span>
    </div>
    <div class="settings-section-actions">
      <button class="btn btn-accent btn-sm" id="save-search">Save</button>
    </div>
    <div class="settings-field" id="meaning-box" style="margin-top:16px">
      <label class="settings-label" style="display:flex;align-items:center;gap:8px;cursor:pointer">
        <input type="checkbox" id="s-local-embeddings" ${s.local_embeddings === true ? 'checked' : ''}>
        Match passages by meaning on this machine
      </label>
      <span class="settings-hint">Off by default. Ask, the assistant and the paper writer then find a
        passage that says the same thing in other words. It uses the embedding model named above,
        installed on this machine (the optional <code>semantic</code> extra): no passage text leaves
        this machine and no model provider is called. A model that is not on disk yet is downloaded
        once, when you press Prepare.</span>
      <div id="meaning-status" class="settings-hint" role="status" style="margin-top:8px"></div>
      <div class="settings-section-actions">
        <button class="btn btn-secondary btn-sm" id="meaning-prepare" style="display:none">Prepare</button>
      </div>
    </div>
  </div>

  <!-- 2b. Open-access lookups -->
  <div class="settings-card" id="sc-oa-lookups">
    <div class="settings-card-title">Open-Access Lookups</div>
    <div class="settings-field">
      <label class="settings-label">Contact email (open-access lookups)</label>
      <input type="text" class="settings-input" id="s-contact-email"
        value="${escapeHtml(s.contact_email || '')}" placeholder="you@example.com">
      <span class="settings-hint">Optional. Sent to Unpaywall when searching for a free PDF of a
        failed paper — it identifies you as a polite API user and can unlock lookups that would
        otherwise be skipped. Never shared beyond that request.</span>
    </div>
    <div class="settings-section-actions">
      <button class="btn btn-accent btn-sm" id="save-oa-lookups">Save</button>
    </div>
  </div>

  <!-- 2b-2. Catalogue lookups -->
  <div class="settings-card" id="sc-catalogues">
    <div class="settings-card-title">Catalogue Lookups</div>
    <div class="settings-field">
      <label class="settings-label">OpenAlex API key</label>
      <input type="password" class="settings-input" id="s-openalex-key" autocomplete="new-password"
        placeholder="${openalexInfo.set ? 'Saved: ' + escapeHtml(openalexInfo.masked || '****') + ' — type to replace' : 'optional'}">
      <span class="settings-hint">Optional and free. OpenAlex is one of the catalogues used to
        check references and to find papers. Without a key it answers about 100 title searches
        a day, shared by everyone on your network. After that, a reference only OpenAlex would
        have matched is reported as <em>could not verify</em> until the next day. A free key
        raises this to about 1,000 a day. Create one at
        <code>openalex.org/settings/api-key</code>. The key is sent only to OpenAlex.</span>
    </div>
    <div class="settings-field">
      <label class="settings-label">Semantic Scholar API key</label>
      <input type="password" class="settings-input" id="s-s2-key" autocomplete="new-password"
        placeholder="${s2Info.set ? 'Saved: ' + escapeHtml(s2Info.masked || '****') + ' — type to replace' : 'optional'}">
      <span class="settings-hint">Optional and free. Semantic Scholar is used to find papers,
        and to check a reference the other catalogues could not match. Requests without a key
        share one allowance with everyone else and are often refused; a reference that needed
        it is then reported as <em>could not verify</em>. Request a key at
        <code>semanticscholar.org/product/api</code>. The key is sent only to Semantic Scholar.</span>
    </div>
    <div class="settings-field">
      <label class="settings-label">NCBI (PubMed) API key</label>
      <input type="password" class="settings-input" id="s-ncbi-key" autocomplete="new-password"
        placeholder="${ncbiInfo.set ? 'Saved: ' + escapeHtml(ncbiInfo.masked || '****') + ' — type to replace' : 'optional'}">
      <span class="settings-hint">Optional and free. Only used when the biomedical sources
        (PubMed) are switched on below. Without a key, lookups are paced at about 3 a second;
        with one, about 10 a second, so a long reference list is checked faster. Create one
        in your NCBI account settings at <code>ncbi.nlm.nih.gov/account</code>.
        The key is sent only to NCBI.</span>
    </div>
    <div class="settings-section-actions">
      <button class="btn btn-accent btn-sm" id="save-catalogues">Save</button>
    </div>
  </div>

  <!-- 2c. Downloads folder (the click-to-download watcher, spec 7.6) -->
  <div class="settings-card" id="sc-downloads">
    <div class="settings-card-title">Downloads Folder</div>
    <div class="settings-field">
      <label class="settings-label">Downloads folder</label>
      <input type="text" class="settings-input" id="s-downloads-dir"
        value="${escapeHtml(s.downloads_dir || '')}"
        placeholder="${escapeHtml(s.downloads_dir_detected || 'no folder detected — type one')}">
      <span class="settings-hint">Where your browser saves files. When a paper can only be
        fetched by you, Research Companion watches this folder — <strong>only</strong> for the
        ten minutes after you click <em>Open at publisher</em>, only for new <code>.pdf</code>
        files, and only to read page one for an identifier. Leave it blank to use the detected
        folder${s.downloads_dir_detected ? ' (' + escapeHtml(s.downloads_dir_detected) + ')' : ''}.
        ${s.downloads_dir_detected ? '' : 'Nothing was detected on this machine, so watching stays off until you set one.'}</span>
    </div>
    <div class="settings-section-actions">
      <button class="btn btn-accent btn-sm" id="save-downloads">Save</button>
    </div>
  </div>

  <!-- 3. Appearance -->
  <div class="settings-card" id="sc-appearance">
    <div class="settings-card-title">Appearance</div>
    <div class="settings-field">
      <label class="settings-label">Theme</label>
      <div class="settings-theme-cards">
        <button class="settings-theme-card ${s.theme === 'dark' ? 'selected' : ''}" data-theme-pick="dark">
          <div class="settings-theme-swatches">
            <div class="settings-theme-swatch" style="background:#0d1117"></div>
            <div class="settings-theme-swatch" style="background:#161b22"></div>
            <div class="settings-theme-swatch" style="background:#58a6ff"></div>
          </div>
          Dark
        </button>
        <button class="settings-theme-card ${s.theme === 'light' ? 'selected' : ''}" data-theme-pick="light">
          <div class="settings-theme-swatches">
            <div class="settings-theme-swatch" style="background:#ffffff;border-color:#d0d7de"></div>
            <div class="settings-theme-swatch" style="background:#f6f8fa;border-color:#d0d7de"></div>
            <div class="settings-theme-swatch" style="background:#58a6ff"></div>
          </div>
          Light
        </button>
      </div>
    </div>
    <div class="settings-field">
      <label class="settings-label">Accent color</label>
      <div class="settings-accent-row">
        <button class="settings-accent-swatch ${s.accent === 'blue' ? 'selected' : ''}" data-accent-pick="blue" style="background:#58a6ff" title="Blue" aria-label="Blue accent"></button>
        <button class="settings-accent-swatch ${s.accent === 'teal' ? 'selected' : ''}" data-accent-pick="teal" style="background:#3fb6a8" title="Teal" aria-label="Teal accent"></button>
        <button class="settings-accent-swatch ${s.accent === 'violet' ? 'selected' : ''}" data-accent-pick="violet" style="background:#a78bfa" title="Violet" aria-label="Violet accent"></button>
      </div>
    </div>
    <div class="settings-field">
      <label class="settings-label">Density</label>
      <div class="settings-density-row">
        <button class="settings-density-btn ${s.density === 'comfortable' ? 'selected' : ''}" data-density-pick="comfortable">Comfortable</button>
        <button class="settings-density-btn ${s.density === 'compact' ? 'selected' : ''}" data-density-pick="compact">Compact</button>
      </div>
    </div>
    <div class="settings-section-actions">
      <button class="btn btn-accent btn-sm" id="save-appearance">Save</button>
    </div>
  </div>

  <!-- 4. Retrieval -->
  <div class="settings-card" id="sc-retrieval">
    <div class="settings-card-title">Retrieval</div>
    <div class="settings-retrieval-row">
      <div class="settings-field">
        <label class="settings-label">Sections retrieved (k_sections)</label>
        <input type="number" class="settings-input" id="s-k-sections" value="${escapeHtml(String(s.k_sections || 6))}" min="1" max="20">
        <span class="settings-hint">Default: 6 &nbsp;&middot;&nbsp; Range: 1–20</span>
      </div>
      <button class="settings-reset-link" id="reset-k" title="Reset to default">Reset</button>
      <div class="settings-field">
        <label class="settings-label">Character budget (char_budget)</label>
        <input type="number" class="settings-input" id="s-char-budget" value="${escapeHtml(String(s.char_budget || 8000))}" min="1000" max="50000">
        <span class="settings-hint">Default: 8000 &nbsp;&middot;&nbsp; Range: 1000–50000</span>
      </div>
      <button class="settings-reset-link" id="reset-budget" title="Reset to default">Reset</button>
    </div>
    <div class="settings-section-actions">
      <button class="btn btn-accent btn-sm" id="save-retrieval">Save</button>
    </div>
  </div>

  <!-- 4b. Citations -->
  <div class="settings-card" id="sc-citations">
    <div class="settings-card-title">Citations</div>
    <label class="settings-label" style="display:flex;align-items:center;gap:8px;cursor:pointer">
      <input type="checkbox" id="s-auto-add-citations" ${s.auto_add_citations !== false ? 'checked' : ''}>
      Automatically download papers cited by your draft
    </label>
    <span class="settings-hint">Each downloaded paper costs one model extraction call
      (~$0.02&ndash;$0.10). Anything that cannot be fetched stays listed in the
      Citations panel.</span>
    <label class="settings-label" style="display:flex;align-items:center;gap:8px;cursor:pointer;margin-top:12px">
      <input type="checkbox" id="s-claim-audit" ${s.claim_audit === true ? 'checked' : ''}>
      Check whether cited sources actually support the claim
    </label>
    <span class="settings-hint">Fetches the passage each citation points at and judges
      whether it supports the claim citing it &mdash; the failure a verbatim quote check
      cannot catch. Costs one model call per citation, so it runs only when you press
      <strong>Check citations</strong> in the Report or the Draft. Advisory: it never blocks or edits
      anything, and &ldquo;could not check&rdquo; is reported separately from
      &ldquo;not supported&rdquo;.</span>
  </div>

  <!-- 4b-2. Reworded-passage (paraphrase) overlap check -->
  <div class="settings-card" id="sc-paraphrase">
    <div class="settings-card-title">Overlap Check</div>
    <label class="settings-label" style="display:flex;align-items:center;gap:8px;cursor:pointer">
      <input type="checkbox" id="s-semantic-overlap" ${s.semantic_overlap === true ? 'checked' : ''}>
      Also look for reworded passages
    </label>
    <span class="settings-hint">Off by default. The overlap check looks for matching wording
      between your draft and your papers. When this is on, it also compares passages by meaning,
      using an embedding model installed on this machine (the optional
      <code>semantic</code> extra). No passage text leaves this machine and no model provider is
      called; the model itself is downloaded once. If no model is installed,
      the result says the check did not run and why.</span>
    <label class="settings-label" style="display:flex;align-items:center;gap:8px;cursor:pointer;margin-top:12px">
      <input type="checkbox" id="s-semantic-overlap-remote" ${s.semantic_overlap_allow_remote === true ? 'checked' : ''}>
      Allow a remote embedding model when none is installed here
    </label>
    <span class="settings-hint">Off by default. Used only when the check above is on and no
      model is installed on this machine. It then sends passages from your draft and your papers to the
      Hugging Face Inference API, using the Hugging Face token saved above.</span>
    <div class="settings-field" style="margin-top:12px">
      <label class="settings-label" for="s-semantic-threshold">Similarity threshold</label>
      <input type="number" class="settings-input" id="s-semantic-threshold"
        value="${escapeHtml(String(s.semantic_overlap_threshold ?? 0.83))}" min="0" max="1" step="0.01">
      <span class="settings-hint">Default: 0.83 &nbsp;&middot;&nbsp; Range: 0–1. Two passages
        are reported when their similarity is at or above this. Lower finds more, with more
        false alarms.</span>
    </div>
    <div class="settings-section-actions">
      <button class="btn btn-accent btn-sm" id="save-paraphrase">Save threshold</button>
    </div>
  </div>

  <!-- 4b-3. Command-line review -->
  <div class="settings-card" id="sc-cli-review">
    <div class="settings-card-title">Command-Line Review</div>
    <label class="settings-label" style="display:flex;align-items:center;gap:8px;cursor:pointer">
      <input type="checkbox" id="s-readiness-narrative" ${s.readiness_narrative === true ? 'checked' : ''}>
      Write a short reviewer's summary and fix plan
    </label>
    <span class="settings-hint">Off by default. Applies to <code>research-companion review</code>
      run from the command line. One model call per review, and only when the review found something to fix.
      The summary is written by the model from the review's own findings; it does not change them.</span>
  </div>

  <!-- 4b-4. Other programs (MCP) -->
  <div class="settings-card" id="sc-mcp">
    <div class="settings-card-title">Other Programs (MCP)</div>
    <label class="settings-label" style="display:flex;align-items:center;gap:8px;cursor:pointer">
      <input type="checkbox" id="s-mcp-costed" ${s.mcp_costed_tools === true ? 'checked' : ''}>
      Let other programs use the paid tools
    </label>
    <span class="settings-hint">Off by default. Other programs that connect to Research Companion
      can always use the free checks. When this is on, and a model provider key is set, they can
      also ask questions of your library and run a full review.
      Each call is paid for with your model provider key.</span>
    <div class="settings-field" style="margin-top:12px">
      <label class="settings-label" for="s-mcp-cap">Cost cap per call (US dollars)</label>
      <input type="number" class="settings-input" id="s-mcp-cap"
        value="${escapeHtml(String(s.mcp_cost_cap_usd ?? 1))}" min="0" max="100" step="0.25">
      <span class="settings-hint">Default: 1 &nbsp;&middot;&nbsp; Range: 0–100.
        A call estimated to cost more than the cap is refused. A provider whose price is not
        known is refused too, because its cost cannot be checked against the cap.</span>
    </div>
    <div class="settings-section-actions">
      <button class="btn btn-accent btn-sm" id="save-mcp">Save cap</button>
    </div>
  </div>

  <!-- 4c. Connectors -->
  <div class="settings-card" id="sc-connectors">
    <div class="settings-card-title">Biomedical Connectors</div>
    <label class="settings-label" style="display:flex;align-items:center;gap:8px;cursor:pointer">
      <input type="checkbox" id="s-connectors" ${(s.connectors || []).length ? 'checked' : ''}>
      Verify and search biomedical sources (PubMed / Europe PMC)
    </label>
    <span class="settings-hint">Off by default. When on, citation checks and prior-art
      also query PubMed and Europe PMC, and you can add papers by PMID. Nothing changes
      for non-biomedical work.</span>
  </div>

  <!-- 5. About -->
  <div class="settings-card" id="sc-about">
    <div class="settings-card-title">About / Help</div>
    <div style="display:flex;flex-direction:column;gap:var(--space-2)">
      <a href="https://github.com/LaraibOSS/Research-Companion/blob/main/docs/USER_MANUAL.md" target="_blank" rel="noopener" class="settings-label" style="color:var(--color-accent)">User Manual &#8599;</a>
      <a href="https://github.com/LaraibOSS/Research-Companion" target="_blank" rel="noopener" class="settings-label" style="color:var(--color-accent)">GitHub Repository &#8599;</a>
      <button class="btn btn-secondary btn-sm" id="replay-intro" style="align-self:flex-start;margin-top:var(--space-2)">Replay intro tour</button>
    </div>
  </div>
</div>`;

  _wireEvents(s);
}

// ---------------------------------------------------------------------------
// Event wiring
// ---------------------------------------------------------------------------

function _wireEvents(s) {
  // Close button — return to the previous view (full-page view has no backdrop)
  const closeBtn = _el.querySelector('#settings-close');
  if (closeBtn) closeBtn.addEventListener('click', () => navigateBack());

  // Track local appearance state for instant apply
  const localAppearance = {
    theme: s.theme || 'dark',
    accent: s.accent || 'blue',
    density: s.density || 'comfortable',
  };

  // Theme pick
  _el.querySelectorAll('[data-theme-pick]').forEach(btn => {
    btn.addEventListener('click', () => {
      localAppearance.theme = btn.dataset.themePick;
      _el.querySelectorAll('[data-theme-pick]').forEach(b => b.classList.toggle('selected', b === btn));
      applyTheme(localAppearance);
    });
  });

  // Accent pick
  _el.querySelectorAll('[data-accent-pick]').forEach(btn => {
    btn.addEventListener('click', () => {
      localAppearance.accent = btn.dataset.accentPick;
      _el.querySelectorAll('[data-accent-pick]').forEach(b => b.classList.toggle('selected', b === btn));
      applyTheme(localAppearance);
    });
  });

  // Density pick
  _el.querySelectorAll('[data-density-pick]').forEach(btn => {
    btn.addEventListener('click', () => {
      localAppearance.density = btn.dataset.densityPick;
      _el.querySelectorAll('[data-density-pick]').forEach(b => b.classList.toggle('selected', b === btn));
      applyTheme(localAppearance);
    });
  });

  // Provider change: show only the fields that provider uses.
  const providerSelect = _el.querySelector('#s-provider');
  if (providerSelect) {
    providerSelect.addEventListener('change', () => {
      const f = providerFields(providerSelect.value);
      _el.querySelectorAll('[data-provider-field]').forEach(node => {
        node.hidden = !f[node.dataset.providerField];
      });
      const modelLabel = _el.querySelector('#s-model-label');
      if (modelLabel) {
        modelLabel.textContent = f.modelRequired ? 'Model name (required)' : 'Model name (optional override)';
      }
      const modelInput = _el.querySelector('#s-model');
      if (modelInput) modelInput.placeholder = _modelPlaceholder(providerSelect.value);
    });
  }

  // A preset fills the Server URL only. Nothing is saved until Save.
  _el.querySelectorAll('[data-preset]').forEach(btn => {
    btn.addEventListener('click', () => {
      const preset = compatiblePreset(btn.dataset.preset);
      const urlInput = _el.querySelector('#s-base-url');
      if (!preset || !urlInput) return;
      urlInput.value = preset.url;
      const hint = _el.querySelector('#s-preset-hint');
      if (hint) hint.textContent = `${preset.label}: ${preset.hint} Then type the model name above and choose Save.`;
    });
  });

  // Save model section
  const saveModel = _el.querySelector('#save-model');
  if (saveModel) {
    saveModel.addEventListener('click', async () => {
      const provider = _el.querySelector('#s-provider').value;
      const model = _el.querySelector('#s-model').value.trim() || null;
      const anthropicKey = _el.querySelector('#s-anthropic-key').value;
      const openaiKey = _el.querySelector('#s-openai-key').value;
      const compatKey = _el.querySelector('#s-compat-key').value;
      const baseUrl = _el.querySelector('#s-base-url').value.trim();
      const ollamaUrl = _el.querySelector('#s-ollama-url').value.trim();
      const numCtxRaw = _el.querySelector('#s-ollama-num-ctx').value.trim();
      const ollamaNumCtx = numCtxRaw === '' ? (s.ollama_num_ctx || 16384) : Number(numCtxRaw);
      const formState = {
        provider, model,
        theme: s.theme, accent: s.accent, density: s.density,
        k_sections: s.k_sections, char_budget: s.char_budget,
        base_url: baseUrl,
        ollama_url: ollamaUrl,
        ollama_num_ctx: ollamaNumCtx,
        anthropic_api_key: anthropicKey,
        openai_api_key: openaiKey,
        openai_compatible_api_key: compatKey,
        hf_token: '',
      };
      const errors = validateSettings({
        base_url: baseUrl, ollama_url: ollamaUrl, ollama_num_ctx: ollamaNumCtx,
      });
      if (providerFields(provider).modelRequired && !model) {
        errors.unshift('Enter the model name your server runs (for example llama3.1:8b).');
      }
      if (errors.length) { showToast(errors[0], 'error'); return; }
      await _savePatch(formState, s, saveModel);
    });
  }

  // Save search section
  const saveSearch = _el.querySelector('#save-search');
  if (saveSearch) {
    saveSearch.addEventListener('click', async () => {
      const hfToken = _el.querySelector('#s-hf-token').value;
      const formState = {
        provider: s.provider, model: s.model,
        theme: s.theme, accent: s.accent, density: s.density,
        k_sections: s.k_sections, char_budget: s.char_budget,
        anthropic_api_key: '',
        openai_api_key: '',
        hf_token: hfToken,
        embed_model: _el.querySelector('#s-embed-model').value.trim(),
      };
      await _savePatch(formState, { ...s, embed_model: s.embed_model || '' }, saveSearch);
    });
  }

  // Save open-access lookups section
  const saveOaLookups = _el.querySelector('#save-oa-lookups');
  if (saveOaLookups) {
    saveOaLookups.addEventListener('click', async () => {
      const contactEmail = _el.querySelector('#s-contact-email').value.trim();
      const formState = {
        provider: s.provider, model: s.model,
        theme: s.theme, accent: s.accent, density: s.density,
        k_sections: s.k_sections, char_budget: s.char_budget,
        contact_email: contactEmail,
        anthropic_api_key: '', openai_api_key: '', hf_token: '',
      };
      await _savePatch(formState, s, saveOaLookups);
    });
  }

  // Save catalogue lookups section
  const saveCatalogues = _el.querySelector('#save-catalogues');
  if (saveCatalogues) {
    saveCatalogues.addEventListener('click', async () => {
      const openalexKey = _el.querySelector('#s-openalex-key').value.trim();
      const s2Key = _el.querySelector('#s-s2-key').value.trim();
      const ncbiKey = _el.querySelector('#s-ncbi-key').value.trim();
      const formState = {
        provider: s.provider, model: s.model,
        theme: s.theme, accent: s.accent, density: s.density,
        k_sections: s.k_sections, char_budget: s.char_budget,
        anthropic_api_key: '', openai_api_key: '', hf_token: '',
        openalex_api_key: openalexKey,
        s2_api_key: s2Key,
        ncbi_api_key: ncbiKey,
      };
      await _savePatch(formState, s, saveCatalogues);
    });
  }

  // Save downloads folder
  const saveDownloads = _el.querySelector('#save-downloads');
  if (saveDownloads) {
    saveDownloads.addEventListener('click', async () => {
      const downloadsDir = _el.querySelector('#s-downloads-dir').value.trim();
      const formState = {
        provider: s.provider, model: s.model,
        theme: s.theme, accent: s.accent, density: s.density,
        k_sections: s.k_sections, char_budget: s.char_budget,
        downloads_dir: downloadsDir,
        anthropic_api_key: '', openai_api_key: '', hf_token: '',
      };
      await _savePatch(formState, s, saveDownloads);
    });
  }

  // Save appearance section
  const saveAppearance = _el.querySelector('#save-appearance');
  if (saveAppearance) {
    saveAppearance.addEventListener('click', async () => {
      const formState = {
        provider: s.provider, model: s.model,
        theme: localAppearance.theme,
        accent: localAppearance.accent,
        density: localAppearance.density,
        k_sections: s.k_sections, char_budget: s.char_budget,
        anthropic_api_key: '', openai_api_key: '', hf_token: '',
      };
      await _savePatch(formState, s, saveAppearance);
    });
  }

  // Save retrieval section
  const saveRetrieval = _el.querySelector('#save-retrieval');
  if (saveRetrieval) {
    saveRetrieval.addEventListener('click', async () => {
      const kSections = parseInt(_el.querySelector('#s-k-sections').value, 10);
      const charBudget = parseInt(_el.querySelector('#s-char-budget').value, 10);
      const formState = {
        provider: s.provider, model: s.model,
        theme: s.theme, accent: s.accent, density: s.density,
        k_sections: kSections, char_budget: charBudget,
        anthropic_api_key: '', openai_api_key: '', hf_token: '',
      };
      const errors = validateSettings({ k_sections: kSections, char_budget: charBudget });
      if (errors.length) { showToast(errors[0], 'error'); return; }
      await _savePatch(formState, s, saveRetrieval);
    });
  }

  // Claim-audit toggle — saves immediately on change
  const claimAudit = _el.querySelector('#s-claim-audit');
  if (claimAudit) {
    claimAudit.addEventListener('change', async () => {
      try {
        const updated = await api.putSettings({ claim_audit: claimAudit.checked });
        store.setSettings(updated);
        showToast(claimAudit.checked
          ? 'Citation claim checks on — run them from the Report'
          : 'Citation claim checks off', 'info');
      } catch (err) {
        claimAudit.checked = !claimAudit.checked;
        showToast(`Save failed: ${err.message}`, 'error');
      }
    });
  }

  // Citations auto-download toggle — saves immediately on change
  const autoAdd = _el.querySelector('#s-auto-add-citations');
  if (autoAdd) {
    autoAdd.addEventListener('change', async () => {
      try {
        const updated = await api.putSettings({ auto_add_citations: autoAdd.checked });
        store.setSettings(updated);
        showToast(autoAdd.checked
          ? 'Cited papers will download automatically'
          : 'Automatic citation downloads off', 'info');
      } catch (err) {
        autoAdd.checked = !autoAdd.checked;
        showToast(`Save failed: ${err.message}`, 'error');
      }
    });
  }

  // Matching by meaning: the toggle saves at once; Prepare embeds the papers.
  const localEmb = _el.querySelector('#s-local-embeddings');
  const meaningBtn = _el.querySelector('#meaning-prepare');
  const meaningLine = _el.querySelector('#meaning-status');
  const showMeaning = (status, result) => {
    if (!meaningLine || !meaningBtn) return;
    const m = meaningModel(status, result);
    meaningLine.textContent = m.lines.join(' ');
    meaningBtn.style.display = m.button ? '' : 'none';
    meaningBtn.textContent = m.button;
    meaningBtn.disabled = false;
  };
  const loadMeaning = () => api.getMeaningStatus().then((st) => showMeaning(st, null))
    .catch((err) => { if (meaningLine) meaningLine.textContent = `Could not read the status: ${err.message}`; });
  if (localEmb) {
    loadMeaning();
    localEmb.addEventListener('change', async () => {
      try {
        const updated = await api.putSettings({ local_embeddings: localEmb.checked });
        store.setSettings(updated);
        _settings = updated;
        await loadMeaning();
      } catch (err) {
        localEmb.checked = !localEmb.checked;
        showToast(`Save failed: ${err.message}`, 'error');
      }
    });
  }
  if (meaningBtn) {
    meaningBtn.addEventListener('click', async () => {
      meaningBtn.disabled = true;
      meaningBtn.textContent = 'Preparing…';
      if (meaningLine) meaningLine.textContent = 'Reading your papers. This can take a few minutes; keep this page open.';
      try {
        const result = await api.prepareMeaning();
        showMeaning(result, result);
      } catch (err) {
        showToast(`Could not prepare: ${err.message}`, 'error');
        await loadMeaning();
      }
    });
  }

  // Reworded-passage check toggles — save immediately on change
  const semOverlap = _el.querySelector('#s-semantic-overlap');
  if (semOverlap) {
    semOverlap.addEventListener('change', async () => {
      try {
        const updated = await api.putSettings({ semantic_overlap: semOverlap.checked });
        store.setSettings(updated);
        _settings = updated;
        showToast(semOverlap.checked
          ? 'The overlap check will also look for reworded passages'
          : 'The overlap check will look for matching wording only', 'info');
      } catch (err) {
        semOverlap.checked = !semOverlap.checked;
        showToast(`Save failed: ${err.message}`, 'error');
      }
    });
  }
  const semRemote = _el.querySelector('#s-semantic-overlap-remote');
  if (semRemote) {
    semRemote.addEventListener('change', async () => {
      try {
        const updated = await api.putSettings({ semantic_overlap_allow_remote: semRemote.checked });
        store.setSettings(updated);
        _settings = updated;
        showToast(semRemote.checked
          ? 'A remote embedding model may be used when none is installed here'
          : 'Remote embedding model not allowed', 'info');
      } catch (err) {
        semRemote.checked = !semRemote.checked;
        showToast(`Save failed: ${err.message}`, 'error');
      }
    });
  }
  const saveParaphrase = _el.querySelector('#save-paraphrase');
  if (saveParaphrase) {
    saveParaphrase.addEventListener('click', async () => {
      const raw = _el.querySelector('#s-semantic-threshold').value.trim();
      const threshold = raw === '' ? NaN : Number(raw);
      const errors = validateSettings({ semantic_overlap_threshold: threshold });
      if (errors.length) { showToast(errors[0], 'error'); return; }
      // Compare against the latest saved settings: the two toggles above save
      // on their own and must not be undone by a re-render from a stale copy.
      await _savePatch({ semantic_overlap_threshold: threshold }, _settings || s, saveParaphrase);
    });
  }

  _wireToggle('#s-readiness-narrative', 'readiness_narrative',
    'Command-line reviews will include a written summary',
    'Command-line reviews will not include a written summary');
  _wireToggle('#s-mcp-costed', 'mcp_costed_tools',
    'Other programs may use the paid tools',
    'Other programs may use the free checks only');
  const saveMcp = _el.querySelector('#save-mcp');
  if (saveMcp) {
    saveMcp.addEventListener('click', async () => {
      const raw = _el.querySelector('#s-mcp-cap').value.trim();
      const cap = raw === '' ? NaN : Number(raw);
      const errors = validateSettings({ mcp_cost_cap_usd: cap });
      if (errors.length) { showToast(errors[0], 'error'); return; }
      await _savePatch({ mcp_cost_cap_usd: cap }, _settings || s, saveMcp);
    });
  }

  // Biomedical connectors toggle — saves immediately on change
  const connectorsToggle = _el.querySelector('#s-connectors');
  if (connectorsToggle) {
    connectorsToggle.addEventListener('change', async () => {
      try {
        const updated = await api.putSettings(buildConnectorsPatch(connectorsToggle.checked));
        store.setSettings(updated);
        showToast(connectorsToggle.checked
          ? 'Biomedical connectors enabled'
          : 'Biomedical connectors off', 'info');
      } catch (err) {
        connectorsToggle.checked = !connectorsToggle.checked;
        showToast(`Save failed: ${err.message}`, 'error');
      }
    });
  }

  // Reset links
  const resetK = _el.querySelector('#reset-k');
  if (resetK) {
    resetK.addEventListener('click', () => {
      const inp = _el.querySelector('#s-k-sections');
      if (inp) inp.value = '6';
    });
  }
  const resetBudget = _el.querySelector('#reset-budget');
  if (resetBudget) {
    resetBudget.addEventListener('click', () => {
      const inp = _el.querySelector('#s-char-budget');
      if (inp) inp.value = '8000';
    });
  }

  // Replay intro
  const replayBtn = _el.querySelector('#replay-intro');
  if (replayBtn) {
    replayBtn.addEventListener('click', () => {
      // Clear tour localStorage keys; F2 wires the actual tour
      for (const key of Object.keys(localStorage).filter(k => k.startsWith('rc.tour'))) {
        localStorage.removeItem(key);
      }
      window.location.hash = '#/home';
    });
  }
}

/** A checkbox that saves one boolean setting as soon as it changes. */
function _wireToggle(selector, field, onMessage, offMessage) {
  const box = _el.querySelector(selector);
  if (!box) return;
  box.addEventListener('change', async () => {
    try {
      const updated = await api.putSettings({ [field]: box.checked });
      store.setSettings(updated);
      _settings = updated;
      showToast(box.checked ? onMessage : offMessage, 'info');
    } catch (err) {
      box.checked = !box.checked;
      showToast(`Save failed: ${err.message}`, 'error');
    }
  });
}

function _modelPlaceholder(provider) {
  if (provider === 'ollama') return 'e.g. llama3.1:8b (as listed by `ollama list`)';
  if (provider === 'openai_compatible') return 'the model name your server serves';
  if (provider === 'openai') return 'e.g. gpt-4o-2024-11-20';
  return 'e.g. claude-3-5-sonnet-20241022';
}

// ---------------------------------------------------------------------------
// Save helper
// ---------------------------------------------------------------------------

async function _savePatch(formState, original, btn) {
  const patch = buildSettingsPatch(formState, original);
  if (Object.keys(patch).length === 0) {
    showToast('No changes to save.', 'info');
    return;
  }
  btn.disabled = true;
  try {
    const updated = await api.putSettings(patch);
    store.setSettings(updated);
    _settings = updated;
    showToast('Settings saved.', 'info');
    // Refresh masked placeholders by re-rendering
    if (_el) _render(updated);
  } catch (err) {
    showToast(`Save failed: ${escapeHtml(String(err.message || err))}`, 'error');
  } finally {
    btn.disabled = false;
  }
}

# Roadmap — Research Companion

Phased plan grounded in `RESEARCH_EVALUATOR_PLAN.md` (evidence).

Legend: 🟢 ship first · 🟡 differentiator · 🔵 reach/moat
Status: ✅ shipped · 🟠 partial · ⬜ not started

> **Status note.** Phases 1–3 are essentially complete, and several capabilities
> shipped beyond the original #1–#14 plan (see "Shipped beyond the original plan").
> The work landed as a **multi-agent pipeline** under `research_companion/agents/`
> plus supporting top-level modules, not the dedicated `novelty/` package the
> original plan named. The mapping below records where each item actually lives so
> the roadmap tracks the code.

---

## Phase 1 — Novelty MVP (the wedge)
*Goal: a researcher gets a cited, evidence-verified novelty assessment + a clean bibliography check.*

- ✅ 🟢 **#1 Reference validator** — validates the paper's bibliography against arXiv, CrossRef, OpenAlex and Semantic Scholar (DBLP available via the opt-in DBLP connector); flags suspect/unverified refs. LLM-free. → `research_companion/refcheck/` (`parse.py`, `retrieval.py`, `matching.py`, `validate.py`); CLI `research-companion refcheck`.
- ✅ 🟢 **#2 Contribution extraction** — extracts contribution/problem claims + evidence. → `research_companion/agents/problem.py` (`ProblemStatementAgent`) + `research_companion/extract.py`.
- ✅ 🟢 **#3 Multi-source prior-art retrieval** — OpenAlex/arXiv/CrossRef (+ DBLP via the opt-in connector for CS prior art) + canonical-ID dedup. Results that are the paper itself, or dated after it, are set aside before the novelty check. → `research_companion/agents/priorart.py` + `research_companion/refcheck/retrieval.py`.
- ✅ 🟢 **#4 Evidence verifier** — anchor/exact→normalized→fuzzy quote match vs fulltext; unverified quotes demoted. → `research_companion/rebuttal/verify.py` (`verify_quote`, `locate_quote`).
- ✅ 🟡 **#5 Contribution-level comparison** — claim × prior art / concept-graph neighborhood; polarity-typed matches. → `research_companion/agents/novelty.py` (`NoveltyAgent`) + `research_companion/compare.py`.
- ✅ 🟡 **#6 Novelty report + graph view + CLI** — aggregated verdicts, interactive graph, CLI. → `research_companion/report.py`, `research_companion/viz.py`, CLI `review` / `compare`; lab dashboard.

## Phase 2 — Reviewer critique + venue fit — COMPLETE
- ✅ 🟡 **#7 Scope/venue-fit checker** — matches contributions+abstract against a venue's scope with a deterministic topic-overlap prefilter grounding an LLM fit verdict (strong/moderate/weak/out_of_scope + desk-reject risk). → `research_companion/venues.py` (CS/ML registry + `topic_overlap`) + `research_companion/agents/venuefit.py` (`VenueFitAgent`, `normalize_verdict`); CLI `review --venue <slug>`. Cross-discipline coverage tracked as #11.
- ✅ 🟡 **#8 Reviewer-style critique engine** — multi-agent pass (methodology/rationale/discussion/fatal-flaw) with confidence scoring. → `research_companion/agents/orchestrator.py` coordinating the `review` lanes (`citation` / `priorart` / `novelty` / `confidence` and the integrity lanes); CLI `review`. (`problem` and `tracker` are library-level agents, not part of the `review` pipeline.)
- ✅ 🟡 **#9 Severity-ranked actionable report** — findings are now classified into critical/major/minor and ranked worst-first (OpenJudge Criticality-Verification pattern) on top of the existing confidence scores. → `research_companion/agents/severity.py` (`rank_findings`, `SeverityAgent`); rendered at the top of `report.py`.
- ✅ 🟡 **#10 Framing/structure advisor** — IMRaD section parse + section-by-section guidance. → `research_companion/sections.py` + `research_companion/alignment.py`; CLI `align`.

## Phase 3 — Universal reach + integrity
- ✅ 🔵 **#11 Cross-discipline venue knowledge base** — data-driven KB (`research_companion/data/venues.json`, 19 venues across 9 disciplines: ML, NLP, vision, data-mining/IR, biomedical, physics, psychology, economics, general) with per-venue scope, reporting checklists, and desk-reject rules; loaded by `venues.py` with a discipline model (`infer_discipline`, `suggest_alternatives`, `venues_for_discipline`). Feeds the venue-fit checker (#7) beyond CS/biomed and grounds its verdicts in real venue requirements. Extending it needs no code change — see `docs/VENUE_KB.md`.
- ✅ 🔵 **#12 Reproducibility / data-availability checker** — deterministic scan for public code/data links, availability statements, methods-completeness signals, and EQUATOR/PRISMA/CONSORT-family checklists → high/medium/low level + gaps. → `research_companion/reproducibility.py` + `research_companion/agents/reproducibility.py` (`ReproducibilityAgent`); rendered in `report.py`.
- ✅ 🔵 **#13 Ethics declarations + near-duplicate detection** — integrity-declaration detection ships (funding, conflict-of-interest, author contributions, ethics/IRB approval, informed consent → `research_companion/ethics.py` + `agents/ethics.py`), and **near-duplicate/overlap detection** ships as of 0.7.1 (deterministic local shingling vs your library, with an opt-in consent-gated external seam → `research_companion/overlap.py` + `agents/overlap.py`; CLI `check-overlap`). **Deferred:** true web-corpus plagiarism (needs an external similarity service + privacy model).
- ✅ 🔵 **#14 Accuracy benchmark** — labeled validation harness measuring verdict quality vs reviewers. → `research_companion/eval/` (`novelty_openreview.py`, `citation_pr.py`, `pvalue.py`) + `research_companion/agents/benchmark.py`; results in `eval/results/`.

## Shipped beyond the original plan (0.6.1–0.7.1)
- ✅ **Statistical soundness (Statcheck + GRIM)** — recompute reported p-values from the test statistic + df and flag inconsistencies; check reported means for arithmetic plausibility. Deterministic, dependency-free. → `research_companion/statcheck/` + `agents/statsoundness.py`; CLI `check-stats`.
- 🟠 **Reported numbers against your logs** — looks for each number a paper reports in a folder of experiment logs and result files, and says which it found. Deterministic and local; a number that is not found is reported as not found, never as wrong. Since 0.8 it is also a free agent on the Agents page (see "Shipped since 0.8"). Still tried on one real write-up only. → `research_companion/results_check.py`; CLI `check-results`.
- ✅ **Interoperability** — BibTeX/RIS export, `.bib` import (Zotero/Mendeley), and LaTeX `\cite`-key resolution. → `research_companion/interop/`; CLI `export-bib` / `import-bib` / `cite-tex`. All three are in the Lab since 0.8.
- ✅ **MCP trust-layer server** — exposes four deterministic, key-free verification tools (`verify_citation`, `ground_claim`, `citation_coverage`, `search_library`) to external agents. → `research_companion/mcp_server.py` + `mcp_tools.py`; CLI `mcp serve`.
- ✅ **Domain connectors (PubMed + Europe PMC)** — biomedical citation
  verification (incl. PMID-only refs), prior-art, and OA full-text ingest.
  Opt-in via `settings.connectors` / `--connectors`; off by default (the
  tool is byte-identical when disabled). → `research_companion/connectors/`.
- ✅ **DBLP connector** — the authoritative CS bibliography as a third opt-in
  domain connector (`--connectors dblp`), for citation verification and
  prior-art search; metadata-only, free API, off by default. A CS-aware nudge
  suggests it when a CS paper has unverified references. → `connectors/dblp.py`.
- ✅ **Graph enrichment** — typed citation polarity (based-on/support/contrast/
  refutation/mention, evidence-grounded) on the cross-paper graph + a labeled
  prior-art taxonomy in the report. → `agents/citation_polarity.py`,
  `taxonomy.py`, `agents/taxonomy.py`.
- ✅ **Desk-reject compliance linter** — deterministic, venue-gated checks
  (page/length limit, required sections, anonymization leaks, citation
  completeness) against structured venue-KB rules. → `compliance.py`,
  `agents/compliance.py`; CLI `check-compliance`.
- ✅ **Submission-readiness synthesis** — a single go/no-go verdict + a
  prioritized cross-lane action list at the top of every review, aggregated
  deterministically from whatever lanes ran (blockers = compliance
  desk-rejects; everything else a warning), with honest coverage caveats.
  → `readiness.py`.
- ✅ **Semantic (paraphrase) overlap** — an opt-in embedding-based pass in the
  near-duplicate lane that catches reworded/translated reuse the lexical
  shingler misses. Local sentence-transformers by default (optional
  `semantic` extra); the Hugging Face API only with explicit consent
  (`semantic_overlap_allow_remote`). → `semoverlap.py`.
- ✅ **Readiness LLM narrative** — an opt-in "reviewer's take" + prioritized fix
  plan written by the configured LLM on top of the deterministic readiness
  verdict. Grounded strictly in the readiness dict (it can rephrase and order
  the existing punch-list, never invent findings); display-only; off by
  default (`readiness_narrative` setting) and byte-identical when off.
  → `readiness_narrative.py`.
- ✅ **Cost-gated MCP tools (v2)** — `ask_library` (cited LLM Q&A over the
  library) and `review_draft` (the reviewer-style pipeline, read-only) join the
  MCP server behind a triple boundary: an explicit `mcp_costed_tools` opt-in
  (off by default), an LLM key for the resolved provider, and a per-call
  `mcp_cost_cap_usd` estimate cap with a structured refusal. A default
  `mcp serve` still exposes exactly the four key-free tools.
  → `mcp_tools.py`, `mcp_server.py`, `cost.py`, `review_runner.py`,
  `docs/mcp-schemas/tools.v2.json`.

## Shipped since 0.8

Everything here is in the code on `main`. "Shipped" means it runs and has
tests; it does not mean it was measured. What was not verified is listed under
"What's genuinely open" below and in `docs/RELEASE_0.9.md`.

### Paper writer
- ✅ **Paper projects: idea and results in, checked draft out** — six steps (idea, tables and figures, outline, write, check, paper). A model writes one section per call from passages of the library. A citation counts as verified only when its quote is found, word for word, in the passage the model was shown; every number is looked up in the result tables and files, then in the cited passages, and one that is not found is reported as not found, never as wrong. → `research_companion/paperwriter/` (`project.py`, `outline.py`, `write.py`, `review.py`, `assemble.py`, `api.py`); prompts in `research_companion/prompts.py`; Lab page `lab/static/js/views/paper.js` + `paperHelpers.js`; CLI `research-companion paper new|list|show|write|check`.
- ✅ **Tables and figures from a results folder** — tables read from `.csv`/`.tsv`/`.json`/`.jsonl`/`.md` with every cell kept as written; bar and line charts and method diagrams drawn by code as SVG; charts suggested by rule from the columns. No model. → `paperwriter/tables.py`, `paperwriter/figures.py`; CLI `paper tables`.
- ✅ **Find the literature, and papers to draw on** — several searches of the public catalogues merged into one list; a failed search is listed as failed. A found paper the author ticks is cited from its abstract only, and every place that shows the citation says so. Up to 8 library papers can be pinned to a section. → `paperwriter/literature.py`, `write.retrieve_sources`; CLI `paper find|found|use`.
- ✅ **Fix flagged sections** — one model call per flagged section; the revision is kept only when the check finds fewer problems in it. Code decides. → `write.revise_section(only_if_better=True)`, `write.sections_to_fix`. Lab only.
- ✅ **Reviewer's read, and answering the concerns** — one model call lists concerns, each of which must quote the paper; the quote is looked up and a concern whose quote is not there is kept and marked. Answering revises one section per call and keeps a revision only when the check finds no more problems in it. → `paperwriter/reviewer.py`. Lab only.
- ✅ **Exports** — Markdown, one print-ready HTML page, LaTeX with the figures written as TikZ, BibTeX, a zip of all of them, and a PDF build with a LaTeX tool already on the machine (latexmk, pdflatex or tectonic; none found means not built, with the reason). → `paperwriter/assemble.py`, `html.py`, `tikz.py`, `pdf.py`; CLI `paper export [--pdf] [--style-dir]`.
- ✅ **Hand-off to the Agents page** — the assembled paper is saved as a library record and made the draft, marked as written by this tool so the writer never cites it. → `paperwriter/handoff.py`. Lab only.
- ✅ **The paper in counts** — sections, citations verified, numbers found, and, beside a library paper, how many of that paper's references the draft also cites. Counts with totals; not a quality score. → `paperwriter/score.py`; CLI `paper score [--against]`.
- 🟠 **Benchmark on real papers** — writes a library paper again from its title and abstract with its own text withheld, then counts what was cited and verified. Cost is stated before a run (papers × sections model calls). The harness ships, on the command line and as a panel on the Paper page; **a benchmark large enough to trust has not been run** (see open item 3). → `paperwriter/bench.py`; CLI `paper bench`; Lab `lab/static/js/views/paperBench.js` + `paperBenchHelpers.js`.
- ✅ **One-call model reading of a handed-over paper** — offered on the Paper step after the hand-off; a changed paper drops the earlier reading. Tested with a stand-in model only. → `paperwriter/handoff.py`, `POST /api/paper-projects/{id}/read-draft`.

### Matching by meaning
- 🟠 **Embedding model on this machine** — a setting (`local_embeddings`, off by default) that ranks passages by meaning for Ask, the chat assistant and the paper writer with a model installed locally (the optional `semantic` extra). No passage text leaves the machine. Settings shows how many papers are ready and prepares the rest; vectors made by another model count as not ready. Tested with a stand-in model only (open item 5). → `research_companion/meaning.py`, `embed.py`; Lab `/api/meaning/status`, `/api/meaning/prepare`; CLI `research-companion embed [--status] [--enable]`.
- ✅ **The status says what is known about the model** — loaded, failed (with the loader's reason) or not tried; a failed model is never counted as in use. → `embed.local_model_state`, `meaning.status`.

### Agents page
- ✅ **Results checker agent** — the reported-numbers-against-your-logs check as a free agent that needs a results folder. → `agents/results.py` over `results_check.py`; CLI `run-agents <paper> results --results-folder`.
- ✅ **Rebuttal drafter in the Lab, with an editable split** — reviewer comments are split into concerns by fixed rules (free); the split can be corrected before the paid run, and the page states two model calls per concern. → `agents/rebuttal.py`, `rebuttal/segment.py`; Lab `/api/agents/split-reviews`; CLI `run-agents --reviews FILE`.
- ✅ **Result colours follow what was found** — green only when something was examined and every group passed; neutral when nothing was examined or something could not be checked. → `agents/findings.py` (`result_tone`).
- ✅ **Cost counts prerequisites** — a free agent that runs after a paid one is badged "Needs a paid check". → `agents/catalog.py`, `lab/static/js/agentsHelpers.js`.
- ✅ **Literature scout: more searches, what each result shares** — up to four searches limited to work up to the paper's year; each result says which of the paper's ideas and how many title words it shares; results are ranked by meaning when that is on and the model loads, and the result says which ordering was used. Ranking by meaning was tested with a stand-in model only. → `agents/priorart.py`.
- ✅ **Reference checker reads the paper's own reference list** — not the extraction's related-work strings; the result says which list was checked and how many lines could not be read. → `agents/citation.py`, `refcheck/parse.py`.
- ✅ **Statistics checker: result numbers and signs of spread** — a count from the text, shown when no test statistic is found. Not a finding. → `statcheck/spread.py`.

### Library, Draft and Settings
- ✅ **`.bib` import from the Lab, with a preview** — entries are added as details only (title, authors, year). → `interop/bibimport.py`; Lab `/api/library/import-bib`.
- ✅ **BibTeX / RIS export from the Library page** → `interop/bibtex.py`, `interop/ris.py`; Lab `/api/library/export`.
- ✅ **Details-only papers and "Add PDF"** — a paper with no text is shown as that, not as queued, and can be given its PDF. → `details_only` on the paper summary in `lab_api.py`; `lab/static/js/libraryHelpers.js`.
- ✅ **Check LaTeX citations from the Draft page** → `interop/latex.py`; Lab `/api/cite-tex`, `lab/static/js/components/citeTexDialog.js`.
- ✅ **Settings covers every setting** — NCBI key, embedding model, the reworded-passage overlap check, the command-line reviewer's summary, the MCP cost options. → `settings.py`, `lab/static/js/views/settings.js`.
- ✅ **Open-model providers** — `ollama` (native API, with a context length that refuses rather than cuts) and `openai_compatible` (any server speaking the OpenAI chat API), with one-click addresses for Gemini, Groq, OpenRouter, Together and LM Studio. A provider whose price is not known gets "price not known", never a dollar figure. → `research_companion/llm.py`, `cost.py`, `lab/static/js/settingsHelpers.js` (`COMPATIBLE_PRESETS`).

### Graph, Compare, Timeline, chat
- ✅ **Links between papers and one node per thing** — citation edges read from reference lists, shared-entity links, and "similar name" links that stay separate nodes. → `graph.py`.
- ✅ **Compare agrees with the graph** — the same naming rule; nearly-same names listed apart; a paper that was never read is said to be not read rather than to share nothing. → `compare.py`.
- ✅ **Timeline: one row per idea** — an idea that papers gave two kinds is one row. → `temporal.py`.
- ✅ **The chat assistant is shown the draft** it is asked about. → `converse.py`.

### Lab quality
- ✅ **A failed load is shown as a failure**, with the reason and "Try again", on Gaps, Timeline, Report and Graph. → `lab/static/js/loadStateHelpers.js`.
- ✅ **Cost stated on paid buttons before the click.** → `lab/static/js/costNotes.js`.
- ✅ **One notice row, grouped navigation, light-theme contrast, narrow windows.** → `lab/static/js/bannerStack.js`, `lab/static/index.html`, `lab/static/css/`.
- 🟠 **Keyboard focus kept inside open dialogs** — every dialog except the reader (open item 6). → `lab/static/js/focusTrap.js`.

### Reading reference lists
- 🟠 **Titles, margin line numbers, broken words, unnumbered lists** — a surname-first author list is no longer taken for the title; a run of margin line numbers is dropped; a list whose authors are written in full is split at the right places. One style is still read badly (open item 7). → `refcheck/parse.py`.

---

## What's genuinely open

Phases 1–3 are shipped, plus statistical soundness, interoperability, the MCP
trust-layer (now including the cost-gated `ask_library`/`review_draft` v2
tools), local near-duplicate detection, semantic (paraphrase) overlap, and the
work listed under "Shipped since 0.8". Items 1 and 2 are deliberately
deferred. Items 3 to 7 are things that shipped without the evidence or the
last piece they need:

1. **True web-corpus plagiarism** (🔵) — the local near-duplicate check ships (`overlap.py`, plus an opt-in embedding/paraphrase pass in `semoverlap.py`); detecting reuse against an external corpus needs a similarity service + a privacy model. The consent-gated `ExternalOverlapProvider` seam already exists; design the boundary before shipping a provider.
2. **Entity databases** (🟡) — additional metadata sources beyond the shipped DBLP/PubMed/Europe PMC connectors.
3. **A paper-writer benchmark large enough to trust** — `paper bench` and the Benchmark panel exist, and were run once on two papers (introduction and related work, one run each). That is an indication only: nothing can be concluded from it about how well the writer does, and no claim is made. Open: a run on enough papers, in more than one field, with the library each paper needs; and a look at how a long run behaves in the browser, where it is one request.
4. **Venue style files** — the paper writer loads a LaTeX style the author names and copies style files from a folder the author gives. No venue's style file is shipped, and none is fetched.
5. **Matching by meaning with a real model** — `local_embeddings`, `embed` and the scout's ranking by meaning were tested with a stand-in model only. No real embedding model was loaded in testing, so whether it finds better passages, and how long preparing a library takes, are not measured.
6. **Focus in the reader** — the reader now brings focus back when it lands on the page behind. Still to do: check it by hand with a PDF frame open, where Tab passes through the frame's own controls.
7. **Reference lists with the year straight after the authors** — such a list still glues some entries together. Entries that cannot be read are counted and reported as not read.

Ongoing (no code, data authoring): grow the venue KB (`docs/VENUE_KB.md`) with
more venues/disciplines as needed — this is expected maintenance, not a blocking
roadmap item.

### Importable issues (remaining only)

To create these as GitHub issues, point at the repo you own (`gh repo set-default`) and run:

```bash
gh issue create --title "True web-corpus plagiarism provider" --label "phase-3,tier-3,research" \
  --body "Local near-duplicate detection ships (overlap.py) with a consent-gated ExternalOverlapProvider seam. Add a real web-corpus similarity provider; design the integration boundary and privacy model first."
```

## Known issues carried past v0.3.0 — RESOLVED

All three carried-forward issues were fixed in the roadmap-known-issues pass:

- ✅ **settings.embed_model is persisted but not consumed** — now wired through
  `qa`/`converse` ranking and the embedding backfill (arg → settings →
  `DEFAULT_EMBED_MODEL`); the "needs backfill" check is model-aware, so switching
  models re-embeds rather than silently falling back to BM25.
- ✅ **Gap-relevance threshold meant different things in BM25 vs hybrid mode** —
  `gaps._relevance_score()` now normalizes the prefilter score to a
  mode-independent `[0, 1]` (hybrid passes through; raw BM25 saturates via
  `s/(s+1)`), so `sim_threshold` has consistent meaning with or without an HF token.
- ✅ **publish.yml re-runs hard-fail on existing PyPI files** — `twine upload`
  now uses `--skip-existing`, making re-runs of a successful publish idempotent.

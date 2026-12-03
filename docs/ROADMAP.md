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

- ✅ 🟢 **#1 Reference validator** — validates the paper's bibliography against arXiv, CrossRef and OpenAlex (Semantic Scholar is not used here; DBLP available via the opt-in DBLP connector); flags suspect/unverified refs. LLM-free. → `research_companion/refcheck/` (`parse.py`, `retrieval.py`, `matching.py`, `validate.py`); CLI `research-companion refcheck`.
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
- 🟠 **Reported numbers against your logs** — looks for each number a paper reports in a folder of experiment logs and result files, and says which it found. Deterministic and local; a number that is not found is reported as not found, never as wrong. Command line only so far: no agent, no Lab view, and tried on one real write-up. → `research_companion/results_check.py`; CLI `check-results`.
- ✅ **Interoperability** — BibTeX/RIS export, `.bib` import (Zotero/Mendeley), and LaTeX `\cite`-key resolution. → `research_companion/interop/`; CLI `export-bib` / `import-bib` / `cite-tex`.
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

---

## What's genuinely open

Phases 1–3 are shipped, plus statistical soundness, interoperability, the MCP
trust-layer (now including the cost-gated `ask_library`/`review_draft` v2
tools), local near-duplicate detection, and semantic (paraphrase) overlap. The
remaining items are deliberately deferred:

1. **True web-corpus plagiarism** (🔵) — the local near-duplicate check ships (`overlap.py`, plus an opt-in embedding/paraphrase pass in `semoverlap.py`); detecting reuse against an external corpus needs a similarity service + a privacy model. The consent-gated `ExternalOverlapProvider` seam already exists; design the boundary before shipping a provider.
2. **Entity databases** (🟡) — additional metadata sources beyond the shipped DBLP/PubMed/Europe PMC connectors.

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

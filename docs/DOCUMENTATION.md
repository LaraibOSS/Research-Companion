# Research Companion — Full Documentation

**Version 0.9.1 · MIT License · https://github.com/LaraibOSS/Research-Companion**

This is the single consolidated reference for Research Companion: what it is, how
it is built, every feature it ships, and where it is going. For task-oriented
usage see [USER_MANUAL.md](USER_MANUAL.md); for the ingestion internals see
[DEVELOPER_GUIDE.md](DEVELOPER_GUIDE.md); for the plan of record see
[ROADMAP.md](ROADMAP.md).

0.9.1 is the release described here; 0.9.0 was the first of the 0.9 line on PyPI.
0.8.0 was tagged but never uploaded, so the PyPI release before 0.9.0 is 0.5.14. For what changed see [RELEASE_0.9.md](RELEASE_0.9.md) and
[RELEASE_0.8.md](RELEASE_0.8.md).

---

## 1. Overview & identity

Research Companion is a **local-first, open-source** tool for writing and
evaluating research papers. You give it papers — your own draft and the
literature around it — and a team of specialized agents reads them, builds a
shared knowledge graph, and answers the questions every author and reviewer
faces: *Are my references real? Is my contribution novel? Which papers support
or threaten my draft, and where? Have I read everything my bibliography cites?
Does the paper fit its venue? Is the work reproducible?*

Its single organizing principle is **verifiability**. Every verdict carries
evidence you can check; every quote is verified verbatim against the source
text; deterministic computation is preferred over LLM guesswork; and when
something cannot be verified, the tool says so on screen rather than hiding it.

**Key properties**
- **Local-first** — all state is plain files under `~/.research-companion/`.
  No database, no required server beyond the local Lab.
- **Deterministic-first** — most checks (references, reproducibility, ethics,
  severity, strength, suggestions, timeline, retrieval fallback) run with no LLM,
  so they are cheap, reproducible, and inspectable. Reference checks send titles
  or identifiers to public catalogues; the others need no network.
- **Verifiable** — grounded Q&A with `[S#]` citations, verbatim quote checking,
  char-span provenance to the exact source passage, an append-only event audit
  log, and reference validation against authoritative external records.
- **Honest about limits** — no misconduct/plagiarism claims, no semantic
  entailment, no autonomous code execution.

---

## 2. Installation & quickstart

```bash
pip install research-companion          # base CLI
pip install "research-companion[server]"  # + the web Lab (FastAPI/uvicorn)
pip install "research-companion[docling]" # + layout-aware parsing / OCR
pip install "research-companion[semantic]" # + an embedding model on this machine
pip install "research-companion[mcp]"     # + the MCP server

# the latest source, from a clone of the repository
pip install -e ".[server]"

# CLI quickstart
research-companion add https://arxiv.org/abs/2410.05779
research-companion build                 # LLM extraction (cached) + build the graph
research-companion view                  # interactive HTML graph
research-companion chat "what are the main approaches?"

# The Research Lab (browser workspace)
research-companion lab serve             # http://127.0.0.1:8765
```

- **Python:** `>=3.10,<3.14`.
- **Keys:** `ANTHROPIC_API_KEY` (default provider) or `OPENAI_API_KEY`; optional
  `HF_TOKEN` for semantic search. Stored in a local `.env`, never committed.
  A local model through Ollama needs no key (§5.4).
- **Offline demos (zero-key):** `python examples/demo_offline.py` (full review +
  rebuttal), `python examples/demo_lab_offline.py` (Lab event replay).

---

## 3. End-to-end workflow

Research Companion spans the paper lifecycle:

1. **Ideation / organization** — isolated *Researches* (workspaces).
2. **Discovery** — `discover` (Semantic Scholar topic search + citation expansion).
3. **Ingestion** — add arXiv/DOI/S2 IDs or PDFs; folder ingest; Docling/pypdfium.
4. **Knowledge graph** — concepts/methods/datasets/claims/results merged across papers.
5. **Q&A** — quote-grounded answers with `[S#]` citations and reader jump-to-span.
6. **Citation verification** — coverage (bibliography as ground truth) + placement.
7. **Novelty & alignment** — claim-level novelty vs prior art; draft alignment.
8. **Reviewer-grade checks** — venue-fit, severity ranking, reproducibility, ethics.
9. **Rebuttal** — grounded point-by-point reviewer responses.

---

## 4. Architecture

### 4.1 Data flow

A paper flows: **ingestion → text extraction → sectioning → LLM structured
extraction → graph delta → alignment/strength → retrieval → agents → report/UI.**

- **Ingestion** — `fetch.py::add_paper` pulls from arXiv/DOI/Semantic Scholar/local
  PDF. PDFs are parsed by `parsers/` (pypdfium2 default; docling optional).
- **Sectioning + extraction** — `sections.py` builds the section tree; `extract.py`
  does LLM structured entity extraction, cached on a prompt SHA.
- **Graph** — `graph.py::build_graph` merges per-paper entities into a cross-paper
  NetworkX graph persisted as `graph.json`.
- **Retrieval** — `qa.py` builds a section-unit index; `retrieve.py::rank_units`
  ranks (BM25 + optional embeddings) and returns grounded answers with `[S#]`
  citations and char-span provenance.
- **Agents** — the review DAG runs analysis agents over a paper.
- **Report** — `report.py` turns agent results into a self-contained HTML+JSON report.

### 4.2 The async agent runtime

The review is a small, dependency-ordered team of agents:

- **`agents/base.py`** — the `Agent` ABC (`name`, `role`, `depends_on`, async
  `run(ctx)`), plus `AgentContext` (holds `paper_id`, `bus`, a shared `data`
  blackboard) and `AgentResult`.
- **`agents/orchestrator.py`** — `run_agents()` validates the DAG (Kahn's
  algorithm; cycle/duplicate/unknown-dependency checks) and runs every ready agent
  concurrently via `asyncio.gather`. **Failure isolation is the contract:** one
  agent's exception never kills the run; dependents of a failed agent are skipped
  with an explicit `"dependency failed: <dep>"` reason.
- **`agents/bus.py`** — an in-process async pub/sub `Bus` with full history,
  mirroring every event to an optional append-only `EventLog`.
- **`agents/events.py`** — typed events (`AgentStarted`, `Finding`, `AgentDone`,
  `AgentError`, plus Lab pipeline events) and the JSONL `EventLog` audit trail.

`cli.py::_cmd_review` builds the agent list, wires a `Bus(log=EventLog(...))`, and
runs `asyncio.run(run_agents(...))`, persisting the report and a per-run JSONL log
under `~/.research-companion/…/runs/`.

### 4.3 Persistence — JSON store, no database

`store.py` keeps all state as files under `RESEARCH_COMPANION_DIR` (default
`~/.research-companion/`). Global state (`.env`, `settings.json`, workspace
registry) lives at the root; each workspace lives under `workspaces/<id>/`:

- `papers/<id-dirname>/` — one dir per paper: `paper.pdf`, `metadata.json`,
  `text.txt`, `extraction.json`, plus cached `sections`, `structure`, `alignment`,
  `strength`, `embeddings`, `gaps`, and the review report.
- `graph.json` (merged NetworkX graph) + `graph.html` (viz) at the workspace root.
- `runs/*.jsonl` — per-review agent event logs.
- `paper_projects/` — the paper writer's projects.

A **paper record** (`PaperMetadata`) holds `paper_id`, `title`, `authors`, `year`,
`abstract`, `source_url`, `arxiv_categories`, `added_at`, `parse_source`
(`pypdfium` / `docling` / `docling+ocr`), and `ocr_used`. Files are written
atomically (tmp + `os.replace`). There is **no SQL/NoSQL database**; the only
datastore-like dependency is NetworkX (in-memory, serialized to JSON).

### 4.4 Retrieval internals

- **BM25 (in-memory)** — `rank.py`: Okapi BM25 (`k1=1.5`, `b=0.75`), lowercase
  alphanumeric tokenization (≥3 chars, minus stopwords). Built fresh per query.
- **Chunking with char provenance** — `chunking.py::chunk_section` splits sections
  into ~1200-char overlapping windows (150 overlap) on paragraph/sentence
  boundaries; each chunk carries **absolute** `char_start`/`char_end` so
  `paper_text[char_start:char_end] == chunk_text` (exact reader highlighting).
- **Hybrid ranking** — `retrieve.py::rank_units` fuses `0.5·BM25 + 0.5·cosine` via
  per-pool min-max normalization; embeddings are optional (`embed.py`, cached per
  sub-chunk): Hugging Face vectors when `HF_TOKEN` is set, or a model on this
  machine when the `local_embeddings` setting is on (§5.4). **Deterministic
  degradation:** with no vectors it falls back to raw BM25 order bit-for-bit
  and tags results `mode: "bm25"` vs `"hybrid"`; it never raises for embedding
  reasons.

### 4.5 The Lab server

- **App factory** — `lab_api.py::create_lab_app(bus, *, llm=None)` builds a FastAPI
  app; FastAPI/uvicorn are lazily imported so the base package needs neither.
- **Serving** — `serve_lab(port=8765)` runs uvicorn on `127.0.0.1`; `GET /` returns
  the SPA `index.html`; static assets mount at `/static`.
- **API surface** — about 130 `/api` endpoints: papers CRUD/upload/retry, draft +
  citations (resolve/link) + placement, sections, graph, ingest (+scan), jobs,
  failures, align, ask, compare, settings, suggestions, workspaces, saved views,
  gaps, temporal, journey, search, converse, agents, library import/export,
  Zotero, matching by meaning, the paper writer (`/api/paper-projects`, in
  `paperwriter/api.py`) and its benchmark (`/api/paper-bench`), and
  `GET /api/events` (SSE stream). Requests from other web origins are refused
  (`cross_origin_rejection`).
- **Frontend** — a hand-rolled vanilla-JS SPA under `lab/static/js/`
  (`store.js`/`reducer.js`/`router.js`/`main.js`, `sse.js`, `components/*`,
  `views/*`, and `*Helpers.js` modules). No build step.

---

## 5. Feature catalog

### 5.1 CLI reference

| Command | Purpose |
|---|---|
| `add <target…> [-f FILE] [--title] [--authors] [--year]` | Add arXiv/DOI/S2/local-PDF paper(s); batch from file. The three detail flags are for a single local PDF |
| `build [--provider] [--model] [--force]` | LLM entity extraction (cached) + build graph |
| `cost-estimate [--provider] [--model]` | Projected API cost for the next build |
| `view [--no-open]` | Render/open the interactive HTML graph |
| `chat ["question"] [--depth N]` | Graph-traversal RAG Q&A with citations (one-shot or REPL) |
| `search <query> [-k KIND] [-n N] [--json]` | Keyword search over graph nodes |
| `list [--json]` / `remove <id>` / `stats` | Library management + graph statistics |
| `acquire [id] [--all] [--list]` | Retry the PDF for a paper that could not be fetched |
| `export [--format markdown\|csv\|json\|obsidian] [--output PATH]` | Export the graph to portable formats |
| `discover [topic] [--expand] [--add] [-n N] [--year-min] [--year-max] [--min-citations]` | Semantic Scholar topic search / citation expansion |
| `refcheck <id> [--connectors NAMES] [--json]` | Validate references against arXiv, CrossRef, OpenAlex and Semantic Scholar |
| `check-stats <id> [--json]` | Recompute reported p-values (Statcheck) + GRIM mean check |
| `check-results <id> --against FOLDER [--json]` | Look for the paper's reported numbers in a folder of logs and result files (local, no model calls) |
| `check-overlap <id> [--semantic] [--allow-remote] [--external] [--json]` | Near-duplicate passages vs the library; `--semantic` adds the reworded-passage pass; external is opt-in/consent-gated |
| `check-compliance <id> --venue SLUG [--json]` | Check a paper against a venue's submission rules (desk-reject linter) |
| `embed [--status] [--enable] [--json]` | Prepare the library so passages are matched by meaning as well as words. Free |
| `export-bib [--format bibtex\|ris] [-o FILE]` | Export the library as BibTeX/RIS |
| `import-bib <file.bib>` | Import a Zotero/Mendeley `.bib` into the library |
| `import-zotero [--collection KEY] [--dry-run] [--json]` | Import from the Zotero desktop app through its local API (read-only; `--list-collections` lists keys) |
| `cite-tex <file.tex> [--bib FILE] [--json]` | Resolve a LaTeX draft's `\cite` keys against a `.bib` |
| `mcp serve [--transport stdio\|sse]` | Run the MCP trust-layer server (verification tools for external agents) |
| `agents [--json]` | List the agents: what each does, what it costs, how to run it |
| `run-agents <id> <agent…> [--venue] [--problem-statement TEXT] [--reviews FILE] [--results-folder FOLDER] [--json]` | Run chosen agents on one paper; their dependencies are added |
| `review <id> [--fast] [--report DIR] [--serve] [--port N] [--venue SLUG] [--connectors NAMES] [--json]` | Run the review team |
| `rebuttal <id> [--reviews FILE] [--emit-segments FILE] [--segments FILE] [--tone …]` | Grounded point-by-point reviewer replies; the two segment flags let you correct the split first |
| `paper <subcommand>` | The paper writer (table below) |
| `set-draft [id] [--clear] [--show]` | Designate/clear/show the draft paper |
| `align <id> [--against DRAFT] [--force]` | Score a paper against the draft |
| `ask ["question"] [-k N] [--section ID] [--json]` | BM25-retrieved section Q&A with `[S#]` sources |
| `compare <A> <B> [--no-summary]` | Entity/results overlap + optional LLM narrative |
| `gaps [--refresh]` / `timeline` | Research-gap analysis / temporal overview |
| `workspace list\|create\|use` | Manage isolated research workspaces |
| `lab serve [--port N] [--no-open]` / `lab ingest <folder> [--no-align]` / `lab failures` | The web Lab (server, folder ingest, failure list) |

Commands that call a model take `--provider` (`anthropic`, `openai`,
`openai_compatible`, `ollama`) and `--model` for one run. `--connectors` takes
comma-separated names (`europepmc`, `pubmed`, `dblp`); all are off by default.

**`paper` subcommands.** These work on the same projects as the Lab's Paper page.
Cost uses the catalogue's words: `free` (this machine), `network` (public
catalogues), `model` (paid calls to your provider). Every `model` command prints
its plan and spends only with `--yes`.

| Subcommand | Purpose | Cost |
|---|---|---|
| `new <title> [--idea-file FILE] [--venue VENUE] [--results FOLDER]` | Start a paper project with the standard outline | free |
| `list [--json]` | List the paper projects of the open research | free |
| `show <project>` | The outline, and what each written section's check found | free |
| `tables <project>` | Read the tables in the results folder | free |
| `write <project> [--section ID] [--yes]` | Write sections, one model call each | model |
| `find <project> [--query WORDS] [--all]` | Search the public catalogues for papers to cite; sends only the words of each search | network |
| `found <project> [--all] [--json]` | The papers the last search found, and which are in use | free |
| `use <project> KEY… \| --none` | Choose which found papers the writer may cite, from their abstracts only | free |
| `check <project> [--json]` | What could not be verified | free |
| `fix <project> [--section ID] [--yes]` | Revise the sections whose check found a problem; a revision is kept only when the check finds fewer problems in it | model |
| `review <project> [--yes] [--json]` | A reviewer's concerns from one model call; each concern's quote is looked up in the paper | model |
| `answer <project> [--section ID] [--yes]` | Revise sections to answer the reviewer's quoted concerns; a revision is kept only when the check finds no more problems in it | model |
| `make-draft <project>` | Save the paper to the library and make it the draft, so the agents can check it | free |
| `score <project> [--against PAPER_ID] [--all] [--json]` | The paper in counts, optionally beside a real paper's reference list | free |
| `bench [PAPER_ID…] [--sections KINDS] [--find N] [--yes] [--json]` | Write library papers again from their abstracts, their own text withheld, and count the result. With no paper named it lists which can be used | listing free; a run is model |
| `export <project> --out FOLDER [--force] [--pdf] [--style-dir DIR]` | Write `paper.html`, `paper.tex`, `paper.md`, `refs.bib` and `figures/` to a folder; `--pdf` also builds `paper.pdf` with a LaTeX tool on this computer | free |

`fix`, `review`, `answer` and `make-draft` are in the source after release
`0.9.0`; that release has them on the Paper page only.

### 5.2 Agents

Source of truth: `research_companion/agents/catalog.py` (`CARDS`); list them with
`research-companion agents [--json]`. Cost is one of three words: `free` (runs on
this machine, no key, no network), `network` (sends titles or identifiers to
public catalogues, no key), `model` (paid calls to your model provider).

| name | Title | Cost | What you get back |
|---|---|---|---|
| ingest | Reader | free | Loads the paper and what was extracted from it, and places it in your library's graph |
| priorart | Literature scout | network | Searches scholarly catalogues for work related to the paper |
| citation | Reference checker | network | Looks every reference up and reports it as found, found with mismatched details, or not found |
| statsoundness | Statistics checker | free | Recomputes reported p-values and tests whether reported means are arithmetically possible |
| results | Results checker | free | Looks for each number the paper reports in the logs and result files in a folder you choose |
| overlap | Overlap checker | free | Flags passages that closely repeat another paper in your own library |
| compliance | Venue rules checker | free | Checks the paper against the target venue's submission rules |
| reproducibility | Reproducibility checker | free | Looks for public code and data, an availability statement, and a complete methods description |
| ethics | Declarations checker | free | Looks for funding, conflict-of-interest, ethics and consent statements |
| novelty | Novelty assessor | model | Compares each claimed contribution with the related work that was found |
| citation_polarity | Citation stance reader | model | Labels how the paper uses each citation: builds on it, supports it, or contrasts with it |
| taxonomy | Theme mapper | model | Groups the related work into labelled themes |
| benchmark | Benchmark finder | free | Suggests evaluation benchmarks that related work used |
| venuefit | Venue fit assessor | model | Judges whether the paper's scope matches the target venue |
| problem | Problem statement refiner | model | Sharpens your problem statement against your library and the related work found |
| tracker | New work watcher | network | Sweeps recent publications for new work on the paper's topics |
| confidence | Confidence scorer | free | Gives each claim a confidence value and an uncertainty band from the checks above |
| severity | Triage | free | Ranks every finding so you fix what matters first |
| rebuttal | Rebuttal drafter | model | Drafts a response to each reviewer concern, grounded in the paper |

A `free` agent can depend on a paid one: `confidence` and `severity` run after
`novelty`, and the Agents page badges them "Needs a paid check". Some agents need
an input: `compliance` and `venuefit` a venue, `results` a results folder,
`problem` a problem statement, `rebuttal` reviewer comments.

Dependencies are declared via `depends_on`; `review` wires ingest + citation +
priorart + statsoundness + reproducibility + ethics + overlap always-on, adds
novelty + citation_polarity + confidence + benchmark + severity + taxonomy unless
`--fast`, and adds venuefit + compliance when `--venue` is given. `results`,
`problem` and `tracker` are not part of `review`; run them with `run-agents` or
from the Agents page.

### 5.3 The Research Lab UI

- **Pages** — the sidebar groups them by research stage. Home (journey +
  next-best-action) and Researches come first. **Collect:** Brainstorm (start
  from an idea: find papers, directions, a novelty check), Library (cards/list,
  filters, `.bib` and Zotero import, BibTeX/RIS export). **Understand:** Graph
  (live vis.js growth, Draft/Explore modes), Timeline, Gaps, Ask, Compare.
  **Write:** Draft (alignment cards, LaTeX citation check), Report (a cited
  literature review of the library on a topic), Paper (the paper writer, with
  its Benchmark panel), Notes (saved notes and revision checklist). **Check:**
  Agents (choose agents to run on a paper, with the cost shown first). Then
  Help (guides and glossary, a panel) and Settings. Suggestions has a route but
  no sidebar button.
- **Views** — one module per page in `lab/static/js/views/`: `home`,
  `researches`, `brainstorm`, `library`, `graph`, `timeline`, `gaps`, `ask`,
  `compare`, `draft`, `report`, `paper` (+ `paperBench`), `notes`, `agents`,
  `settings`, `suggestions`.
- **Panels/components** — Citation Coverage (`citationsPanel.js`), Citation
  Placement (`placementPanel.js`), Reader (`reader.js`, char-offset highlight),
  Companion chat (`conversePanel.js`), Suggestions (`suggestionsPanel.js`), Help
  (`helpPanel.js`), LaTeX citation check (`citeTexDialog.js`), ingest modal +
  progress dock, welcome/key-prompt dialog, workspace switcher, toasts.

### 5.4 Key end-user features

- **Ingestion pipeline** — pluggable parser layer; pypdfium2 default, optional
  Docling for layout/reading-order/tables/figures and forced full-page OCR.
  Docling runs in an **isolated subprocess** so a native crash/timeout falls back
  to pypdfium instead of killing the Lab; truncated parses fall back too. Folder
  ingest with pre-scan + per-file selection.
- **Library / dedup / metadata** — cross-source de-duplication (same paper via
  arXiv and as a local PDF); auto-extracted title/authors/year with a "Needs
  metadata" fallback and manual edit; OCR badge.
- **Citation coverage & placement** — your draft's bibliography as ground truth
  (in-library vs missing, one-click add, partial-coverage disclaimer); placement
  checks each `[n]` and author-year citation is in the right section.
- **Quote-grounded Q&A** — section-scoped answers with `[S#]` citations; verbatim
  quote verification surfaces `unverified_quotes`; click a citation to open the
  reader at the exact char span.
- **Alignment & strength** — per-section strengthens/challenges/alternative
  verdicts with verified evidence quotes; deterministic strength scoring.
- **Reviewer-grade checks (0.6)** — venue-fit, severity ranking, reproducibility,
  and integrity declarations (see §5.2 and [RELEASE_0.6.md](RELEASE_0.6.md)).
- **Rebuttal** — splits reviews, groups duplicate concerns, quotes only real
  passages (unground spans flagged), assembles a planned-revisions changelog.
- **Reports** — self-contained `report.html` + `report.json`; live SSE dashboard.
- **Interoperability** — BibTeX/RIS export of the library (`export-bib`), `.bib`
  import from Zotero/Mendeley (`import-bib`), and LaTeX `\cite`-key resolution
  against a `.bib` (`cite-tex`) — deterministic, in `research_companion/interop/`.
  All three are also in the Lab: `.bib` import from **Add papers** with a preview
  (entries are added as details only: title, authors, year, no paper text),
  BibTeX/RIS export from the Library page, and the LaTeX citation check on the
  Draft page.
- **Zotero import** — reads the library of the Zotero desktop app on this
  computer through its local API (`interop/zotero.py`; `import-zotero`, and in
  the Lab). Nothing is written to Zotero. An item without a PDF is added as
  details only.
- **MCP trust-layer** — `research-companion mcp serve` exposes four deterministic,
  key-free tools (`verify_citation`, `ground_claim`, `citation_coverage`,
  `search_library`) to external agents over MCP. Logic in
  `research_companion/mcp_tools.py`; SDK wiring in `mcp_server.py` (optional `[mcp]`
  extra, lazily imported); versioned schemas in `docs/mcp-schemas/`. Two paid
  tools, `ask_library` and `review_draft`, are added only with the
  `mcp_costed_tools` setting on (off by default), a key for the provider, and a
  per-call cost cap (`mcp_cost_cap_usd`).
- **Near-duplicate detection** — `research-companion check-overlap` flags passages
  that near-duplicate another paper in your **own library** (deterministic k-word
  shingling + containment, `research_companion/overlap.py`), with char-span
  provenance. Local-only by default; an opt-in, consent-gated external-provider seam
  (`check-overlap --external`) exists for web-corpus checking but ships no provider
  and sends nothing off-machine without an explicitly registered provider + consent.
- **Reworded-passage overlap** — an opt-in second pass in the same check
  (`research_companion/semoverlap.py`; the `semantic_overlap` setting or
  `check-overlap --semantic`) that compares passages by embedding, to catch reuse
  the word-based pass misses. It uses a model on this machine (the `semantic`
  extra); a remote model only with explicit consent (`--allow-remote`). A pass
  that was asked for and did not run is reported as not run.
- **Matching by meaning** — `research_companion/meaning.py`. The
  `local_embeddings` setting (off by default) ranks passages by meaning as well
  as words for Ask, the chat assistant and the paper writer, with an embedding
  model installed on this machine (the `semantic` extra). No passage text leaves
  the machine. Settings and `embed --status` say how many papers are ready;
  vectors made by another model count as not ready. If the model is off, not
  installed or fails to load, passages are matched by their words only and the
  status says so, with the loader's reason. Tested with a stand-in model only.
- **Paper writer** — `research_companion/paperwriter/`; the Lab's Paper page and
  `research-companion paper`. Six steps: idea, tables and figures, outline, write,
  check, paper.
  - Tables are read from the `.csv`/`.tsv`/`.json`/`.jsonl`/`.md` files of a
    results folder with every cell kept as written; charts and method diagrams
    are drawn by code. No model.
  - A model writes one section per call from the idea, the tables and passages
    of the library. The number of calls is stated first.
  - Every citation needs a quote, and code looks the quote up. A citation counts
    as verified only when its quote is found, word for word, in the passage the
    model was shown. That is all "verified" means: whether the sentence follows
    from the passage is for the author to read.
  - Every number is looked up in the result tables and files, then in the cited
    passages. One that is not found is reported as not found, never as wrong.
  - Find the literature searches the public catalogues (`network`; only the
    search words are sent). A found paper is cited from its abstract only, and
    the reference list says it was not read. It can also look up, by title,
    the papers that two or more of the library's papers cite and the library
    does not hold (read from their reference lists on this machine).
  - Fix flagged sections: one model call per flagged section; the revision is
    kept only when the check finds fewer problems in it. Code decides.
  - Reviewer's read: one model call lists concerns; each must quote the paper,
    and a concern whose quote is not found is kept and marked. A model's
    opinion, not a check.
  - Hand-off: the assembled paper is saved to the library and made the draft, so
    the agents on the Agents page can run on it.
  - Export: Markdown, one HTML page, LaTeX with figures as TikZ, BibTeX, and a
    PDF built with a LaTeX tool already on the computer (latexmk, pdflatex or
    tectonic). If none is found, nothing is built and the reason is given. No
    venue style files are shipped.
- **Paper-writer benchmark** — `paperwriter/bench.py`; `paper bench` and the
  Benchmark panel on the Paper page. It writes a library paper again from its
  title and abstract with its own text withheld, then counts citations whose
  quote was found and how many of the real paper's references the draft also
  cites. Counts with totals; no model judges the writing. Cost is stated first:
  papers × sections model calls, at most 10 papers a run. In the source after
  release `0.9.0` a Lab run goes on in the background and is saved after every
  paper; in `0.9.0` itself the page must stay open. It has been run once, on two
  papers. That is an indication only.
- **Open-model providers** — besides Anthropic and OpenAI, the provider can be
  `ollama` (a local model, no key) or `openai_compatible` (any server that speaks
  the OpenAI chat API). Settings has one-click addresses for Google Gemini, Groq,
  OpenRouter, Together AI and LM Studio; a button fills the address only. These
  two providers have no default model. A provider whose price is not known gets
  "price not known" in cost estimates, never a dollar figure. → `llm.py`,
  `cost.py`.

---

## 6. Tech stack & dependencies

- **Build:** setuptools ≥68. **Python:** `>=3.10,<3.14`.
- **Runtime deps:** `anthropic>=0.40`, `openai>=1.40`, `pypdfium2>=4`,
  `httpx>=0.27`, `networkx>=3.0`, `jinja2>=3.1`, `feedparser>=6.0`.
- **Optional extras:** `server`/`demo` = `fastapi>=0.110` + `uvicorn>=0.29` +
  `opentelemetry-api<1.47`; `docling` = `docling>=2`; `mcp` = `mcp>=1.0,<3` (the
  MCP trust-layer server); `semantic` = `sentence-transformers>=2.2` (embedding
  model on this machine); `dev` = pytest, pytest-asyncio, ruff, fastapi, uvicorn,
  `opentelemetry-api<1.47`.
- **Entry point:** `research-companion = research_companion.cli:main`.
- **Version:** single source of truth in `pyproject.toml`; `__init__.py` reads
  installed metadata so `--version` never drifts.
- **Tests:** pytest (`testpaths=["tests"]`, `asyncio_mode="auto"`, a `slow`
  marker) — about 4,500 Python tests; `node --test tests/js/*.test.mjs` — about
  1,380 JS tests. `scripts/check_test_count.py` fails if either count shrinks.
- **Lint:** ruff (line-length 110, `E501` ignored, select `E,F,I,B,UP,SIM`).

---

## 7. Design principles

- **Local-first** — plain files, in-memory graph, no DB, no required server.
- **Deterministic-first** — deterministic engines are foregrounded; retrieval
  degrades bit-for-bit to pure BM25 when embeddings are unavailable.
- **Verifiability** — grounded answers, verbatim quote checks, `refcheck` against
  authoritative records, and a typed append-only event audit trail.
- **Char-span provenance** — absolute offsets thread from chunking → Q&A → reader
  so the exact evidence span is highlightable.
- **Honesty boundaries** — failures surface honestly (`text_quality`,
  `IngestFailed`, `FAILED` lanes); checks report only what they compute and skip
  ambiguous cases rather than guess.

---

## 8. Roadmap — where this is going

Shipped through **0.9.0**: the full novelty MVP (Phase 1), reviewer critique +
venue fit (Phase 2), universal reach + integrity (Phase 3 — venue KB,
reproducibility, integrity declarations), a deterministic **statistical soundness**
checker (Statcheck + GRIM), **interoperability** (BibTeX/RIS export, `.bib` import,
LaTeX `\cite`-key resolution, Zotero import), the **MCP trust-layer server** (four
key-free tools, plus two cost-gated tools that are off by default), and
**near-duplicate detection** (`check-overlap`: local shingling overlap vs your
library, an opt-in reworded-passage pass, and an opt-in consent-gated external
seam). Also shipped: opt-in **domain connectors** (PubMed, Europe PMC, DBLP), the
**desk-reject compliance linter** (`check-compliance`), citation stance and a
prior-art taxonomy in the review, a submission-readiness summary, and the check of
**reported numbers against your logs** (`check-results`; tried on one real
write-up only).

0.8 made the checks that need no model run without a paid step, and made a check
that did not run never read as a pass. 0.9 added the **paper writer** and its
exports, the **benchmark** harness for it, **matching by meaning** on this
machine, the Results checker and Rebuttal drafter on the Agents page, `.bib`
import and BibTeX/RIS export in the Lab, and **open-model providers** (Ollama and
OpenAI-compatible servers). See [ROADMAP.md](ROADMAP.md), "Shipped since 0.8".

Shipped is not the same as measured. Open, per [ROADMAP.md](ROADMAP.md):

- **True web-corpus plagiarism** — needs an external similarity service and a
  privacy model. The consent-gated seam exists; no provider ships. Deferred.
- **More entity databases** — metadata sources beyond DBLP, PubMed and Europe PMC.
  Deferred.
- **A paper-writer benchmark large enough to trust** — the harness was run once
  on two papers. Nothing can be concluded from that about how well the writer
  does.
- **Venue style files** — the writer loads a LaTeX style the author names; none is
  shipped or fetched.
- **Matching by meaning with a real model** — tested with a stand-in model only.
- **Focus in the reader** — in the source after `0.9.0` the reader brings focus
  back when it lands on the page behind. Not yet checked by hand with a PDF
  frame open.
- **Reference lists** — entries that cannot be read are counted and reported,
  not dropped. Some layouts are still read unevenly.

**Out of scope (non-goals):** misconduct/fraud claims, semantic entailment,
autonomous code execution, cloud/multi-user, GRIMMER/SPRITE (SD-level), and
typesetting LaTeX itself: the paper writer exports `paper.tex` and builds the
PDF with the LaTeX tool already on your computer.

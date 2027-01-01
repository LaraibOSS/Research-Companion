<div align="center">

<img src="docs/images/logo.png" alt="Research Companion" width="190">

<h1>Research&nbsp;Companion</h1>

**Every AI research tool generates. This one checks.**

[![research-companion on PyPI](https://img.shields.io/pypi/v/research-companion?style=flat-square&label=research-companion%20on%20PyPI&color=0b7285)](https://pypi.org/project/research-companion/)
[![MIT licensed](https://img.shields.io/badge/MIT-licensed-informational?style=flat-square)](LICENSE)
[![Python 3.10–3.13](https://img.shields.io/badge/python-3.10%E2%80%933.13-blue?style=flat-square)](pyproject.toml)
[![CI](https://img.shields.io/github/actions/workflow/status/LaraibOSS/Research-Companion/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/LaraibOSS/Research-Companion/actions/workflows/ci.yml)

[![5,922 tests, both suites ratcheted in CI](https://img.shields.io/badge/5%2C922%20tests-both%20suites%20ratcheted%20in%20CI-2b8a3e?style=flat-square)](tests)
[![Deterministic core runs with no API key](https://img.shields.io/badge/deterministic%20core-runs%20with%20no%20API%20key-8250df?style=flat-square)](#why-research-companion)
[![20 degradation mechanisms proved in CI](https://img.shields.io/badge/20%20degradation%20mechanisms-proved%20in%20CI-c2255c?style=flat-square)](docs/DEGRADATION_REGISTRY.json)
[![Your library is stored on your machine](https://img.shields.io/badge/your%20library-stored%20on%20your%20machine-e8590c?style=flat-square)](#configuration--security)

Drop in papers. Get a knowledge graph you can question, answers with citations to
the exact page, and a read on your own draft before a reviewer sees it.

**[Take the tour ↓](#the-tour) · [See it in full](https://laraiboss.github.io/Research-Companion/) · [Walkthrough](docs/WALKTHROUGH.md) · [Install](#installation) · [Skills](#claude-code-skills)**

</div>

---

## The tour

Eleven steps, each one building on the last. Every screenshot below is one run on
one library — eleven papers on efficient LLM inference, plus a draft — so what
you see in step 9 is what step 1 grew into.

You can stop at any step and still have something useful.

<br>

### 1 · Add papers

Paste an arXiv ID, a DOI, a URL, or point it at a folder of PDFs.
That is the whole setup.

```bash
research-companion add 2309.06180
```

<img src="docs/images/library.png" alt="The Library tab: papers added, shown as cards with authors, year and evidence strength">

If a publisher blocks the automatic download — some do, even for articles they
themselves mark open access — the tool looks for a legitimate free copy
elsewhere first, including the paper's own arXiv preprint by title. What it
still cannot fetch is queued under **Needs you** with a plain-language reason
naming the publisher that refused, and a button that opens the article in
your browser. Download the PDF yourself and add it, or retry the whole queue
later with `research-companion acquire --all`.

**Already using Zotero?** Bring the library in with one step. Zotero 7 or
later serves your library to other programs on this computer once you tick
*Settings → Advanced → "Allow other applications on this computer to
communicate with Zotero"*. No Zotero account or key is involved, and nothing
is written back to Zotero.

```bash
research-companion import-zotero --dry-run    # see what would happen first
research-companion import-zotero              # or --collection KEY (see --list-collections)
```

Each item is added by its arXiv id or DOI when it has one, else from the PDF
Zotero already holds, else as details only; items already in your library are
skipped. In the Lab, the same import is the **Import from Zotero** tab of *Add
papers*, with a Preview before anything is added. Importing does not start
any paid analysis.

<br>

### 2 · It maps the ideas, not the citations

Five papers using one method become **one node** linked to all five — concepts,
methods, datasets, claims and results, drawn from the papers themselves. This is
what your corpus is actually made of.

<img src="docs/images/graph.png" alt="The Graph tab: a concept-level knowledge graph of concepts, methods, datasets and claims">

> **What it is honest about:** this is density *within your corpus*, not the field.
> Load six papers on one method and that method will look dominant.

<br>

### 3 · Ask it anything

Plain language in, an answer out — with a citation after every claim, down to the
**paper and section**. Click any citation to open the source at that passage.

<img src="docs/images/ask.png" alt="The Ask tab answering a question with inline citation chips to specific papers and sections">

> **What it is honest about:** if your library does not cover the question, it says
> so rather than guessing. That refusal is the feature.

<br>

### 4 · Put two papers side by side

Shared ground, unique contributions, and a metric table built from what each
paper actually reported — a dash where a paper simply did not measure that.

<img src="docs/images/compare.png" alt="The Compare tab: two papers with shared and unique concepts and a table of reported metrics">

<br>

### 5 · See what is still unsolved

Every paper's own stated limitations and future work, gathered across the whole
library and marked open, partial or addressed. Not the tool guessing where the
gaps are — **the authors saying it**, with the quote to prove they did.

<img src="docs/images/gaps.png" alt="The Gaps tab: research gaps synthesised across the library, typed, status-marked and citing sources">

The same gaps laid over a timeline of when each concept, method and dataset
entered your corpus — so "this is new" becomes something you can look at.

<img src="docs/images/timeline.png" alt="The Timeline tab: concepts and methods plotted by year, with open gaps marked">

Read a gap, have a thought, write it down — and the note remembers **where you
were standing when you had it**. Not just which paper it concerned: the gap you
were looking at, with one click back to it.

<img src="docs/images/notes.png" alt="The Notes tab: a note carrying a ◇ Gap origin chip that links back to the gap it was written from, beside an older note with no origin">

Three weeks later that is the difference between a sentence you trust and a
sentence you have to re-derive. And if the gap is ever re-clustered away, the
note still reads — it just stops being a link. Less information, never a broken
screen.

<br>

### 6 · Or start with no papers at all

Type a topic and it searches real catalogues — OpenAlex, Semantic Scholar,
arXiv, Crossref, PubMed — and hands you the results to add one at a time.

<img src="docs/images/brainstorm.png" alt="The Brainstorm tab: a topic search returning real papers from OpenAlex with abstracts and Add buttons">

Then it turns what you collected into directions you could actually work on,
each one citing the papers and the open gaps behind it — and telling you exactly
how much it read to get there.

<img src="docs/images/directions.png" alt="Research Directions: proposed directions, each scored and citing the papers and gaps it came from">

<br>

### 7 · Write, with the literature beside you

Set your draft and every section is checked against your papers: which strengthen
it, which challenge it, which offer an alternative — each with the located quote
behind the judgement, marked verified or unverified.

<img src="docs/images/draft.png" alt="The Draft tab: per-section alignment cards showing stance, relevance and supporting quotes">

<br>

### 8 · Check where you cited it, not just whether

Every reference in your bibliography matched against your library, and every
in-text citation compared against the section it is *most relevant to*. Citing a
paper in Related Work when it belongs in Results is the kind of thing a reviewer
notices and you do not.

<img src="docs/images/citations.png" alt="The Citation placement panel: each cited paper with where it is cited, where it is most relevant, and a misplaced flag">

<br>

### 9 · Get a cited review of your own library

A topic becomes investigation questions you can edit **before** paying to answer
them — planning is one model call, answering is one per question.

<img src="docs/images/report.png" alt="The Report tab: a cited literature review with per-question coverage bars and citation chips">

> **What it is honest about:** the coverage number in that screenshot reads 1%,
> and it is left there. It counts passages our own keyword search judged relevant
> — a low number means the search cast a wide net, not that the answer is wrong.
> Reporting it flattered would make it useless.

<br>

### 10 · Check it before anyone else does

The last step costs nothing at all — no API key, no network beyond the public
catalogues. Every reference looked up for real, every reported statistic
recomputed, every venue rule checked.

```bash
research-companion refcheck    <paper_id>             # do the references exist? has any been retracted?
research-companion check-stats <paper_id>             # do the numbers add up?
research-companion check-results <paper_id> --against runs/   # are the reported numbers in your logs?
research-companion check-compliance <paper_id> --venue neurips
```

```text
OK [verified]   Vaswani et al. Attention is all you need. NeurIPS
OK [verified]   Devlin et al. BERT: pre-training of deep bidirectional transformers
XX [unverified] Zzyzx Q. Nonexistent. A paper that was never written anywhere.

Summary: 39 verified, 0 suspect, 1 unverified (40 references)
```

<br>

### 11 · Or let the agents do it

Every check and analysis above is also an **agent**: a named helper that does
one job on a paper and reports back. Open **Agents** in the Lab, tick the ones
you want, and press Run. Before you do, the page tells you which other agents
will run because yours depend on them, and whether anything will cost money.
Afterwards each agent says what it found, with the count it found it in
("9 found, 1 with mismatched details, 2 not found, of 12 references").

```bash
research-companion agents                                   # what each one does, and what it costs
research-companion run-agents <paper_id> citation statsoundness
research-companion run-agents <paper_id> problem --problem-statement "..."
```

| Cost label | Meaning |
|---|---|
| Free | Runs on your machine. No key, nothing sent anywhere. |
| Free, online | Looks titles and identifiers up in public catalogues. No key. |
| Uses your model | Makes paid calls to your model provider, or none if it is a local model. |

Results are added to the paper's review; running one agent never erases what
another found earlier.

<br>

---

## What makes it different

Most tools give you one axis: right or wrong, green or red. Research Companion
separates **four** states, everywhere, and refuses to collapse them.

| | means | shown as |
|---|---|---|
| **Verified** | a completed check established it | ✓ green |
| **Advisory** | a model judged it — not a fact | ⚑ amber |
| **Could not check** | attempted, could not finish | – muted |
| **Not applicable** | meaningless for this document | – muted |

A missing reference is never called *fabricated*. Zero statistics found is never
reported as *passed*. An unreachable catalogue is never evidence of absence.
That distinction is enforced in the type system, not left to copy discipline.

---

## Contents

- [The tour](#the-tour)
- [What makes it different](#what-makes-it-different)
- [Why Research Companion](#why-research-companion)
- [Quickstart](#quickstart)
- [Features](#features)
- [Claude Code skills](#claude-code-skills)
- [Installation](#installation)
- [Usage](#usage)
- [Documentation](#documentation)
- [Configuration & security](#configuration--security)
- [Roadmap](#roadmap)
- [Contributing](#contributing)
- [License](#license)

---

## Why Research Companion

Reading 50 papers to get up to speed on a field takes weeks. Existing tools fall into two camps, and neither does what researchers actually want — a graph of *ideas* (not just citations) built from *your own* corpus, that you can both navigate and chat with, on your own machine.

| | Open source | Concept graph | Chat over papers | Self‑hosted | Your own corpus |
|---|:---:|:---:|:---:|:---:|:---:|
| Connected Papers | ✗ | ✗ (citation‑only) | ✗ | ✗ | ✗ |
| ResearchRabbit | ✗ | ✗ | ✗ | ✗ | partial |
| Elicit / Consensus | ✗ | ✗ | ✓ | ✗ | partial |
| Semantic Scholar | partial API | ✗ | ✗ | ✗ | ✗ |
| **Research Companion** | **✓** | **✓** | **✓** | **✓** | **✓** |

Research Companion builds a **concept‑level** knowledge graph — concepts, methods, datasets, claims, results, citations — from your PDFs and arXiv links, then lets you **navigate** it visually and **chat** with it. Every answer cites the exact papers (and sections) it drew from, so you verify before you cite. Then it turns the same discipline on the paper *you're* writing: alignment scoring, an agentic review team, and integrity checks that open with a single **ready / revise / not ready** verdict.

> **Local‑first & honest by design.** The deterministic core runs with no API key and no network; anything that costs money or sends data anywhere is opt‑in, and the tool stays byte‑identical when a feature is off.

---

## Quickstart

```bash
git clone https://github.com/LaraibOSS/Research-Companion.git
cd Research-Companion
pip install -e .

# 1) Add a couple of papers, build the cross-paper graph
research-companion add https://arxiv.org/abs/2404.16130   # GraphRAG
research-companion add https://arxiv.org/abs/2410.05779   # LightRAG
research-companion build

# 2) Explore it
research-companion view                                    # interactive HTML graph
research-companion chat "how do GraphRAG and LightRAG differ?"   # cited answer
```

Prefer the browser workspace? Install the server extra and open the **Research Lab**:

```bash
pip install -e ".[server]"
research-companion lab serve      # opens http://127.0.0.1:8765
```

Drop a folder of PDFs into the Lab and papers stream into a live graph in real time. No API key? Try the fully offline demos:

```bash
python examples/demo_offline.py        # agentic review pipeline (6 lanes + rebuttal)
python examples/demo_lab_offline.py    # Research Lab event replay (papers, graph, strength)
```

> **Note on versions:** the source tree is at `0.9.1`. The `main` branch can be ahead of the PyPI release: anything merged after the latest tag is in the source only until the next release.

---

## Features

### 📚 Ingest & knowledge graph
- **Universal ingestion** — arXiv, DOI (Crossref), Semantic Scholar, and local PDFs; batch‑add from a file; folder ingest with a per‑file selection list and live status.
- **Robust PDF reading** — pypdfium2 by default; the optional **Docling** engine adds OCR for scanned/image PDFs plus layout‑aware sections, tables, and reading order. Scanned PDFs that yield no text **fail honestly** instead of entering your library empty.
- **Concept‑level graph** — the same method appearing in five papers becomes **one node** with edges back to each; co‑occurring concepts get weighted `co_mentioned` edges. Every entity records **which papers it appears in**.

### 💬 Chat, Ask & Compare
- **Graph‑traversal RAG** — lexical seed → BFS over the graph → structured context → cited answer. The graph topology *is* the relevance signal (no embedding step required).
- **Verifiable answers** — click a `[n]` citation and the source paper opens scrolled to and highlighting the exact passage the answer used.
- **Ask & Compare** — token‑efficient, section‑scoped Q&A, and a structured head‑to‑head of any two papers.

### ✍️ Your draft, reviewed
- **Draft alignment** — every paper scored against the paper you're writing (`strengthens / challenges / alternative`) with verified evidence quotes and a strong / moderate / weak strength colour. A draft set or created after its library was ingested shows its own outline immediately; one click on **Analyze this draft** aligns every library paper against it in the background (opt‑in, since it uses your model).
- **Agentic review** — a team of lanes (citation, prior‑art, novelty, statistical soundness, reproducibility, ethics, overlap, venue‑fit, compliance) topped by a single **submission‑readiness verdict** and a cross‑lane "fix this first" list.
- **Integrity checks** — desk‑reject compliance linter, p‑value/GRIM statistics recompute, and near‑duplicate/paraphrase overlap detection — deterministic and LLM‑free at the core.
- **Rebuttal assistant** — grounded, point‑by‑point replies to reviewers; any span the model can't ground is flagged `CHECK` rather than shipped.

### 🔎 Discover & interoperate
- **Discover missing papers** — topic search and citation‑expansion via Semantic Scholar (free, no key), deduped against your library.
- **Domain connectors** — opt‑in **PubMed**, **Europe PMC**, and **DBLP** so biomedical and CS references verify and prior‑art reaches beyond the general databases.
- **Interoperability** — read‑only Zotero import through Zotero's local API, BibTeX/RIS export, `.bib` import from Zotero/Mendeley, LaTeX `\cite`‑key resolution, and Obsidian/Markdown/CSV/JSON graph export.
- **MCP trust‑layer server** — four deterministic, key‑free verification tools for any MCP‑capable agent (plus two opt‑in costed tools behind an explicit setting and cost cap).
- **Claude Code skills** — `/refcheck` and `/submission-check` run the free, deterministic checks from inside Claude Code; `/literature-scout`, `/research-agents`, `/paper-review` and `/rebuttal` cover reading lists, choosing an agent, a pre-submission review and answering reviewers, stating any cost before it is spent. All run on a scratch workspace that never touches your real research. See [Claude Code skills](#claude-code-skills).

### 🧪 Research Lab (browser)
- **Live‑growing graph** over SSE, section‑wise subgraphs that keep retrieval focused, a built‑in reader (Text + original‑PDF tabs), a **Simplified** plain‑English reader, **Notes** you can capture anywhere and export as a revision checklist, an adaptive **Home** dashboard (a genuinely empty workspace opens on a two‑path first‑run chooser — *Brainstorm from an idea* or *I already have a draft* — then a product intro with quick‑nav to every tab, then a compact journey view with next‑steps and a timeline once you have a draft), and a **Researches** tab: a sortable table tracking every research — papers/analyzed/failed, draft + version count, citation coverage, strength mix, open items, and draft‑updated / last‑activity / created — with a persistent **+ New research** button plus rename / archive / delete.
- **Brainstorm tab** — start from just a topic: search the literature (optionally AI‑expanded into related queries), see what's already in your library at a glance, and add what you want; then **Generate directions** to turn your library + discovery results + open gaps into a ranked, citation‑backed list of research directions, **Check novelty** on any one of them to get a grounded verdict against real prior work, **Generate brief** to turn your session's papers into section headings seeded with cited, editable, note‑able bullet points to write around, and **Draft this direction** to turn a direction into a real, editable draft outline that flows straight into your existing draft pipeline. Your whole Brainstorm session (topic, papers, directions, the brief) is saved per research, so it's still there when you come back — the front door of the ideation pipeline.
- **Gaps tab** — every paper's self-declared limitations/future-work, synthesized into deduped, citation-backed, ranked themes across your whole library — typed (limitation/future-work), classified (method/resources/evaluation/application/problem), and flagged open/partial/addressed, complementing the Timeline's per-paper diamond view.
- **Report tab** — turn a topic into a structured, cited literature review over your own library: 4–6 LLM-generated investigation sub-questions grounded in your library's own concepts and papers, each answered by the same grounded, quote-verified Q&A engine behind Ask — with citation chips back to the exact paper/section — run as a background job with live "Answering N/M" progress; scope is explicitly your library, never the open web. Before running the (more expensive) answering pass, an editable **research plan** lets you review, edit, add, remove, and reorder the generated investigation questions — then **Run report** answers exactly the set you approved; the original one-click "Generate report" one-shot flow still works unchanged for anyone who wants to skip the checkpoint. An opt-in **Score evidence** pass rates each citation for relevance to its question and stance (supports/contradicts/neutral) toward its answer — an honest, clearly-labeled AI judgment, never presented as "verified". Every report also carries a free, LLM-free **coverage** signal — a per-question and overall bar showing how much of the library material our own search judged relevant actually made it into the citations, always labeled a BM25 heuristic (not ground truth) with auditable raw counts. A one-click **Download (.md)** lets you save or share the whole report as a plain markdown file — the same citations, badges, and honesty caveats, never stripped of context.
- **Paper tab** — write a draft paper from your own idea, your result files and your library, in six steps: idea, tables and figures, outline, write, check, paper. Tables are read from your `.csv`/`.tsv`/`.json`/`.jsonl`/`.md` result files and charts and method diagrams are drawn by code, not by a model; the page suggests the charts your tables can make (by rule from their columns) and draws them in one click. A model writes one section per call from passages of your library; a citation counts as verified only when its quote is found in the cited passage, and every number is looked up in your tables and results folder, with the table, column and row it was found in. You choose which papers a section must draw on. **Find the literature** runs several searches of the public catalogues at once (they start from your title and outline), merges the results, and lists a search that failed as failed; it can also look up, by title, the papers that two or more of your library's papers cite, and says how many were found, not found, or could not be looked up; a found paper you tick is cited from its abstract only, a quote is still checked against that abstract, and the reference list and the check say the paper was not read. You tick which sections, tables and figures go in. **Fix flagged sections** revises each section the check flagged and keeps a revision only when the check finds fewer problems in it. A **reviewer's read** lists a model's concerns, each with a quote looked up in your paper, and **Answer the reviewer's concerns** revises the quoted sections, keeping a revision only when the check finds no new problem in it. Download one HTML page that prints to a PDF from any browser (no LaTeX needed), Markdown, LaTeX (optionally loading a venue style you name; figures are written as TikZ so LaTeX draws them itself), BibTeX and figures as one zip, **build the PDF** with a LaTeX tool already on your computer (latexmk, pdflatex or tectonic; if none is found the page says so and builds nothing), or **make the paper your draft** so the Agents page can check it. **The paper in counts** (Check step) says how much is written, how many citations and numbers were verified, and, beside a paper from your library, how many of that paper's references the draft also cites; these are counts, not a quality score. Nothing unverified is shown as verified.
- **Honest "no research selected" state** — fresh installs and fully‑emptied libraries show a plain **Research: none** in the top bar instead of a hidden default workspace; `main` is now an ordinary, renamable research like any other.

<sub>📄 Full version history lives in the release notes: [0.9](docs/RELEASE_0.9.md) · [0.8](docs/RELEASE_0.8.md) · [0.7](docs/RELEASE_0.7.md) · [0.6](docs/RELEASE_0.6.md) · [0.5](docs/RELEASE_0.5.md) · [0.4](docs/RELEASE_0.4.md) · [0.3](docs/RELEASE_0.3.md) · [0.2](docs/RELEASE_0.2.md)</sub>

---

## Claude Code skills

Research Companion's commands also work without the UI. Six [Claude Code](https://claude.com/claude-code)
skills live in [`skills/`](skills/) and answer a researcher's question directly:

| skill | question | cost |
|---|---|---|
| [`/submission-check`](skills/submission-check/SKILL.md) | Would this get desk-rejected? Venue rules, statcheck/GRIM, self-overlap. | free |
| [`/refcheck`](skills/refcheck/SKILL.md) | Do these references actually exist? Are any retracted? CrossRef / OpenAlex / arXiv / Semantic Scholar. | free (network only) |
| [`/literature-scout`](skills/literature-scout/SKILL.md) | What should I read on this topic? Candidates from Semantic Scholar. | free (network only) |
| [`/research-agents`](skills/research-agents/SKILL.md) | Which agent do I want, and what will it cost? | free |
| [`/paper-review`](skills/paper-review/SKILL.md) | What would a reviewer flag? A readiness verdict with the checks that did not run. | fast review free after a one-time paid extraction; full review paid — asks first |
| [`/rebuttal`](skills/rebuttal/SKILL.md) | Help me answer these reviews. Drafts grounded in quotes checked against the paper. | paid (model calls per concern) — asks first |

```bash
cp -r skills/refcheck skills/submission-check skills/literature-scout \
      skills/paper-review skills/rebuttal skills/research-agents ~/.claude/skills/
```

```
/refcheck paper.pdf
/submission-check paper.pdf --venue neurips
/literature-scout speculative decoding
/paper-review paper.pdf
```

They also trigger on the question phrased naturally — "are these citations real?",
"will this get desk-rejected?", "help me answer these reviews".

All default to a **scratch workspace**, so an agent invoked from any directory
cannot write into whichever research you last had open. The two that can spend
money show the estimate and ask before any paid call. And all follow the same
reporting rule as the rest of the tool: a check that did not run is never shown
as a check that passed, and a reference that could not be found is reported as
*not found*, never as fabricated. Details and the rationale: [`skills/README.md`](skills/README.md).

## Installation

```bash
git clone https://github.com/LaraibOSS/Research-Companion.git
cd Research-Companion
pip install -e ".[server]"      # core + Research Lab server (fastapi, uvicorn)

# you also need ONE of:
export ANTHROPIC_API_KEY=sk-ant-...   # default provider
# or
export OPENAI_API_KEY=sk-...          # use --provider openai
```

**Better PDF ingestion (optional):**

```bash
pip install "research-companion[docling]"   # OCR + layout-aware parsing
```

The core install parses digital PDFs with pypdfium2. **Docling** adds OCR for scanned/image PDFs plus layout‑aware sections and table/figure capture; it's auto‑detected when present (override with `RESEARCH_COMPANION_PARSER=pypdfium|docling`). Semantic search is optional — set `HF_TOKEN` to enable hybrid retrieval, otherwise BM25 lexical search is used.

---

## Usage

```bash
# Add papers — arXiv, DOI, Semantic Scholar, or local PDF
research-companion add https://arxiv.org/abs/2404.16130
research-companion add ./my-paper.pdf --title "My Paper" --authors "Alice,Bob" --year 2024
research-companion add -f examples/graph-rag-corpus/papers.txt   # batch, one per line

research-companion cost-estimate     # ~$0.02–$0.20 per paper before you build
research-companion build             # extract entities + build the cross-paper graph
research-companion view              # interactive graph in the browser
research-companion chat "what are the main approaches?"   # cited answer (or REPL)
```

Output lands in `~/.research-companion/` (override with `PAPERGRAPH_DIR`):

```
~/.research-companion/
├── papers/arxiv__2404_16130/{paper.pdf, metadata.json, text.txt, extraction.json}
├── graph.json     # NetworkX node-link format, hackable
└── graph.html     # interactive viz, double-click to open
```

<details>
<summary><b>Full CLI reference</b></summary>

```
research-companion add <url-or-pdf>... [-f FILE] [--title T] [--authors A,B] [--year Y]
research-companion build [--provider anthropic|openai] [--model M] [--force]
research-companion cost-estimate [--provider anthropic|openai] [--model M]
research-companion discover <topic> [-n LIMIT] [--year-min Y] [--year-max Y] [--add] [--json]
research-companion discover --expand [-n LIMIT] [--min-citations N] [--add] [--json]
research-companion view [--no-open]
research-companion chat [<question>] [--provider P] [--depth N]
research-companion search <query> [-k concept|method|...] [-n LIMIT] [--json]
research-companion list [--json]
research-companion remove <paper-id>
research-companion stats
research-companion export [--format markdown|csv|json|obsidian] [--output DIR]

# Research Lab (requires the [server] extra)
research-companion lab serve [--port N] [--no-open]
research-companion lab ingest <folder>
research-companion lab failures
research-companion set-draft <paper-id>
research-companion align <paper-id> [--against <draft-id>] [--force]
research-companion ask "<question>" [--section <section-id>]
research-companion compare <paper-a> <paper-b>
research-companion gaps [--refresh] [--json]
research-companion timeline [--json]

# Multiple researches (workspaces)
research-companion workspace list      # * marks the active workspace
research-companion workspace create <name>
research-companion workspace use <name>

# Review & integrity checks
research-companion review <paper-id> [--venue SLUG] [--fast] [--report DIR] [--serve] [--json]
research-companion refcheck <paper-id> [--connectors europepmc,pubmed,dblp] [--json]
research-companion check-compliance <paper-id> --venue SLUG [--json]   # desk-reject linter
research-companion check-stats <paper-id> [--json]                     # Statcheck + GRIM
research-companion check-results <paper-id> --against <folder> [--json]  # reported numbers vs your logs
research-companion check-overlap <paper-id> [--semantic] [--allow-remote] [--json]
research-companion rebuttal <paper-id> --reviews FILE [--tone deferential|balanced|firm]
research-companion mcp serve                                           # MCP trust-layer server

# Paper writer (the same projects as the Lab's Paper tab)
research-companion paper new "Working title" [--idea-file FILE] [--venue SLUG] [--results FOLDER]
research-companion paper list | show <project-id> | tables <project-id>   # free
research-companion paper write <project-id> [--section ID] [--yes]       # prints the plan; calls a model only with --yes
research-companion paper check <project-id> [--json]                     # what could not be verified; free
research-companion paper find <project-id> [--query "a few words" ...]   # search public catalogues for papers to cite; free, sends only the search words
research-companion paper found <project-id> [--all] [--json]             # what the last search found, and which papers are in use
research-companion paper use <project-id> KEY [KEY ...] | --none         # found papers the writer may cite, from their abstracts only
research-companion paper score <project-id> [--against PAPER_ID] [--json] # the paper in counts; with --against, how many of a real paper's references it also cites. Free
research-companion paper bench [PAPER_ID ...] [--find N] [--yes]          # write library papers again from their abstracts, their own text withheld, and count what was cited and verified; prints the plan, spends only with --yes
research-companion paper export <project-id> --out FOLDER [--force]      # paper.html, paper.tex, paper.md, refs.bib, figures/
research-companion paper export <project-id> --out FOLDER --pdf [--style-dir DIR]  # also build paper.pdf with the LaTeX tool on this computer

# Interoperability
research-companion export-bib [--format bibtex|ris] [--output FILE]
research-companion import-bib <file.bib>
research-companion import-zotero [--collection KEY] [--list-collections] [--dry-run] [--json]
research-companion cite-tex <paper.tex>
```
</details>

<details>
<summary><b>Programmatic API</b></summary>

```python
from research_companion import add_paper, build_graph, chat, view

add_paper("https://arxiv.org/abs/2410.05779")
add_paper("10.1145/1234567.1234568")       # DOI
G = build_graph()                          # NetworkX Graph
view()                                     # opens HTML
ans = chat("what is GraphRAG?")
print(ans.answer)                          # cited answer
print(ans.papers)                          # papers used in retrieval
```
</details>

<details>
<summary><b>Supported paper sources & what gets extracted</b></summary>

| Source | Example | Metadata | PDF |
|--------|---------|----------|-----|
| **arXiv** | `2410.05779` or `https://arxiv.org/abs/2410.05779` | arXiv API | always free |
| **DOI** | `10.1145/...` or `https://doi.org/10.1145/...` | Crossref API | varies (paywalled = metadata only) |
| **Semantic Scholar** | S2 URL or 40‑char hex ID | S2 API | via arXiv/DOI fallback |
| **Local PDF** | `./paper.pdf` | manual `--title`/`--authors` | your file |

Each paper yields structured entities merged into the cross‑paper graph:

```json
{
  "concepts":     [{"name": "Knowledge graph", "definition": "..."}],
  "methods":      [{"name": "GraphRAG", "description": "..."}],
  "datasets":     [{"name": "HotpotQA", "description": "..."}],
  "claims":       [{"text": "Graph-based RAG outperforms vector RAG on multi-hop."}],
  "results":      [{"metric": "F1", "value": "78.9", "dataset": "HotpotQA"}],
  "related_work": ["Lewis et al. 2020", "..."]
}
```
</details>

<details>
<summary><b>How the chat works (graph‑traversal RAG)</b></summary>

1. **Lexical seed selection** — find top‑K nodes whose label/definition matches your question terms.
2. **BFS** — expand outward from those seeds (default depth 2) to assemble a relevant subgraph.
3. **Render** — turn the subgraph into structured text context (papers, concepts, methods, results, relationships).
4. **Answer** — send context + question to Claude/GPT with a citation‑required system prompt.

No embedding step: the graph topology is the relevance signal. For research papers — where the value is in *cross‑paper* relationships, not nearest‑neighbour chunks — graph traversal gives a more useful retrieval pattern. Re‑running `build` is **free**; extractions are cached and only re‑run when the prompt changes.
</details>

---

## Documentation

- **[Walkthrough](docs/WALKTHROUGH.md)** ([PDF](docs/WALKTHROUGH.pdf)) — start here. One researcher, one topic, every feature in order: create a research, brainstorm it into a library, build the graph, and take a draft through to submission checks. Diagrams at each stage.
- **[Full Documentation](docs/DOCUMENTATION.md)** ([PDF](docs/DOCUMENTATION.pdf)) — the single consolidated reference: overview, architecture, every feature, CLI, agents, Lab UI, tech stack, and roadmap.
- **[User Manual](docs/USER_MANUAL.md)** ([PDF](docs/USER_MANUAL.pdf)) — every feature, how to use it, and how to read outputs honestly.
- **[Developer Guide](docs/DEVELOPER_GUIDE.md)** — how the ingestion pipeline works end to end and how to extend or test it.
- **[Venue KB](docs/VENUE_KB.md)** — the cross‑discipline venue knowledge base and how to extend it.
- **[Roadmap](docs/ROADMAP.md)** — what's shipped and what's next.

---

## Configuration & security

API keys (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, and optional `HF_TOKEN` for semantic search) belong in a local `.env` file with `0600` permissions — never committed. You can manage all keys and settings from the Settings page in the Research Lab.

| Variable | Purpose | Default |
|---|---|---|
| `RESEARCH_COMPANION_DIR` | Where papers + graph are stored | `~/.research-companion/` |
| `RESEARCH_COMPANION_WORKSPACE` | Force a research (workspace) for one command | active workspace |
| `ANTHROPIC_API_KEY` | Required for `--provider anthropic` (default) | – |
| `OPENAI_API_KEY` | Required for `--provider openai` | – |
| `RESEARCH_COMPANION_PROVIDER` | Default provider (`anthropic` / `openai` / `ollama` / `openai_compatible`) | `anthropic` |
| `RESEARCH_COMPANION_MODEL` | Override the model id. Required for `ollama` and `openai_compatible` | provider default |
| `RESEARCH_COMPANION_OLLAMA_URL` | Ollama server address | `http://localhost:11434` |
| `RESEARCH_COMPANION_OLLAMA_NUM_CTX` | Context length sent to Ollama (tokens). A request that does not fit is refused, not cut | `16384` |
| `RESEARCH_COMPANION_BASE_URL` | Base URL of an OpenAI-compatible server (vLLM, LM Studio, llama.cpp…) | – |
| `RESEARCH_COMPANION_API_KEY` | Optional key for that OpenAI-compatible server | – |
| `HF_TOKEN` | Optional — enables hybrid semantic search through Hugging Face's service (else BM25). A model on this machine can be used instead, with no token: Settings → *Match passages by meaning on this machine* | – |
| `RESEARCH_COMPANION_PARSER` | Force `pypdfium` or `docling` | auto |
| `RESEARCH_COMPANION_MAX_INGESTS` | How many papers are parsed and analysed at once in the Lab (1–8). Lower it if adding many papers runs out of memory | `2` |
| `RESEARCH_COMPANION_ZOTERO_URL` | Where Zotero's local API answers, for `import-zotero` | `http://localhost:23119` |
| `NCBI_EMAIL` / `NCBI_API_KEY` | Optional — raises PubMed/E-utilities rate limits | – |
| `OPENALEX_API_KEY` | Optional and free — raises OpenAlex's daily allowance from about 100 title searches to about 1,000. Without it, long reference lists can come back "could not verify". Also settable in the Lab's Settings | – |
| `S2_API_KEY` | Optional and free — a Semantic Scholar key. Without it, paper search and the last step of reference checking share one allowance with everyone else and are often refused. Also settable in the Lab's Settings | – |

**What leaves your machine.** Your papers, notes, graph and reports are stored on disk under `RESEARCH_COMPANION_DIR`, and nothing is uploaded to a Research Companion service: there isn't one. Three things do go out, each to a service you chose:

- **AI steps** (extraction, Ask, reports, gaps, directions, alignment, claim audit) send paper text to your model provider: Anthropic, OpenAI, or the server you configured. With a local Ollama model they stay on your machine.
- **Semantic search**, only when `HF_TOKEN` is set, sends section text to Hugging Face's hosted embedding API. With *Match passages by meaning on this machine* switched on in Settings, the model on your machine is used instead and no text is sent.
- **Lookups** (adding by DOI or arXiv id, discovery, reference checking) send titles and identifiers to public catalogues such as Crossref, OpenAlex, arXiv and Semantic Scholar.

The key-free checks on a local PDF (`check-stats`, `check-results`, `check-overlap`, `check-compliance`) send nothing.

Cost guidance per paper (Claude Sonnet): ~$0.02–$0.10 per extraction depending on length. Run `research-companion cost-estimate` to project costs before building.

**Using a local model.** Install [Ollama](https://ollama.com), pull a model (`ollama pull llama3.1:8b`), then pick *Local model (Ollama)* in Settings and enter the model name — or set `RESEARCH_COMPANION_PROVIDER=ollama` and `RESEARCH_COMPANION_MODEL=llama3.1:8b`. No key is needed and the cost is $0. Paper extraction needs about 14,000 tokens of context, so keep `RESEARCH_COMPANION_OLLAMA_NUM_CTX` at 16384 or more (within what your model supports); a request that does not fit is refused with a message rather than silently truncated. Small local models follow the JSON instructions less reliably than the hosted ones, so expect more failed extractions. Any other server that speaks the OpenAI chat API works through *Other OpenAI-compatible server* (`RESEARCH_COMPANION_BASE_URL`); its price is not known to the tool, so cost estimates say so, and the costed MCP tools refuse rather than treat it as free.

---

## Roadmap

Shipped across **v0.1 → v0.9**: CLI + graph + cited chat → Research Lab UI → guided journey & discovery → isolated workspaces → citation coverage & robust ingestion → reviewer‑grade integrity checks → the integrity & trust layer (MCP server, readiness verdict, statistical/compliance/overlap checks, domain connectors) → a paper writer that drafts from your idea, result files and library, with every citation's quote and every number looked up by code → a benchmark harness for it that writes library papers again with their own text withheld (not yet run at a size that can be trusted).

**Next:** true web‑corpus plagiarism detection and additional entity‑metadata sources. Full detail in **[docs/ROADMAP.md](docs/ROADMAP.md)**.

---

## Contributing

PRs welcome — anyone can raise one. See **[CONTRIBUTING.md](CONTRIBUTING.md)** for setup, design principles, and the PR checklist, and **[SECURITY.md](SECURITY.md)** for reporting vulnerabilities privately. The codebase is intentionally small (MIT‑licensed, no heavy frameworks). Every PR must pass the three gates CI runs on Python 3.10–3.13 across Ubuntu and Windows:

```bash
pip install -e ".[dev]"
python -m pytest -q
node --test tests/js/*.test.mjs
ruff check research_companion tests examples
```

## Acknowledgements

Design inspired by [GraphRAG](https://github.com/microsoft/graphrag) (Microsoft Research) for the cross‑document community‑summary concept.

## License

MIT © 2026 Laraib Hasan

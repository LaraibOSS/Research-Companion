# Research Companion — User Manual

**Version 0.9.0 · 2026-12-26 · MIT License · https://github.com/LaraibOSS/Research-Companion**

This manual explains everything Research Companion does, how to use it, and —
just as important — how to read its outputs honestly. It assumes no prior
knowledge of the tool.

---

## 1. What is Research Companion?

Research Companion is an open-source assistant for people writing and
evaluating research papers. You give it papers — your own draft and the
literature around it — and a team of specialized AI agents reads them, builds
a shared knowledge graph, and answers the questions every author faces:
*Are my references real? Is my contribution actually novel? Which papers
support or threaten my draft, and where? Have I read everything my own
bibliography cites?*

The one-sentence version: **a team of AI helpers that reads your papers and
checks its own answers before showing you.** Most AI tools hand you fluent
text and leave you to wonder what is real. Research Companion is built the
other way around: every verdict carries evidence you can check, every quote
is verified verbatim against the source text, and when something cannot be
verified the tool says so on screen instead of hiding it.

It runs entirely on your machine (a local store in `~/.research-companion`),
talks to an AI provider you configure (Anthropic, OpenAI, a local model
through Ollama, or any server that speaks the OpenAI chat API — see section
37) only when a task needs it, and costs pennies per paper. It ships with
zero-key offline demos so you can see everything work before configuring any
account.

Every action states its cost in one of three ways, and this manual uses the
same words:

| Cost | Meaning |
|---|---|
| **Free** | Runs on this machine. No key, nothing sent anywhere. |
| **Free, online** (network) | Sends titles or identifiers to public catalogues. No key. |
| **Uses your model** (model) | Makes paid calls to your model provider, or unpaid ones if it is a local model. |

**Who it is for:** researchers and students preparing a submission; anyone
managing a growing pile of PDFs; reviewers and educators who want a working
example of verification-first LLM system design.

## 2. Installation & first launch

```
pip install research-companion
research-companion lab serve
```

Your browser opens **Research Companion** at `http://127.0.0.1:8765`. On first
launch a **"Get set up"** dialog prompts for your LLM key (required) and an
optional Hugging Face token for semantic search, and a four-step onboarding
walks you in:

1. **Connect a model** — open Settings, paste an Anthropic or OpenAI API key.
   Keys are stored in a local `.env` file (never in JSON, never committed),
   masked everywhere in the UI, and take effect immediately — no restart.
   A local model (Ollama) or another OpenAI-style service works too; see
   section 37.
2. **Add your draft** — the Add Papers dialog opens on the Upload tab; drag
   your PDF in and tick **"This is my draft ★"**.
3. **Ingest a folder** — point it at the directory where your PDFs already
   live and watch the knowledge graph grow in real time.
4. **Meet your suggestions** — the bell icon opens concrete, sectioned advice.

Zero-key demos (from a source checkout): `python examples/demo_offline.py`
runs the full review pipeline with no network; `python examples/demo_lab_offline.py`
replays the Lab's event stream.

This walkthrough plays out on the **Home** screen itself, which doubles as a
short product tour for as long as you haven't set a draft — even once you've
ingested a full library of other papers, Home still shows this intro (only
its one-sentence value prop switches to acknowledging the papers you've
added):

- A brand line and one-sentence value prop under the ◆ mark.
- The two calls to action from steps 2–3 above — **★ Add your draft** and
  **Ingest a folder** — right where you land.
- The ①②③④ step strip, highlighting whichever onboarding step you're on.
- Three value pillars in plain language: **Build a concept graph**, **Ask,
  with citations**, and **Get submission-ready**.
- A **quick-nav row** of six cards — **Library**, **Graph**, **Draft**,
  **Ask**, **Timeline**, **Citations** — so you can jump straight to any part
  of the Lab even before you've added anything; Library always shows a live
  paper count (0 until you add one), and Citations opens the
  citation-coverage panel directly.

Once you add a draft, Home switches to a compact view: your draft's title
and version, open/related-papers/addressed counts, the same quick-nav row,
and — below it — the Next Steps strip, your top open suggestions, and the
research-journey timeline (see section 13).

## 3. Core concepts

- **Research (workspace)** — one isolated project: its own papers, graph,
  draft, suggestions, gaps, timeline, saved views, and chat history. API keys
  and appearance settings are global; everything else is per-research.
- **Draft ★** — the one paper that is *yours*. Everything else is analyzed
  relative to it: alignments, suggestions, citation coverage, gaps.
- **Library** — the papers you have ingested. Each is split into sections,
  distilled into concepts/methods/datasets/claims/results, and merged into
  the cross-paper knowledge graph.
- **Verification** — the design principle. Citations are checked against
  live scholarly databases; evidence quotes are located verbatim in source
  text and badged verified/unverified; confidence scores are deterministic
  formulas with visible weights.

## 4. Researches (workspaces)

The top bar shows the active research as a dropdown (e.g. **"My research
▾"**), for a quick switch without leaving the screen you're on. If nothing is
active it reads **"Research: none"** instead (see "Starting fresh" below).

- **Switch** — pick another research from the dropdown; the whole Lab reloads
  into it. Other open tabs reload automatically.
- **All researches…** (also reachable from the sidebar's **Researches** tab,
  right under Home) — a sortable tracking table, one row per research, with
  **rename**, **archive**, and **delete** actions per row, plus a persistent
  **+ New research** button in the page header that reveals the create-name
  row.

### The Researches table

Each row tracks one research at a glance:

- **Research** — its name; a filled dot marks the one you're currently in,
  and a star marks a research that has a draft paper set.
- **Papers** — total papers in the library, with a sub-line breaking that
  down into **analyzed** (parsed and usable) and **failed** (ingestion
  didn't produce usable text).
- **Draft** — the draft paper's title (or `—` if none is set yet), with the
  number of saved draft versions (`vN`) underneath.
- **Citations** — how much of the draft's bibliography is covered by your
  library, as `in_library/total` plus a fill bar; shows `—` until citation
  coverage has been computed at least once for that research.
- **Strength** — a mini segmented bar showing the mix of analyzed papers
  scored **strong** / **moderate** / **weak** (hover it for the exact
  counts); papers not yet scored don't add to any segment.
- **Open items** — open suggestions still waiting on a decision.
- **Draft updated** / **Last activity** — how long ago the draft last
  gained a version, and how long ago anything last happened in that
  research at all; `—` if it's never happened.
- **Created** — the date the research was created.
- **Actions** — **Open** (or **Go to Home** if it's already the active one),
  rename (pencil), archive, and delete.

Click any column header to sort by it; click again to reverse the order.
Clicking anywhere on a row (other than a button) opens that research too.
Archived researches sit in a collapsed **Archived** section below the main
table, dimmed, with no Open button — just Unarchive and Delete.

- **Delete** — the trash icon on any row (archived ones included) deletes
  that research and everything in it. The confirmation names the research
  and its paper count so you know exactly what you are removing. If you
  delete the research you are currently in, the Lab switches you to another
  open one automatically and reloads — or, if that was your last research,
  to the no-research-selected state (see "Starting fresh" below). Deletion
  is blocked with a clear message while a background job is running.
  **Archive** remains the non-destructive option — it hides a research
  without deleting anything.
- **CLI:** `research-companion workspace list|create <name>|use <id-or-name>`;
  a single invocation can also be redirected with the
  `RESEARCH_COMPANION_WORKSPACE` environment variable.
- **Isolated per research:** papers, graph, draft pointer, suggestions, gaps,
  saved views, journey, conversations, event log. **Global:** API keys
  (`.env`), theme/accent/density, provider/model, retrieval knobs.
- **Upgrading from pre-0.4:** your existing store migrates automatically and
  losslessly into `workspaces/main/` on first run — atomic, resumable if
  interrupted, nothing re-ingested, `.env` untouched.

### Starting fresh: "no research selected"

A brand-new install — or a library you've emptied out entirely by deleting
every research — lands on a plain welcome screen with the top bar reading
**Research: none**. Nothing is silently selected for you. Click **Add your
draft** or **Ingest a folder** (or **+ Add papers** in the top bar) and
you'll be asked to name your research before anything is added; from then on
that research is active, exactly like any other.

Everyone's first research used to be a special, undeletable workspace called
`main`. It's now an ordinary one — the app just renames it once, the first
time you open it after upgrading, from "Main" to "My research" (your papers,
draft, and history are untouched). You can rename or delete it from the
Researches screen the same way as any other research you create.

### If search says it is rate-limited

The paper catalogues behind **Brainstorm** search (Semantic Scholar and
OpenAlex) are free, keyless and shared, so they throttle bursts — adding twenty
papers and then searching a few times can trip it. The search says so plainly
and it clears on its own, usually within minutes.

Two settings make it far rarer:

- **Contact email** — sent to OpenAlex, which puts you in its "polite pool"
  with much higher limits. Nothing else is sent, and it is never used for
  anything else.
- **Semantic Scholar API key** — free from
  <https://www.semanticscholar.org/product/api>. Paste it into Settings and
  searches use it automatically, raising your limit substantially.

Both are optional: without them search still works, just closer to the shared
limit. Note that once a limit has already been hit, neither setting lifts it
immediately — the window has to pass.

### First-run: pick how you want to start

On a genuinely empty workspace — no draft, no papers, and no active research
— the **Home** tab greets you with a two-path chooser instead of the usual
dashboard, so a first-time user is never left guessing where to begin:

- **Brainstorm from an idea** — jumps to the Brainstorm tab, where a rough
  topic becomes discovered papers, ranked research directions, a novelty
  check, and a path toward a cited report.
- **I already have a draft** — opens the same guarded draft-upload flow as
  **Add your draft** (you'll be asked to name a research first if you don't
  have one yet), then aligns your draft against the literature.

The chooser is first-run-only: the moment you have a draft, any paper, or an
active research, Home reverts to its normal adaptive welcome/dashboard and the
chooser doesn't reappear.

### Sidebar tab descriptions

Hover any sidebar tab and a short description of what it's for appears
beside it (e.g. Researches: "track all your research projects at a glance").
On narrow screens, where the sidebar collapses to icons only, this
description is replaced by the tab's plain name instead.

The pages are grouped by research stage. **Home** and **Researches** stay on
top, then:

- **Collect** — Brainstorm, Library
- **Understand** — Graph, Timeline, Gaps, Ask, Compare
- **Write** — Draft, Citations, Report, Paper, Notes
- **Check** — Agents

**Help** and **Settings** sit below the groups.

### One notice at a time

Up to three notices can apply at once (no model key, papers missing from the
library, papers missing metadata). Only one is on screen, in one row. A button
on it says how many others are waiting ("1 more notice") and steps to the
next, so no notice is dropped without a count.

## 5. Adding papers

Click **"+ Add papers"** (top right). Five tabs:

- **Upload PDF** (default) — drag a PDF onto the dropzone or click to browse.
  The **"This is my draft ★"** checkbox uploads and marks your draft in one
  step. Duplicate uploads are recognized by content hash and answered gently
  ("Already in your library").
- **arXiv / URL / path** — type an arXiv ID (`2312.12345`), a DOI, a URL, or
  an absolute path to a PDF on disk.
- **Ingest folder** — a directory path; every PDF inside (including
  subfolders) is discovered and processed. The tab **scans the folder first**:
  before anything is ingested you see every PDF listed with a **New** or
  **Already in library** chip and a summary line (e.g. *"12 PDFs — 9 new, 3
  already in your library"*). Each file has a **checkbox** — new files are
  ticked by default; untick any you don't want (or use Select all / none), while
  files already in your library are locked. The button reads **"Ingest N
  selected"** and only the files you picked are ingested. During the run the
  progress dock (bottom-right) shows the full
  file list live — each file moves **Queued → Reading… → Added ✓ / Failed ✗
  / Skipped** — so you can watch exactly where the pipeline is and which files
  were already in your library. The list scrolls for large folders, and when
  the run finishes the dock summarizes *"X added, Y skipped, Z failed."*
- **Import from Zotero** — reads the library of the Zotero desktop app
  (version 7 or later) on this computer. Zotero must be open, with
  *Settings → Advanced → "Allow other applications on this computer to
  communicate with Zotero"* ticked; the tab says so if it is not. Pick the whole
  library or one collection, click **Preview** to see what each item would
  become, then **Import**. Items are added by arXiv id or DOI when they have
  one, else from the PDF Zotero holds, else as details only; items already in
  your library are skipped, and the report lists anything that could not be
  added with its reason. Nothing is written to Zotero and no analysis is
  started. CLI: `research-companion import-zotero --dry-run`.
- **Import .bib file** — choose a BibTeX file (`.bib` or `.bibtex`) exported
  from your reference manager. Free: the file is read in the browser and its
  text goes only to the Lab on this machine. Choosing the file shows a
  **preview** first and adds nothing: *"Preview of 40 entries: 31 would be
  added as details only, 7 already in your library, 2 cannot be added. Nothing
  has been added yet."* Entries that cannot be added are listed with the
  reason. **Import** then adds them. Each entry is added with its title,
  authors and year. **No paper text is downloaded**, so these papers cannot be
  searched, mapped or analysed until you add their PDF (see "Details-only
  papers" in section 6). Entries already in your library are left alone. A
  file too large for the page can be imported with
  `research-companion import-bib <file.bib>`.

Files that cannot be parsed (scanned/corrupt PDFs) become red failure cards
with the exact reason and a one-click **Retry** — no silent failures.

### What parses automatically, and what needs OCR

Every PDF goes through a pluggable parser layer. **Digital PDFs** (a real text
layer — most papers you download) parse automatically: the text is extracted,
split into sections, and analysed with no setup. By default this uses
**pypdfium2**, which handles single- and most multi-column layouts well.

**Scanned or image-only PDFs** have no text layer — there is nothing to read —
so out of the box they cannot be parsed. Rather than entering your library
empty and quietly breaking search, such a PDF now **fails honestly** with the
message *"No extractable text — the PDF appears to be scanned/image-only.
Install the OCR engine (pip install research-companion[docling]) or add the
paper's metadata by hand."* You have two ways to fix it:

- **Install the OCR engine.** `pip install research-companion[docling]` adds the
  optional **Docling** parser. It is detected and used automatically, and it
  brings three things: **OCR** (so scanned PDFs become readable text),
  **layout-aware reading order** (better on complex, multi-column, or
  figure-heavy papers), and **real document structure** (sections, tables, and
  figure captions read from the document itself rather than guessed). With it
  installed, retry the failed paper and it will ingest. OCR is slower than
  normal parsing — expect a scanned paper to take noticeably longer — because it
  runs full-page recognition over every page. While OCR runs, the progress
  indicator shows **"OCR-ing scanned PDF (may take a few minutes)…"** so a slow
  scan reads as *working*, not stalled. Once ingested, a paper whose text was
  recovered by OCR wears a quiet **OCR** badge in the Library (card and list
  views): a reminder that its text came from image recognition and may contain
  recognition errors, unlike a paper read from an embedded text layer. Digital
  PDFs show no badge.
- **Add metadata by hand.** If you don't want to install the OCR engine, you can
  still keep the paper: set its **title, authors, and year** with **Edit
  metadata** (section 6) so it appears on the timeline and in citation matching,
  and use **View original PDF** in the reader (section 11) to read the scanned
  source directly. The paper simply won't contribute its text to search or
  alignment until it has extractable text.

## 6. The Library

Two views, toggled at the top right of the Library:

- **Grid** — cards with strength colors and stance chips.
- **List** — a sortable table: Title (your draft pinned first with ★), Year,
  **Status** (`Queued` → `Processing` → `Ingested`, or `Failed` with inline
  Retry), **Strength**, **Relation** to your draft (strengthens / challenges
  / alternative), and Added. Status pills update live during a folder ingest.

**Strength** is a deterministic triage score computed from four visible
signals — extraction completeness (0.30), citation health (0.25), alignment
with your draft (0.25), recency (0.20) — renormalized over whichever signals
exist. Green = strong, yellow = moderate, orange = weak, gray = unscored.
It is a convenience for triage, not a judgment of the paper's science.

Every card (grid) and every row (list) carries a **Remove** button, so you
never have to open the drawer just to delete a paper. Removing the paper
marked as your draft ★ clears the draft flag automatically.

Click any row/card for the drawer: metadata, sections, alignment summary,
**Set as draft** / **Unset draft** (marking a draft is no longer one-way),
and Remove.

### Details-only papers and "Add PDF"

A paper added from a `.bib` file, or from Zotero without a PDF, has only its
title, authors and year. The Library shows it as **details only** (hover the
label: *"Only the title, authors and year are stored. Add the PDF to read and
analyse this paper."*). Nothing is queued for it and there is nothing to read
yet.

Both the list and the card grid show an **Add PDF** button for such a paper;
on the card it stands where **Read** would be. Choose the PDF and the toast
reads *"PDF uploaded. Reading it now."* The paper is then read like any other
upload. Until then a details-only paper cannot be cited by the paper writer
and cannot be matched by meaning; both places say so rather than counting it
as a failure.

### Export the library (BibTeX / RIS)

The **Export…** menu in the Library header saves the papers of the open
research as a reference file: **BibTeX (.bib)** or **RIS (.ris)**. Free; the
file is written on this machine. Your draft is left out, and the toast says
so (*"Exported 12 papers to …. Your draft was left out."*). An empty library
downloads nothing and says there are no papers to export. Every entry is
written as a journal article, so check the entry type of preprints and books
before you use the file. CLI: `research-companion export-bib [--format
bibtex|ris] [-o FILE]`.

### Find a PDF online

A paper can fail to ingest simply because there was no PDF to read — a DOI
or Semantic Scholar link that turned out to be paywalled, for example. Any
such paper (grid card or list row) shows a **Find PDF** button next to
**Upload PDF**. Click it and the tool searches a handful of free,
open-access sources (Semantic Scholar, Unpaywall, OpenAlex, arXiv) for a
downloadable copy:

- **Found it** — the PDF downloads straight into your library and the paper
  re-ingests automatically, exactly like a successful upload.
- **Didn't find a direct download** — you'll usually still get something: a
  muted **"Not freely available — try:"** line appears with a handful of
  links (the paper's page on Semantic Scholar or the publisher's site, its
  DOI page, a Google Scholar search) that open in a new tab so you can check
  yourself and upload the PDF by hand if you find one.

A header button, **"Find PDFs for all missing (n)"**, runs this search for
every failed paper at once, one at a time, so you don't have to click
through each one.

**Be honest about what this does and doesn't do.** It only ever checks
open-access aggregators and hands you links — it never scrapes a
publisher's site or bypasses a paywall. A genuinely paywalled paper will
usually end in links to follow yourself, not an automatic download.

One optional setting affects this: a **contact email**
(Settings → see section 18) that identifies you politely to one of the
lookup sources (Unpaywall requires one). Leaving it blank is fine — it just
means that one source is skipped; everything else still runs.

### Paper metadata — automatic and manual

Every paper carries a **title, authors, and year**. These are no longer just
the filename: when a paper is analysed the tool reads them straight from its
text and fills them in automatically, and existing papers that predate this
are backfilled once — any paper that has extracted text but no year is re-read
the first time you open its workspace to recover its metadata. **Scanned or
image-only PDFs with no extractable text cannot be auto-filled** — there is
nothing to read — so you set their metadata by hand.

- **"Needs metadata" indicator.** Any paper still missing authors or a year
  wears an amber **"Needs metadata"** marker in the Library, and a banner
  tells you how many papers need attention so nothing quietly stays
  half-identified.
- **Edit it by hand.** Open the paper's drawer and click **Edit metadata** to
  reveal a form for the **title**, **authors**, and **year** (the year is
  constrained to 1900–2100). Fill in what is missing or correct what was
  extracted and **Save**; the indicator clears once the paper has both authors
  and a year.

Metadata is not cosmetic — two features depend on it. The **Timeline**
(section 16) needs a year to place a paper at all, so papers only appear there
once their year is set. **Citation coverage** (section 7) matches a cited
reference to a paper you already own by **first-author surname + exact year**
as well as by title, so accurate authors and year stop the tool from urging
you to "Add" a paper that is already in your library.

## 7. Citation coverage — your bibliography as ground truth

When you set a draft, its References section is parsed (four splitting
strategies with sanity checks) and every cited paper is matched against your
library by arXiv ID, DOI, title, or **first-author surname + year**.

- **Automatic downloads** (default on): missing cited papers with a
  recognizable arXiv ID or DOI are downloaded and ingested with **zero
  clicks** the moment your draft or library changes. Title-only references
  get one automatic resolution pass against CrossRef/OpenAlex — deliberately
  conservative, because a false match would download the wrong paper.
  Settings → Citations → "Automatically download papers cited by your draft"
  is the off-switch (each download costs one model extraction call,
  ~$0.02–0.10).
- **The Citations panel** lists every cited paper with its status:
  *In library ✓*, *Downloading…*, *Add ↓* (one-click, or "Add all"),
  *Not checked*, *Unresolved ?* (could not be fetched — hover any row for
  the raw citation string).
- **The disclaimer banner** — whenever coverage is incomplete, every view
  shows a slim banner: *"Analysis covers N of M cited papers — Add missing."*
  Alignments, suggestions, and gaps are only as complete as the library they
  run against; the tool says so rather than letting partial coverage
  masquerade as a full picture. Collapsible per session; never disappears
  for good until coverage is complete.
- **Honest fallback:** if PDF text defeats bibliography parsing, the list
  falls back to the related-work extraction and says so in an amber note —
  labeled, never silent.

When automatic matching misses — a cited reference worded differently from a
paper's real title, say — you can **link it by hand**, from either side:

- **From the Citations panel.** Each not-in-library citation row has a
  **"Link…"** control that opens an inline dropdown of your library papers
  (the ones still needing metadata are listed first, since they are the
  likeliest matches). Pick the paper and the citation is linked to it.
- **From the paper drawer.** Open a library paper and use **"This is a cited
  reference…"** to attach it to one of your draft's citations from the paper
  side.
- **What the titles and years mean.** The picker shows titles and years drawn
  from your **draft's citations**, not from the papers themselves — a
  disclaimer says so — so you are choosing on the citation's terms, not the
  library's.
- **What linking does.** The citation is marked **In library** and the mark is
  durable: it survives coverage recomputes and reverts only if you delete the
  paper it points to. Linking also **backfills the paper's year** from the
  citation (year only) when the paper had none, so a previously yearless paper
  appears on the **Timeline** (section 16) right away. Authors are left
  untouched — fill those in with **Edit metadata** (section 6) when you want
  them.

## 8. Citation placement

Citation coverage asks *whether* each cited paper is in your library.
**Citation placement** asks a different question: is each cited paper
discussed in the draft section where it is **most relevant**? Open it from
the **Citations button in the left sidebar** (visible with a draft set). Each
cited paper gets one of three verdicts:

- **Well-placed** — the paper is cited in the section it fits best.
- **Misplaced** — the paper would be more relevant in a different section
  than the one that cites it; the panel names the section it suggests.
- **Unknown** — placement could not be determined for that reference.

**Limitation (v1).** Placement only activates for **numbered `[n]`
bibliographies** parsed from the draft's References section — the analysis
needs the `[n]` markers to tie each in-text citation to a reference. Drafts
that use author–year (e.g. *(Smith et al., 2021)*) or any other
non-numbered citation style show **"not applicable"** rather than a guess.
There is no CLI command for placement; it is a Lab-only view.

## 9. The knowledge graph

Every paper becomes concepts, methods, datasets, claims, and results, merged
across papers (five papers mentioning GraphRAG = one node, five connections).

- **Draft view** (default when a draft is set) — a deterministic layout with
  your draft at the center under a gold halo, its sections as an inner ring,
  and every library paper placed in labeled sectors by how it relates:
  STRENGTHENS / CHALLENGES / ALTERNATIVE / unaligned, with relation-colored
  edges (green / red / amber). Click a paper to expand its extracted
  entities. Same graph, same picture, every time.
- **Explore view** — the free-form physics layout for open-ended browsing,
  with kind filters and search.
- **Section subgraphs** — the left panel filters the graph to any section of
  your draft.
- **Saved views** — save the subgraph behind any Ask answer (or hand-picked
  nodes) as a named view; pin, rename, reload from the Graph sidebar.
- **Entity provenance** — click a concept, method, or dataset node and its
  detail panel shows **"Appears in N papers"** with the contributing papers
  listed, so you can see at a glance which of your papers share it.

## 10. Draft analysis (alignments)

Every library paper gets a verdict against *your* sections: which it
**strengthens**, **challenges**, or offers an **alternative** to — each with
a relevance meter, a written rationale, and evidence quotes from the other
paper **verified verbatim** against its text (✓ verified / unverified badge
when the quote cannot be found). The Draft view shows your section tree with
stance chips; "view in graph" jumps to that section's subgraph.

**Seeing your outline before any analysis, and the "Analyze this draft"
button.** Alignment normally runs when a paper is ingested, against whatever
draft was active then. A draft you set or create *afterwards* — most often via
**Draft this direction** — has no alignments yet, so the Draft view would once
have shown only "No sections found." It now falls back to your draft's **own
outline**: every section is listed immediately, just without stance chips. To
fill them in, click **Analyze this draft** in the Draft view's toolbar — a
one-click, opt-in pass that aligns every analyzed paper in your library against
the current draft (this uses your model, so it's never run automatically). It
runs in the background with live *Analyzing N/M* progress, and the sections
populate with stance chips as each paper completes. Re-run it any time you've
added papers or reworked the draft.

**Writing in LaTeX?** The Draft page also has a free **Check LaTeX
citations** button, with or without a draft set. See section 38.

## 11. Reading papers and sections

The Lab has a built-in **reader** so the source text is always one click from
any claim about it — you never have to leave the app to check what a paper
actually says.

**Ways to open it:**

- **A draft section** — click a section in the draft view's section list, or
  a section in the **graph** section list, to open the reader on your draft's
  extracted text, scrolled to that section and highlighted.
- **A paper** — the graph node's **"Read paper"** action, the **Read** button
  on any library card or list row, or the same button in the paper drawer,
  opens that paper's full extracted text.
- **An evidence quote** — click a **verified evidence quote** on a draft
  alignment card and the cited paper opens with that exact quote highlighted.
  Locating the quote is whitespace- and case-insensitive; if it cannot be
  located, the paper still opens with a notice rather than failing silently.

**Inside the reader:**

- A **section-navigation rail** lists the paper's sections as plain numbers
  (*"1. Introduction"*, *"2. Related Work"*, ...); click any one to jump to
  it. The current section (or the located quote) is highlighted.
- **Three tabs: Original, Simplified, and Text — for papers with a stored
  PDF.** **Original** is the default — it shows the actual typeset PDF (real
  formulas, tables, and figures, not the plain-text extraction) in a
  built-in viewer. When you arrive via a quote or citation click, the
  viewer searches for that quote and highlights it in the PDF itself; if it
  can't be located (locating is best-effort, not guaranteed), a small notice
  says so and points you at the Text tab, which shows the quote highlighted
  in the extracted text when it can be located there. **Text** is the
  exact-offset view described above — unchanged. A paper with **no stored
  PDF at all** (for example, added by DOI or Semantic Scholar ID whose
  download failed) only gets **Simplified** and **Text** — it opens on
  Simplified once the paper has been analyzed, or Text otherwise. The
  reader also falls back to Text automatically (with a toast) if the
  Original tab's viewer fails to load.
- **Simplified** turns the analysis you already ran into plain-English
  bullets grouped as *What this paper is about*, *Key claims*, *How they did
  it*, and *What they found* — instant, free, and offline, since it's built
  from the same extraction the review team already produced, not a new AI
  call. Each bullet links back to the section it came from. If the paper
  hasn't been analyzed yet, the tab says so plainly and points you at the
  Library to run analysis.
  - **"Simplify further"** (shown when you have an AI provider key
    configured) asks your configured provider for a tighter rewrite in one
    call — instructed to use only facts already in the paper, never add
    outside information. The result is cached, so you only pay for it once;
    it's labeled *"AI-simplified · &lt;model&gt; · Regenerate"* so you always
    know which version you're looking at, with a **"Show auto summary"**
    link back to the free version. If a Simplify further call fails, your
    last cached rewrite (if any) stays exactly as it was.
  - **Read it as an aid, not a substitute** — a plain note on the tab says
    so: simplification can lose nuance that matters. Check the **Original**
    tab for the real thing before you rely on a claim. Nothing shown here is
    ever fed back into Ask, Draft alignment, or citations — it's for your
    eyes only.
- **View original PDF** (in the header) still opens the stored PDF in a new
  browser tab, independent of the in-reader Original tab.
- **Scanned PDFs** still have a stored file, so — like any paper with a PDF —
  they open on the Original tab by default. Switch to the Text tab (where a
  paper with no stored PDF at all lands directly, unless it's ready to open
  on Simplified) and you'll see a clear empty-state — *"No extracted text —
  use View original PDF"* — instead of a blank pane, so you always have a
  way to reach the source.
- The Text tab's note about figures and charts not being part of the
  extracted text now points you at the **Original** tab (when the paper has
  one) to see them as typeset, instead of only linking out to the PDF.

## 12. The review team

`research-companion review <paper-id> --serve --report out/` runs the full
pre-submission review with a live dashboard:

| Lane | What it does | What you get |
|---|---|---|
| citation | Resolves every bibliography entry against arXiv → CrossRef → OpenAlex → Semantic Scholar | verified / suspect / unverified per reference, with reasons |
| priorart | Retrieves related work via Semantic Scholar (OpenAlex fallback) | ranked closest prior papers |
| novelty | Extracts your claimed contributions with verbatim quotes; compares against prior art; verifies every quote | per-claim verdicts: novel / incremental / overlaps / anticipated |
| confidence | Deterministic score per claim from three signals (evidence verification 1.0, novelty confidence 0.8, citation health 0.6) | e.g. `0.72 ± 0.15` — the band widens when signals disagree |
| benchmark | Mines the graph and related work for evaluation benchmarks | suggested benchmarks you may be expected to report |
| statsoundness | Recomputes reported p-values from the test statistic + df (Statcheck) and checks reported means for arithmetic plausibility (GRIM) | consistent / inconsistent / decision-flip per test; impossible means |
| reproducibility | Deterministic scan for public code/data links, availability statements, methods-completeness, and EQUATOR/PRISMA/CONSORT mentions | high / medium / low reproducibility level + the specific gaps |
| ethics | Detects integrity declarations (funding, conflict-of-interest, ethics/IRB, informed consent, author contributions) | which declarations are present / missing |
| overlap | Flags passages that near-duplicate another paper in your **own library** (deterministic shingling; local-only) | overlapping passages with the matched paper + char spans |
| severity | Classifies all of the above signals critical / major / minor | a worst-first ranked list at the top of the report |
| venuefit | *(with `--venue <slug>`)* matches contributions + abstract against the venue's scope via a deterministic topic-overlap prefilter grounding an LLM verdict | strong / moderate / weak / out-of-scope + desk-reject risk |
| compliance | *(with `--venue <slug>`)* deterministic desk-reject linter — page/length limit, required sections, double-blind anonymization leaks, citation completeness | desk-reject / warning findings per check (also its own `check-compliance` command) |
| rebuttal | (own command) grounds point-by-point reviewer responses in retrieved passages | replies with honesty badges |

`statsoundness`, `reproducibility`, `ethics`, and `overlap` are deterministic and
**always on**; `severity` runs in the full pass; `venuefit` and `compliance` run when you pass
`--venue` (e.g. `--venue neurips`). Venue scope, checklists, and desk-reject rules come from a
knowledge base you can extend without code — see [VENUE_KB.md](VENUE_KB.md).

**Semantic (paraphrase) overlap:** the overlap lane can additionally catch
*reworded* reuse that exact-text shingling misses. It's off by default —
enable it with `research-companion check-overlap <paper-id> --semantic` or by
turning on the `semantic_overlap` setting (which also enables it inside
`review`). Install the local embedding backend with
`pip install 'research-companion[semantic]'` — the model weights download on
first use, but your text never leaves the machine. Without the local backend
you can pass `--allow-remote` (or set `semantic_overlap_allow_remote`), which
sends both your draft's and your library's passage text to the Hugging Face
Inference API and requires `HF_TOKEN`. If neither backend is available the
tool falls back to the lexical check and says so: a reworded-passage pass that
was asked for (by the flag or by the setting) and did not run is reported as
not run, with the reason, and the summary line ends *"the check for reworded
passages did not run"*. Semantic matches are advisory warnings — they never block a review and are never labeled plagiarism.
The same three options are in the Lab under **Settings → Overlap Check**
(section 18).

**Reviewer's take (readiness narrative):** on top of the deterministic
go/no-go readiness verdict, an opt-in LLM pass can add a short "reviewer's
take" plus a prioritized fix plan — it may rephrase and re-order the existing
blockers and warnings, but it never invents a finding and never sees the
paper itself, only the verdict. It's off by default — turn it on with the
`readiness_narrative` setting. It requires a configured LLM provider and API
key, and is skipped under `--fast` (and silently skipped on any error, e.g. no
key configured). Either way, the deterministic verdict and its blocker/warning
lists are unchanged — the narrative is an additional, display-only layer on
top, never a replacement.

Lanes run concurrently with failure isolation: one failing lane degrades the
report, never the run. `--fast` runs only LLM-free lanes. Every run appends
to a JSONL audit log.

Each lane is also an **agent** you can run on its own, from the Lab's
**Agents** page or with `research-companion run-agents`. See section 33.

## 13. Suggestions & revision tracking

Deterministic rules read your review, alignments, and gap map and produce
concrete, sectioned advice: *discuss paper X as an alternative in related
work*, *back this claim with evidence*, *fix this unverified citation*. Each
suggestion has a severity, a rationale, and a source; they live in the bell
panel with Dismiss / Discuss actions.

**Revision tracking:** when you upload a new version of your draft,
conservative matchers detect what you incorporated and flip those suggestions
to **addressed** automatically. Dismissals are sticky. The **Home** view
shows your journey: version pills, open/addressed counts, a severity donut,
a sparkline over time, and a Next Steps strip — its lead "Do this next" card
driven by simple rules.

## 14. Ask & search

Type a question in **Ask**; the tool ranks all paper sections and sends only
the best slices to the model. Answers come back with numbered citation chips
(hover for a mini-card; **click through to open the source paper in the
reader, scrolled to and highlighting the exact passage the answer drew
from** — verify it yourself, not just "somewhere in this paper"), a
grounding strip ("Grounded in 6 sources across 2 papers"), and a warning
panel listing any quoted span that could not be verified against the
sources. Questions can be scoped to a single section of your draft.

**Hybrid semantic search:** add a free Hugging Face token in Settings and
retrieval fuses BM25 with embedding similarity. Without the token, ranking
is byte-identical to pure BM25 — a tested degradation contract. You can also
match by meaning with a model installed on this machine, with no token and no
passage text leaving the machine; that is a separate switch, off by default
(section 36).

**Long sections are chunked, not truncated.** A section longer than roughly
1200 characters is split into overlapping, boundary-aware sub-chunks before
retrieval, and each chunk's full text is searchable — content deep in a long
section is no longer invisible to keyword search. Every retrieved chunk
carries its exact character span in the paper, so citation chips and the
reader (section 11) can point to and highlight the precise passage an answer
drew from, not just "somewhere in this section."

## 15. The Companion (chat)

The floating chat button opens the Companion — a candid senior-colleague
persona that can discuss any artifact: the review, a section's alignment, a
specific suggestion (click **Discuss** on it), a gap, or a paper. Answers are
grounded in retrieved sections with [S#] citations; quotes are verified
verbatim; unverifiable spans are flagged, not hidden. Clicking a citation
opens the reader at the exact source passage, the same span-jump as Ask.
Conversations persist on disk per research. With no review report yet, it
degrades to a project overview — it always answers.

Each thread has a **Clear chat** button that wipes its history and deletes
the conversation stored on disk — it works even if nothing has been
persisted yet.

## 16. Timeline, gaps & the Gaps tab

The **Timeline** lays out concepts, methods, and datasets by year — when each
first appeared and how it evolved. Toggle the **gap overlay**: amber diamonds
are limitations papers admitted in their own limitation/future-work sections
(quoted and verified verbatim); your draft is the blue diamond. Click a gap
for the evidence quote and a Discuss button. Gaps your draft addresses are
highlighted; open gaps relevant to your draft become suggestions.

An idea gets **one row**, even when your papers gave it two kinds (one paper
calls it a concept, another a method). The row takes the more specific kind
(dataset, then method, then concept) and holds every paper from both. Hover
its label to see the other kind: *"Shown as a method. Also given as a concept
in your papers; both are on this row."* The graph itself still keeps the two
apart.

### The Gaps tab

The Timeline's diamonds show *individual* gaps against a timeline; the
**Gaps** tab (left rail) shows the *synthesized* picture instead: near-duplicate
gaps from across your library grouped into cross-corpus **themes**, so
"three papers all said the same thing is missing" reads as one bullet instead
of three.

Each bullet carries:
- A **type badge** — `Limitation` (something the paper admits it can't do) or
  `Future work` (something the authors say should be done next) — and an
  **FWS chip** classifying *what kind* of gap it is: Method, Resources,
  Evaluation, Application, Problem, or Other.
- **Citation chips** — every paper that raised (a member of) this theme;
  click one to open that paper.
- A **status pill** — `Open` (nothing in your library addresses it yet),
  `Partially addressed`, or `Addressed`; a `★ Your draft` badge appears when
  your own draft is one of the addressing papers.
- A **frequency** count — how many distinct papers raised this gap.

Use the **type**/**status** filter chips and the **Relevance / Recency /
Frequency** sort buttons to narrow the list. **Refresh gaps** re-runs
extraction, resolution, and theme synthesis (one LLM call to group gaps into
themes) — the result is cached, so re-opening the tab afterward is instant
until something changes. With no papers yet (or nothing synthesized), the
tab shows: *"Add papers, then Refresh to surface research gaps."* Themes are
only ever built from **quote-verified** gaps and always carry their source
citations — the synthesis groups what your papers already say, it never
invents a gap.

## 17. Background activity

The Lab tells you what it is doing:

- **Topbar spinner** — appears whenever anything runs, with a live label:
  *"Downloading 1810.04805"*, *"Checking references…"*, *"3 tasks running"*.
- **Progress dock** (bottom) — one line per running task.
- **Downloading… chips** on citation rows being fetched right now.
- The coverage banner switches to in-flight text while downloads run.

A tab opened mid-work picks up running tasks immediately. Idle = invisible.

## 18. Settings reference

The Settings page is a column of cards, in this order:

- **Model Provider** — the provider (**Anthropic**, **OpenAI**, **Local model
  (Ollama)**, or **Other OpenAI-compatible server**), the model name, and the
  fields that provider needs. API keys are write-only fields, masked, stored
  in the local `.env`, and applied without a restart. The model name is an
  optional override for Anthropic and OpenAI and is required for the other
  two. For an OpenAI-compatible server there is a **Server URL** with
  one-click addresses for **Google Gemini**, **Groq**, **OpenRouter**,
  **Together AI** and **LM Studio (this computer)**, and an optional API key.
  For Ollama there is an **Ollama URL** and a **Context length (tokens)**.
  Section 37 explains each.
- **Semantic Search** — the **Hugging Face token** for hybrid retrieval, the
  **Embedding model** (the model that turns passages into numbers for semantic
  search and for the reworded-passage check; blank means the default,
  `sentence-transformers/all-MiniLM-L6-v2`), and the box **Match passages by
  meaning on this machine** with its status line and **Prepare** button
  (section 36).
- **Open-Access Lookups** — **Contact email**, optional, blank by default.
  Used only when you click **Find PDF** (section 6) to identify you politely
  to one of the lookup sources (Unpaywall). Leaving it blank just skips that
  one source; the rest of the search still runs.
- **Catalogue Lookups** — three optional, free keys. Each is sent only to its
  own service.
  - **OpenAlex API key** — without one, OpenAlex answers about 100 title
    searches a day, shared by everyone on your network; after that a reference
    only OpenAlex would have matched is reported as *could not verify* until
    the next day. A key raises this to about 1,000 a day.
  - **Semantic Scholar API key** — requests without a key share one allowance
    with everyone else and are often refused.
  - **NCBI (PubMed) API key** — only used when the biomedical sources are
    switched on (see Biomedical Connectors below). Without a key, lookups are
    paced at about 3 a second; with one, about 10 a second, so a long
    reference list is checked faster.
- **Downloads Folder** — where your browser saves files. When a paper can only
  be fetched by you, the tool watches this folder only for the ten minutes
  after you click *Open at publisher*, only for new `.pdf` files, and only to
  read page one for an identifier. Blank uses the detected folder.
- **Appearance** — dark/light theme, three accents (blue, teal, violet),
  comfortable/compact density.
- **Retrieval** — `k_sections` (default 6, range 1–20) and `char_budget`
  (default 8000, range 1000–50000) control how much context Ask/Companion
  retrieve.
- **Citations** — "Automatically download papers cited by your draft"
  (default on; each downloaded paper costs one model extraction call), and
  "Check whether cited sources actually support the claim" (default off; one
  model call per citation, and only when you press **Check citations** in the
  Report or the Draft).
- **Overlap Check** — **Also look for reworded passages** (off by default):
  the overlap check then also compares passages by meaning, using an embedding
  model installed on this machine (the optional `semantic` extra). No passage
  text leaves this machine and no model provider is called. If no model is
  installed, the result says the check did not run and why. **Allow a remote
  embedding model when none is installed here** (off by default) sends
  passages from your draft and your papers to the Hugging Face Inference API
  with your token, and only in that case. **Similarity threshold** — default
  0.83, range 0–1; lower finds more, with more false alarms.
- **Command-Line Review** — **Write a short reviewer's summary and fix plan**
  (off by default). Applies to `research-companion review`. One model call per
  review, and only when the review found something to fix.
- **Other Programs (MCP)** — **Let other programs use the paid tools** (off by
  default; the `mcp_costed_tools` setting) and **Cost cap per call (US
  dollars)** (default 1, range 0–100; `mcp_cost_cap_usd`). A call estimated to
  cost more than the cap is refused. A provider whose price is not known is
  refused too, because its cost cannot be checked against the cap. See "MCP
  tools for external agents" in section 19.
- **Biomedical Connectors** — "Verify and search biomedical sources (PubMed /
  Europe PMC)", off by default.
- **About / Help** — replay the intro tour; links to the manual and the
  repository.

Close Settings with the **×** button (top-right) or **Escape** — it returns you
to the view you came from.

## 19. CLI reference

Everything in the web UI has a command-line twin:

```
research-companion add <arXiv-id|DOI|URL|PDF...>   # add papers (batch/--from-file supported)
research-companion build                            # run extraction, build the graph (cached)
research-companion cost-estimate                    # projected API cost before building
research-companion list | remove | stats | search   # library management & keyword search
research-companion view                             # standalone interactive graph page
research-companion chat ["question"]                # conversational Q&A (REPL without arg)
research-companion ask "question"                   # token-efficient, citation-checked QA
research-companion set-draft <paper-id>             # anchor your draft
research-companion align <paper-id>                 # one alignment verdict
research-companion compare <A> <B>                  # side-by-side comparison
research-companion review <paper-id> [--serve] [--venue <slug>] [--connectors NAMES]  # the full review (+ dashboard, venue-fit)
research-companion rebuttal <paper-id> --reviews FILE  # grounded reviewer responses (--emit-segments / --segments to correct the split first)
research-companion agents [--json]                  # every agent: what it does, what it costs, how to run it
research-companion run-agents <paper-id> <agent>... # run chosen agents; their dependencies are added for you
research-companion embed [--status] [--enable]      # prepare the library for matching passages by meaning (free)
research-companion paper <subcommand>               # the paper writer; see "Paper writer commands" below
research-companion refcheck <paper-id> [--connectors NAMES]  # citation validator standalone
research-companion check-compliance <paper-id> --venue <slug>  # desk-reject linter (page/sections/anonymity/citations)
research-companion check-stats <paper-id>           # recompute p-values + GRIM (Statcheck)
research-companion check-results <paper-id> --against <folder>   # reported numbers vs your logs
research-companion check-overlap <paper-id> [--semantic] [--allow-remote]  # near-duplicate passages vs your library (+ opt-in paraphrase pass)
research-companion export-bib [--format bibtex|ris] # export the library as BibTeX/RIS
research-companion import-bib <file.bib>            # import a Zotero/Mendeley .bib into the library
research-companion import-zotero --dry-run          # preview importing from the Zotero app (read-only); drop --dry-run to import
research-companion cite-tex <file.tex> [--bib f.bib]  # resolve a LaTeX draft's \cite keys
research-companion mcp serve                        # MCP server exposing verification to agents (+opt-in ask_library/review_draft)
research-companion discover <topic> [--expand]      # find new papers via Semantic Scholar
research-companion gaps | timeline                  # gap analysis / temporal view
research-companion export <format>                  # markdown, CSV, JSON, Obsidian vault
research-companion workspace list|create|use        # manage researches
research-companion lab serve|ingest|failures        # the web Lab
```

`--connectors NAMES` (comma-separated) turns on optional domain connectors for
`refcheck` and `review` — off by default, no effect on the tool's output when
omitted. Available names:

- `europepmc` — Europe PMC; biomedical citation verification, prior-art, and
  open-access full-text ingest.
- `pubmed` — PubMed; biomedical citation verification and prior-art (no full
  text).
- `dblp` — computer-science bibliography; verification + prior-art, no full
  text.

Example: `research-companion refcheck my-paper --connectors europepmc,pubmed,dblp`.

### Agent commands

```
research-companion agents [--json]
research-companion run-agents <paper-id> <agent> [<agent> ...]
        [--venue VENUE] [--problem-statement TEXT] [--reviews FILE]
        [--results-folder FOLDER] [--json]
```

`agents` lists every agent with its cost and the exact name to run it by.
`run-agents` adds the agents your choice depends on. `--venue` is for the
agents that need a venue, `--problem-statement` for the Problem statement
refiner, `--reviews` (a text file of reviewer comments) for the Rebuttal
drafter, and `--results-folder` for the Results checker. See section 33.

### Paper writer commands

These work on the same projects as the Lab's **Paper** page (section 34).

```
research-companion paper new "Working title" [--idea-file FILE] [--venue VENUE] [--results FOLDER]
research-companion paper list [--json]
research-companion paper show <project-id>
research-companion paper tables <project-id>
research-companion paper write <project-id> [--section ID] [--yes] [--provider P] [--model M]
research-companion paper find <project-id> [--query "a few words" ...] [--all] [--no-cited]
research-companion paper found <project-id> [--all] [--json]
research-companion paper use <project-id> KEY [KEY ...] | --none
research-companion paper check <project-id> [--json]
research-companion paper fix <project-id> [--section ID] [--yes] [--provider P] [--model M]
research-companion paper review <project-id> [--yes] [--json] [--provider P] [--model M]
research-companion paper answer <project-id> [--section ID] [--yes] [--provider P] [--model M]
research-companion paper make-draft <project-id>
research-companion paper score <project-id> [--against PAPER_ID] [--all] [--json]
research-companion paper bench [PAPER_ID ...] [--sections KINDS] [--find N] [--yes] [--json] [--provider P] [--model M]
research-companion paper export <project-id> --out FOLDER [--force] [--pdf] [--style-dir DIR]
```

| Command | What it does | Cost |
|---|---|---|
| `new` | Starts a project with the standard outline. | Free |
| `list`, `show` | The projects of the open research; one project's outline and what each written section's check found. | Free |
| `tables` | Reads the tables in the results folder. | Free |
| `write` | Writes sections, one model call each. Prints the plan and calls nothing without `--yes`. `--section ID` writes (or writes again) one section. | Uses your model |
| `find` | Searches the public catalogues for papers to cite. Only the words of each search are sent. Without `--query` the searches come from the title and outline. | Free, online |
| `found` | The papers the last search found, and which are in use. | Free |
| `use` | Chooses which found papers the writer may cite, from their abstracts only. `--none` uses none. | Free |
| `check` | What could not be verified. No model, no network. | Free |
| `fix` | Revises each section whose check found a problem, one model call each. A revision is kept only when the check finds fewer problems in it; otherwise the earlier text stays and the line says so. Prints the plan and calls nothing without `--yes`. | Uses your model |
| `review` | A reviewer's concerns from one model call. Each concern must quote the paper, and the output says for how many the quoted words were found. A model's opinion, not a check. Calls nothing without `--yes`. | Uses your model |
| `answer` | Revises sections to answer the reviewer's quoted concerns, one model call per section. Concerns whose quote is not in the paper, or whose section changed since the review, are counted and left out. A revision is kept only when the check finds no more problems in it; whether the concern is answered is not checked. Calls nothing without `--yes`. | Uses your model |
| `make-draft` | Saves the assembled paper to the library and makes it the draft, so the agents can check it. Says which draft it replaced. | Free |
| `score` | The paper in counts. With `--against`, how many of a library paper's references the draft also cites; `--all` lists every one not cited. | Free |
| `bench` | Writes library papers again from their abstracts, their own text withheld, and counts the result. With no paper named it lists which can be used. Prints the plan; spends only with `--yes`. | Listing free; a run uses your model |
| `export` | Writes `paper.html`, `paper.tex`, `paper.md`, `refs.bib` and `figures/` to a folder. `--pdf` also builds `paper.pdf` with the LaTeX tool on this computer (latexmk, pdflatex or tectonic); `--style-dir` names a folder with the venue's style files, copied beside `paper.tex`. | Free |

The `--provider` choices are `anthropic`, `openai`, `openai_compatible` and
`ollama`. `fix`, `review`, `answer` and `make-draft` are in the source after
release `0.9.0`; that release has them on the Paper page only.

### Matching by meaning

```
research-companion embed [--status] [--enable] [--json]
```

`--status` only says how many papers are ready and prepares nothing.
`--enable` switches on the embedding model on this machine first (a model not
on disk is downloaded once). With neither, it prepares every paper that is not
ready. See section 36.

### MCP tools for external agents

`research-companion mcp serve` always exposes four deterministic, key-free
tools to any MCP-capable agent — `verify_citation`, `ground_claim`,
`citation_coverage`, `search_library` — with no API key required and nothing
sent anywhere but the bibliographic lookups already used elsewhere.

Two more tools, `ask_library` (cited LLM Q&A over your library) and
`review_draft` (the reviewer-style pipeline, read-only — it never writes to
the store), are available but **off by default**. To turn them on:

1. Enable the **MCP costed tools** setting (`mcp_costed_tools`) in Settings,
   or set it via the settings API/file.
2. Configure an API key for the provider you use (Settings → Model, or the
   matching environment variable). Both a key and the setting are required —
   either one alone leaves the server exposing just the original four tools.

Once both are on, every `ask_library`/`review_draft` call is still checked
against **`mcp_cost_cap_usd`** (default **$1.00 per call**) *before* any LLM
call is made. If the estimated cost exceeds the cap, the call is refused with
a structured error (`{"error", "estimated_cost_usd", "cap_usd"}`) instead of
running — there's no partial charge, and no spend ledger across calls; each
call is estimated fresh. These estimates are coarse guardrails sized from
your retrieval/lane settings, not an invoice from the provider, so treat the
cap as a safety rail, not a budget tracker. **Important caveat for the novelty
lane specifically:** it issues one LLM call per extracted claim, so a claim-heavy
paper's actual cost scales with claim count and can exceed the pre-call estimate —
the cap is a safety rail, not a hard guarantee. `review_draft(fast=true)` runs
only the deterministic lanes — no LLM call, no cost, effectively $0 — the
same as `research-companion review --fast`.

**Restart asymmetry:** the set of tools exposed (whether the costed tools are registered)
is determined at server startup. Changing `mcp_costed_tools` or adding/removing the key
does NOT change which tools a running server exposes — restart `mcp serve` for that.
Only the cost cap (`mcp_cost_cap_usd`) re-read on every call and applies live without restart.

## 20. Data, privacy & costs

- **Everything is local.** The store lives at `~/.research-companion/`
  (override with `RESEARCH_COMPANION_DIR`): global `.env` (keys),
  `settings.json`, `workspaces.json`, and one folder per research under
  `workspaces/` — plain JSON and PDFs you can inspect.
- **What leaves your machine:** paper text goes to the AI provider you
  configured, only when a task needs it (extraction, alignment, answers, and
  — only if you click **"Simplify further"** in the reader — a rewrite of
  that same paper's text, through the same configured provider); the auto
  **Simplified** tab view itself makes no network call at all, since it's
  built from extraction already on disk. Bibliographic lookups query
  CrossRef/OpenAlex/arXiv/Semantic Scholar; a
  **Find PDF** search (section 6) additionally queries Unpaywall, but only
  when you've set a contact email in Settings — Unpaywall requires one as
  its polite identifier, so leaving that field empty means Unpaywall is
  never contacted at all; optional embeddings go to the Hugging Face
  Inference API — unless you switch on **Match passages by meaning on this
  machine** (section 36), in which case passages are embedded here and no
  passage text leaves the machine. With a local Ollama model the AI steps stay
  on your machine too. Nothing else.
- **What the paper writer sends** (section 34): a writing call sends your
  idea, your tables and the chosen passages of your library to your model
  provider. **Find the literature** sends only the words of each search, and
  the titles of the papers your library cites most when that box is ticked, to
  the public catalogues. Your results folder is read on this machine and is not
  sent anywhere; the cells of the tables you tick are part of what the writer
  is shown. Reading tables, drawing charts and diagrams, the check, the
  counts, the exports and the PDF build call no model. (Tectonic, if that is
  your LaTeX tool, downloads the LaTeX packages it needs the first time it
  runs.)
- **Costs, measured live:** extraction ≈ $0.02 per paper (GPT-4o class);
  re-extracting a 16-paper library cost $0.51; an alignment or a grounded
  answer is one model call. Everything cached is free to re-run. The
  reader's **Simplified** tab's auto view is always free (it's built from
  extraction you already paid for); its optional **"Simplify further"**
  button is one more model call, through the same configured provider as
  Ask, and is cached until you hit Regenerate.

## 21. Reading outputs honestly

- **"Verified" means the quote exists** in the source text — it does *not*
  mean the claim is true. A real paper can be cited for a false claim; quote
  verification cannot detect that, and the tool never claims it can.
- **Quote verification is paraphrase-blind.** A fabricated paraphrase passes
  unflagged as long as nothing is quoted.
- **Novelty verdicts are relative to what retrieval surfaced.** If search
  missed the killer prior paper, the verdict cannot know about it. A pilot
  against human reviewers (n=10, published as an honest null) found the
  system identifies genuinely novel papers but under-penalizes weak ones —
  treat novelty as a structured second opinion, not a referee.
- **Scores are honest guesses.** Confidence weights (1.0/0.8/0.6) and
  strength weights (0.30/0.25/0.25/0.20) were chosen by judgment, not tuned
  on held-out data — they are printed on screen precisely so you can
  disagree.
- **Coverage caveats are load-bearing.** The "Analysis covers N of M cited
  papers" banner and the amber related-work-fallback note exist because
  partial context should never masquerade as a full picture.
- **A finished check is not a passed check.** On the Agents page a result is
  green only when something was examined and every part passed. A result
  where nothing was examined, or where something could not be checked, is
  shown in a neutral colour.
- **In the paper writer, "verified" still only means the quote was found.** A
  citation counts as verified when its quote is in the passage the writer was
  shown. Whether the sentence follows from that passage is for you to read.
  A number "not found" in your results is not called wrong: the run may not
  be in the folder. A citation that rests on an abstract only means the paper
  itself was not read.
- **"The paper in counts" and the benchmark are counts, not quality scores.**
  They say how much was written, cited and verified. No model judges the
  writing, and nothing here says the writer is good or better than anything
  else. A benchmark run on fewer than ten papers is labelled an indication,
  not a result.
- **A reviewer's read is one model's reading.** "No concern" is not a pass.
- **A page that failed to load says so.** "Could not be loaded" is about the
  request; it is not a statement that your library is empty.

## 22. Troubleshooting & FAQ

- **A PDF failed to ingest** — usually scanned (no text layer) or corrupt.
  The failure card shows the exact reason. If it says the PDF is
  scanned/image-only, install the OCR engine with
  `pip install research-companion[docling]` and Retry, or add the paper's
  metadata by hand and read the original PDF (see "What parses automatically,
  and what needs OCR" in section 5). Corrupt files: fix or re-download, then
  Retry.
- **"Bibliography could not be parsed" (amber note)** — two-column PDF text
  sometimes defeats the splitter; coverage falls back to the related-work
  extraction, clearly labeled. Hover rows to see raw strings.
- **"Connect a model" shows although I set a key** — keys entered in
  Settings apply instantly; keys set via environment variables are also
  detected. Check Settings → Model shows the provider you intend.
- **A cited paper stays "Unresolved"** — the conservative resolver refused
  to guess. Add it manually via the arXiv/DOI tab; precision beats a wrong
  download.
- **Where did my pre-0.4 store go?** — migrated automatically into
  `~/.research-companion/workspaces/main/`; nothing was lost.
- **Switching research reloads other tabs** — intentional; a tab must never
  show one research's data against another's store.
- **A paper says "details only"** — it came from a `.bib` file or from Zotero
  without a PDF. Use **Add PDF** on its row or card (section 6).
- **A page says "could not be loaded" with a Try again button** — the request
  failed; nothing is known about your data. Check that the Lab server is still
  running, then press **Try again** (section 39).
- **"Nothing was prepared" under Match passages by meaning** — the line after
  it gives the reason: the option is off, the optional package is not
  installed (`pip install "research-companion[semantic]"`), or the model could
  not be loaded, with the loader's own words (section 36).
- **The Build PDF button is off** — no LaTeX tool (latexmk, pdflatex or
  tectonic) was found on this computer. Use **Download to print as PDF
  (.html)** instead, or install one of the three (section 34).
- **A paper-writer section "was written without sources"** — no passage in
  your library matched it. Choose papers under **Papers to draw on**, or find
  some with **Find the literature**, and write it again.

## 23. Notes — capture anything, from anywhere

Notes started as a way to save one specific kind of suggestion (an uncited
paper that could help a section — see below). They've since grown into a
general-purpose capture tool: a running scratchpad of things worth
remembering as you work through your library, your draft, and your
questions, all in one place you can filter, group, and export.

**A note is always one of two things: your own words, or something the tool
already told you, saved verbatim.** Notes never add a new claim, never run
an LLM, and are never fed back into Ask, Draft alignment, strength, or
citation coverage — they're for you, not for the analysis.

### The Draft view's uncited-paper opportunities

The Draft view can tell you about papers already in your library that you
**haven't cited yet** but that could genuinely help a section — because
they'd strengthen it, challenge a claim in it, or offer an alternative
approach. This is not a new AI look at your draft: it is strictly assembled
from analysis you already ran (the same alignment and strength scores behind
the stance chips in section 10), just filtered down to the papers your
bibliography doesn't currently cite. If you haven't set a draft yet, or
nothing qualifies, you simply see nothing here.

Open a section in the Draft view. If any uncited library papers are
relevant to it, you'll see a small **"+n"** badge next to that section in
the list, and below the section's own alignment cards, an **already-expanded**
**"Uncited papers that could help here (n)"** block (you can collapse it if
you want it out of the way). For each suggested paper it shows whether it
strengthens, challenges, or offers an alternative, a relevance percentage, a
short rationale, and — when available — an evidence quote you can click to
open the paper in the reader with that exact passage highlighted.

### The five ways to add a note

A **Save note** button now shows up wherever there's something worth
capturing:

1. **A cited paper's alignment card** (Draft view) — save the evidence quote
   and relation (strengthens/challenges/alternative) already shown there.
2. **An uncited-paper suggestion** (Draft view, above) — save it to track as
   a revision to-do.
3. **The Reader** — select any text while reading a paper, then click **Save
   note** in the reader's header; the selection itself is saved as your
   note's source excerpt (nothing is summarized or reworded).
4. **Any paper card** in your library — a quick "remember this paper" note,
   no need to be reading it or aligning it to a section.
5. **An Ask answer** — click **Save note** under any answer to keep the
   answer text (and its top source, if any) for later; the tool's own
   already-verified answer, saved as-is.

And if none of those fit, you can always **write your own**: a small
**"+ note"** link under any section in the Draft view, or the **New note**
button in the Notes view itself, opens a plain textarea where you type
whatever you want and optionally attach it to a section and/or a paper.

Saving the same paper's suggestion for the same section again just updates
the existing note rather than creating a duplicate — so it's safe to click
Save note more than once on the same alignment card or opportunity.

### The Notes view — your notebook

Open **Notes** from the sidebar to see everything you've saved. It works
like a simple notebook:

- **Group by Section or Paper** — a toggle at the top switches how notes are
  bucketed; notes with neither a section nor a paper attached land in an
  **Unfiled** group at the end.
- **Filter by type** — chips let you show only Alignment, Opportunity,
  Reader, Ask, Paper, or Free-form notes (or All).
- **Filter by status** — Open (the default view), Done, Dismissed, or All.
- Each note shows its type, its relation badge and relevance when it has
  one, its rationale or source excerpt, and a clickable evidence quote when
  available (only shown when the note actually has both a paper and a
  quote to open).
- A **Comment** box lets you jot down your own plan for any note. Mark a
  note **done** once you've acted on it, **Dismiss** it if it doesn't apply
  (dismissed notes stay out of your way but aren't deleted), or **Reopen**
  either one. **Delete** removes a note for good.

**Export as Markdown** turns your *currently visible* notes into a
ready-to-use checklist — one file, grouped however you currently have the
view set (by section or by paper), with a checked box `[x]` for anything
marked done and your comments included; dismissed notes are left out. It's
a plain `.md` file you can drop straight into your revision to-do list or
hand to a co-author.

Like the Simplified reader tab, notes are a **display-only aid**: nothing
you save here is ever fed back into Ask, Draft alignment, or citation
coverage — it's for planning your work, not for the analysis itself.

---

## 24. Brainstorm — discover papers from a topic

The **Brainstorm** tab is the front door for starting from just an idea
rather than a paper you already have. Open it from the left-hand nav (it
sits near the top, next to Home) and type a rough topic or working title —
anything from a single phrase to a half-formed working title works.

Your Brainstorm session is **saved to the research** as you go — your topic,
the papers you found, the research directions, and any novelty verdicts. Leave
the tab and come back (or reload) and it's all still there, so you never have
to start the search over. Each research keeps its own separate session.

- **Search** runs a free, keyless literature search (Semantic Scholar,
  falling back to OpenAlex, plus any domain connectors you've enabled in
  Settings) against exactly what you typed.
- **"Expand my topic with AI"** is an opt-in toggle: turn it on before you
  search and the AI first turns your topic into up to five related search
  queries (synonyms, keyphrases, adjacent subfields) and searches all of
  them, merging and deduplicating the results. This is the only part of
  Brainstorm that costs an LLM call — plain search never does. When it ran,
  you'll see small "searched: &hellip;" chips above the results so you
  always know exactly what was searched.
- Each result shows its title, authors, year, citation count, source
  badge, and a short abstract snippet. A result already in your library is
  marked **In library** instead of showing an Add button.
- **Add** pulls a single result straight into your current research (same
  add pipeline as pasting a URL/DOI); **Add all** does the same for every
  result not already in your library. If you don't have an active research
  yet, adding prompts you to name one first — the same guard used
  everywhere else in the Lab.
- A network hiccup or a failed AI-expand call never breaks the tab: you'll
  see a friendly error with a **Retry** button instead of a blank screen.

Brainstorm is the first surface of a larger ideation arc — research
directions, a novelty check ("has anyone done this?"), and a full
deep-research report are on the roadmap and will grow inside this same
tab.

---

## 25. Research Directions — turn a topic into a ranked list of what to work on

Below the Brainstorm tab's search results sits a **Research Directions**
section. Where the search above answers "what papers exist on this topic?",
this answers "so what should I actually work on?" Click **Generate
directions** and the AI turns your topic, the papers currently in view (both
your library and whatever the search above just found), your knowledge
graph's most underexplored concepts, and any open research gaps into a
ranked list of concrete, citation-backed suggestions.

- Every direction shows a one-line **title**, a one-line **rationale**, a
  type badge (extend a method, new application, underexplored concept, open
  gap, cross-pollination, or other), and **citation chips** — the real
  papers, concepts, or gaps it was grounded in. A direction is never allowed
  to cite something that wasn't actually shown to the AI: any citation it
  tries to invent is silently dropped before you ever see it.
- A citation chip for a paper already in your library opens it directly in
  the reader. A concept or gap chip (or a paper found only via the search
  above, not yet added) is informational.
- Directions are ranked by how well-grounded they are, favoring open gaps
  and underexplored concepts — the "what's missing" tilt — over generic
  extensions.
- **Generate directions** is enabled once you've typed a topic or the search
  above has found at least one paper; it always additionally considers your
  whole library regardless. Like Brainstorm's search, this is a single,
  opt-in, one-shot AI call — nothing is cached or auto-refreshed, since the
  result depends on the exact topic and search results in front of you at
  that moment.
- A network hiccup or a failed AI call never breaks the tab: you'll see a
  friendly error with a **Retry** button instead of a blank section.

Research Directions is the second surface of the ideation arc — a novelty
check ("has anyone done this already?") and a full deep-research report are
on the roadmap and will grow inside this same tab.

### The Brief — headings with cited bullet points to write around

Below Research Directions sits a **Brief** panel. Click **Generate brief** and
the AI turns your topic and **the papers you added this session** into a
structured outline: 6–10 section headings, each seeded with a few concrete
**bullet points**, every bullet **cited** to one of your papers. It's
scaffolding to frame your writing around — points, not prose, and never a
finished draft.

The brief is yours to shape:

- **Edit** any bullet inline, **delete** it, **reorder** it (↑ / ↓), or **add**
  your own bullet under any heading (your own bullets aren't cited — they're
  marked *your note*). **Remove** a whole section you don't need.
- Click a **citation chip** to open that paper in the Library.
- **+ note** on any bullet saves a note (into the Notes tab) so you can capture
  how you'll use that point.

Every AI bullet is grounded only in your real papers and carries its citation —
nothing is invented; a point the model couldn't cite is never shown. Add more
papers and **Regenerate** to refresh it. The brief is saved with your session,
so it's still here when you come back. (Prefer to jump straight to a draft
outline instead? **Draft this direction** (§27) still does that.)

---

## 26. Novelty Gate — has anyone already done this?

Every card in the **Research Directions** section (see §25) now has a
**Check novelty** button. Click it and the AI searches the real literature
for the closest prior work to that specific direction and returns a
verdict — **novel**, **incremental**, **overlaps**, or **anticipated** —
plus a confidence level, a one-line rationale, and the actual papers it
compared against, each a clickable link.

- The verdict is grounded ONLY in real papers the search actually found —
  never invented. If the search turns up nothing relevant, you'll see an
  honest **novel** verdict at low confidence with a note that no prior
  work was found, rather than a false claim of certainty.
- Checking novelty on one direction never disturbs another — each card's
  check runs and updates independently, and the button shows "Checking…"
  only on the card you clicked.
- A result stays visible on its card even if you re-sort or regenerate
  directions during the same visit, so you don't lose it by accident.
- A network hiccup or a failed AI call shows an inline error with a
  **Retry** button on that card, never a broken tab.
- Like Generate directions, this is a single, opt-in, one-shot AI call per
  click — nothing runs automatically, and nothing is cached across visits.

The Novelty Gate is the third surface of the ideation arc — a full
deep-research report is still on the roadmap and will grow inside this
same tab.

---

## 27. Draft this direction — turn an idea into the start of a paper

Every card in the **Research Directions** section (see §25), right next to
**Check novelty** (§26), now has a **Draft this direction** button. Click
it and the AI turns that one direction into a real, editable draft: a
titled outline of research-paper sections (Introduction, Related Work,
Method, and so on, tailored to what this specific direction actually
needs), each with a short description of what belongs there — grounded in
the direction's own rationale and the real papers it cited.

- The new draft becomes your **active draft** immediately, flowing
  straight into the same alignment, opportunities, and citation-coverage
  tools every other draft uses — open the Draft tab and you'll see the
  outline sections there right away. They start without stance chips (no
  library paper has been aligned against this brand-new draft yet); click
  **Analyze this draft** in the Draft toolbar (§10) to align your library
  against it and fill them in.
- Nothing is invented: the outline's descriptions are grounded only in the
  direction's rationale and the grounding papers you already saw on its
  card. It is clearly a scaffold to fill in, not a finished paper.
- If you don't have a research selected yet, clicking the button prompts
  you to name one first — nothing is created until you do.
- Drafting one direction never disturbs another card, and re-clicking the
  same direction replaces its draft rather than creating a duplicate — you
  can regenerate the scaffold as many times as you like.
- If the AI call fails, you'll see an inline error with a **Retry**
  button, and nothing is created — your existing draft, if you had one,
  is untouched.

Draft this direction is the fourth surface of the ideation arc — from
topic, to directions, to a novelty check, to a real starting draft — with
a full deep-research report still on the roadmap.

---

## 28. Report — a cited literature review of your library, from just a topic

The **Report** tab turns a topic into a structured, cited literature
review — built entirely from your own library. Type in a topic, and the
AI investigates it the way a researcher would: it breaks the topic into a
handful of distinct sub-questions grounded in your library's own papers
and concepts, then answers each one using the same grounded, quote-verified
Q&A engine that powers Ask (see §14), complete with citations back to the
exact paper and section.

**How to use it:**

1. Open the **Report** tab and type a topic into the input box (e.g.
   "graph-based retrieval for code search").
2. Click **Generate report**. While it works you'll see live progress —
   "Answering *i* of *N*" — as each investigation question is answered in
   turn.
3. When it finishes, read the assembled report: a topic heading followed
   by one section per investigation question.

**What each section shows:**

- The **investigation question** the AI chose to explore, as a heading.
- A **grounded answer**, written from what your library actually says
  about that question.
- **Citation chips** underneath the answer — click one to open the exact
  cited paper/section in the reader, just like Ask's citations.
- An **"unverified quote"** note when the answer contained a quote the
  system could not verify verbatim in the source text — the same honesty
  guarantee Ask gives you, so you always know which parts of the answer
  are pinned to a checkable source and which aren't.

**Honesty notes:**

- Every citation comes straight from the same cited Q&A engine behind
  Ask — nothing is fabricated, and no paper or quote is invented.
- Investigation questions are grounded only in your library's own
  concepts and papers — the AI is not asking about the open literature in
  general, only about what's in front of it.
- A topic with little relevant material in your library gets an honest
  "there's little in your library on this" answer for that section,
  rather than a confident-sounding invented one.
- Re-generating a report replaces the previous one — there's no history
  of past reports to page through yet.

Report is the first of several planned Deep-Research Report sub-slices.
Relevance/support/contradiction scoring of each citation, a coverage
percentage showing how much of the topic your library actually answers,
an editable research plan you can steer before generation, and export to
a shareable document are all deferred to later slices (2e-2 through
2e-5) — this first slice focuses purely on getting a trustworthy, cited
first draft of the review in front of you.

---

## 29. Score evidence — how strongly each citation actually backs the answer

The **Score evidence** feature lets you rate each citation in a Report for its relevance to the question and its stance toward the answer. Click "Score evidence" in the Report tab's header to trigger an opt-in pass over an already-generated report, and the model will badge each citation chip with a relevance percentage and a stance indicator (supports / contradicts / neutral).

**How to use it:**

1. Once you have a Report, you'll see a **Score evidence** button in the Report tab's header.
2. Click **Score evidence**. You'll see progress "Scoring evidence *j* of *m*" as the model works through each section.
3. After it finishes, each citation chip shows two new pieces of information:
   - A **relevance percentage** (a pill-shaped badge showing how well that passage backs the answer).
   - A **stance icon** (a small triangle, lightning bolt, or diamond, matching the icons elsewhere in the app for supports / contradicts / neutral).
4. You can hover over any badge to see a tooltip explaining what "supports", "contradicts", or "neutral" means in this context.

**Important honesty note:**

These badges are **an AI judgment about how well the cited passage supports the answer** — not independently verified in the same way the green "✓ verified" badge on Ask's citations is (that badge means the exact quote was matched word-for-word in your library). The RCS badges are the model's assessment of relevance and stance, and every one is labeled with a tooltip and a caption under the report header making this clear. You should always read the passage yourself to decide if you agree.

**What happens if a citation's text can't be loaded:**

If the text of a citation can't be retrieved from your library for some reason, it is simply left unbadged — the system never guesses a score.

**Re-scoring:**

You can click **Score evidence** any time to re-score the current report. It will replace the previous badges with fresh scores from the model.

**What's next:**

Score evidence is the second of several planned Deep-Research Report refinements. Coverage scoring (showing how much of your topic your library actually answers), an editable research plan you can guide before generation, and export to a shareable document are all coming in later slices (2e-3 through 2e-5).

---

## 30. Coverage — how much of the relevant material actually made it into the report

Every Report automatically shows a **coverage** signal — a per-question and overall bar indicating how much of the library material our search judged relevant actually ended up cited in the answer. This is computed automatically, for free, every time you generate or regenerate a report, with no button to click and no extra wait.

**What coverage means:**

Coverage answers the question: "Of the passages in my library that the search ranked as relevant to this question, how many actually ended up cited in the answer?" It's always framed as "of the library material *our own search* judged relevant" — never "% of the whole library" (which would be misleading, since the library's full size is orders of magnitude larger than the search results).

**How to read the numbers:**

Each section in your report shows a small coverage bar with a percentage and a raw count in the format `cited/relevant_available`:

- **"3/7"** (43%) means the search found 7 passages in the library ranked as relevant to that sub-question, and 3 of them were actually cited in the answer.
- **"5/5"** (100%) means the answer cited every passage the search ranked relevant to it.
- **"0/0"** (0%) means the search found no relevant material at all for that question — an honest signal. This is never shown as a fake 100%; an empty result stays empty.

A thin sub-question with a low percentage (e.g., "1/7", 14%) is a signal worth investigating manually: it suggests the search ranked many passages as relevant, but the answer drew from very few. You can read the full papers to understand why, or refine your topic and re-generate the report.

An overall **saturation** number near the report header aggregates coverage across all sections, showing the median percentage and total counts, so you can see at a glance how well your library answers your topic.

**Honesty framing:**

Coverage is explicitly labeled a **BM25 heuristic, not ground truth**. It reflects what the library's own keyword and semantic search ranked as relevant, which is an imperfect proxy — not an authoritative measure of "everything truly relevant." A passage might be highly relevant but poorly ranked by the search algorithm; another might score high on keywords but not actually address the question. Coverage is one signal to help you decide if you need more targeted reading or a broader search strategy, not a definitive judgment of your library's completeness.

**What's next:**

Coverage is the third of several planned Deep-Research Report refinements. An editable research plan you can steer before generation and export to a shareable document are deferred to later slices (2e-4 and 2e-5).

---

## 31. Editable Research Plan — review, edit, and approve the questions before the report runs

Every Report now gives you a checkpoint before the expensive answering pass: a **research plan** that lists all the investigation questions the model will answer, ready for you to review, edit, add, remove, and reorder before it commits to answering them.

**What changed:**

Previously, clicking "Generate report" was a single, all-in-one action: the model generated a set of investigation questions AND immediately answered all of them in one background job. Now there is an optional, much cheaper checkpoint in between: you click **Generate plan** to produce the same set of questions (one LLM call), review and edit them (instantly, in your browser), and then click **Run report** to answer exactly the set you approved.

The original one-shot flow is completely unchanged — the plain **Generate report** button still works exactly as before, immediately generating AND answering in one step, for anyone who wants to skip the checkpoint.

**How to use the editable research plan:**

1. Click **Generate plan** — this runs one LLM call to produce the investigation questions grounded in your library, and displays them as an editable list.

2. Edit the questions directly in your browser:
   - Click inside any question to edit its wording.
   - Click the **✕** button next to a question to remove it entirely.
   - Use **▲** and **▼** to reorder questions.
   - Click **+ Add question** at the bottom to write your own investigation question from scratch.
   - All of these edits happen instantly, with no server round-trip — purely client-side.

3. When you're happy with the list, click **Run report** to answer exactly those questions with the same grounded, quote-verified engine, live "Answering N/M" progress bar, and full citation coverage as always.

**Why use it:**

- **Saves money** — you pay for only one LLM call (planning) upfront, then decide which questions are worth the more expensive answering pass. If the model's first guess isn't what you want, edit and re-run instead of generating a whole new report.
- **Puts you in control** — you decide exactly which questions get answered, instead of trusting the model's first-draft list. Add your own domain-specific questions that the model wouldn't think of.
- **Transparent** — every report records the exact set of questions that were actually answered in its metadata, so you can always trace back to your edits.

**What happens if you navigate away:**

If you generate a plan and navigate away (or reload the page) before running the report, the plan is saved as a **draft** and the page automatically reopens in the editable list the next time you visit that report. Your edits are never lost.

**Editing and re-running an existing report:**

An already-answered report has an **Edit plan / re-run** button that lets you revisit the exact set of questions that produced it, make adjustments, and generate a fresh report with your edited questions. This is useful if you want to refine your topic mid-investigation.

**Honesty note — re-running clears prior evidence scores:**

When you run the report (whether via the one-shot "Generate report" button or by running an edited plan), the report is rebuilt completely from scratch, which rebuilds all the answer sections and **clears any prior RCS (evidence scoring) results** — the relevance and stance badges are erased and need to be re-scored if you want them refreshed. This is expected and honest: running the report answers the questions again, and the prior RCS judgment was specific to the old answer text. Simply click **Score evidence** again after the new report finishes if you want the badges updated.

---

## 32. Report Export — save or share your report as markdown

Once you've generated a report, a **Download (.md)** button next to "Score evidence" lets you save the whole report — topic, every question and answer, its citations, relevance/stance badges (where scored), coverage (where computed), and unverified-quote notes — as a single plain-text markdown file you can open, paste into a note, or share with a collaborator.

**How to use it:**

1. Generate a report (and optionally run **Score evidence** / let coverage compute).
2. Click **Download (.md)**. Your browser downloads a file named `research-report.md`.
3. Open it in any text or markdown editor — it reads as a clean literature-review document: a `#` title, an overall coverage line (if computed), then each question as a `##` heading with its answer, a **Citations** list, and any unverified-quote or error notes.

**Honesty carries into the file:** the export is not a "cleaner" or "more certain" version of the report — it repeats exactly what the app already told you. Relevance/stance badges are written as plain text like `_[relevance 80%, supports]_` and the file's footer explicitly states these are AI judgments, not independently verified. Coverage numbers are followed by a note that coverage is a BM25 heuristic relative to your own library search, not a ground-truth measure. Unverified quotes keep their "not found verbatim in your library" caveat. Nothing in the file is fabricated — it only ever repeats what's already in your saved report.

**Before you've generated a report**, the Download button is disabled — there is nothing to export yet.

---

## 33. The Agents page — run one check at a time

Every lane of the review team (section 12) is also an **agent**: a named
helper that does one job on one paper and reports back. Open **Agents** (the
**Check** group of the sidebar), choose a paper from the **Paper** menu (your
draft is chosen by default), tick the agents you want, and press **Run**.

The agents are listed in five stages:

| Stage | Agents |
|---|---|
| **Prepare** | Reader, Literature scout |
| **Check the paper** | Reference checker, Statistics checker, Results checker, Overlap checker, Venue rules checker, Reproducibility checker, Declarations checker |
| **Position the work** | Novelty assessor, Citation stance reader, Theme mapper, Benchmark finder, Venue fit assessor, Problem statement refiner, New work watcher |
| **Decide what to fix first** | Confidence scorer, Triage |
| **Respond to reviewers** | Rebuttal drafter |

`research-companion agents` prints the same list with one sentence on what
each does, what it costs, and how to run it alone.

### The cost is on every card, and again before you press Run

Each card carries a badge:

- **Free** — runs on this machine. No key, nothing sent.
- **Free, online** — looks titles and identifiers up in public catalogues.
- **Uses your model** — makes paid calls to your model provider.
- **Needs a paid check** — the agent is free itself, but it runs after an
  agent that is paid. Triage and the Confidence scorer are badged this way,
  because both run after the Novelty assessor.

When you tick agents, the footer tells you three things before anything runs:
which other agents will run because yours depend on them (*"Also runs,
because the chosen agents need them: …"*), the cost of the whole selection
(*"Free. Runs on this machine."*, *"Free. Looks things up in public
catalogues."* or *"Makes paid calls to your model provider."*), and anything
still missing (*"Venue rules checker needs a venue."*). The button reads
**Run 3 agents**. If a chosen agent uses a model and none is set up, the page
says so and Run stays off.

Some agents need something from you. The field appears in the footer, next to
the Run button, when you tick the agent:

| Field | Needed by |
|---|---|
| **Target venue** | Venue rules checker, Venue fit assessor |
| **Your problem statement** | Problem statement refiner |
| **Results folder** | Results checker |
| **Reviewer comments** | Rebuttal drafter |

### Reading a result

After a run each card shows **Last run:** with one line that includes the
count it was found in, for example *"9 found, 1 with mismatched details, 2 not
found, of 12 references"*. **View results** opens the full result in a side
panel. Running one agent never erases what another found earlier.

The colour of the line follows what was found, not the fact that the agent
finished:

- **red** when a group of problems is present;
- **amber** when only warnings are present;
- **green** only when something was examined and every group passed;
- **neutral** when nothing was examined, when something could not be checked,
  when the result cannot be read, or when the agent has no pass-or-fail
  reading (the Literature scout or the Theme mapper, for example).

A failed agent shows **Failed** with the reason.

### Results checker (free)

Looks for each number the paper reports in the logs and result files in a
folder you choose. Type the full path of the folder under **Results folder**.
It is read on this machine only; nothing is uploaded and no file is changed.

- A number found in a file is listed with the file, the line and the value.
- A number that is not in the folder is listed as **not found**, in a neutral
  colour, never as wrong. The run may simply not be in the folder.
- When nothing could be checked, the result says *"Nothing was checked. This
  is not a pass and not a failure."*
- The result states how many numbers were found and how many were not, out of
  how many reported numbers, with how many files were read and how many were
  not. The first files that were not read are listed with the reason for
  each.

It is not part of `research-companion review`. From the command line:
`research-companion run-agents <paper-id> results --results-folder ~/results`,
or the older `research-companion check-results <paper-id> --against ~/results`.

### Rebuttal drafter (uses your model)

Paste the reviews into **Reviewer comments**. The hint under the box states
the cost and what is sent: the comments are split into separate concerns,
**each concern costs two model calls** (one to sort it, one to draft the
reply), and the comments and passages of your paper are sent to your model
provider. Every quote in a reply is then checked against your paper on this
machine.

**Check the split first** is free and runs on this machine. It shows the
concerns the comments were split into, so a bad split is corrected before it
is paid for:

- edit the text of any concern;
- **Join with above** joins a concern onto the one before it;
- **Add below** adds an empty concern for the same reviewer;
- **Remove** drops a concern, which then gets no reply;
- **Discard this split** goes back to letting the server split the text.

The line above the list restates the cost of what is left: *"5 concerns will
each get a reply: 10 model calls."* The list is sent as it stands and is not
split again. Changing the pasted text discards a split made from the old
text.

The result groups the drafted replies by what the quote check found:

- **Quotes words that are not in the paper** — listed first; the result is
  amber.
- **Quotes nothing from the paper, so not checked** — neutral. A reply that
  quotes nothing could not be checked against the paper. That is not a pass.
- **Every quote was found in the paper**.

Every reply is a draft written by a model. Read and edit each one before
sending. From the command line the same split can be written out and fed
back: `research-companion rebuttal <paper-id> --reviews FILE --emit-segments
segments.json`, then `--segments segments.json`.

### Literature scout: what each result shares

The Literature scout searches the public catalogues (it sends the paper's
title and the names of its main ideas), sets aside the paper itself and work
published after it, and keeps up to 15 results. None of them is read. So that
you can judge each one, its line says what it has in common with your paper:
*"In its title and abstract: recursive transformers; 2 of 10 title words."* A
result that shares none of the main ideas in full says so.

The notes under the list say how it was ordered:

- by how much of the paper's own wording each title and abstract shares (the
  default); or
- by how close each title and abstract is in meaning to the paper's own,
  worked out on this machine, when **Match passages by meaning on this
  machine** is switched on and the model loads (section 36).

If ordering by meaning was tried and failed, the list is ordered by shared
wording and the note gives the reason. The notes also say how many searches
ran, how many did not answer, and how many results are not listed. An empty
list after a search *"does not show there is no related work"*.

### Statistics checker: what it says when it finds no test statistics

The Statistics checker recomputes test statistics written the way psychology
papers write them. On a paper with none it still says nothing was recomputed,
and it adds a count made from the text with no model: how many result numbers
the paper reports, and which signs of spread (a ±, a standard deviation, a
number of seeds, and so on) are in the text. It is a count, not a finding. A
spread shown only in a figure is not seen.

---

## 34. Paper — write a draft paper from your idea, results and library

The **Paper** page (the **Write** group of the sidebar) takes you from an idea
and a folder of result files to a draft paper. A model writes; the page checks
every citation and every number and shows what it could not verify. The draft
is for you to edit. Read and check every line before you submit it.

Type a working title in the box at the top and choose **New paper**. The menu
beside it switches between the paper projects of the open research. A line
starting **Next:** always names the one thing to do next, with a **Go there**
button.

The work is six steps, shown as tabs.

### Step 1 · Idea

| Field | What it is for |
|---|---|
| **Working title** | The paper's title. |
| **Your idea and findings, in your own words** | What the problem is, what you did, and what you found. The writer is given only this, your tables and passages from your library. It is told not to add results you did not give it. |
| **Target venue (optional)** | For example ACL, NeurIPS, ICLR. Used by the venue-rules part of the check. |
| **Authors (optional)** | Names as they should appear, separated by commas. |
| **LaTeX style of the venue (optional)** | The name of the venue's style file without `.sty`, for example `neurips_2026`. The exported LaTeX then loads it. The file itself comes from the venue; none is shipped with this tool. |
| **Folder with your results (optional)** | A folder on this computer with your result files (`.csv`, `.tsv`, `.json`, `.jsonl`, `.md`) and logs. Tables are read from it, and every number in the paper is looked up in it. Nothing in it is sent anywhere. |

**Save** stores them. Free.

### Step 2 · Tables and figures

Everything in this step is free and drawn by code, except one optional button.

- **Read tables from the results folder** — reads the result files on this
  computer. Every cell is kept as written: nothing is rounded, reformatted or
  computed. Each table shows the file it came from and its size, and a file
  that was not used is listed with the reason. At most 200 files are read, and
  a table is cut to its first 60 rows and 12 columns; the page says when rows
  or columns were left out. A folder that does not exist is reported as that,
  not as a folder with no tables.
- For each table: tick **In the paper**, edit the caption, and choose where it
  goes (**Where it fits best**, or after a section you name).
- **Charts** — the page lists the charts your tables can make, worked out by
  rule from the columns; no model looks at your results. **Draw the suggested
  charts** draws them in one click. You can also draw one by hand: choose the
  **Table**, the column to plot **Across**, **Bars** or **Lines**, tick the
  **Columns to plot**, and press **Draw chart**. Rows where a chosen column is
  not a number are not plotted, and the figure says how many.
- **Method diagram** — write boxes and arrows, one chain per line, for example
  `Input tokens -> Encoder -> Output head`. Name an arrow after a colon.
  **Draw diagram** draws it by code from your text.
- **Suggest from my idea** — the one paid button in this step: one call to
  your model provider. It fills the box for you to correct; nothing is drawn
  until you choose **Draw diagram**.

Each figure can be ticked in or out, captioned, placed, or removed.

### Step 3 · Outline

The writer follows the points you give each section. A new project starts with
the standard outline (the usual nine sections). You can edit each section's
title, kind and points (one point per line), move it up or down, remove it,
**Add a section**, and untick **In the paper** to leave a section out while
keeping its text. **Save outline** stores your changes.

- **Replace with the standard outline** — free.
- **Suggest an outline from my idea** — replaces the outline. One call to your
  model provider. If the answer cannot be read, nothing is changed; the
  standard outline is not put in its place without saying so.

### Step 4 · Write

Writing is the paid step, and the page says so: **Write**, **Write again** and
**Revise** each use one call to your model provider. Saving your own edit is
free.

- **Write this section** writes one section. **Write all unwritten sections**
  writes every ticked section that has no text, and states the cost first:
  *"9 sections to write: 9 model calls, one per section."* It never replaces a
  section that is already written, and it stops at the first failure and says
  how many were written.
- Each written section shows whether it was **Written by the model**,
  **Revised by the model** or **Edited by you**, and one line of counts with
  their totals: *"3 of 4 citations verified by a quote · 1 of 6 numbers not
  found in your results · 1 TODO for you"*.
- You can edit the text yourself and press **Save my edit and check it**
  (free; the check runs again, no model is called). **Put the earlier text
  back** undoes the last change.
- **Revise** asks for a change in your own words (*"What to change
  (optional). The problems found are always passed on."*).

**What was checked** opens under each section:

- **Citations.** The model must give a quote for every source it cites. A
  citation is marked **Quote found in the passage** only when that quote is
  found, word for word, in the passage the model was shown. The other states
  are **Quote not found in the passage**, **Quote is in a different passage**
  (the page names it) and **No quote was given**. A quote shorter than five
  words is not evidence. A marker that points at a source the model was not
  given is removed, and counted.
- **Numbers.** Every number with a decimal point or a percent sign and at
  least three significant digits is looked up in your tables and results
  folder, then in the cited passages. One that is found shows where: the
  table, the column and the row. One found in neither is **Not found in your
  results or a cited passage**. It is not called wrong: the run may not be in
  the folder. If a number sits in a table column the sentence does not name,
  or the sentence puts a different word on the row's label, the page asks you
  to read the sentence again. It does not say the sentence is wrong.
- **Passages the model was given.** The passages of your library that matched
  this section (up to 8; up to 12 for related work), with **(shortened to
  fit)** where one was cut. A line below says whether passages were matched by
  their words only, or by their words and by their meaning (section 36). A
  section with no matching passage says it was written without sources.

**Papers to draw on.** Under each section you can tick up to 8 library papers.
A ticked paper is sure to have one of its passages among those the writer is
given, the next time the section is written. A paper with details only cannot
be ticked: it has no text to quote. Your draft, and earlier copies of it, are
not listed, and the page names any it left out.

**Find the literature.** One search per line, a few words each. The searches
start from your title and the points of your outline, and you edit them before
anything is sent. **Search the catalogues** is free and online: it sends only
those words to the public catalogues, and no model. Up to six searches are
run and the results are merged.

**Also look up the papers your library's papers cite most** is ticked by
default when there is something to look up. The reference lists of your
library's papers are read on this machine, and a paper that two or more of
them cite, and that your library does not hold, is looked up by its title (up
to 20, the most cited first). A search by a few words often misses these, and
they are the prior work your own paper most likely needs. Open *"The 20 titles
that would be sent"* to see them first; only the titles are sent. In the
results such a paper comes first and says *"cited by 3 of your library's
papers"*. The line above the results counts them three ways: found by their
title, not found under that title, and could not be looked up. The last is
not the same as not existing: public catalogues limit how often they can be
asked, and after three refusals in a row the rest are not sent. Search again
later, or add a free OpenAlex key in Settings. On the command line,
`paper find` does the same and `--no-cited` skips it.

- The line above the results says how many searches ran: *"5 of 6 searches ran
  and returned 48 papers."* A search that failed is listed as failed with the
  reason. An empty list is *"not the same as there being no such paper"*.
- Tick **Cite from its abstract** to let the writer cite a found paper, up to
  40. Such a paper is cited from its abstract only: the paper itself was not
  read, a quote is still checked against that abstract, and the reference list
  and the check both say so. A found paper with no abstract in the catalogue
  cannot be used: there is nothing to quote.
- **Add to library** adds a found paper to your library, to have it cited from
  its full text instead. It is read in the background, like any paper you
  add, and can be cited once the Library shows it as read.

**Fix flagged sections** revises each section the check flagged, one model
call per section, and states that number first. A revision is kept only when
the check finds fewer problems in it; otherwise the earlier text stays, and
the section says which happened (*"The last fix was kept: 3 problems before, 1
after."*). Code decides this, not the model.

### Step 5 · Check

- **Check the paper** — free. Runs on this computer, no model, no network. It
  looks at the ticked sections as they are now and reports, each part with its
  total:
  - **Sections** — how many ticked sections are written.
  - **Citations** — how many are verified by a quote found in the cited
    passage, and how many rest on an abstract only.
  - **Found papers** — of the found papers in use, how many are cited, and how
    many searches could not be run.
  - **Numbers** — how many were found in your results or a cited passage.
  - **TODO** — any `[TODO]` the writer left for you.
  - **Tables and figures** — text that refers to a table or figure that is not
    in the paper.
  - **Your library** — papers that several of your library papers cite and
    this paper does not.
  - **Copied wording** — passages that match the wording of a paper in your
    library. The web is not searched.
  - **Venue rules** — when a target venue is set.

  A part that could not run reads **Not checked** with the reason. It is never
  shown as nothing found.
- **The paper in counts** — free. **Count** says how much is written, how many
  citations were verified, how many papers are cited from your library and
  from catalogue abstracts, and how many numbers were found. Choose a paper
  from your library under **Beside a real paper (optional)** to see how many
  of that paper's references this draft also cites. These are counts, not a
  judgement of quality. A comparison that cannot be made says *"Not
  compared"* with the reason; it is never shown as nothing in common.
- **A reviewer's read** — **Ask for a reviewer's read** uses one call to your
  model provider. A model reads the written sections as a reviewer would and
  lists up to ten concerns, each marked Major or Minor. It is a judgement, not
  a check: each concern must quote your paper, and the page looks the quote
  up and labels it **Quoted from your paper**, **These words are not in that
  section** or **No quote was given**. A section that was shortened to fit is
  said, and so is a section that changed since the review. *"No concern"* is
  one model's reading, not a pass.
- **Use this in Revise** fills a concern into that section's Revise box on the
  Write step. Nothing is sent until you choose Revise there.
- **Answer the reviewer's concerns** revises each section the reviewer quoted,
  one model call per section, with the number stated first. A concern with no
  quote found in a written section, or about a section changed since the
  review, is left out and counted. A revision is kept only when the check
  finds no more problems in it than before. The check cannot tell whether a
  concern was answered: read each revision. The earlier text can be put back.

### Step 6 · Paper

The last step shows the paper as it will be exported, built from the sections,
tables and figures you ticked, with one line above it on what is still
unverified. Everything here is free.

| Button | What you get |
|---|---|
| **Download everything (.zip)** | The LaTeX, the references, the Markdown and the figures in one zip. |
| **Download to print as PDF (.html)** | One HTML page. Open it in any browser, print, and choose "Save as PDF". No LaTeX is needed. Tables and figures are in place, and a line on what could not be verified is printed at the top. |
| **Download Markdown** | The paper as `.md`. |
| **Download LaTeX** | The paper as `.tex`. Figures are written as TikZ, so LaTeX draws them itself and the file compiles as it is. If you named a venue style in step 1, the file loads it. |
| **Download references (.bib)** | The cited papers as BibTeX. |
| *figure*`.svg` | Each figure on its own. |

**Build the PDF with LaTeX.** The page looks for a LaTeX tool already on this
computer: latexmk, pdflatex or tectonic. Nothing is installed and nothing is
bundled.

- If one is found, the card names it and **Build PDF** builds and downloads
  the PDF. No model is called. Tectonic downloads the LaTeX packages it needs
  the first time it runs, so its first build can take several minutes.
- If none is found, the button is off and the card says so. Use **Download to
  print as PDF (.html)** instead.
- **Folder with the venue's style files (optional)** — only needed if the
  paper uses a venue style. Style files in that folder are copied beside the
  paper. If the paper asks for a style and its file is not there, no PDF is
  built.
- A build counts as done only when the tool exited cleanly and a new PDF is
  there. Otherwise it is a failure, shown with the end of the tool's own
  output.
- A figure that could not be written for LaTeX appears as a box in the LaTeX
  paper and its PDF, and the page names it. The print page shows every figure.

**Check it with the agents.** **Make this paper my draft** saves the paper to
your library and makes it your draft, so the Agents page (section 33) can run
its checks on it: references, statistics, reproducibility, venue rules, and
more. Free: no model, no network. A draft you already have stays in your
library but is no longer the draft, and the page names the paper it replaced.
Ticked sections that are not written yet are left out and counted. You can do
this again after you change the paper. The saved copy is marked as written by
this tool, so the writer never cites it and it is never counted as a paper
that was read.

**Have a model read it (optional, 1 model call).** After the hand-off the page
says *"No model has read this paper yet. The checks that read its text can run;
the ones that search by its ideas, such as the Literature scout, use its title
only."* and offers **Read it with a model (1 model call)**. This is the same
reading every library paper gets when it is added. Nothing is called until you
press it, and pressing it again calls nothing. If the call fails, the paper
stays "not read" and the page says why. If you change the paper and hand it
over again, the page says *"The paper changed, so the model's reading of the
earlier text was removed."*: a reading belongs to the text it read.

### From the command line

`research-companion paper …` works on the same projects. See "Paper writer
commands" in section 19. Fixing flagged sections, the reviewer's read,
answering the reviewer and making the paper your draft are on the page only.

---

## 35. The paper-writer benchmark

The benchmark is a way to look at what the paper writer does on papers whose
answer you know. It writes a published paper of your library again from its
title and abstract, **with its own text withheld**, then counts what could be
verified and how many of the real paper's references the draft also cites.

It reports counts with their totals. It does not say how good the writing is,
and no model is asked to judge it.

### On the Paper page

**Benchmark**, at the top of the Paper page, opens the panel (**Back to the
paper** closes it).

1. **Papers to write again** lists the papers of the research with, for each,
   how many of its references are in your library, or why it cannot be used. A
   paper is refused before any money is spent when it has no abstract, when
   its reference list could not be read, or when none of its references are in
   your library. Your draft and papers handed over from the writer are not
   offered. Listing is free.
2. **Sections to write** — Introduction and Related work are ticked by
   default: they are the sections a reference list can be compared on.
3. **Papers to find in the public catalogues first, for each (0 to 40;
   free)** — with a number above 0, the catalogues are searched by each
   paper's title first and the first usable papers are cited from their
   abstracts. Only the words of the title are sent. The paper being written
   again is never put in use.
4. The line above the button states the cost: *"2 papers × 2 sections = 4
   model calls on your provider."* The button carries the number too: **Run
   the benchmark (4 model calls)**. At most 10 papers in one run.

A run takes a minute or more for each paper. In the source after release
`0.9.0` it runs in the Lab, not in the page: the panel says how many papers
are done, you can leave the page and come back, and what is done is saved
after every paper. A run that was cut short (the Lab was closed) is shown as
not finished, with how many papers it covers. One run at a time, and the
research cannot be switched while it runs. In `0.9.0` itself, keep the page
open.

**Last run** shows, for the whole run and per paper:

- how many papers were written again, and with how many model calls;
- sections written, of those asked for;
- citations whose quote was found in the source, of all citations;
- references of the real papers that the drafts also cite — of all of them,
  and of the ones the writer could cite at all (those in your library, or
  found and used). Read the two together: a reference that is not in your
  library and was not found could not have been cited.

It also says what limits the result: reference entries of the real papers that
could not be read and are not counted; catalogue searches that could not be
run; and, with fewer than ten papers, that *"this is an indication, not a
result"*. If any passage of a paper's own text reached the writer, the panel
says that number must be 0 and not to use the run. A paper whose model call
failed is recorded as not run with the reason, and the rest go on.

**Read the draft** opens the project the benchmark wrote. Those projects are
marked *(written by the benchmark)* in the project menu. The last run is saved
with the research.

### From the command line

```
research-companion paper bench                                   # lists which papers can be used. Free.
research-companion paper bench <paper-id> [<paper-id> ...]       # prints the plan and the number of model calls; calls nothing
research-companion paper bench <paper-id> ... --yes              # makes the calls
research-companion paper bench <paper-id> ... --find 10 --sections introduction,related_work --yes
```

### What has and has not been run

The benchmark has been run once on two papers. That is an indication only. No
benchmark large enough to trust has been run, and this manual makes no claim
about how well the writer does.

---

## 36. Matching passages by meaning on this machine

Ask, the chat assistant and the paper writer rank passages by their words. A
passage that says the same thing in other words can then be missed. When a
paper's passages have been embedded, they are ranked by meaning as well.

There are two ways to get that. A Hugging Face token (section 14) sends the
passages to Hugging Face's hosted service. The option here does it with a
model installed on this machine instead: **no passage text leaves this machine
and no model provider is called**. It is free.

### Switching it on

1. Install the optional package once:
   `pip install "research-companion[semantic]"`.
2. In **Settings → Semantic Search**, tick **Match passages by meaning on this
   machine**. It is off by default (the `local_embeddings` setting).
3. The status line under it says how much of the library is ready, for example
   *"12 of 16 papers are ready for the model
   sentence-transformers/all-MiniLM-L6-v2."* and *"The other 4 are matched by
   words only until prepared."* Press **Prepare 4 papers** to embed the rest.
   A model that is not on disk yet is downloaded once, when you press Prepare.
4. Ticking the box does not prove the model works. Until something has loaded
   it, the status says it is not yet known that the model can be loaded. If a
   load fails, the status gives the loader's own reason and says passages are
   matched by their words only, however many papers are ready.

The model used is the one named under **Embedding model** in the same card.
Vectors made by another model are counted as not ready: vectors from two
models cannot be compared. After you change the model, prepare again.

### What the status line can say

- A paper with details only has no text and can never be matched. It is
  counted apart (*"2 more have details only and cannot be matched."*), not as
  a failure.
- *"Prepared 3 of 4 papers. 1 could not be prepared. The first reason given:
  …"* — a paper that fails is recorded with the reason and the rest go on.
- *"Nothing was prepared."* followed by the reason: the option is switched
  off, the optional package is not installed, or the model could not be
  loaded, with the loader's own words. A run that did nothing is not reported
  as a run.
- If the option is off and a Hugging Face token is set, the line says that
  passages are sent to the Hugging Face service with your token.

### Where it shows

- The paper writer's **What was checked** says, per section, whether passages
  were matched *"by their words and by their meaning"* or *"by their words
  only"*.
- The Literature scout lists its results by meaning when this is on and the
  model loads, and says which ordering it used (section 33).
- The reworded-passage overlap check (**Settings → Overlap Check**) is a
  separate switch that uses the same embedding model.

### From the command line

```
research-companion embed --status     # how many papers are ready; prepares nothing
research-companion embed --enable     # switch it on, then prepare what is not ready
research-companion embed              # prepare what is not ready
```

`--json` prints the result as JSON. When nothing can be prepared the command
says why and exits with an error.

### Not verified

Matching by meaning on this machine has been tested with a stand-in model
only. No real embedding model was loaded in testing, so how well it ranks, and
how long **Prepare** takes on a real library, are not measured.

---

## 37. Open models and other providers

Every model call goes to the provider you choose in **Settings → Model
Provider**. There are four choices.

| Provider | What it is | Model name | Key |
|---|---|---|---|
| **Anthropic** | The hosted Anthropic API. | Optional override | Anthropic API key |
| **OpenAI** | The hosted OpenAI API. | Optional override | OpenAI API key |
| **Local model (Ollama)** | A model running on this computer through Ollama (Gemma, Llama, Qwen, Mistral and others). | Required | None |
| **Other OpenAI-compatible server** | Any server that speaks the OpenAI chat API: vLLM, LM Studio, a llama.cpp server, or a hosted gateway. | Required | Optional |

The two local or self-hosted choices have no default model. You must type the
name of the model your server runs; if it is missing, the tool says which
setting to fill in rather than guessing a name.

### A local model through Ollama

Install Ollama, pull a model (for example `ollama pull llama3.1:8b`), choose
**Local model (Ollama)** and type the model name. No key is needed and there
is no per-token cost.

- **Ollama URL** — leave blank for Ollama on this machine.
- **Context length (tokens)** — how much text the model sees at once. The
  default is 16384. Paper extraction needs about 14,000. A request that does
  not fit is refused with a message; it is not silently cut. Keep the value
  within what your model supports.

Small local models follow the JSON instructions less reliably than the hosted
ones, so expect more failed extractions.

### Another OpenAI-style service

Choose **Other OpenAI-compatible server**. Under **Server URL**, press one of
the buttons to fill in the address of a known service, or type your own:

| Button | Fills in | Notes |
|---|---|---|
| **Google Gemini** | `https://generativelanguage.googleapis.com/v1beta/openai/` | Needs a Gemini API key from Google AI Studio. Type the model name as Google lists it. |
| **Groq** | `https://api.groq.com/openai/v1` | Hosted open models (Llama, Gemma, Qwen). Needs a Groq API key. |
| **OpenRouter** | `https://openrouter.ai/api/v1` | One key for many open and closed models. Needs an OpenRouter API key. |
| **Together AI** | `https://api.together.xyz/v1` | Hosted open models. Needs a Together API key. |
| **LM Studio (this computer)** | `http://localhost:1234/v1` | Runs on this computer. Start the local server in LM Studio first. No key needed. |

A button fills the address only. Nothing is saved until you press **Save**,
and you still type the model name and, where the service needs one, the key
under **API key (optional)**.

The price of such a server is not known to the tool. Cost estimates therefore
read *"price not known"* instead of a dollar figure, and the paid MCP tools
refuse to run on it, because the cost cannot be checked against the cap.

### The same settings as environment variables

| Variable | Purpose |
|---|---|
| `RESEARCH_COMPANION_PROVIDER` | `anthropic`, `openai`, `ollama` or `openai_compatible` |
| `RESEARCH_COMPANION_MODEL` | The model name. Required for `ollama` and `openai_compatible` |
| `RESEARCH_COMPANION_BASE_URL` | The address of an OpenAI-compatible server |
| `RESEARCH_COMPANION_API_KEY` | An optional key for that server |
| `RESEARCH_COMPANION_OLLAMA_URL` | The Ollama address (default `http://localhost:11434`) |
| `RESEARCH_COMPANION_OLLAMA_NUM_CTX` | The context length sent to Ollama (default `16384`) |

Commands that call a model also take `--provider` and `--model` for one run.

---

## 38. Check LaTeX citations

If you write in LaTeX, the **Draft** page has a **Check LaTeX citations**
button (it is there with and without a draft set). It is free: the two files
are read on this machine, nothing is saved, and nothing is looked up online.

1. Choose your `.tex` file, or paste the LaTeX.
2. Choose your `.bib` file, or paste the BibTeX.
3. Press **Check**.

The result says, each with its total:

- how many `\cite` keys have no entry in the `.bib` (*"2 of 31 keys cited have
  no entry in the .bib."*), and lists them under **Cited, with no entry in the
  .bib**;
- which entries are never cited (**In the .bib, never cited**);
- which keys appear more than once (**In the .bib more than once**).

Things to know:

- Only the keys are compared. Whether each entry is a real paper is the
  Reference checker's job (section 33).
- If the keys could not be looked up, they are listed as *"Not looked up"*
  with the reason. That is never shown as a pass.
- With `\nocite{*}` in the draft, every entry of the `.bib` is printed and
  none is counted as unused.
- Only one `.tex` file is read. A draft split over `\input` files must be
  checked file by file; the dialog reminds you of this when it finds no
  `\cite`.

CLI: `research-companion cite-tex <file.tex> [--bib refs.bib] [--json]`.

---

## 39. How the Lab tells you what happened

A few behaviours are the same on every page.

**A failed load is shown as a failure.** When Gaps, Timeline, Report or Graph
cannot fetch their data, the page shows one block that says so, gives the
reason, and has a **Try again** button: *"Your gaps could not be loaded (the
Lab server did not answer). Nothing is shown because the request failed, not
because there is nothing to show."* If data from an earlier load is on screen
it stays, with a notice that it *"may be out of date"*. An empty page is shown
only when the page is known to be empty.

**A paid button says what it costs before the click.** Next to each button
that calls your model there is a line in model calls, for example *"Each
question uses one call to your model provider."* (Ask) or *"Refresh gaps uses
your model provider: up to one call per paper, one per gap a paper states, and
one to group them."* (Gaps). The Paper page, the Benchmark panel and the
Rebuttal drafter state the number of calls for what you ticked. An action
whose cost is not known is never described as free.

**Light theme.** The light theme has its own colours for links, badges,
warnings and labels, so they can be read on a white page. The graph stays dark
in both themes.

**Narrow windows.** In a narrow window the page gives way instead of being cut
off at the edge: the Library toolbar wraps, and the controls in the top bar
stay in reach.

**Dialogs and the keyboard.** While a dialog is open (Add Papers, Check LaTeX
citations, a confirmation, saving a graph view, the set-up dialog), Tab stays
inside it, and closing it returns focus to where it was. The reader is the
exception: it embeds a PDF frame, so it does not keep Tab inside.

---

### Roadmap (what's next)

The MCP trust-layer server shipped in 0.7.0 (`research-companion mcp serve`, four
deterministic key-free tools) and near-duplicate/overlap detection in 0.7.1. The
cost-gated `ask_library`/`review_draft` MCP tools (opt-in setting + key + a
per-call cost cap) have since shipped too — see "MCP tools for external agents"
above. Since 0.8 the Agents page gained the Results checker and the Rebuttal
drafter, and the paper writer, its benchmark, matching by meaning on this
machine, `.bib` import and library export, and the LaTeX citation check
shipped (sections 33–39; see [RELEASE_0.9.md](RELEASE_0.9.md)). Still open: a
benchmark run large enough to trust, venue style files, and a test of matching
by meaning with a real model. See [ROADMAP.md](ROADMAP.md).

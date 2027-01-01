# Research Companion — Manual Test Plan

**Scope:** the Brainstorm/ideation arc and the clarity & trust work (per-page help, provenance, research identity, add feedback, discovery filters, Timeline), sections 2–12; and what shipped after release 0.8 (the Agents page, the paper writer and its benchmark, matching by meaning, `.bib` import and library export, the LaTeX citation check, Settings, open-model providers), sections 13–25.
**Audience:** a tester with no prior knowledge of this codebase.
**Last updated:** 2026-12-25 · sections 2–12 cover everything merged up to `main` @ PR #73; sections 13–25 cover PR #121 to PR #173.

---

## 1. Before you start

### 1.1 Run the app

```bash
cd <repo root>
pip install -e ".[server]"
research-companion lab serve            # opens http://127.0.0.1:8765
```

If a server is already running on that port, use `--port 8800` and adjust the URLs below.

### 1.2 Configure it (needed for anything AI-powered)

Open **Settings** (left nav, bottom) and set:

| Setting | Why | Required for |
|---|---|---|
| **Provider + API key** (Anthropic or OpenAI), or a local or OpenAI-style model (§25) | All AI features | §5, §6, §7, §9, and every case marked **Paid** in §14–§25 |
| **Contact email** | Raises the OpenAlex rate limit ("polite pool") | §4 (reduces failures) |
| **Semantic Scholar API key** — free from <https://www.semanticscholar.org/product/api> | Raises the S2 rate limit substantially | §4 (reduces failures) |
| `pip install "research-companion[semantic]"` | An embedding model on this machine | §17, §18.16 |
| A LaTeX tool (latexmk, pdflatex or tectonic) — optional | Building the paper's PDF | §23.8–§23.10 (§23.7 needs a machine without one) |
| A folder of your own result files, e.g. `~/results` | Tables, the number check, the Results checker | §18.9–§18.13, §20, §21 |

Without an AI key, the deterministic features (§3, §8, §10, §11, and every case marked **Free** or **Network** in §13–§25) still work; AI features will report a missing model rather than crashing — **that is correct behavior, not a bug.**

### 1.3 Two test workspaces

Several tests need a **brand-new, empty** research. Create one from **Researches → + New research** (e.g. `QA-Empty`). Keep a second research with real papers in it (e.g. `QA-Full`) for the tests that need data.

### 1.4 Read this before filing a bug

**Rate limiting is expected, not a bug.** The paper catalogues (Semantic Scholar, OpenAlex) are free, keyless and shared. Adding 20 papers then searching repeatedly *will* trip a limit. The correct behavior is a **friendly message**, not a crash:

> "Search is rate-limited right now — the paper catalogues are free and shared, so they throttle bursts. Wait a minute and try again."

Seeing a raw `Client error '429 Too Many Requests' for url ...` **is** a bug — report it. Seeing the friendly message is a pass. Note that once a limit is hit, setting the email/API key does **not** lift it immediately; the window has to pass.

### 1.5 How to report

For each case record: **PASS / FAIL / BLOCKED**, the browser console output (F12 → Console) if anything looks broken, and a screenshot for visual issues. A blank page or a `ReferenceError` in the console is always a bug — report it with the console text.

---

## 2. Smoke test (do this first — 2 minutes)

| # | Step | Expected |
|---|---|---|
| 2.1 | Open the app | Loads without an error page |
| 2.2 | Open F12 → Console | **No red errors** (a 404 for a favicon is fine) |
| 2.3 | Click every left-nav tab in turn: Home, Researches, Brainstorm, Library, Graph, Timeline, Gaps, Ask, Compare, Draft, Citations, Report, Paper, Notes, Agents | Every tab renders content. **A blank tab is a bug** — note which one and the console text |
| 2.4 | Look at the top bar | Shows the active research name, **never** "Research: none" while a research is selected |

**If 2.3 fails, stop and report** — everything downstream will fail too.

---

## 3. Per-page help and the AI disclaimer

Applies to **every** tab.

| # | Step | Expected |
|---|---|---|
| 3.1 | On any tab, look at the bottom-right | A small round **`?`** button is present (above the chat bubble) |
| 3.2 | Click it | A panel opens with the page name, a short paragraph on **what the page does**, a **"What it uses"** section, and a reliability/verification section |
| 3.3 | Press **Escape**, then click `?` again | Panel closes, then reopens (it is permanent — it must never disappear for good) |
| 3.4 | Repeat 3.1–3.2 on **all 15 tabs** (Paper and Agents included) | Every tab has a `?` with copy specific to that page — not generic filler |
| 3.5 | Open `?` on **Brainstorm, Draft, Report, Ask, Gaps, Graph, Compare** | Shows an **AI disclaimer**: content is AI-assisted, can be wrong, verify before citing |
| 3.6 | Open `?` on **Library, Timeline, Citations, Notes, Researches** | States **no AI is used** and the result is deterministic |
| 3.7 | Open `?` on **Timeline** | Explains how to read the page *and* why some papers may be missing (no publication year) |

---

## 4. Brainstorm — search, result count, ranking

Use the `QA-Full` research.

| # | Step | Expected |
|---|---|---|
| 4.1 | Go to **Brainstorm**. Look at the controls beside the search box | A **result-count** dropdown (20 / 30 / 40 / 50) and a **rank** dropdown (Balanced / Most cited / Top venues) |
| 4.2 | Type a topic (e.g. `knowledge graph retrieval`) → **Search** | Results appear. Each row shows title, authors, year, citation count, and a source badge |
| 4.3 | Set count to **50**, search again | Noticeably more results than the default 20 (subject to what the source returns) |
| 4.4 | Set rank to **Most cited**, search | Results ordered by citation count, highest first |
| 4.5 | Set rank to **Top venues**, search | Papers from recognized venues (NeurIPS, ICML, ACL, EMNLP, ICLR, AAAI, …) appear **first** |
| 4.6 | Look for a **venue badge** on rows | Recognized venues show a pill with the venue name; unrecognized ones show plain text or nothing |
| 4.7 | Set rank to **Balanced**, search | A mix — heavily-cited papers still rank high, but recent top-venue papers are not buried at the bottom |
| 4.8 | Search rapidly ~10 times in a row | Eventually the **friendly rate-limit message** (§1.4), never a raw HTTP error |

> ⚠️ **§4.6 is the highest-priority unverified item.** The venue badge has never been confirmed against live data (the dev machine was continuously rate-limited). Please record **how many of ~20 results show a venue badge**. If it is near zero, that is a real finding — report it.

---

## 5. Brainstorm — adding papers

| # | Step | Expected |
|---|---|---|
| 5.1 | Search, then click **Add** on one result | A confirmation **receipt** appears near the top of the tab |
| 5.2 | Read the receipt | States how many papers are being added **and into which research by name**; links to **View in Library**; includes a disclaimer that PDFs which fail to download must be added manually |
| 5.3 | Click the receipt's **×** | It dismisses |
| 5.4 | Click **Add all** | Receipt reports the number queued |
| 5.5 | Click **Add all** again immediately (everything now in library) | Receipt says **"Nothing to add"** and reports how many were **skipped as already present** — it must not silently do nothing |
| 5.6 | Go to **Library** while papers are still being added | Papers appear with a processing state; the UI stays responsive (navigation is never blocked) |
| 5.7 | Wait for ingestion to finish | Papers reach a finished state; any that failed are clearly marked |
| 5.8 | Note a failed paper (if any) | It is marked failed with a reason — this is expected for publishers that block downloads, and the receipt already told you to add those manually |

---

## 6. Brainstorm — Research Directions

| # | Step | Expected |
|---|---|---|
| 6.1 | Scroll to **Research Directions** | An intro paragraph explains what it does and what it reads (your topic, the papers you added, the concept graph, open gaps) |
| 6.2 | While papers are still being added, look above the button | A notice: *"N papers are still being added. Generate now and directions will only use the M already analyzed."* |
| 6.3 | Wait until ingestion finishes, watch the notice | It updates on its own — it must not stay stale |
| 6.4 | With papers that were never analyzed (e.g. failed), check the notice | Says they have **not been analyzed yet** and to retry from the Library — it must **not** say "still being added" (that would imply waiting for something that will never arrive) |
| 6.5 | Click **Generate directions** | A ranked list of directions appears, each with a rationale, a type badge, and **citation chips** |
| 6.6 | Look directly under the results | A **provenance line**: *"Grounded in X papers, Y concepts from your graph, and Z open gaps."* The numbers should be plausible for your library |
| 6.7 | Look at the bottom of the section | A disclaimer that results are AI-suggested, **not exhaustive**, and come only from the papers you added |
| 6.8 | Click a citation chip | Opens that paper in the Library |
| 6.9 | Click **Check novelty** on a direction | A verdict against real prior work, clearly labelled as a model judgment |

---

## 7. Brainstorm — the Brief

| # | Step | Expected |
|---|---|---|
| 7.1 | Scroll to **Brief** → click **Generate brief** | Section headings appear, each with several bullet points |
| 7.2 | Inspect the bullets | Every AI bullet carries a **citation chip** to one of your papers. A bullet with no citation should not exist |
| 7.3 | Read the caption | States the brief is AI-suggested, grounded in your papers, and free to edit |
| 7.4 | Hover a bullet | Row actions appear: **Edit, ↑, ↓, + note, ×** |
| 7.5 | Click **Edit**, change the text, **Save** | The bullet updates and keeps the change |
| 7.6 | Use **↑ / ↓** | The bullet moves within its section; it cannot move past the first/last position |
| 7.7 | Click **+ bullet** under a section, type text, save | Your bullet is added and marked as **your note** (no citation — correct, since you wrote it) |
| 7.8 | Click **×** on a bullet, and **Remove** on a section | They are deleted |
| 7.9 | Click **+ note** on a bullet, write something, save | Confirmation appears; the note shows up in the **Notes** tab |
| 7.10 | Click a citation chip | Opens that paper in the Library |

---

## 8. Session persistence

| # | Step | Expected |
|---|---|---|
| 8.1 | In Brainstorm: search, add papers, generate directions, generate a brief | All present |
| 8.2 | Navigate to another tab, then back to Brainstorm | **Everything is still there** — topic in the box, results, directions, brief |
| 8.3 | Reload the browser (F5), return to Brainstorm | Still there |
| 8.4 | Switch to a **different research**, go to Brainstorm | That research's own session (likely empty) — sessions must not leak between researches |
| 8.5 | Switch back to the first research | Its session is restored |

---

## 9. Research identity (top bar, Home, first entry)

| # | Step | Expected |
|---|---|---|
| 9.1 | With a research selected, check the top bar | Shows the **research name**. "Research: none" here is a bug |
| 9.2 | Go to **Home** with a draft set | Shows **"◆ Research Companion / \<research name\>"** — both the product name and the active research, even in dashboard mode |
| 9.3 | Switch research from the top-bar dropdown | Top bar and Home both update to the new name |
| 9.4 | Open **Brainstorm** in a research where none is active (or a fresh install) | You are prompted to **name the research project** up front |
| 9.5 | Dismiss that prompt | An inline banner remains: *"Name your research project to get started"* with a button — work must never land nowhere |
| 9.6 | Click that button and name it | Prompt disappears; the name appears in the top bar |
| 9.7 | On a **brand-new empty** workspace, open **Home** | A two-path chooser: **Brainstorm from an idea** / **I already have a draft** |
| 9.8 | Click each path | First goes to Brainstorm; second opens the draft-upload flow |
| 9.9 | Add a paper, return to Home | The chooser is gone (it is first-run only) |

---

## 10. Draft tab

| # | Step | Expected |
|---|---|---|
| 10.1 | In Brainstorm, click **Draft this direction** on a direction | A draft is created and becomes active |
| 10.2 | Open the **Draft** tab | The draft's **outline sections are listed immediately** — "No sections found" is a bug |
| 10.3 | Look at the toolbar | A hint that the draft has not been analyzed yet, plus an **Analyze this draft** button |
| 10.4 | Click a section | The detail pane shows it, saying no papers are aligned yet |
| 10.5 | Click **Analyze this draft** | A background job starts with progress; the UI stays usable |
| 10.6 | Wait for it to finish | Sections populate with stance chips (strengthens / challenges / alternative) |
| 10.7 | Open an alignment card | Shows rationale and evidence quotes, with verified/unverified badges |
| 10.8 | With no papers analyzed at all, click **Analyze this draft** | A clear message explaining why it cannot run — never a crash |
| 10.9 | Check the draft in **Library** | It is **not** stuck showing as pending/unprocessed |

---

## 11. Timeline

| # | Step | Expected |
|---|---|---|
| 11.1 | Open **Timeline** | Below the toolbar, an explanation of **how to read the grid**: what a row is, what a column is, what a dot means |
| 11.2 | Read it | It says what to *conclude* (a long row = an enduring idea, a recent row = emerging, an empty stretch = a period your library misses) — not just labels |
| 11.3 | Check the colour key | **Concept / Method / Dataset** swatches whose colours match the dots in the chart |
| 11.4 | If any papers lack a year | A note states how many cannot be placed and to add the year from the Library |
| 11.5 | Toggle **Concepts / Methods / Datasets** chips | Rows filter accordingly |
| 11.6 | Toggle **Gap overlay** | Gap diamonds appear/disappear; the diamond legend explains open / partial / addressed / your draft |

---

## 12. Regression sweep (things that broke before — verify they stay fixed)

| # | Check | Expected |
|---|---|---|
| 12.1 | Open Brainstorm and check the console | No `ReferenceError`. The tab has been blanked twice by this exact bug |
| 12.2 | Top bar with a research active | Never "Research: none" |
| 12.3 | Draft tab on a newly created draft | Outline shows immediately, not "No sections found" |
| 12.4 | Trigger a search rate limit | Friendly message, never a raw `429` HTTP dump |
| 12.5 | Settings → set **Contact email**, save, reload | The value **persists** (it was silently discarded before) |
| 12.6 | Settings → set the **Semantic Scholar API key**, save, reload | Persists (shown masked) |

---

## How cost is marked in sections 13 to 25

Every case from here on has a **Cost** column, in the product's own words:

| Mark | Meaning |
|---|---|
| **Free** | Runs on this machine. No key, no network. |
| **Network** | Sends titles, identifiers or search words to public catalogues. No key, no model. |
| **Paid (n calls)** | Makes calls to your model provider. The number is the one the page or the code states. With a local Ollama model the calls are made but cost nothing. |

**Do the free and network cases first.** A paid case is only worth running when
its free neighbours pass. Before every paid click, check that the page stated
the number of calls. If it did not, that is a bug: report it and do not click.

---

## 13. Navigation, notices and failed loads

| # | Step | Expected | Cost |
|---|---|---|---|
| 13.1 | Look at the left nav | Home and Researches on top, then four headed groups: **Collect** (Brainstorm, Library), **Understand** (Graph, Timeline, Gaps, Ask, Compare), **Write** (Draft, Citations, Report, Paper, Notes), **Check** (Agents). Help and Settings below | Free |
| 13.2 | In a research with papers missing metadata and no model key set, look under the top bar | **One** notice row, not two or three stacked. A button on it says how many others are waiting (e.g. "1 more notice") | Free |
| 13.3 | Click that button, then dismiss the notice shown | The next notice appears each time. None disappears without having been shown | Free |
| 13.4 | Open **Gaps**, then stop the Lab server (Ctrl+C in its terminal) and press **Refresh gaps** or reload the tab's data | A block says the gaps *"could not be loaded"* or *"could not be refreshed"*, gives a reason, and has a **Try again** button. It must **not** show the empty-state advice ("Add papers, then Refresh…") | Free |
| 13.5 | With the server still stopped, open **Timeline**, **Report** and **Graph** | Each shows the same kind of block with **Try again**. Graph must not show "nodes 0 · edges 0 · papers 0" | Free |
| 13.6 | Start the server again, press **Try again** | The page loads its data | Free |
| 13.7 | Settings → Appearance → **Light**. Visit Home, Library, Draft, Agents, Paper | Links, badges, warnings and labels can be read on the white page. The Graph stays dark, with readable labels | Free |
| 13.8 | Make the browser window narrow (about 700–900 px wide) and visit Library and Home | Nothing is cut off at the right edge: **Add papers** and the notice button are in reach; the Library toolbar wraps | Free |
| 13.9 | Open **+ Add papers**, press **Tab** repeatedly | Focus stays inside the dialog and cycles. Press Escape: focus returns to where it was | Free |
| 13.10 | Open a paper in the reader (original PDF tab), press **Tab** repeatedly | In the source after release `0.9.0`: focus goes through the reader's buttons and the PDF's own controls, and when it would land on the page behind it comes back to the reader. In `0.9.0` itself focus can leave the reader (known, §26) | Free |
| 13.11 | Open **Timeline** on a library where one idea was called a concept by one paper and a method by another | One row for that idea, not two. Hovering its label says which other kind your papers gave it | Free |

---

## 14. Library — `.bib` import, details-only papers, export

Use a small `.bib` file exported from a reference manager (5–10 entries, one of them a paper already in the library).

| # | Step | Expected | Cost |
|---|---|---|---|
| 14.1 | **+ Add papers** → count the tabs | Five: Upload PDF, arXiv / URL / path, Ingest folder, Import from Zotero, **Import .bib file** | Free |
| 14.2 | On **Import .bib file**, read the hint | Says each entry is added with title, authors and year, that **no paper text is downloaded**, and that entries already in the library are left alone | Free |
| 14.3 | Choose a file that is not `.bib` (e.g. a `.txt`) | Refused with "That is not a .bib file…". Import stays disabled | Free |
| 14.4 | Choose your `.bib` file | A **preview** line: "Preview of N entries: A would be added as details only, B already in your library, C cannot be added. Nothing has been added yet." Entries that cannot be added are listed with a reason. The Library is unchanged | Free |
| 14.5 | Check A + B + C against N | They add up to N | Free |
| 14.6 | Click **Import** | A line "Of N entries: A added as details only, …" and a toast with the same sentence. The new papers appear in the Library | Free |
| 14.7 | Choose the same file again | Preview says 0 would be added; **Import** is disabled ("Nothing new to add") | Free |
| 14.8 | Find an imported paper in the Library, list view and grid view | Shows **details only** (not "queued"). Hovering explains only title, authors and year are stored. An **Add PDF** button is there; on the card it replaces **Read** | Free |
| 14.9 | Click **Add PDF** and choose the paper's PDF | Toast "PDF uploaded. Reading it now." The paper leaves the details-only state | Paid (the paper is read like any added paper: one extraction call) |
| 14.10 | Library header → **Export…** → **BibTeX (.bib)** | A `.bib` file downloads. Toast "Exported N papers to …", and "Your draft was left out." if a draft is set. The menu returns to "Export…" | Free |
| 14.11 | Count the entries in the file | N entries; the draft is not among them | Free |
| 14.12 | **Export…** → **RIS (.ris)** | A `.ris` file downloads with the same papers | Free |
| 14.13 | In a research whose only paper is the draft, export | No file. Toast says there are no papers to export and that the draft is left out | Free |
| 14.14 | Hover the Export menu | Tooltip warns every entry is written as a journal article, so preprints and books need checking | Free |

---

## 15. Draft — Check LaTeX citations

Prepare a `.tex` file with a few `\cite{...}` keys and a `.bib` in which one cited key is missing, one entry is never cited, and one key appears twice.

| # | Step | Expected | Cost |
|---|---|---|---|
| 15.1 | Open **Draft** with **no** draft set | A **Check LaTeX citations** button is offered ("Writing in LaTeX?") | Free |
| 15.2 | Open **Draft** with a draft set | The same button is in the toolbar | Free |
| 15.3 | Click it and read the first line of the dialog | Says it is free, the files are read on this machine, nothing is saved and nothing is looked up online | Free |
| 15.4 | Press **Check** with nothing chosen | "Choose or paste your .tex file first." | Free |
| 15.5 | Choose the `.tex` and the `.bib`, press **Check** | Headline "1 of N keys cited has no entry in the .bib." Three lists with counts: **Cited, with no entry in the .bib**, **In the .bib more than once**, **In the .bib, never cited**. Each key is the right one | Free |
| 15.6 | Read the last line of the result | Says only the keys were compared, and that whether each entry is a real paper is the Reference checker's job | Free |
| 15.7 | Fix the `.bib` so every key resolves; check again | Headline "All N keys cited have an entry in the .bib." | Free |
| 15.8 | Choose the `.tex` only, leave the `.bib` empty | "N keys cited. Not looked up." with the reason. It must **not** read as a pass | Free |
| 15.9 | Paste text with no `\cite` | "No \cite was found in the .tex text." and a reminder about files that only `\input` others | Free |
| 15.10 | Add `\nocite{*}` to the `.tex`, check | Says all entries are printed and none is counted as unused | Free |
| 15.11 | Tab through the dialog; press Escape | Focus stays inside; Escape closes it | Free |
| 15.12 | Command line: `research-companion cite-tex paper.tex --bib refs.bib` | Reports the same keys | Free |

---

## 16. Settings

| # | Step | Expected | Cost |
|---|---|---|---|
| 16.1 | Open **Settings** and read the card titles | Model Provider, Semantic Search, Open-Access Lookups, Catalogue Lookups, Downloads Folder, Appearance, Retrieval, Citations, Overlap Check, Command-Line Review, Other Programs (MCP), Biomedical Connectors, About / Help | Free |
| 16.2 | Catalogue Lookups → type a value into **NCBI (PubMed) API key**, Save, reload | Persists, shown masked ("Saved: … — type to replace"). The hint says it is only used when the biomedical sources are switched on | Free |
| 16.3 | Read the OpenAlex and Semantic Scholar hints | Each says the key is optional and free, what happens without it ("could not verify"), and that the key is sent only to that service | Free |
| 16.4 | Semantic Search → **Embedding model**: type a model name, Save, reload | Persists. Blank falls back to the default shown as placeholder | Free |
| 16.5 | **Overlap Check** → tick **Also look for reworded passages**, reload | Persists. The hint says no passage text leaves the machine and that if no model is installed the result says the check did not run and why | Free |
| 16.6 | With that ticked and the `semantic` extra **not** installed, run the Overlap checker on the Agents page (or `check-overlap <id>`) | The result says the check for reworded passages **did not run**, with the reason. It must not look like a clean reworded-passage result | Free |
| 16.7 | **Similarity threshold**: set 0.9, **Save threshold**, reload | Persists. A value outside 0–1 is refused | Free |
| 16.8 | **Other Programs (MCP)** → tick **Let other programs use the paid tools**; set **Cost cap per call** to 0.5, **Save cap**, reload | Both persist. The hint says a provider whose price is not known is refused | Free |
| 16.9 | **Command-Line Review** → read the hint | Says: off by default, applies to `research-companion review`, one model call per review and only when the review found something to fix | Free |

---

## 17. Matching passages by meaning on this machine

Needs `pip install "research-companion[semantic]"` for 17.4 onward. The first Prepare downloads the embedding model once.

| # | Step | Expected | Cost |
|---|---|---|---|
| 17.1 | Settings → Semantic Search, with **Match passages by meaning on this machine** unticked and no Hugging Face token | Status line: "Passages are matched by their words only." No Prepare button (not even an empty one) | Free |
| 17.2 | `research-companion embed --status` | Says how many papers are ready and prepares nothing | Free |
| 17.3 | Tick the box **without** the `semantic` extra installed, press Prepare if offered (or run `research-companion embed`) | "Nothing was prepared." followed by a reason that names the missing package or gives the loader's own words. Not reported as a run | Free |
| 17.4 | With the extra installed, tick the box | Status "X of Y papers are ready for the model …", "The other N are matched by words only until prepared.", and a **Prepare N papers** button | Free |
| 17.5 | Press **Prepare N papers** | "Prepared a of N papers." Any failure is counted and the first reason given. The button goes away when nothing is left | Free (downloads the model once) |
| 17.6 | Library with a details-only paper | It is counted apart: "… more have details only and cannot be matched." Not counted as a failure | Free |
| 17.7 | Change **Embedding model** to another model, Save | Papers count as not ready for the new model until prepared again | Free |
| 17.8 | `research-companion embed --enable` on a fresh settings file | Switches the option on, then prepares | Free |
| 17.9 | Paper page → a written section → **What was checked** (see §21) | The line under the passages says "matched by their words and by their meaning" when ready, "by their words only" when not | — |
| 17.10 | Tick the box on a machine where the model cannot load, press Prepare or ask a question, reopen Settings | The status gives the loader's own reason and "Until it loads, passages are matched by their words only." | Free |
| 17.11 | Tick the box right after starting the Lab, before any question | The status says it is not yet known that the model can be loaded | Free |

> ⚠️ **Record what you see in 17.5.** Matching by meaning was tested with a stand-in model only. Whether a real model loads, how long Prepare takes, and whether Ask and the paper writer find better passages with it are all unmeasured. Note the model, the number of papers and the time taken.

---

## 18. Agents page — basics, result colours, Results checker, Literature scout

Use `QA-Full` with a draft set. For 18.9–18.13 you need a folder of logs or result files, some of which contain numbers the paper reports.

| # | Step | Expected | Cost |
|---|---|---|---|
| 18.1 | Open **Agents** | Five headed groups: Prepare, Check the paper, Position the work, Decide what to fix first, Respond to reviewers. The draft is chosen in the **Paper** menu | Free |
| 18.2 | Read the badge on each card | One of **Free**, **Free, online**, **Uses your model**, **Needs a paid check**. Triage and Confidence scorer read **Needs a paid check**, not Free | Free |
| 18.3 | Compare the page with `research-companion agents` | Same agents, same cost for each | Free |
| 18.4 | Tick **Triage** only | Footer: "Also runs, because the chosen agents need them: …" naming the Novelty assessor, and "Makes paid calls to your model provider." Do **not** run | Free |
| 18.5 | Untick it. Tick **Venue rules checker** | A **Target venue** field appears next to the Run button, with "Venue rules checker needs a venue." Run is disabled | Free |
| 18.6 | Type a venue (e.g. `neurips`) | The blocker goes and Run enables **as you type**, without leaving the field | Free |
| 18.7 | Tick only free, on-machine agents (Statistics, Reproducibility, Declarations, Overlap) and Run | Cost line "Free. Runs on this machine." The button reads "Run N agents", counting any agent added because yours need it. Each card then shows **Last run:** with a line that includes a total | Free |
| 18.8 | Look at the colours of the Last run lines | Green **only** where something was examined and everything passed. A result with problems is red or amber. A result where nothing was examined or something could not be checked is neutral. No line is green just for having finished | Free |
| 18.9 | Tick **Results checker** | Badge **Free**. A **Results folder** field appears; its hint says the folder is read on this machine only and no file is changed | Free |
| 18.10 | Leave the folder field empty | "Results checker needs a results folder." Run is disabled | Free |
| 18.11 | Type a folder that does not exist, Run, **View results** | "Nothing was checked. This is not a pass and not a failure." with the reason. Not a list of every number marked missing | Free |
| 18.12 | Type the real folder, Run, **View results** | Counts "found in your files" and "not found", of N reported numbers. Found numbers show file, line and value. Not-found numbers are neutral, never called wrong. Files read / not read are counted | Free |
| 18.13 | Check three found numbers against the files by hand | Each is at the file and line stated | Free |
| 18.14 | Tick **Reference checker** and Run | Cost line "Free. Looks things up in public catalogues." The result is "… found, … with mismatched details, … not found, of N references" | Network |
| 18.15 | Tick **Literature scout** and Run, **View results** | Up to 15 papers. Under each: a line saying what it shares ("In its title and abstract: …; k of n title words."). Notes say how many searches ran, how the list was ordered, that none was read, and how many results are not listed | Network |
| 18.16 | With matching by meaning switched on and prepared (§17), run the scout again | The note says results are listed by how close each is in meaning, worked out on this machine. If the model failed to load, it says ordering by meaning was tried and failed, with the reason | Network |
| 18.17 | Open a result, then navigate to another page | The result panel closes with the page | Free |
| 18.18 | `research-companion run-agents <paper-id> results --results-folder <folder>` | Same result as 18.12 | Free |

> ⚠️ **Record for 18.16:** ordering by meaning was tested with a stand-in model only. Note whether the closest work is listed first.

---

## 19. Agents page — Rebuttal drafter

Use a short text of reviewer comments (two reviewers, about five concerns in all).

| # | Step | Expected | Cost |
|---|---|---|---|
| 19.1 | Tick **Rebuttal drafter** | Badge **Uses your model**. A **Reviewer comments** box appears. The hint states: each concern costs **two model calls**, and the comments and passages of your paper are sent to your model provider | Free |
| 19.2 | Paste the comments, click **Check the split first** | A list of concerns, each labelled with its reviewer. Headline "N concerns will each get a reply: 2N model calls." No model is called | Free |
| 19.3 | Edit one concern's text | It keeps the edit | Free |
| 19.4 | **Join with above** on the second concern | The two become one; the headline now counts N−1 and 2(N−1) | Free |
| 19.5 | **Remove** one; **Add below** one and leave it blank | Removed concern is gone. The blank one is not counted in the headline | Free |
| 19.6 | Remove every concern | "No concerns left, so there is nothing to reply to." Pressing Run is refused with a reason; no model is called | Free |
| 19.7 | Change the pasted text in the box | The old split is discarded | Free |
| 19.8 | **Discard this split** | Back to the single **Check the split first** button | Free |
| 19.9 | Paste text with HTML in it (`<b>x</b>`), split | Shown as text, not rendered | Free |
| 19.10 | Split to exactly 2 concerns and **Run** | Before the click: "2 concerns will each get a reply: 4 model calls." and "Makes paid calls to your model provider." | **Paid (4 calls: 2 per concern)** |
| 19.11 | **View results** | Replies grouped: **Quotes words that are not in the paper** (first, amber), **Quotes nothing from the paper, so not checked** (neutral), **Every quote was found in the paper**. Each shows the concern, the draft reply and any planned revision. A note says these are drafts to read and edit | — |
| 19.12 | Pick one reply in the "every quote was found" group and search the paper for its quote | The quoted words are in the paper | Free |
| 19.13 | With no model set up, tick the drafter | "A chosen agent uses a model, and no model is set up…" Run is disabled | Free |

---

## 20. Paper writer — idea, tables and figures, outline

Prepare a folder `~/results` with at least one `.csv` of results (a first column of settings and two or more numeric columns) and one file that is not a table.

| # | Step | Expected | Cost |
|---|---|---|---|
| 20.1 | Open **Paper** with no project | "No paper project yet. Type a working title above and choose New paper." | Free |
| 20.2 | Press **New paper** with the title box empty | "Give the paper a working title first." | Free |
| 20.3 | Type a title, **New paper** | Six step tabs: 1. Idea, 2. Tables and figures, 3. Outline, 4. Write, 5. Check, 6. Paper. A **Next:** line says to describe your idea | Free |
| 20.4 | Fill the idea, venue, authors and the results folder; **Save**; reload the page | Everything persists. The project is chosen again | Free |
| 20.5 | Step 2 → **Read tables from the results folder** | Tables are listed with source file and size. Files not used are listed with a reason. The cost note says "Free." | Free |
| 20.6 | **Show the table** and compare five cells with the file | Every cell is exactly as written in the file: no rounding, no reformatting | Free |
| 20.7 | Set the results folder to a path that does not exist, read tables | An error naming the problem. It must not say "No table was found in that folder." | Free |
| 20.8 | Read the suggested charts line | "N charts can be drawn from your tables as they are. Worked out by rule from the columns; no model looks at your results." | Free |
| 20.9 | **Draw the suggested charts** | Toast "N charts drawn." The figures appear, each with In the paper, caption, placement and Remove | Free |
| 20.10 | Draw a chart by hand: pick the table, **Across**, **Bars**, tick two columns, **Draw chart** | A bar chart of those columns. Values match the table | Free |
| 20.11 | Method diagram: type `A -> B -> C` and `B -> B: repeat`, **Draw diagram** | A diagram with three boxes, arrows, and the labelled loop | Free |
| 20.12 | **Suggest from my idea** | The page says "Uses one call to your model provider." The box is filled; **nothing is drawn** until you press Draw diagram | **Paid (1 call)** |
| 20.13 | Step 3: read the outline | The standard outline, nine sections, each with points | Free |
| 20.14 | Edit a title, add a point, move a section up, untick one, **Save outline**; reload | All changes persist | Free |
| 20.15 | **Replace with the standard outline** | Back to the nine sections. Marked Free | Free |
| 20.16 | **Suggest an outline from my idea** | The page says it replaces the outline and uses one call. The outline changes; if the answer cannot be read, an error is shown and the outline is unchanged | **Paid (1 call)** |

---

## 21. Paper writer — find the literature, write, fix

Needs a library with several read papers on the paper's topic. **Run 21.1–21.7 first; they are free or network only.**

| # | Step | Expected | Cost |
|---|---|---|---|
| 21.1 | Step 4, top card | "Write, Write again and Revise each use one call to your model provider. Saving your own edit is free." Beside **Write all unwritten sections**: "N sections to write: N model calls, one per section." | Free |
| 21.2 | **Find the literature**: read the box | Searches are pre-filled, one per line, from the title and outline | Free |
| 21.3 | Clear the box, **Search the catalogues** | "Type at least one search first, a few words on a line." Nothing is sent | Free |
| 21.4 | Type three searches, **Search the catalogues** | "X of 3 searches ran and returned N papers." A failed search is listed as failed with its reason. Papers already in the library are marked **In your library** | Network (only the search words are sent) |
| 21.4a | With two or more library papers that have reference lists, read the tick box under the searches | "Also look up the N papers your library's papers cite most", ticked, with how many library papers were read. **The N titles that would be sent** lists them | Free |
| 21.4b | Leave it ticked, **Search the catalogues** | A second line: "X of the N papers your library cites were found by their title", with those not found and those that could not be looked up said apart. Such papers come first and say "cited by K of your library's papers" | Network (the search words and those titles are sent) |
| 21.4c | Untick it, search again | No titles are sent and no second line is shown | Network (only the search words are sent) |
| 21.5 | Tick **Cite from its abstract** on two results | A warning line: "2 found papers in use. They are cited from the abstract only: the paper itself was not read…" | Free |
| 21.6 | Find a result with no abstract | Its tick box is disabled, with "The catalogue has no abstract for it, so there is nothing to quote." | Free |
| 21.7 | Open **Papers to draw on** under a section; tick two library papers | "(2 chosen)". A details-only paper is disabled with "details only: it has no text to quote". The draft is not listed | Free |
| 21.8 | **Write this section** on Related Work | Status **Written by the model**, a counts line with totals ("a of b citations verified by a quote · …") | **Paid (1 call)** |
| 21.9 | Open **What was checked** | Citations each with a status and the quote. Numbers each with a status and, when found, table/column/row. **Passages the model was given** lists the sources; the two papers ticked in 21.7 are marked "chosen by you"; found papers are marked "abstract only; the paper was not read". A line says how passages were matched | — |
| 21.10 | Take one citation marked **Quote found in the passage**; open that paper and search for the quote | The quoted words are there, word for word | Free |
| 21.11 | Take one number marked **In your results**; look it up at the table, column and row named | It is there | Free |
| 21.12 | Type a number that is in no file into the section text (e.g. `91.37%`), **Save my edit and check it** | Status **Edited by you**. The number is listed **Not found in your results or a cited passage**. It is not called wrong. No model is called | Free |
| 21.13 | **Put the earlier text back** | The earlier text returns | Free |
| 21.14 | Type a request in the Revise box, **Revise** | Status **Revised by the model**; the check runs again | **Paid (1 call)** |
| 21.15 | **Write all unwritten sections** with 2 sections left unwritten | The line said "2 sections to write: 2 model calls, one per section." Progress "Writing … (1 of 2)". Sections already written are not replaced | **Paid (2 calls: 1 per unwritten section)** |
| 21.16 | With at least one flagged section, read the line beside **Fix flagged sections**, then click it | Before: "N sections with a problem: N model calls, one per section. A revision is kept only when the check finds fewer problems in it." After: a toast "k of N revisions were kept…", and each section says whether its last fix was kept, with the counts before and after | **Paid (N calls: 1 per flagged section)** |
| 21.17 | For a fix that was **not** kept | The section text is unchanged from before the fix | Free |
| 21.18 | Write a section in a research with an empty library | The section says no passage matched and it was written without sources | **Paid (1 call)** |

---

## 22. Paper writer — check, counts, reviewer's read

| # | Step | Expected | Cost |
|---|---|---|---|
| 22.1 | Step 5 → **Check the paper** | Marked "Free. Runs on this computer. No model, no network." Rows: Sections, Citations, (Found papers), Numbers, (TODO), Your library, Copied wording, Venue rules. Each states a total | Free |
| 22.2 | With no venue set | The venue row reads **Not checked** with a reason. It must not read as passed | Free |
| 22.3 | With found papers in use | Citations row notes how many citations rest on an abstract only and names the papers | Free |
| 22.4 | **The paper in counts** → **Count** with "No comparison" | Four lines: sections written and words; citations verified with share; papers cited from library / catalogue abstracts; numbers found. A note says these are counts, not a judgement of quality | Free |
| 22.5 | Choose a library paper under **Beside a real paper**, **Count** | "k of the N references in "…" are cited here", how many of its references are in your library, and any reference entries that could not be read. A paper with no readable reference list gives "Not compared:" with the reason, never "0 in common" | Free |
| 22.6 | **Ask for a reviewer's read** | Marked "Uses one call to your model provider." A list of concerns (at most ten), each Major or Minor, each naming a section. Under each quote: **Quoted from your paper**, **These words are not in that section**, or **No quote was given**. The summary says how many concerns quote words that are in the paper | **Paid (1 call)** |
| 22.7 | Take a concern labelled **Quoted from your paper** and search the section for the quote | The words are there | Free |
| 22.8 | Edit that section's text, return to Check | The concern is marked "This section has changed since the review." | Free |
| 22.9 | **Use this in Revise** on a concern | You land on the Write step with the Revise box filled. A toast says choosing Revise there is one model call. Nothing was sent | Free |
| 22.10 | Read the line beside **Answer the reviewer's concerns**, then click | Before: "c concerns in N sections: N model calls, one per section…", with any concerns left out counted and the reason. After: toast "k of N revisions were kept. Read each one: the check cannot tell whether a concern was answered." | **Paid (N calls: 1 per section quoted)** |

---

## 23. Paper writer — the paper, exports, PDF, hand-off, command line

| # | Step | Expected | Cost |
|---|---|---|---|
| 23.1 | Step 6 | A stats line (sections written, citations verified, numbers) and a preview with tables and figures in place and numbered references. A reference cited from an abstract says "Cited from its abstract only; not read." | Free |
| 23.2 | Untick a table in step 2, return to step 6 | The table is gone from the preview | Free |
| 23.3 | **Download to print as PDF (.html)**; open the file; print to PDF | One self-contained page with figures. A line on what could not be verified is at the top of the first page | Free |
| 23.4 | **Download Markdown**, **Download LaTeX**, **Download references (.bib)**, a figure `.svg` | Each downloads. The `.bib` button is disabled when nothing is cited | Free |
| 23.5 | **Download everything (.zip)** and unpack | Holds the LaTeX, the references, the Markdown and the figures | Free |
| 23.6 | Open the `.tex` | Figures are TikZ pictures, not included image files | Free |
| 23.7 | On a machine with **no** LaTeX tool: read **Build the PDF with LaTeX** | Says no LaTeX tool was found and points to the print page. **Build PDF** is disabled | Free |
| 23.8 | On a machine with latexmk, pdflatex or tectonic: **Build PDF** | The card names the tool. A PDF downloads; toast "The PDF was built and downloaded." With tectonic the first build can take several minutes | Free (tectonic downloads LaTeX packages on first run) |
| 23.9 | Set **LaTeX style of the venue** to a style you do not have, build without a style folder | No PDF is built, with a message about the missing style. Not a silent success | Free |
| 23.10 | Give a folder holding that venue's `.sty` (you supply it; none is shipped), build | The PDF builds in the venue style | Free |
| 23.11 | **Make this paper my draft** | "This paper is now your draft (n sections, w words)." If a draft existed: "It replaced "…" as the draft; that paper is still in your library." Unwritten ticked sections are counted as left out. Link to the Agents page | Free |
| 23.12 | Follow the link; run the free agents on it (§18.7) | They run on the handed-over paper | Free |
| 23.13 | Back on the Paper page, open **Papers to draw on** | The handed-over paper is not offered as a paper to cite | Free |
| 23.14 | After 23.11, read the line under the hand-off message | "No model has read this paper yet. …" and a **Read it with a model (1 model call)** button | Free |
| 23.15 | Press **Read it with a model (1 model call)** with no model set up | "No model is set up. …"; the button is still offered and the paper stays not read | Free |
| 23.16 | With a model set up, press it | The line says a model has read the paper and how many main ideas and claims it found; the button is gone | Paid (1 call) |
| 23.17 | Change a section, **Make this paper my draft** again | "The paper changed, so the model's reading of the earlier text was removed." and the button is offered again | Free |
| 23.14 | `research-companion paper list` then `paper show <project-id>` | The same projects and section states as the page | Free |
| 23.15 | `research-companion paper write <project-id>` (no `--yes`) | Prints the sections and the number of model calls, then "Nothing was written and no model was called." | Free |
| 23.16 | `research-companion paper check <project-id>` and `paper score <project-id>` | The same counts as the page | Free |
| 23.17 | `research-companion paper find <project-id> --query "a few words"`, then `paper found`, then `paper use <project-id> KEY` | Searches listed with how many each found; the chosen paper is reported in use, cited from its abstract only | Network |
| 23.18 | `research-companion paper export <project-id> --out ~/paper-out` | Writes `paper.html`, `paper.tex`, `paper.md`, `refs.bib` and `figures/`. Running it again without `--force` says the folder already holds them and "Nothing was written." | Free |
| 23.19 | Add `--pdf` (and `--style-dir` if a style is set) | Builds `paper.pdf`, or says no LaTeX tool was found | Free |

---

## 24. Paper writer — benchmark

Needs a research with published papers that cite each other, each with an abstract.

| # | Step | Expected | Cost |
|---|---|---|---|
| 24.1 | Paper page → **Benchmark** | The panel replaces the project. Its first paragraph says listing is free and a run costs one model call for each paper and section | Free |
| 24.2 | Read **Papers to write again** | Each paper says "a of b of its references are in your library", or "Cannot be used." with a reason. The draft and papers handed over from the writer are not listed | Free |
| 24.3 | With nothing ticked | "Tick the papers to write again." The button is disabled | Free |
| 24.4 | Tick 2 usable papers; leave Introduction and Related work ticked | "2 papers × 2 sections = 4 model calls on your provider." The button reads **Run the benchmark (4 model calls)** | Free |
| 24.5 | Untick both sections | "Tick at least one section to write." Button disabled | Free |
| 24.6 | Set **Papers to find in the public catalogues first** to 5 | The plan line adds that the catalogues are searched by each paper's title first: free, and only the words of the title are sent. The call count does not change | Free |
| 24.7 | `research-companion paper bench` (no ids) | Lists the same usable and unusable papers. Calls nothing | Free |
| 24.8 | `research-companion paper bench <id> <id>` (no `--yes`) | Prints the plan with the number of model calls and "Nothing was written and no model was called." Then try `paper bench --yes` with no ids: refused, because it would spend on the whole library | Free |
| 24.9 | Run with **1 paper × 1 section** | While running: "Writing: 0 of 1 paper done. Now: <title>." and that the run goes on if you leave the page. Leave the page and come back: the line is still there | **Paid (1 call: papers × sections)** |
| 24.10 | Read **Last run** | Lines with totals: papers written and model calls; sections written; citations whose quote was found; references of the real paper also cited, of all and of those the writer could cite. The warning "With 1 paper this is an indication, not a result." | — |
| 24.11 | Check there is **no** warning that passages of a paper's own text reached the writer | That count must be 0. If the warning appears, report it as a bug | — |
| 24.12 | **Read the draft** | Opens the project the benchmark wrote; it is marked "(written by the benchmark)" in the project menu | Free |
| 24.13 | Reload the page, open Benchmark | The last run is still shown | Free |
| 24.14 | Tick 11 papers (if you have them) | "At most 10 papers in one run; 11 are ticked." Button disabled | Free |

> ⚠️ **This is the least-tested area.** The benchmark has been run once, on two papers. No run was made from the browser before release, so the result table was not seen with real numbers, and a long run is a single request whose behaviour on a browser timeout is untested. Record: the number of papers and sections, the time taken, the numbers in **Last run**, and whether the page stayed usable. Do not report the numbers as a measure of the writer's quality: with fewer than ten papers the panel itself calls them an indication.

---

## 25. Open-model providers

Run whichever of these you have access to. Each needs its own key or local server.

| # | Step | Expected | Cost |
|---|---|---|---|
| 25.1 | Settings → Model Provider → open the **Provider** menu | Anthropic, OpenAI, Local model (Ollama), Other OpenAI-compatible server | Free |
| 25.2 | Choose **Other OpenAI-compatible server** | Fields: Server URL with five buttons (Google Gemini, Groq, OpenRouter, Together AI, LM Studio (this computer)), API key (optional). The model label reads **Model name (required)** | Free |
| 25.3 | Click each button | The Server URL is filled with that service's address and a hint says what key it needs. **Nothing is saved** until Save: reload without saving and the old value is back | Free |
| 25.4 | Leave the model name empty, Save, then try Ask | Either the save is refused or the question fails with a message naming the missing model. No model name is guessed, and no answer is produced by some other model | Free |
| 25.5 | Choose **Local model (Ollama)** | Fields: Ollama URL and Context length (tokens), default 16384. No key field | Free |
| 25.6 | With Ollama running and a model pulled: set the model name, Save, ask one question in **Ask** | A cited answer | Paid (1 call; no charge with a local model) |
| 25.7 | Set Context length to 2048 (the smallest the field allows), add a paper | The extraction request is refused with a message saying it does not fit. It is not silently cut | Free |
| 25.8 | With one hosted OpenAI-style service (Gemini, Groq, OpenRouter or Together): fill the address with its button, type the model name and key, Save, ask one question | A cited answer | **Paid (1 call)** |
| 25.9 | With that provider active, run `research-companion cost-estimate` | The estimate reads "price not known", not a dollar figure | Free |
| 25.10 | With that provider active and the paid MCP tools on, call `ask_library` from an MCP client | Refused: the price is not known, so the cost cannot be checked against the cap | Free |

---

## 26. Known limitations (do not file these)

- **Rate limiting** — see §1.4. Expected under bursty use; the settings in §1.2 reduce but cannot eliminate it, and never lift a limit already hit.
- **Venue recognition is best-effort.** The venue knowledge base holds short names (NeurIPS, ACL…). A source reporting only a long form with no acronym will not be badged. Still worth reporting *how often* badges appear (§4.6).
- **AI output can be wrong.** Directions, briefs, novelty verdicts, alignments and reports are model-generated. Content being imperfect is not a bug; content presented as *verified fact*, or a citation pointing at a paper you do not have, **is**.
- **Coverage percentages** in the Report are a keyword-search heuristic, labelled as such — not ground truth.
- **The reader in `0.9.0` does not keep Tab inside it.** It embeds a PDF frame, so keyboard focus can leave the reader. The source after `0.9.0` brings focus back when it lands on the page behind; that was checked in Chrome on a paper with no PDF, not with a PDF frame open. Every other dialog keeps focus (§13.9).
- **No venue style files are shipped.** The paper writer loads a style you name; the `.sty` file comes from the venue and you supply the folder (§23.9–§23.10).
- **Some reference lists are still read badly.** A list with the year straight after the authors still glues some entries together. Entries that could not be read are counted and said, which is correct; a wrong count that is *not* said is a bug.
- **The benchmark is an indication, not a result.** It has been run once on two papers. The panel says so itself for any run under ten papers. Do not file the size of its numbers; do file a count shown without its total, or a paid run that was not announced.
- **Matching by meaning was tested with a stand-in model only.** How well it ranks is unmeasured; record what you see (§17, §18.16) rather than filing ranking quality as a bug.
- **Paper-writer text can be wrong.** It is a model's draft. A sentence being weak is not a bug. A citation shown as verified whose quote is not in the passage, a number shown as found that is not in your files, or a paid call made without its cost stated first **is**.
- **Only the first 50 Timeline rows are drawn**, so a folded row (§13.11) may be off screen in a large library.

---

## 27. Summary sheet

| Section | Area | Result | Notes |
|---|---|---|---|
| 2 | Smoke test | | |
| 3 | Per-page help + AI disclaimer | | |
| 4 | Search, count, ranking, venue badge | | **record badge count (§4.6)** |
| 5 | Adding papers | | |
| 6 | Research Directions | | |
| 7 | Brief | | |
| 8 | Session persistence | | |
| 9 | Research identity | | |
| 10 | Draft tab | | |
| 11 | Timeline | | |
| 12 | Regression sweep | | |
| 13 | Navigation, notices, failed loads | | |
| 14 | `.bib` import, details only, export | | |
| 15 | Check LaTeX citations | | |
| 16 | Settings | | |
| 17 | Matching by meaning | | **record model, papers, time (§17.5)** |
| 18 | Agents: basics, colours, Results checker, scout | | |
| 19 | Agents: Rebuttal drafter | | paid cases run? y/n |
| 20 | Paper: idea, tables and figures, outline | | paid cases run? y/n |
| 21 | Paper: find, write, fix | | paid cases run? y/n |
| 22 | Paper: check, counts, reviewer | | paid cases run? y/n |
| 23 | Paper: exports, PDF, hand-off, CLI | | LaTeX tool used: |
| 24 | Paper: benchmark | | **record papers, sections, time, Last run numbers** |
| 25 | Open-model providers | | provider(s) tried: |

# Release notes — 0.9

Research Companion 0.9 is about **writing with the checks switched on**. 0.8
made sure a check that did not run is never shown as a check that passed. 0.9
applies the same rule to text the tool writes for you: a draft paper in which
every citation needs a quote that is looked up, every number is looked up in
your own result files, and what could not be verified is shown as that.

These notes describe release `0.9.0`, tagged `v0.9.0`. The last version on
PyPI before it was `0.5.14`; `0.8.0` was tagged but its upload failed.

Cost is stated the way the product states it: **free** (runs on this machine),
**network** (titles, identifiers or search words sent to public catalogues),
**model** (paid calls to your model provider).

---

## 0.9.1 — Finding the prior work, and a benchmark that runs in the background

Released 2027-01-01. Everything in 0.9.0, plus:

- **Look up what your library cites.** Find the literature can also look up,
  by title, the papers that two or more of your library's papers cite and your
  library does not hold. They are read from the reference lists on your
  machine; only the titles are sent. `paper find` does the same
  (`--no-cited` skips it), and so does the benchmark's search.
- **Four more paper commands:** `paper fix`, `paper review`, `paper answer`
  and `paper make-draft`. The paid ones print their plan and spend nothing
  without `--yes`.
- **The benchmark runs in the Lab, not in the page.** It shows how many papers
  are done, survives a closed tab, and saves after every paper.
- **Fixes:** a reference list with one stray number is no longer read as a
  numbered list; the reader view keeps keyboard focus; one dark-theme chip now
  meets 4.5:1 contrast; a paper whose PDF is on disk but not yet read is read
  before it is called a paper with no text.

### Measured for this release

Ten library papers were written again from their abstracts (introduction and
related work, 20 model calls, their own text withheld), once with the title
search only and once with the lookup above. The run with the lookup was cut
short by the public catalogues: they refused most lookups for seven of the ten
papers.

| | Title search only | With the lookup |
|---|---|---|
| Sections written | 20 of 20 | 20 of 20 |
| Citations verified by a quote | 36 of 59 | 41 of 65 |
| The real papers' references the writer could cite | 38 of 698 | 61 of 698 |
| Of those, cited | 6 | 13 |

These count what was cited and verified, not how good the writing is. One
model, one field, one library.

### Not verified in 0.9.1

- **The quicker lookup path was not timed against live catalogues.** Both
  were refusing requests by then.
- **The four new commands were run with a stand-in model only.**
- **Most of a real paper's references are still out of reach.** The writer
  cites only what is in the library or was found and put in use.

## 0.9.0 — Paper writer, more agents in the Lab, matching by meaning on this machine

### What is new

#### A paper writer

The Lab has a **Paper** page, and the command line has `research-companion
paper`. Both work on the same projects. A paper is built in six steps: idea,
tables and figures, outline, write, check, paper.

- **Tables and figures come from your files, not from a model.** Tables are
  read from the `.csv`, `.tsv`, `.json`, `.jsonl` and `.md` files of a results
  folder with every cell kept as written. Charts and method diagrams are drawn
  by code. The page suggests the charts your tables can make, by rule from
  their columns. Free.
- **A model writes one section per call** from your idea, your tables and
  passages of your library. The page states the number of calls before a
  click, and `paper write` prints its plan and calls nothing without `--yes`.
- **Every citation needs a quote, and the quote is checked.** A citation counts
  as verified only when its quote is found, word for word, in the passage the
  model was shown. A citation to a source the model was not given is removed
  and counted.
- **Every number is looked up** in your tables and results folder, then in the
  cited passages. A number that is found shows the table, column and row. One
  that is not found is reported as not found, never as wrong: the run may not
  be in the folder.
- **Find the literature** runs several searches of the public catalogues and
  merges them (network; only the search words are sent). A search that failed
  is listed as failed. A found paper you tick is cited from its abstract only,
  and the reference list and the check both say the paper was not read.
- **Papers to draw on**: tick up to 8 library papers per section to make sure
  the writer is shown a passage from each.
- **Fix flagged sections** revises each section the check flagged, one model
  call each, and keeps a revision only when the check finds fewer problems in
  it. Code decides, not the model.
- **A reviewer's read** is one model call. Each concern must quote your paper;
  the quote is looked up, and a concern whose quote is not there is kept and
  marked. **Answer the reviewer's concerns** revises the quoted sections, one
  call each, and keeps a revision only when the check finds no more problems
  in it. The check cannot tell whether a concern was answered, and the page
  says so.
- **Exports**: Markdown; one HTML page that prints to a PDF from any browser;
  LaTeX with the figures written as TikZ, so it compiles as it is; BibTeX; a
  zip of all of them. **Build PDF** uses a LaTeX tool already on the computer
  (latexmk, pdflatex or tectonic). If none is found, nothing is built and the
  page says why.
- **Make this paper my draft** hands the paper to the Agents page so the
  existing checks can run on it. Free.
- **Read it with a model (1 model call)**, offered after the hand-off, gives
  the handed-over paper the same reading every library paper gets, so the
  checks that search by its ideas have more than its title. Only on a click.
  Handing over a changed paper removes the reading of the earlier text.
- **The paper in counts** (`paper score`): how much is written, how many
  citations were verified, how many numbers were found, and, beside a library
  paper, how many of that paper's references the draft also cites. Counts with
  totals. Not a quality score.
- **A benchmark** (`paper bench`, and a **Benchmark** panel on the Paper
  page): writes a library paper again from its title and abstract with its own
  text withheld, then counts what was cited and verified. Listing which papers
  can be used is free. A run is one model call per paper per section, stated
  before the click. See "What is not verified".

Fixing flagged sections, the reviewer's read, answering the reviewer and the
hand-off are on the Paper page only; they have no command yet.

#### Matching passages by meaning, on this machine

Ask, the chat assistant and the paper writer could rank passages by meaning
only with a Hugging Face token, which sends the passages to a remote service.
A new setting, `local_embeddings` (off by default), does it with an embedding
model installed on this machine (the optional `semantic` extra). No passage
text leaves the machine and no model provider is called. Free.

- **Settings → Semantic Search → Match passages by meaning on this machine**
  shows how many papers are ready for the model named there and has a
  **Prepare** button for the rest.
- `research-companion embed [--status] [--enable] [--json]`.
- Vectors made by another model count as not ready. A paper with details only
  is counted apart, not as a failure.
- When nothing can be prepared, the answer says why, with the loader's own
  reason. A run that did nothing is not reported as a run.

#### More of the review in the Lab

- **Results checker** (free): the check of a paper's reported numbers against
  a folder of your logs is an agent on the Agents page. A number that is not
  in the folder is listed as not found, in a neutral colour. When nothing
  could be checked, the result says so and is neither a pass nor a failure.
  Also `run-agents <paper-id> results --results-folder FOLDER`.
- **Rebuttal drafter** (model): runs from the Agents page. The page states two
  model calls per concern and what is sent. **Check the split first** (free)
  shows how the comments were split into concerns; each can be edited, joined
  to the one above, or removed before anything is paid for. Replies are
  grouped by what the quote check found, and a reply that quotes nothing is
  shown as not checked, never as verified. Also `run-agents --reviews FILE`.
- **Check LaTeX citations** (free): a button on the Draft page, with and
  without a draft set. It says which `\cite` keys have no entry in a `.bib`,
  which entries are never cited, and which keys appear twice. Keys that were
  not looked up are listed and never shown as a pass.

#### Library

- **Import a `.bib` file** from **Add papers**, with a preview that adds
  nothing. Entries are added as **details only**: title, authors and year, no
  paper text. Free.
- **Details-only papers** are shown as that, not as "queued", and have an
  **Add PDF** button.
- **Export…** saves the library as BibTeX or RIS from the Library page. The
  draft is left out, and the toast says so. Free.

#### Settings

- An **NCBI (PubMed) API key**, the **Embedding model**, the **Overlap Check**
  card (look for reworded passages, allow a remote model, similarity
  threshold), the command-line reviewer's summary, and the **MCP** cost
  options now have controls.
- **Open-model providers.** Besides Anthropic and OpenAI, the provider can be
  a local model through Ollama or any server that speaks the OpenAI chat API.
  The Server URL has one-click addresses for Google Gemini, Groq, OpenRouter,
  Together AI and LM Studio. A button fills the address only; nothing is saved
  until Save. A local or self-hosted provider has no default model: a guessed
  name would only move the failure. A provider whose price is not known gets
  "price not known" in cost estimates, never a dollar figure, and the paid MCP
  tools refuse to run on it.

### What changed

- **A finished check is no longer green for having finished.** On the Agents
  page the "Last run" line is coloured by what was found: green only when
  something was examined and every group passed; neutral when nothing was
  examined or something could not be checked.
- **A free agent that needs a paid one says so.** Triage and the Confidence
  scorer run after the Novelty assessor and are badged "Needs a paid check"
  instead of "Free".
- **The fields an agent needs are next to the Run button**, and typing in one
  takes effect at once.
- **Literature scout.** It runs several searches instead of one, asks only for
  work up to the paper's year, and says how many searches ran and how the list
  was ordered. Each result says what it shares with the paper. When matching
  by meaning is on and the model loads, results are ranked by meaning; if that
  fails, the result says so and gives the reason. The card stays `network`.
- **Reference checker** reads the paper's own reference list, not the
  extraction's summary of related work, and says which list was checked and
  how many lines could not be read.
- **Statistics checker.** When it finds no test statistics it also counts the
  result numbers in the text and the signs of spread beside them. A count, not
  a finding.
- **Overlap check.** A reworded-passage pass that was asked for and did not
  run is said to have not run, in the summary line as well. The result states
  how many passages were compared.
- **Knowledge graph.** Papers are linked to each other: by citation, by shared
  entities, and by a "similar name" link that keeps the two as separate nodes.
  A short form in brackets or a plain plural no longer makes a second node.
- **Compare** uses the graph's naming rule, lists nearly-same names apart from
  what is shared, and says a paper was not read instead of showing that it
  shares nothing.
- **Timeline.** An idea that papers gave two kinds is one row, not two.
- **Chat assistant.** It is shown the draft it is asked about, and each check
  is listed with what it found or as not run.
- **Navigation** is grouped by research stage: Collect, Understand, Write,
  Check.
- **Notices** share one row, with a count of the others waiting.
- **Paid buttons state their cost before the click**, in model calls.

### Fixes

- **Matching by meaning was reported as in use when the model could not
  load.** Ticking the box said the papers were ready although nothing had
  loaded the model. The status now says whether the model was loaded, failed
  (with the loader's reason) or has not been tried.
- **Three labels were hard to read** with the teal accent in the light theme
  and on Home in the dark theme, and the LaTeX citation dialog stayed open
  after going to another page.
- **A failed load was shown as an empty page.** Gaps, Timeline, Report and
  Graph caught their fetch error and drew the empty state, so a server fault
  read as a fact about the library. Each now says the request failed, gives
  the reason, and has a **Try again** button. Data from an earlier load stays
  on screen with a notice that it may be out of date.
- **Light theme.** Links, badges, warnings and labels kept the dark theme's
  bright colours and were hard to read on white. The light theme now sets its
  own.
- **Narrow windows.** The page kept its width and was cut off at the edge,
  where nothing scrolls. It now gives way.
- **Dialogs** keep keyboard focus inside them while open, and closed dialogs
  are out of the Tab order.
- **Reference lists.** An author list ending in an initial is no longer taken
  for the title; a link or preprint line is never the title; margin line
  numbers of a review copy are no longer counted as unread references; a word
  broken across a line loses its invisible mark; a list whose authors are
  written in full is split at the right places.
- **Gaps and Home.** A gap that a saved result says was addressed is counted
  as compared; a count not made yet is shown as "not read yet", never as 0.
- **Venue rules and declarations.** A paragraph that opens with a section's
  name satisfies the rule for that section, and the result says it is a
  paragraph. On an anonymised submission, statements that would name the
  authors are listed as left out for review, not as missing.
- **Paper PDF build.** Tectonic is given time for its first run, when it
  downloads the packages it needs.

### What is not verified

Each of these shipped. None of them has the evidence that would let these
notes say it works well.

- **The benchmark has not been run at a size that can be trusted.** Two papers
  were run once each (introduction and related work). That is an indication
  only. Nothing here says how well the paper writer does, and nothing here
  compares it with any other tool. The Benchmark panel was not run from a
  browser before release, so its result table has not been seen with real
  numbers, and a long run is a single request whose behaviour on a browser
  timeout is untested.
- **Matching by meaning was tested with a stand-in model only.** No real
  embedding model was loaded in testing, and no model read a handed-over
  paper. Whether it finds better passages,
  whether the scout's ranking by meaning puts the closest work first, and how
  long **Prepare** takes on a real library are not measured.
- **No venue style files are shipped.** The paper writer loads a style you
  name and copies style files from a folder you give. The files themselves
  come from the venue.
- **The reader does not keep Tab inside it.** It embeds a PDF frame. Every
  other dialog does.
- **A reference list with the year straight after the authors still glues some
  entries together.** Entries that cannot be read are counted and reported as
  not read.
- **The paper writer was not checked against a labelled set.** Its checks are
  computed (a quote is in the passage or it is not; a number is in the files
  or it is not). Whether a sentence follows from the passage it cites is for
  the author to read, and the page says so. The pull request that added the
  writer reports one end-to-end run with a real model, on one provider and one
  sample paper; how often quotes verify on other models or in other fields is
  not measured. The check that asks you to read a sentence again because of
  its wording is tested on crafted sentences.
- **Several paid paths were exercised with a stand-in model only**, as their
  pull requests say: the Rebuttal drafter's run from the Lab, writing a
  section from a found abstract, and answering the reviewer's concerns. Run
  the paid cases of `docs/MANUAL_TEST_PLAN.md` (sections 19 to 24) before
  relying on them.
- **No call was made to the services behind the one-click addresses** (Gemini,
  Groq, OpenRouter, Together, LM Studio). The addresses are the ones each
  service documents; see section 25 of the test plan.
- **The PDF build was run with tectonic only**, on one small paper and with no
  venue style file. latexmk and pdflatex are supported by the code and were
  not run.
- **The manual test cases for this release were written from the source.**
  They have not been run in a browser.

### Where to read more

- [User Manual](USER_MANUAL.md), sections 33 to 39.
- [Manual Test Plan](MANUAL_TEST_PLAN.md), sections 13 to 25.
- [Roadmap](ROADMAP.md), "Shipped since 0.8" and "What's genuinely open".

# Evaluation Harnesses

This directory contains offline and live evaluation harnesses for research-companion.

---

## 1. Citation P/R Corruption Benchmark (`citation_pr`)

A **controlled synthetic corruption** benchmark that measures how accurately
the reference-checking pipeline detects corrupted bibliography entries.

### How it works

- 40 "gold" reference records are defined inline (deterministic; no network).
- `corrupt()` produces a labeled set of clean and corrupted entries (fabricated
  titles, wrong DOIs, swapped authors) using a seeded RNG.
- The pipeline is evaluated on precision, recall, and F1 of flagging corrupted
  references.

### Running it

```bash
python -m research_companion.eval.citation_pr
```

No API key or network access required.  The run is deterministic (seed=42) and
should reproduce the committed artifacts exactly.

### Committed results

Results are stored in `eval/results/`:

- `eval/results/citation_pr.json` — full metrics dict (precision, recall, F1,
  per-corruption-type breakdown).
- `eval/results/citation_pr.md` — human-readable summary table.

**Note:** Because this is a controlled synthetic corruption benchmark, ceiling
scores are expected and intended — the benchmark is designed as a sanity check,
not a hard generalization test.  Precision is 1.0 by construction under the oracle lookup (clean refs self-match the same GOLD list); only recall is diagnostic.

---

## 2. Novelty-vs-OpenReview Harness (`novelty_openreview`)

Compares research-companion's NoveltyAgent verdicts against human reviewer scores from
OpenReview, reporting Spearman rank correlation with a permutation p-value.

### Important: this eval requires network access and a model

Running it live requires:

1. A configured model provider (by default a valid `ANTHROPIC_API_KEY`, or
   `OPENAI_API_KEY`).
2. Network access to Semantic Scholar (prior-art search).
3. The ICLR papers already in the store, with their text (see below).

It makes one model call per paper plus one per claimed contribution.

### How to assemble ICLR cases

1. Go to [OpenReview](https://openreview.net) and find ICLR papers with
   published reviews that include a **Novelty** or **Contribution** rating.
2. For each paper:
   a. Download the PDF.
   b. Add it to the store: `research-companion add path/to/paper.pdf --title "..." --authors "..."`.
   c. Build the graph: `research-companion build`.
3. Compute `human_novelty` for each paper as the **average** of the reviewer
   novelty/contribution scores, on a 1-5 scale (e.g. if three reviewers rate
   3, 4, 3 the average is 3.33).
4. Create a `cases.jsonl` file, one JSON object per line:

   ```jsonl
   {"paper_id": "local:abc123", "human_novelty": 3.33}
   {"paper_id": "local:def456", "human_novelty": 4.5}
   ```

A row that is not valid JSON, lacks either field, has a `human_novelty` that
is not a number from 1 to 5, or repeats a `paper_id` is skipped. Skipped rows
are listed in the result with their line numbers; they never stop the run and
are never dropped silently.

### Running it

```bash
python -m research_companion.eval.novelty_openreview cases.jsonl \
    --limit 5 --checkpoint novelty_run/checkpoint.jsonl --out novelty_run/
```

Write to a directory of your own, as above. `--out eval/results/` would
replace the committed pilot files described below.

- `--limit N` runs only the first N usable cases (N at least 1). Start with a few.
- `--checkpoint FILE` appends each finished paper to FILE as one JSONL line.
  Re-running with the same file reuses those papers without calling the model
  again, so an interrupted run resumes.
  - A paper whose run **failed** (a model error, an unreachable search) is not
    recorded, so the next run tries it again. A paper with no text in the
    store is not recorded either. A run that completed and found nothing to
    assess is recorded: that is a result, not an outage.
  - A checkpoint written with a different prompt, provider or model is
    refused before any model call. Use one checkpoint file per run
    configuration.
  - A reused paper takes its `human_novelty` from the current cases file, so
    correcting a label does not need a paid re-run. Its score is computed
    again from the claim verdicts and confidences kept in the checkpoint, so
    reused and new papers are always scored by the same rules.
  - A last line cut off by a crash is ignored.
- `--provider P --model M` choose the model; otherwise the configured default.
- `--out DIR` writes `novelty_openreview.json` and a `novelty_openreview.md`
  generated from it. The directory and the checkpoint file are checked before
  the run starts. If the result still cannot be saved at the end, it is
  printed anyway and the exit code is 2.
- `--json` prints the full result on stdout and nothing else; progress
  notices from the agents go to stderr.

### What counts as assessed

- A **claim** is assessed when the agent gave it one of the four verdicts:
  `novel` (5.0), `incremental` (3.5), `overlaps` (2.0), `anticipated` (1.0).
  Any other verdict is recorded as `unassessed` and gets no score.
- A **paper** is assessed when its agent run succeeded and at least one claim
  is assessed. Its score is the confidence-weighted mean over its assessed
  claims only.
- A paper is **not assessed** when it has no text in the store, its run
  failed, no claims were extracted, or no claim received a verdict. It has no
  score and a stated reason.

There is no neutral score. Not-assessed papers are counted beside the result
and take no part in the correlation or the p-value.

### What it reports

```
papers: 91 assessed of 100 (9 not assessed)
claims: 512 assessed of 540
rank agreement (Spearman): 0.310   permutation p = 0.003 (10,000 permutations, seed 42)
```

(The numbers above only show the format.)

- With fewer than three assessed papers, or when the system's scores or the
  reviewers' scores do not vary at all, the agreement cannot be computed. It
  is reported as `n/a` with the reason, never as 0.
- The result records the run: date, provider, model, a hash of the two novelty
  prompts, the cases file and the limit.
- It also records that the agent reads only the first 20,000 characters of a
  paper and the first 300 of each prior-art abstract. These are limits of the
  run as a whole; the result does not yet say which individual papers were
  actually cut.
- Each paper's row has its score or its reason, its claims by verdict, and how
  many prior-art papers the search returned for it.

### Committed result: a small pilot, not significant

`eval/results/novelty_openreview.md` and `.json` come from the one live run so
far (2026-07-03, 10 ICLR 2025 papers, all agent runs succeeded). They were
produced by the earlier version of this harness, which gave a neutral 3.0 to
anything it could not assess and did not write the p-value itself (it was
added by hand afterwards). No run failed in the pilot, but the files do not
have the fields described above and do not record how many claims went
without a verdict.

Spearman rank agreement with the averaged reviewer scores was rho = 0.283,
with a seeded two-sided permutation p = 0.416 (10,000 permutations) -- **not
significant**. System scores compress toward "novel" (4.4-5.0) while reviewer
scores spread from 2.3 to 5.0. Ten papers cannot support a claim either way;
read it as a pilot null, not as evidence the screen works or fails.

---

## 3. Reference-checker benchmark (`refcheck_bench`)

Measures how often `refcheck` catches a fabricated reference and how often it
accuses a real one, on any labelled file. Every entry goes through the real
validation path -- parse, catalogue lookup, validate -- exactly as a
bibliography line does in `research-companion refcheck`. Only the catalogue
behind the lookup is swappable.

It is a module entry point, like the other harnesses here, rather than a
product command: it is a measurement tool for people working on the checker.

### File formats

**Native JSONL**, one object per line:

```jsonl
{"entry": "Kaiming He, Xiangyu Zhang, Shaoqing Ren, and Jian Sun. Deep residual learning for image recognition. In CVPR, 2016.", "label": "real"}
{"entry": "@article{k, title={Some Invented Title}, author={Doe, Jane}, year={2020}}", "label": "fabricated", "type": "invented_title"}
```

- `entry` -- a bibliography line (parsed by `parse_reference_string`, as the
  checker parses a paper's bibliography) or a BibTeX entry (its authors are
  kept structured, as the MCP tool passes them, so the author-overlap check
  runs).
- `label` -- `real` or `fabricated`.
- `type` -- optional category for the per-type breakdown.

**HALLMARK** ([rpatrik96/hallmark](https://github.com/rpatrik96/hallmark),
MIT licence, v1.2.5), via `--format hallmark` or auto-detection. The dataset
is pinned to commit `848b453eb37c5cabeaa5ed73c2865e0f95af52c6`; its
`dev_public` split has 1,119 entries (501 valid, 618 hallucinated across 14
types). The dataset is not copied into this repository. Fifteen of its rows
(the first of each hallucination type and the first valid one) are kept
unchanged in `tests/fixtures/hallmark_dev_sample.jsonl` under that licence, and
the adapter is tested against them; it also loads all 1,119 dev rows with none
skipped. `test_public` has not been downloaded or run, so it stays a fair
final check.

The adapter accepts the entry as `bibtex` / `bibtex_entry` / `raw_bibtex` /
`entry` (a BibTeX string) or `fields` (a dict of BibTeX fields, which is what
the real file carries); the label as `label` (`VALID` / `HALLUCINATED`,
case-insensitive) or a boolean `is_hallucinated`; the type as
`hallucination_type` / `type` / `category`. A file that matches neither format
fails with a message naming these fields.

Rows that cannot be read are reported with their line numbers and excluded;
they are never silently dropped.

### Running it

Offline, against the shipped smoke set and its catalogue fixture:

```bash
python -m research_companion.eval.refcheck_bench eval/cases/refcheck_smoke.jsonl \
    --catalogue eval/cases/refcheck_smoke_catalogue.json
```

Live, against arXiv -> CrossRef -> OpenAlex (network, no model). OpenAlex
answers only about 100 title searches a day without an API key, so a keyless
run of any size will be partial: see the HALLMARK result below. Set a free key
in the Lab's Settings, or as `OPENALEX_API_KEY`, to raise that to about 1,000 a
day. The result records whether a key was sent, never the key.

```bash
python -m research_companion.eval.hallmark_fetch --split dev_public
python -m research_companion.eval.refcheck_bench eval/cases/hallmark/dev_public.jsonl \
    --format hallmark --cache hallmark_cache.jsonl --out eval/results/hallmark_dev
```

- The first command downloads the split from the pinned commit into
  `eval/cases/hallmark/` (git-ignored), checks its sha256 before writing it,
  and records where it came from beside it. The benchmark refuses to run on a
  file that no longer matches that record.
- Requests are sequential, with `--delay` seconds (default 1.0) between
  network calls. The 1,119-entry dev split took about an hour with most
  OpenAlex calls refused; a complete run will take longer. Start with
  `--limit`.
- `--out DIR` saves the result as `refcheck_bench.json` and a generated
  `refcheck_bench.md`. Every result records the run that produced it: date,
  file and checksum, dataset commit, catalogues, delay and thresholds.
- `--cache FILE` records every catalogue **response** (not verdicts) as one
  JSONL line. Re-running with the same file replays what was recorded and asks
  only for the rest, so an interrupted run resumes; a truncated last line is
  ignored. Because verdicts are always recomputed, the same cache re-measures
  the matcher after a change. An outage is never recorded. Use one cache file
  per catalogue source -- do not mix a fixture run's cache with a live one.
- `--json` prints the full result, including every row's verdict and reasons.

### What it reports

- **Confusion matrix**: label (real / fabricated) against verdict (verified /
  suspect / unverified / not checked).
- **Detection rate**: fabricated entries judged `suspect` or `unverified`,
  over fabricated entries a catalogue answered for.
- **False-accusation rate**: real entries judged `suspect` or `unverified`,
  over real entries a catalogue answered for. This is the number that matters
  most: at a low base rate of fabrication, a checker that cries wolf gets
  ignored.
- **Not checked**: entries for which no catalogue could be reached. Counted
  separately and excluded from both rates.
- **Per type**: the same rates for each `type`, each with its denominator.
  For HALLMARK, two types are marked "not compared": an invented venue name
  and a wrong arXiv version. The checker compares title, authors and
  identifiers, flags a year that has not happened yet, and compares the
  venue only between conferences it knows, in the same year. Both types stay
  in the detection rate; a second line gives the rate over the twelve types
  it does compare.

### HALLMARK dev result (2026-12-03)

The current result, in `eval/results/hallmark_dev/` with every row's verdict
and reasons. All 1,119 entries of `dev_public`, four catalogues (arXiv,
CrossRef, OpenAlex, Semantic Scholar) and doi.org, no API key for any of them.
The catalogue answers are those of 2026-12-03, replayed with the checks added
since (venue, one-word title, short author list); no catalogue was asked
again.

| | |
|---|---|
| False-accusation rate | 1.0% (5 of 501 valid entries checked; none unchecked) |
| Detection rate | 76.4% (446 of 584 hallucinated entries checked; 34 not checked) |
| Detection among the twelve types the checker compares | 89.5% (444 of 496 checked) |

| type | checked | flagged | not checked | compared |
|---|---|---|---|---|
| chimeric_title | 44 | 44 | 3 | yes |
| future_date | 30 | 30 | 0 | yes |
| hybrid_fabrication | 27 | 27 | 4 | yes |
| merged_citation | 30 | 30 | 0 | yes |
| placeholder_authors | 41 | 41 | 0 | yes |
| plausible_fabrication | 62 | 61 | 16 | yes |
| fabricated_doi | 37 | 37 | 1 | yes |
| partial_author_list | 32 | 31 | 0 | yes |
| swapped_authors | 70 | 56 | 1 | yes |
| near_miss_title | 43 | 34 | 9 | yes |
| preprint_as_published | 31 | 27 | 0 | yes |
| wrong_venue | 49 | 26 | 0 | yes |
| nonexistent_venue | 39 | 1 | 0 | no: a venue name the checker does not know is not judged |
| arxiv_version_mismatch | 49 | 1 | 0 | no: the year is not compared, and the venue only when the years agree |
| valid | 501 | 5 | 0 | yes |

How to read it:

- **A reference that is invented is caught.** Invented titles, merged
  citations, placeholder authors, future years and near-total fabrications
  are flagged at or near 100% of those checked.
- **A real paper cited at the wrong conference is caught about two times in
  three** (53 of 80 across `wrong_venue` and `preprint_as_published`). The
  venue is compared only between the 17 conferences the checker knows, and
  only when the cited year is the record's year. Of the 27 missed, 16 have a
  record that names no venue (most are found on arXiv by identifier), 5 a
  preprint record, 2 a journal record, 1 a record from another year, and for
  3 the record is at the conference the citation names.
- **Other wrong details mostly are not caught.** An invented venue name
  (1 of 39) is not judged, because an unfamiliar name is as likely to be a
  real venue the checker has not heard of. A wrong arXiv version (1 of 49)
  changes the year as well, and a venue is not compared across years.
- **A title with one word replaced is caught** (34 of 43), and so is **an
  author list with names dropped** (31 of 32). The nine titles still missed
  differ by a plural, by an added or dropped word, or by two words, none of
  which the one-word check judges. The one author list still missed leaves
  out one author of six.
- **A cited DOI that does not exist is caught** (37 of 37). When the matched
  record carries no DOI to compare with, doi.org is asked whether the cited
  one is registered. Before that check, six of these were accepted.
- **The five false accusations**: two matched a different record; one
  matched a record with the cited title but other authors and another DOI,
  which is unresolved; one cites a DOI that differs from the record's; and
  one has a title the record words differently.

What this does not show:

- **It is not one clean run.** The catalogue answers were gathered over three
  days (2026-12-01 to 2026-12-03) and replayed from a cache; only what was
  missing was asked afresh. Semantic Scholar refuses many requests that carry
  no key, so the final pass was run three times, each time asking only for
  what had been refused before. The last of them added the doi.org check.
- **34 hallucinated entries are still unchecked**: Semantic Scholar refused
  those requests each time. They are excluded from the detection rate, and
  16 of them are `plausible_fabrication`, a type that is otherwise nearly
  always caught, so the rate is probably a little low.
- **Run-to-run variation**, and anything beyond the dev split. `test_public`
  was not run.
- **The cache is not committed** (about 40 MB), so the run cannot be replayed
  from this repository.
- **HALLMARK's own labels.** One `plausible_fabrication` entry was accepted
  because Semantic Scholar holds a paper with exactly that title and those
  authors.

The sections below are the history: the first, partial run and each change
measured against it.

### The one-word title and short author list checks (2026-12-04)

A title was accepted at 90% similarity to the record's, so one replaced word
passed. The author check asked what share of the cited authors are in the
record, so two of a paper's seven authors passed in full. Two reasons were
added, on the same catalogue answers:

| | before | after |
|---|---|---|
| False-accusation rate | 1.0% (5 of 501) | 1.0% (5 of 501) |
| Detection rate | 67.0% (391 of 584) | 76.4% (446 of 584) |

- **55 entries changed, all hallucinated, all from accepted to flagged**: 30
  `partial_author_list`, 22 `near_miss_title`, 3 `swapped_authors`.
- **No valid entry gained either reason,** of the 496 that were accepted.
- **The title reason** needs the same number of words with exactly one
  differing, and the two words must be different words: a plural or a
  spelling variant is not judged. That leaves out 3 `near_miss_title`
  entries whose change is a plural.
- **The author reason** needs the citation to list fewer than four fifths of
  the record's authors, with no "et al." or "and others". Flagging any
  shortfall would have added 2 hallucinated entries and 2 valid ones, whose
  catalogue records carry a duplicated or extra author.
- **Both thresholds were chosen on this split,** so "no valid entry flagged"
  is not an independent test of them.
- **The author reason needs parsed authors.** The benchmark supplies them. A
  reference read from a PDF's bibliography is a plain line with none, so
  this check does not apply to it.

### The venue check (2026-12-03)

Before it, the venue was never compared: a real paper cited as "ICML, 2023"
when it was published at AAAI in 2023 verified. With it, on the same
catalogue answers:

| | before | after |
|---|---|---|
| False-accusation rate | 1.0% (5 of 501) | 1.0% (5 of 501) |
| Detection rate | 58.2% (340 of 584) | 67.0% (391 of 584) |

- **51 entries changed, all hallucinated, all from accepted to flagged**: 27
  `preprint_as_published`, 23 `wrong_venue`, 1 `arxiv_version_mismatch`.
- **No valid entry gained the reason.** 371 of the 496 accepted valid
  entries have a record that names a known conference, so that is the number
  the check could have wrongly flagged.
- **Why the years must agree.** Comparing across years as well would have
  flagged 21 more hallucinated entries and 3 valid ones. Of those three, one
  is a NeurIPS 2021 paper whose CrossRef record is its extended abstract in
  the IJCAI 2022 sister-conference track; the other two are ICML papers
  whose CrossRef record sits in a later NeurIPS volume. A record from another
  year may be another publication of the same work, so nothing is claimed.
- **The rule was chosen on this split.** The same-year condition was picked
  after seeing those three cases, so "no valid entry flagged" is not an
  independent test of it.
- **The rate among compared types fell from 80.8% to 78.4%** because two
  types joined it (80 entries, 53 flagged), not because anything got worse.

### The first run, 2026-12-01: partial

One live run on 2026-12-01 over all 1,119 entries of `dev_public`. Its full
result is kept in `eval/results/hallmark_dev_2026-12-01/`.

**Only 661 of the 1,119 entries could be checked.** For the other 458 (169
valid, 289 hallucinated) no catalogue gave an answer, so they are excluded
from both rates below. Probed straight after the run, OpenAlex refused
requests that carry no API key ("Insufficient budget", retry after about ten
hours); the cache holds 76 OpenAlex answers against 807 from CrossRef. The
status of each call was not logged during the run, so that cause is inferred
for the individual entries. In effect, an entry that arXiv and CrossRef did not
match had no third catalogue, and the checker correctly said "could not
verify" instead of "not found".

This skews what was measured. The checked entries lean towards those CrossRef
could match, and the direction of the effect on either rate is not known.
Treat the numbers as a first reading, not as the checker's accuracy on this
set.

| | |
|---|---|
| False-accusation rate | 26.2% (87 of 332 valid entries checked; 169 not checked) |
| Detection rate | 67.5% (222 of 329 hallucinated entries checked; 289 not checked) |
| Detection among the nine types the checker compares | 87.6% (177 of 202 checked) |

| type | checked | flagged | not checked | compared |
|---|---|---|---|---|
| plausible_fabrication | 32 | 32 | 46 | yes |
| swapped_authors | 33 | 33 | 38 | yes |
| chimeric_title | 18 | 18 | 29 | yes |
| placeholder_authors | 16 | 16 | 25 | yes |
| fabricated_doi | 19 | 19 | 19 | yes |
| hybrid_fabrication | 15 | 15 | 16 | yes |
| merged_citation | 17 | 17 | 13 | yes |
| near_miss_title | 33 | 19 | 19 | yes |
| partial_author_list | 19 | 8 | 13 | yes |
| arxiv_version_mismatch | 28 | 13 | 21 | no: the venue and year are not compared |
| nonexistent_venue | 29 | 11 | 10 | no: the venue is not compared |
| wrong_venue | 31 | 10 | 18 | no: the venue is not compared |
| future_date | 16 | 5 | 14 | no: the year is not compared |
| preprint_as_published | 23 | 6 | 8 | no: the venue is not compared |
| valid | 332 | 87 | 169 | yes |

What this does not show:

- **A complete run.** 41% of the entries were not checked.
- **Run-to-run variation.** This is one run on one day, and the catalogues
  change.
- **Anything beyond the dev split.** `test_public` was not run.
- **A reproducible replay.** The catalogue cache is 38 MB and is not
  committed, so repeating the run means asking the catalogues again. The same
  cache file does let a later run pick up the unchecked entries without
  repeating the rest.

### Findings for later work

Observations from this run. None is fixed here; each needs its own
before-and-after measurement.

- **OpenAlex without a key stops answering.** This affects anyone using the
  checker, not only this benchmark: references that arXiv and CrossRef do not
  match come back as "could not verify".
- **Most false accusations come from matching the wrong record.** In 57 of the
  87, the record taken as the match has a different title from the cited paper
  (title similarity below the checker's own 0.9 threshold), and the entry is
  then flagged because the authors differ. One example: a book chapter called
  "Model-Based Reinforcement Learning" taken as the match for a paper whose
  longer title contains those words.
- **20 of the 87 were not found at all**, 7 of them cited with a DOI.
- **10 of the 87 matched the right record and were still flagged**: 7 for a DOI
  conflict (5 of those cite an arXiv DOI while the record carries another DOI),
  3 for author overlap, of which at least 2 are a surname spelled without its
  accents ("Erdogmus" against "Erdoğmuş").
- **Entries citing an arXiv DOI** (`10.48550/arXiv.…`) are looked up in
  CrossRef, which does not register those DOIs; the arXiv id is not derived
  from the DOI. Of 19 such valid entries that were checked, 9 were flagged.
- **45 of the 222 detections are incidental.** They are in the five types the
  checker does not compare: real papers with only a venue or year changed,
  flagged for an author mismatch (32) or not found (13), not for the venue or
  year. The same behaviour produces the false accusations above, so the 67.5%
  overstates what the checker detects on purpose.
- **Misses**: 82 of the 107 are in the five types the checker does not compare.
  The other 25 are a title changed by a word or two (14 `near_miss_title`) and
  an author list with names dropped (11 `partial_author_list`).
- A failed OpenAlex call is recorded under the name "crossref", and a failed
  arXiv call under "openalex" (`refcheck/retrieval.py`).


### After the first two fixes: a replay, not a new run

Two of the findings above are fixed: a surname now matches its spelling
without accents, and a reference cited by an arXiv DOI is looked up in arXiv
(and its published DOI is no longer a conflict). The effect was measured by
replaying the same cached catalogue answers before and after, on 2026-12-01.
arXiv was asked live for the entries that newly needed it; OpenAlex was still
refusing, so both replays are as partial as the run above.

| | before | after |
|---|---|---|
| False-accusation rate | 24.7% (84 of 340 checked) | 22.5% (77 of 342 checked) |
| Detection rate | 67.3% (222 of 330 checked) | 59.4% (231 of 389 checked) |
| Detection among compared types | 87.6% (177 of 202 checked) | 82.7% (196 of 237 checked) |
| Not checked | 449 | 388 |

The "before" column differs slightly from the committed run because a few
OpenAlex calls that were refused then were answered on the replay.

Detection fell, and the reason matters. 20 hallucinated entries that had been
flagged now verify, and 30 that could not be checked now verify too; all but
one cite an arXiv DOI. Before, they were flagged because the wrong record had
been matched or because of the DOI conflict. Matched against the right record,
the checker has nothing to object to: it does not compare venue or year, it
accepts an author list while 60% of the cited names match, and it accepts a
title that differs by a word. The earlier figure counted those accidents as
detections. The replays themselves are not committed.

### After the future-year check: a second replay

A cited year more than one year ahead of the calendar is now flagged. Replayed
on 2026-12-02 from the same saved answers:

- The check fired on 30 entries. All 30 are `future_date` entries, which is
  every one in the split. None of the 501 valid entries has such a year.
- Among entries checked in both replays, the only verdicts that changed are
  12 `future_date` entries, from missed to detected.
- 7 of the 30 still count as not checked, because no catalogue answered for
  them. They carry the year reason, but the benchmark does not score an entry
  no catalogue answered for.

The rates of this replay are not comparable with the table above and are not
quoted: OpenAlex's daily allowance had reset, so it answered for 132 entries
it had refused the day before (not checked fell from 388 to 256). Of the 50
valid entries among them, 28 were falsely accused. That is the wrong-record
problem described above, not an effect of this check.

### After searching by the title: a third run

Looking into those false accusations showed the cause was mostly not the
matching. For 405 of the 1,119 entries the catalogues had been searched with
something other than the title, in 362 of them the author list: the code that
picks the title out of a bibliography line mistook a title in title case for a
list of names. Two fixes followed. A reference whose title is supplied as its
own field is searched by that title, and the guess for plain lines no longer
prefers the author list (it picks the title in 1,090 of the 1,119 lines the
benchmark builds, up from 714).

Run on 2026-12-03, reusing the saved answers and asking the catalogues afresh
for the entries whose search text changed. Over the 857 entries checked in
both this run and the previous replay:

| | before | after |
|---|---|---|
| False-accusation rate | 26.3% (102 of 388) | 18.3% (71 of 388) |
| Detection rate | 65.9% (309 of 469) | 62.3% (292 of 469) |

Over everything each run checked, the figures are 26.8% (105 of 392) and 18.4%
(85 of 463) for false accusations, and 65.8% (310 of 471) and 63.0% (358 of
568) for detection. Not checked fell from 256 to 88.

- 32 valid entries went from falsely accused to accepted, and one the other
  way.
- 20 hallucinated entries went from detected to missed. They had been flagged
  against a wrong record found by searching with the authors; found by their
  title, they match the right record and differ from it only in a venue, a
  version, or a part of the title or author list the checker accepts.
- 81 of the 85 remaining false accusations are still a different record taken
  as the match. CrossRef does not hold most NeurIPS, ICML and ICLR papers,
  returns a loosely similar title, and that record is accepted before OpenAlex
  is asked.

This run is not committed either, and it is one run on one day.

### Asking the next catalogue: not yet measurable

The lookup now keeps a record that disagrees with the citation aside and asks
the next catalogue, instead of stopping at it. Run the same day, this moved
two valid entries from falsely accused to accepted and nothing else among the
valid ones: 17.8% (83 of 465 checked). The run says little, because OpenAlex's
allowance without a key was already spent and it answered no new search. The
change only helps when a later catalogue answers.

Two things were learned while trying to measure it another way:

- DBLP answered every request that day with a "making sure you're not a bot"
  page. Its connector read that as "nothing found", 83 times in a row. A
  connector that cannot be consulted is now reported as could not verify.
- Asked for the 83 falsely accused entries by title, Semantic Scholar returned
  a record that agrees with the citation for 77, one that disagrees for 2,
  and nothing for 2; 2 requests could not be completed. It is not yet one of
  the reference checker's catalogues.

### Semantic Scholar as the fourth catalogue

Semantic Scholar was added as the last catalogue, asked only when no earlier
one returned a record that agrees with the citation. Over the 1,025 entries
checked both before and after (first pass, same day):

| | before | after |
|---|---|---|
| False-accusation rate | 17.8% (83 of 465) | 3.2% (15 of 465) |
| Detection rate | 62.0% (347 of 560) | 56.2% (315 of 560) |

68 valid entries went from falsely accused to accepted. 32 hallucinated
entries went from detected to missed: 20 are in the four types the checker
does not compare, 8 are `partial_author_list`, and the other four are one
each of `near_miss_title`, `swapped_authors`, `fabricated_doi` and
`plausible_fabrication`. Each had been flagged against a different paper,
or not found, before; matched to the right record, the checker finds nothing
it compares that differs. A second pass, which only retried refused requests, brought
false accusations down to 6 of 501.

### Whether a cited DOI is registered

Replayed the same day with the doi.org check added. It gave a reason for 10
entries, all hallucinated and none valid: the 6 `fabricated_doi` entries that
had been accepted, 2 `plausible_fabrication` entries already flagged for other
reasons, and 2 entries no catalogue answered for. doi.org answered "not
registered" for 10 DOIs and "registered" for 7. Two other verdicts changed in
this replay because Semantic Scholar answered requests it had refused before:
one valid entry went from falsely accused to accepted, and one hallucinated
entry from not checked to detected. That is the result at the top of this
section.

### The smoke set

`eval/cases/refcheck_smoke.jsonl` has 30 entries: 15 real references to
well-known papers in several citation styles (two as BibTeX), and 15
fabricated ones across eight types (invented title, wrong authors as a line and
as BibTeX, a short real title as the prefix of an invented longer one -- with
and without the real authors -- wrong year, invented venue, wrong arXiv id).
`refcheck_smoke_catalogue.json` is a hand-written catalogue of the real
papers, not a recording of a live API: it is served through the real
`arxiv_lookup` / `crossref_lookup`, with a search that returns the five best
word-overlap candidates for any query, as a catalogue search does.

Current results, pinned in `tests/test_eval_refcheck_bench.py`:

| | |
|---|---|
| Detection rate | 73.3% (11 of 15 checked) |
| False-accusation rate | 0.0% (0 of 15 checked) |
| Not checked | 0 |

Before the author-corroboration change the same set gave 60.0% (9 of 15) and
6.7% (1 of 15). That change caught both fabrications that put invented
authors on a real title in a plain bibliography line, and stopped the one
false accusation: the real "Deep learning" (LeCun, Bengio and Hinton, Nature
2015), which the 15-character floor rejected along with short generic phrases.

The containment fix holds (all three short-title-prefix fabrications with
invented authors are caught). The remaining misses are properties of the
checker: wrong year and invented venue verify (neither is compared), and a
fabrication that reuses the real authors defeats the containment rule.

This is 30 hand-picked entries against a hand-written catalogue. It shows
which kinds of fabrication the checker can and cannot see; it is not an
estimate of field accuracy. The HALLMARK result above is the first measurement
on data the checker was not built around.

---

## 4. Claim-audit benchmark (`claim_audit_bench`)

Measures the claim audit -- does a cited passage support a claim -- on a
labelled file. Each case goes through the real `audit_claim` (prompt,
response parsing, minimum-passage rule, fail-closed paths) with the passage as
the anchored source text. One model call per case.

```jsonl
{"claim": "Graph retrieval reduces error by 12 points.", "passage": "...", "label": "supported"}
{"claim": "Graph retrieval cuts hallucination by 40%.", "passage": "...", "label": "not_supported", "type": "contradict"}
```

```bash
python -m research_companion.eval.claim_audit_bench claims.jsonl --limit 50 [--provider P --model M] [--json]
```

It reports the **detection rate** (`not_supported` cases judged NOT_SUPPORTED)
and the **false-accusation rate** (`supported` cases judged NOT_SUPPORTED),
each over cases with a conclusive verdict. **Inconclusive** audits -- a model
error, an "unclear" answer, a passage under 40 characters, no model configured
-- are counted separately and excluded from both rates.

### SciFact cases

**SciFact** (Wadden et al., 2020) pairs expert-written scientific claims with
the abstracts they cite. Its labelled development split converts to this
format:

```bash
python -m research_companion.eval.scifact_fetch            # writes eval/cases/scifact/claims_dev.jsonl
python -m research_companion.eval.claim_audit_bench eval/cases/scifact/claims_dev.jsonl --limit 50
```

- **340 cases from 300 claims**, one per claim and cited abstract: 138
  `support`, 71 `contradict`, 131 `noinfo`.
- `SUPPORT` -> `supported`; `CONTRADICT` -> `not_supported`; a cited abstract
  with no evidence -> `not_supported` (type `noinfo`), since a passage that
  says nothing about a claim does not support it.
- **The passage is the whole abstract for every type.** Only SUPPORT and
  CONTRADICT cases have rationale sentences, so using them would let the
  length of the passage give the label away.
- The archive is checked against a pinned sha256 and refused if it differs.
  The file is not committed (`eval/cases/scifact/` is git-ignored); the
  source record written beside it states the licence (claims CC BY 4.0,
  abstracts ODC-By 1.0).
- The test split has no public labels and is not converted.

**The harness has not been run on SciFact or any other real set.** The run
is one model call per case and needs a configured model provider; the tests
use a fake model. What the claim audit gets right is therefore still
unmeasured.

---

## Reporting results honestly

These rules apply to every number from these harnesses, in a pull request, a
paper or a README:

1. **State the denominator.** "73% detection" means nothing without "11 of 15
   checked". The harnesses print both; quote both.
2. **Unreachable is not a pass.** An entry no catalogue answered for (or an
   audit that did not conclude) is neither a detection nor an acceptance.
   Report the not-checked count beside the rates; never fold it into either.
3. **Lead with the false-accusation rate.** It is the rate that decides
   whether a user keeps trusting the warnings.
4. **Say what the set is.** A hand-built smoke set measures which failure
   kinds are visible, not field accuracy. A live run depends on catalogue
   state on the day: record the date, the `--limit`, and the cache file.
5. **Say what is unverified.** Results through the HALLMARK adapter must say
   that its field mapping was designed from the dataset description, unless
   it has since been checked against the real file.
6. **A matcher or prompt change needs a before-and-after on the same set.**
   Re-run with the same cache file and report which entries moved.

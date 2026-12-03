# Reference-checker benchmark (2026-12-03T12:30:59+00:00)

- dataset: rpatrik96/hallmark@848b453eb37c5cabeaa5ed73c2865e0f95af52c6, data/v1.2/dev_public.jsonl
- file sha256: 7e7576ea26337a4075df9d4a3acad7c9a252583e659e235c355233a221286f7f
- catalogues: arxiv, crossref, openalex, semanticscholar
- OpenAlex API key: not sent
- delay between network calls: 1 s
- entries: all usable
- title match threshold 0.9, author overlap threshold 0.6

- **False-accusation rate:** 1.2% (6 of 501 checked) (real entries judged suspect or unverified)
- **Detection rate:** 57.1% (333 of 583 checked) (fabricated entries judged suspect or unverified)
- Among types the checker compares: 79.3% (329 of 415 checked)
- Not checked (no catalogue reachable): 35 (0 real, 35 fabricated), excluded from both rates
- Entries run: 1119 of 1119 usable; rows skipped as malformed: 0

| label | verified | suspect | unverified | not checked |
|---|---|---|---|---|
| real | 495 | 6 | 0 | 0 |
| fabricated | 250 | 290 | 43 | 35 |

| type | label | checked | flagged | rate | compared |
|---|---|---|---|---|---|
| arxiv_version_mismatch | fabricated | 49 | 0 | 0.0% (0 of 49 checked) | no: the venue and year are not compared |
| chimeric_title | fabricated | 43 | 43 | 100.0% (43 of 43 checked) | yes |
| fabricated_doi | fabricated | 37 | 31 | 83.8% (31 of 37 checked) | yes |
| future_date | fabricated | 30 | 30 | 100.0% (30 of 30 checked) | yes |
| hybrid_fabrication | fabricated | 27 | 27 | 100.0% (27 of 27 checked) | yes |
| merged_citation | fabricated | 30 | 30 | 100.0% (30 of 30 checked) | yes |
| near_miss_title | fabricated | 43 | 12 | 27.9% (12 of 43 checked) | yes |
| nonexistent_venue | fabricated | 39 | 1 | 2.6% (1 of 39 checked) | no: the venue is not compared |
| partial_author_list | fabricated | 32 | 1 | 3.1% (1 of 32 checked) | yes |
| placeholder_authors | fabricated | 41 | 41 | 100.0% (41 of 41 checked) | yes |
| plausible_fabrication | fabricated | 62 | 61 | 98.4% (61 of 62 checked) | yes |
| preprint_as_published | fabricated | 31 | 0 | 0.0% (0 of 31 checked) | no: the venue is not compared |
| swapped_authors | fabricated | 70 | 53 | 75.7% (53 of 70 checked) | yes |
| wrong_venue | fabricated | 49 | 3 | 6.1% (3 of 49 checked) | no: the venue is not compared |
| valid | real | 501 | 6 | 1.2% (6 of 501 checked) | yes |

What this does not show:

- One run. Nothing here says how much the numbers move between runs.
- Catalogue state on the day: the catalogues change, so a later run can differ.
- This split only: the rates describe the entries in this file, not references in general.

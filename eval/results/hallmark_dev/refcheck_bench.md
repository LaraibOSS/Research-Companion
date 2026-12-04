# Reference-checker benchmark (2026-12-04T17:53:25+00:00)

- dataset: rpatrik96/hallmark@848b453eb37c5cabeaa5ed73c2865e0f95af52c6, data/v1.2/dev_public.jsonl
- file sha256: 7e7576ea26337a4075df9d4a3acad7c9a252583e659e235c355233a221286f7f
- catalogues: arxiv, crossref, openalex, semanticscholar, doi.org
- OpenAlex API key: not sent
- delay between network calls: 0 s
- entries: all usable
- title match threshold 0.9, author overlap threshold 0.6

- **False-accusation rate:** 1.0% (5 of 501 checked) (real entries judged suspect or unverified)
- **Detection rate:** 76.4% (446 of 584 checked) (fabricated entries judged suspect or unverified)
- Among types the checker compares: 89.5% (444 of 496 checked)
- Not checked (no catalogue reachable): 34 (0 real, 34 fabricated), excluded from both rates
- Entries run: 1119 of 1119 usable; rows skipped as malformed: 0

| label | verified | suspect | unverified | not checked |
|---|---|---|---|---|
| real | 496 | 5 | 0 | 0 |
| fabricated | 138 | 402 | 44 | 34 |

| type | label | checked | flagged | rate | compared |
|---|---|---|---|---|---|
| arxiv_version_mismatch | fabricated | 49 | 1 | 2.0% (1 of 49 checked) | no: the year is not compared, and the venue only when the years agree |
| chimeric_title | fabricated | 44 | 44 | 100.0% (44 of 44 checked) | yes |
| fabricated_doi | fabricated | 37 | 37 | 100.0% (37 of 37 checked) | yes |
| future_date | fabricated | 30 | 30 | 100.0% (30 of 30 checked) | yes |
| hybrid_fabrication | fabricated | 27 | 27 | 100.0% (27 of 27 checked) | yes |
| merged_citation | fabricated | 30 | 30 | 100.0% (30 of 30 checked) | yes |
| near_miss_title | fabricated | 43 | 34 | 79.1% (34 of 43 checked) | yes |
| nonexistent_venue | fabricated | 39 | 1 | 2.6% (1 of 39 checked) | no: a venue name the checker does not know is not judged |
| partial_author_list | fabricated | 32 | 31 | 96.9% (31 of 32 checked) | yes |
| placeholder_authors | fabricated | 41 | 41 | 100.0% (41 of 41 checked) | yes |
| plausible_fabrication | fabricated | 62 | 61 | 98.4% (61 of 62 checked) | yes |
| preprint_as_published | fabricated | 31 | 27 | 87.1% (27 of 31 checked) | yes |
| swapped_authors | fabricated | 70 | 56 | 80.0% (56 of 70 checked) | yes |
| wrong_venue | fabricated | 49 | 26 | 53.1% (26 of 49 checked) | yes |
| valid | real | 501 | 5 | 1.0% (5 of 501 checked) | yes |

What this does not show:

- One run. Nothing here says how much the numbers move between runs.
- Catalogue state on the day: the catalogues change, so a later run can differ.
- This split only: the rates describe the entries in this file, not references in general.

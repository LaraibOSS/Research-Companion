# Reference-checker benchmark (2026-12-01T12:47:41+00:00)

- dataset: rpatrik96/hallmark@848b453eb37c5cabeaa5ed73c2865e0f95af52c6, data/v1.2/dev_public.jsonl
- file sha256: 7e7576ea26337a4075df9d4a3acad7c9a252583e659e235c355233a221286f7f
- catalogues: arxiv, crossref, openalex
- delay between network calls: 1 s
- entries: all usable
- title match threshold 0.9, author overlap threshold 0.6

- **False-accusation rate:** 26.2% (87 of 332 checked) (real entries judged suspect or unverified)
- **Detection rate:** 67.5% (222 of 329 checked) (fabricated entries judged suspect or unverified)
- Among types the checker compares: 87.6% (177 of 202 checked)
- Not checked (no catalogue reachable): 458 (169 real, 289 fabricated), excluded from both rates
- Entries run: 1119 of 1119 usable; rows skipped as malformed: 0

| label | verified | suspect | unverified | not checked |
|---|---|---|---|---|
| real | 245 | 67 | 20 | 169 |
| fabricated | 107 | 177 | 45 | 289 |

| type | label | checked | flagged | rate | compared |
|---|---|---|---|---|---|
| arxiv_version_mismatch | fabricated | 28 | 13 | 46.4% (13 of 28 checked) | no: the venue and year are not compared |
| chimeric_title | fabricated | 18 | 18 | 100.0% (18 of 18 checked) | yes |
| fabricated_doi | fabricated | 19 | 19 | 100.0% (19 of 19 checked) | yes |
| future_date | fabricated | 16 | 5 | 31.2% (5 of 16 checked) | no: the year is not compared |
| hybrid_fabrication | fabricated | 15 | 15 | 100.0% (15 of 15 checked) | yes |
| merged_citation | fabricated | 17 | 17 | 100.0% (17 of 17 checked) | yes |
| near_miss_title | fabricated | 33 | 19 | 57.6% (19 of 33 checked) | yes |
| nonexistent_venue | fabricated | 29 | 11 | 37.9% (11 of 29 checked) | no: the venue is not compared |
| partial_author_list | fabricated | 19 | 8 | 42.1% (8 of 19 checked) | yes |
| placeholder_authors | fabricated | 16 | 16 | 100.0% (16 of 16 checked) | yes |
| plausible_fabrication | fabricated | 32 | 32 | 100.0% (32 of 32 checked) | yes |
| preprint_as_published | fabricated | 23 | 6 | 26.1% (6 of 23 checked) | no: the venue is not compared |
| swapped_authors | fabricated | 33 | 33 | 100.0% (33 of 33 checked) | yes |
| wrong_venue | fabricated | 31 | 10 | 32.3% (10 of 31 checked) | no: the venue is not compared |
| valid | real | 332 | 87 | 26.2% (87 of 332 checked) | yes |

What this does not show:

- One run. Nothing here says how much the numbers move between runs.
- Catalogue state on the day: the catalogues change, so a later run can differ.
- This split only: the rates describe the entries in this file, not references in general.

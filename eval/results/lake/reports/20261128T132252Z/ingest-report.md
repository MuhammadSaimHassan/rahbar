# Ingestion run 20261128T132252Z

- operation: ingest /corpus
- collection: `rahbar-c300` (embedding `nomic-embed-text`, chunk size 300/50)
- generation published: 4c5dc8ff964b4c1ba47035a0293613fa

| Counter | Value |
| --- | --- |
| files_seen | 9 |
| unchanged | 0 |
| accepted | 8 |
| archived | 1 |
| quarantined | 0 |
| previously_quarantined | 0 |
| replaced | 0 |
| superseded_now | 0 |
| deleted_documents | 0 |
| restored | 0 |
| chunks_embedded | 1048 |
| chunks_deleted | 0 |
| chunks_status_changed | 0 |

## Verification (per document, per check)

| File | doc_key | Quality | Completeness | Recency | Uniqueness | Action |
| --- | --- | --- | --- | --- | --- | --- |
| academic-rules-handbook-jun-2026.pdf | academic-rules-undergrad@2026-06 | PASS: 78672 chars, 100% clean, 100% word-like | PASS: source, title, version 2026-06, 58 page(s) | PASS: no other version of academic-rules-undergrad | PASS: no duplicate | accept |
| annual-report-2019-20.pdf | annual-report-2019-20@2019-20 | PASS: 42625 chars, 100% clean, 100% word-like | PASS: source, title, version 2019-20, 33 page(s) | PASS: no other version of annual-report-2019-20 | PASS: no duplicate; closest academic-rules-undergrad@2026-06 at 0.869 | accept |
| annual-report-2023-24.pdf | annual-report-2023-24@2023-24 | PASS: 172024 chars, 100% clean, 100% word-like | PASS: source, title, version 2023-24, 85 page(s) | PASS: no other version of annual-report-2023-24 | PASS: no duplicate; closest annual-report-2019-20@2019-20 at 0.914 | accept |
| faculty-entrepreneurship-and-technical-start-ups-policy.pdf | faculty-entrepreneurship-and-technical-start-ups-policy@2022-05 | PASS: 9815 chars, 100% clean, 100% word-like | PASS: source, title, version 2022-05, 8 page(s) | PASS: no other version of faculty-entrepreneurship-and-technical-start-ups-policy | PASS: no duplicate; closest academic-rules-undergrad@2026-06 at 0.832 | accept |
| fee-structure-page.html | fee-structure-page@snapshot-2026-11-04 | PASS: 3059 chars, 100% clean, 99% word-like | PASS: source, title, version snapshot-2026-11-04, 1 page(s) | PASS: no other version of fee-structure-page | PASS: no duplicate; closest academic-rules-undergrad@2026-06 at 0.788 | accept |
| grading-page.html | grading-page@snapshot-2026-11-04 | PASS: 3942 chars, 100% clean, 100% word-like | PASS: source, title, version snapshot-2026-11-04, 1 page(s) | PASS: no other version of grading-page | PASS: no duplicate; closest academic-rules-undergrad@2026-06 at 0.838 | accept |
| prospectus-2026-academic-rules-and-regulations.pdf | prospectus-2026-academic-rules-and-regulations@2026 | PASS: 17499 chars, 100% clean, 100% word-like | PASS: source, title, version 2026, 5 page(s) | PASS: no other version of prospectus-2026-academic-rules-and-regulations | PASS: no duplicate; closest grading-page@snapshot-2026-11-04 at 0.916 | accept |
| student-handbook-jun-2026.pdf | student-handbook-jun-2026@2026-06 | PASS: 118469 chars, 100% clean, 100% word-like | PASS: source, title, version 2026-06, 64 page(s) | PASS: no other version of student-handbook-jun-2026 | PASS: no duplicate; closest academic-rules-undergrad@2026-06 at 0.908 | accept |
| undergraduate-academic-rules-aug-2023.pdf | academic-rules-undergrad@2023-08 | PASS: 25987 chars, 100% clean, 100% word-like | PASS: source, title, version 2023-08, 26 page(s) | **FAIL**: superseded: newer version academic-rules-undergrad@2026-06 is in the lake | PASS: no duplicate; closest prospectus-2026-academic-rules-and-regulations@2026 at 0.907 | archive |

## Chunks per document in the vector store (count by doc_key)

| doc_key | manifest status | chunks in store (by status) | in store | in manifest |
| --- | --- | --- | --- | --- |
| academic-rules-undergrad@2023-08 | archived | archived=129 | 129 | 129 |
| academic-rules-undergrad@2026-06 | active | active=296 | 296 | 296 |
| annual-report-2019-20@2019-20 | active | active=57 | 57 | 57 |
| annual-report-2023-24@2023-24 | active | active=351 | 351 | 351 |
| faculty-entrepreneurship-and-technical-start-ups-policy@2022-05 | active | active=23 | 23 | 23 |
| fee-structure-page@snapshot-2026-11-04 | active | active=8 | 8 | 8 |
| grading-page@snapshot-2026-11-04 | active | active=8 | 8 | 8 |
| prospectus-2026-academic-rules-and-regulations@2026 | active | active=20 | 20 | 20 |
| student-handbook-jun-2026@2026-06 | active | active=156 | 156 | 156 |

Collection count: 1048. Orphan documents: none. Mismatched: none.

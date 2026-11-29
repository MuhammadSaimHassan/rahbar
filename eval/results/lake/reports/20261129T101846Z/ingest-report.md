# Ingestion run 20261129T101846Z

- operation: ingest /corpus-batches/batch-b
- collection: `rahbar` (embedding `nomic-embed-text`, chunk size 400/50)
- generation published: 2b1484d93c5445b9bea1d534b103041a

| Counter | Value |
| --- | --- |
| files_seen | 12 |
| unchanged | 0 |
| accepted | 5 |
| archived | 0 |
| quarantined | 0 |
| previously_quarantined | 7 |
| replaced | 0 |
| superseded_now | 1 |
| deleted_documents | 0 |
| restored | 0 |
| chunks_embedded | 32 |
| chunks_deleted | 0 |
| chunks_status_changed | 8 |

## Verification (per document, per check)

| File | doc_key | Quality | Completeness | Recency | Uniqueness | Action |
| --- | --- | --- | --- | --- | --- | --- |
| b01-grading-policy-mirror.html | grading-policy-mirror@2026-11 | PASS: 3942 chars, 100% clean, 100% word-like | PASS: source, title, version 2026-11, 1 page(s) | PASS: no other version of grading-policy-mirror | **FAIL**: exact duplicate of grading-page@snapshot-2026-11-04 (same file sha256) | unchanged (quarantined earlier) |
| b02-fees-2026-copy.html | fees-shared-copy@2026-11 | PASS: 3059 chars, 100% clean, 99% word-like | PASS: source, title, version 2026-11, 1 page(s) | PASS: no other version of fees-shared-copy | **FAIL**: exact duplicate of fee-structure-page@snapshot-2026-11-04 (same file sha256) | unchanged (quarantined earlier) |
| b03-academic-rules-summary.md | academic-rules-summary@2026-09 | PASS: 17521 chars, 100% clean, 100% word-like | PASS: source, title, version 2026-09, 1 page(s) | PASS: no other version of academic-rules-summary | **FAIL**: near-duplicate of prospectus-2026-academic-rules-and-regulations@2026 (cosine 0.992 >= 0.95) | unchanged (quarantined earlier) |
| b04-start-ups-policy.pdf | start-ups-policy-reupload@2022-05 | **FAIL**: extraction failed: PdfminerException: Unexpected EOF | **FAIL**: missing metadata: page count; truncated: 1,549,123 bytes on disk, 3,872,809 declared; truncated: PDF has no %%EOF trailer | PASS: no other version of start-ups-policy-reupload | PASS: no exact duplicate; near-duplicate not evaluated (no usable text) | unchanged (quarantined earlier) |
| b05-hostel-rules.md | hostel-rules@unversioned | PASS: 989 chars, 100% clean, 100% word-like | **FAIL**: missing metadata: source, doc_version | PASS: not compared: document has no version | PASS: no duplicate; closest academic-rules-undergrad@2026-06 at 0.754 | unchanged (quarantined earlier) |
| b06-grading-page-2026-12.html | grading-page@snapshot-2026-12-01 | PASS: 4054 chars, 100% clean, 100% word-like | PASS: source, title, version snapshot-2026-12-01, 1 page(s) | PASS: newest version; supersedes grading-page@snapshot-2026-11-04 | PASS: no duplicate; closest prospectus-2026-academic-rules-and-regulations@2026 at 0.908 | accept |
| b07-library-services.md | library-services@2026-10 | PASS: 1185 chars, 100% clean, 100% word-like | PASS: source, title, version 2026-10, 1 page(s) | PASS: no other version of library-services | PASS: no duplicate; closest fee-structure-page@snapshot-2026-11-04 at 0.763 | accept |
| b08-scanned-circular.txt | scanned-circular@2026-10 | **FAIL**: garbled: only 84% normal characters | PASS: source, title, version 2026-10, 1 page(s) | PASS: no other version of scanned-circular | PASS: no exact duplicate; near-duplicate not evaluated (no usable text) | unchanged (quarantined earlier) |
| b09-empty-notice.md | empty-notice@2026-11 | **FAIL**: empty: 68 characters of text | PASS: source, title, version 2026-11, 1 page(s) | PASS: no other version of empty-notice | PASS: no exact duplicate; near-duplicate not evaluated (no usable text) | unchanged (quarantined earlier) |
| b10-parking-and-vehicle-rules.md | parking-and-vehicle-rules@2026-11 | PASS: 1445 chars, 100% clean, 100% word-like | PASS: source, title, version 2026-11, 1 page(s) | PASS: no other version of parking-and-vehicle-rules | PASS: no duplicate; closest prospectus-2026-academic-rules-and-regulations@2026 at 0.766 | accept |
| b11-cafeteria-guidelines.md | cafeteria-guidelines@2026-11 | PASS: 1119 chars, 100% clean, 100% word-like | PASS: source, title, version 2026-11, 1 page(s) | PASS: no other version of cafeteria-guidelines | PASS: no duplicate; closest library-services@2026-10 at 0.802 | accept |
| b12-sports-complex-rules.md | sports-complex-rules@2026-11 | PASS: 1178 chars, 100% clean, 100% word-like | PASS: source, title, version 2026-11, 1 page(s) | PASS: no other version of sports-complex-rules | PASS: no duplicate; closest library-services@2026-10 at 0.813 | accept |

## Lake and index changes

- archived grading-page@snapshot-2026-11-04: superseded by grading-page@snapshot-2026-12-01

## Chunks per document in the vector store (count by doc_key)

| doc_key | manifest status | chunks in store (by status) | in store | in manifest |
| --- | --- | --- | --- | --- |
| academic-rules-undergrad@2023-08 | archived | archived=127 | 127 | 127 |
| academic-rules-undergrad@2026-06 | active | active=291 | 291 | 291 |
| annual-report-2019-20@2019-20 | active | active=44 | 44 | 44 |
| annual-report-2023-24@2023-24 | active | active=314 | 314 | 314 |
| cafeteria-guidelines@2026-11 | active | active=6 | 6 | 6 |
| faculty-entrepreneurship-and-technical-start-ups-policy@2022-05 | active | active=21 | 21 | 21 |
| fee-structure-page@snapshot-2026-11-04 | active | active=8 | 8 | 8 |
| grading-page@snapshot-2026-11-04 | archived | archived=8 | 8 | 8 |
| grading-page@snapshot-2026-12-01 | active | active=8 | 8 | 8 |
| library-services@2026-10 | active | active=6 | 6 | 6 |
| parking-and-vehicle-rules@2026-11 | active | active=6 | 6 | 6 |
| prospectus-2026-academic-rules-and-regulations@2026 | active | active=15 | 15 | 15 |
| sports-complex-rules@2026-11 | active | active=6 | 6 | 6 |
| student-handbook-jun-2026@2026-06 | active | active=122 | 122 | 122 |

Collection count: 982. Orphan documents: none. Mismatched: none.

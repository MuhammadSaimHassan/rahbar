# Ingestion run 20261128T110252Z

- operation: ingest /data/lake/inbox
- collection: `rahbar` (embedding `nomic-embed-text`, chunk size 400/50)
- generation published: 67560f54fdb1477cac4d52825ca4cacc

| Counter | Value |
| --- | --- |
| files_seen | 1 |
| unchanged | 0 |
| accepted | 1 |
| archived | 0 |
| quarantined | 0 |
| previously_quarantined | 0 |
| replaced | 1 |
| superseded_now | 0 |
| deleted_documents | 0 |
| restored | 0 |
| chunks_embedded | 7 |
| chunks_deleted | 6 |
| chunks_status_changed | 0 |

## Verification (per document, per check)

| File | doc_key | Quality | Completeness | Recency | Uniqueness | Action |
| --- | --- | --- | --- | --- | --- | --- |
| b10-parking-and-vehicle-rules.md | parking-and-vehicle-rules@2026-11 | PASS: 1642 chars, 100% clean, 100% word-like | PASS: source, title, version 2026-11, 1 page(s) | PASS: same version, changed content | PASS: no duplicate; closest sports-complex-rules@2026-11 at 0.784 | accept |

## Lake and index changes

- replaced changed content of parking-and-vehicle-rules@2026-11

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
| parking-and-vehicle-rules@2026-11 | active | active=7 | 7 | 7 |
| prospectus-2026-academic-rules-and-regulations@2026 | active | active=15 | 15 | 15 |
| sports-complex-rules@2026-11 | active | active=6 | 6 | 6 |
| student-handbook-jun-2026@2026-06 | active | active=122 | 122 | 122 |

Collection count: 983. Orphan documents: none. Mismatched: none.

# Ingestion run 20261128T110759Z

- operation: restore grading-page@snapshot-2026-12-01
- collection: `rahbar` (embedding `nomic-embed-text`, chunk size 400/50)
- generation published: 8bf3c51bbe3344a585ccc14d10319d77

| Counter | Value |
| --- | --- |
| files_seen | 0 |
| unchanged | 0 |
| accepted | 0 |
| archived | 0 |
| quarantined | 0 |
| previously_quarantined | 0 |
| replaced | 0 |
| superseded_now | 1 |
| deleted_documents | 0 |
| restored | 1 |
| chunks_embedded | 0 |
| chunks_deleted | 0 |
| chunks_status_changed | 16 |

## Verification (per document, per check)

| File | doc_key | Quality | Completeness | Recency | Uniqueness | Action |
| --- | --- | --- | --- | --- | --- | --- |

## Lake and index changes

- archived grading-page@snapshot-2026-11-04: rolled back to grading-page@snapshot-2026-12-01
- restored grading-page@snapshot-2026-12-01 to active (no re-embedding)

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
| student-handbook-jun-2026@2026-06 | active | active=122 | 122 | 122 |

Collection count: 977. Orphan documents: none. Mismatched: none.

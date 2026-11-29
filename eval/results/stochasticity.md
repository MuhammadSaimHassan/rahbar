# 20261129T063250Z (baseline) vs 20261129T073220Z (baseline-run2)

Index: {'collection': 'rahbar', 'generation': 'd82b1647063143b9afbe97411d000423', 'embed_model': 'nomic-embed-text'} -> {'collection': 'rahbar', 'generation': 'd82b1647063143b9afbe97411d000423', 'embed_model': 'nomic-embed-text'}
Golden: 38 q (0316f1c47a77) -> 38 q (0316f1c47a77)

| Level | Metric | first | second | difference |
| --- | --- | --- | --- | --- |
| module | paraphrase_mean_cosine | 0.8296 | 0.8296 | 0.0 |
| module | unrelated_mean_cosine | 0.4006 | 0.4006 | 0.0 |
| module | gap | 0.429 | 0.429 | 0.0 |
| module | in_domain_gap | 0.3221 | 0.3221 | 0.0 |
| module | embed_ms_per_chunk.mean | 362.8375 | 506.4624 | 143.6249 |
| module | determinism.max_abs_component_difference | 0.0 | 0.0 | 0.0 |
| component | recall@3 | 0.7333 | 0.7333 | 0.0 |
| component | recall@5 | 0.8 | 0.8 | 0.0 |
| component | mrr | 0.7222 | 0.7222 | 0.0 |
| component | ndcg@5 | 0.7304 | 0.7304 | 0.0 |
| noise | recall@5 | 0.7167 | 0.7167 | 0.0 |
| noise | ndcg@5 | 0.6646 | 0.6646 | 0.0 |
| end_to_end | faithfulness | 0.5556 | 0.5556 | 0.0 |
| end_to_end | abstention_correctness | 0.875 | 0.875 | 0.0 |
| end_to_end | citation_validity | 1.0 | 1.0 | 0.0 |
| end_to_end | answered_rate | 0.3 | 0.3 | 0.0 |
| end_to_end | keyword_correctness | 0.2 | 0.2 | 0.0 |
| end_to_end | fallback_rate | 0.5263 | 0.5263 | 0.0 |
| end_to_end | latency_s.p50 | 62.065 | 62.665 | 0.6 |
| end_to_end | latency_s.p95 | 160.8285 | 165.862 | 5.0335 |

Questions whose retrieved documents/pages differ: none

Questions whose answer differs:
- o01: answer text differs

# Release gate: rules and why each threshold has its value (Part C2)

The gate (`eval/gate.py`) compares a candidate's full suite run with the promoted baseline
(`/results/baseline.json`), using the rules in the `release-gate` ConfigMap
(`k8s/overlays/ragops/gate-configmap.yaml`, a copy of `eval/gate.yaml`; `eval/tests/test_gate.py` keeps the
two identical). Exit codes: 0 = release, 1 = blocked, 2 = cannot compare (different golden set
sha256 or question ids, so a "better" number could just be an easier test).

| Rule | Value | Why this value |
|---|---|---|
| recall@5 ≥ baseline − 0.02 | 0.02 | On 30 retrievable questions one question equals 0.033 of recall@5. 0.02 therefore allows no lost question; only rounding-level change passes. Two identical-seed baseline runs differed by 0.0 (`eval/results/stochasticity.md`), so any drop is a real change, not noise. |
| nDCG@5 ≥ baseline − 0.05 | 0.05 | nDCG also moves when a relevant chunk falls from rank 1 to rank 2–3 without being lost, a smaller harm. 0.05 allows about one such reorder but not a lost question plus reorders. |
| faithfulness ≥ 0.5 | 0.5 (absolute) | The judge (llama3.2:3b) agreed with our hand labels on 6 of 9 answers (κ 0.31), so a tight relative rule would gate on judge noise. An absolute floor catches a release where most answers make unsupported claims. The baseline is 0.556. |
| abstention correctness ≥ baseline | +0.0 | Answering an unanswerable question with a confident fake fact is the worst user-facing failure, so a release may never abstain less correctly than the live one. |
| citation validity ≥ 0.95 | 0.95 (absolute) | Every citation must point to a retrieved chunk. The validator enforces this, so the live value is 1.0; 0.95 allows one malformed citation in about 20 before blocking. |
| latency p95 ≤ 240 s | 240 s | The API's generation timeout is 90 s per attempt × 2 attempts plus retrieval and queueing. The baseline p95 is 161 s and run-to-run noise was 5 s, so 240 s blocks only a release that is about 50% slower. |
| answered_rate ≥ baseline − 0.10 | 0.10 | Added after the all-minilm candidate passed the first six rules while abstaining on 5 of 6 answerable questions (`eval/results/subset-plumbing-20261128/README.md`). Abstention correctness rewards a system that refuses everything; this rule stops it. 0.10 equals 3 of 30 answerable questions. |

**Changing a threshold needs no rebuild** (Part F2): edit the ConfigMap, `kubectl apply -k
k8s/overlays/ragops`, and rerun the gate Job (`python scripts/run_eval_job.py k8s/gate-job.yaml`).
A demo of PASS→FAIL caused only by a ConfigMap edit is recorded in
`eval/results/subset-plumbing-20261128/README.md`.

**Official outcomes (2026-11-29):** the chunk-300 candidate (`rahbar-c300`) failed on faithfulness (0.364 < 0.5)
while improving answered_rate (0.30 → 0.43): smaller chunks got more answers, and fewer of them were
supported. The all-minilm result is in `eval/results/cluster/*-cand-minilm-gate.json`.

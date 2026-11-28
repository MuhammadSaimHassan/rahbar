# Release-path plumbing test on the cluster (8-question subset), 2026-11-28

Not the official Part B/C numbers: these runs used `SUITE_ARGS=--only o01,o03,o10,e02,a01,u04,h01,h03`
to check the whole release path before the 40-minute full runs. They are kept because they
are real cluster evidence for two findings.

| Run | Job | Index | Result |
| --- | --- | --- | --- |
| `20261128T133940Z-baseline` | `eval-baseline` (MODE=baseline) | `rahbar` (nomic, 400/50) | promoted to `/results/baseline.json` |
| `20261128T144003Z-candidate` | `eval-candidate` (MODE=gate) | `rahbar-minilm` (all-minilm) | gate PASS with the first 6 rules |

**Finding 1: the deliberately bad candidate passed the first gate.** Retrieval was as good
as the baseline (recall@5 0.917 vs 0.917, nDCG@5 0.936 vs 0.841), faithfulness 1.0, p95
latency lower, but it abstained on 5 of 6 answerable questions (answered rate 0.17 vs 0.50):
all-minilm similarities fall below the relevance floor (0.70) that was calibrated for
nomic-embed-text, so almost every question looks unanswerable. Faithfulness looked perfect
only because a single answer was left to judge. A component metric looked fine while the
end-to-end behaviour was broken (report question G4 b).

**Finding 2 (Part F2): a ConfigMap edit changes the gate decision without a rebuild.** The
rule `answered_rate >= baseline - 0.10` was added to the ConfigMap `release-gate`, and the
gate-only Job (`k8s/gate-job.yaml`) re-applied the gate to the same result file:

```
before the ConfigMap edit:   GATE PASS            job/gate: Complete
after  the ConfigMap edit:   end_to_end.summary.answered_rate  >= baseline - 0.1  0.5  0.1667  0.4  FAIL
                             GATE FAIL: answered_rate   job/gate: Failed
```

`20261128T144003Z-candidate-gate.json` is the decision after the edit.

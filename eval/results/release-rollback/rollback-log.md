# Release and rollback demo (2026-11-29T10:15:43Z)

## 0. live release before
8
baseline-400-50
CHROMA_COLLECTION=rahbar
EMBED_MODEL=nomic-embed-text
EMBED_DIMENSION=768
Q: What minimum CGPA avoids an undergraduate academic warning under the June 2026 rules?
A: The minimum CGPA required to avoid an academic warning is 2.00. [academic-rules-handbook-jun-2026.pdf / 5.4 Academic Warning/Probation]
   cites academic-rules-handbook-jun-2026.pdf p24 / 5.4 Academic Warning/Probation
   trace=d479f210aa9a4989a5cce3877689e427 cache=MISS outcome=grounded generation=d82b1647063143b9afbe97411d000423 seconds=47.7
   retrieved 0.856 academic-rules-handbook-jun-2026.pdf p24
   retrieved 0.835 academic-rules-handbook-jun-2026.pdf p25
   retrieved 0.825 academic-rules-handbook-jun-2026.pdf p24

## 1. release cand-chunk300 (gate FAIL on faithfulness, released on purpose as the 'bad release')
14:        rahbar/release: cand-chunk300-300-50
19:            - {name: CHROMA_COLLECTION, value: rahbar-c300}
deployment.apps/api configured
statefulset.apps/chroma configured
Waiting for deployment "api" rollout to finish: 1 out of 3 new replicas have been updated...
Waiting for deployment "api" rollout to finish: 1 out of 3 new replicas have been updated...
Waiting for deployment "api" rollout to finish: 1 out of 3 new replicas have been updated...
Waiting for deployment "api" rollout to finish: 2 out of 3 new replicas have been updated...
Waiting for deployment "api" rollout to finish: 2 out of 3 new replicas have been updated...
Waiting for deployment "api" rollout to finish: 2 out of 3 new replicas have been updated...
Waiting for deployment "api" rollout to finish: 1 old replicas are pending termination...
Waiting for deployment "api" rollout to finish: 1 old replicas are pending termination...
deployment "api" successfully rolled out
Q: What minimum CGPA avoids an undergraduate academic warning under the June 2026 rules?
A: The minimum CGPA required to avoid an undergraduate academic warning under the June 2026 rules is 2.00. [academic-rules-handbook-jun-2026.pdf / 5.4 Academic Warning/Probation]
   cites academic-rules-handbook-jun-2026.pdf p24 / 5.4 Academic Warning/Probation
   trace=3c40bcf20d99498ba8be4c9a0439a701 cache=MISS outcome=grounded generation=4c5dc8ff964b4c1ba47035a0293613fa seconds=20.8
   retrieved 0.856 academic-rules-handbook-jun-2026.pdf p24
   retrieved 0.835 academic-rules-handbook-jun-2026.pdf p25
   retrieved 0.825 academic-rules-handbook-jun-2026.pdf p24
7         <none>
8         <none>
9         <none>


## 2. kubectl rollout undo deployment/api
Warning: resource deployments/api was previously managed with 'kubectl apply'. Rolling back will not update the kubectl.kubernetes.io/last-applied-configuration annotation, which may cause unexpected behavior on future 'kubectl apply' operations. Consider using 'kubectl apply' with your previous configuration file instead.
deployment.apps/api rolled back
Waiting for deployment "api" rollout to finish: 1 out of 3 new replicas have been updated...
Waiting for deployment "api" rollout to finish: 1 out of 3 new replicas have been updated...
Waiting for deployment "api" rollout to finish: 1 out of 3 new replicas have been updated...
Waiting for deployment "api" rollout to finish: 2 out of 3 new replicas have been updated...
Waiting for deployment "api" rollout to finish: 2 out of 3 new replicas have been updated...
Waiting for deployment "api" rollout to finish: 2 out of 3 new replicas have been updated...
Waiting for deployment "api" rollout to finish: 1 old replicas are pending termination...
Waiting for deployment "api" rollout to finish: 1 old replicas are pending termination...
deployment "api" successfully rolled out
baseline-400-50
CHROMA_COLLECTION=rahbar
EMBED_MODEL=nomic-embed-text
Q: What minimum CGPA avoids an undergraduate academic warning under the June 2026 rules?
A: The minimum CGPA required to avoid an academic warning is 2.00. [academic-rules-handbook-jun-2026.pdf / 5.4 Academic Warning/Probation]
   cites academic-rules-handbook-jun-2026.pdf p24 / 5.4 Academic Warning/Probation
   trace=c9aba44866ca488987aeffc32e1434df cache=HIT outcome=grounded generation=d82b1647063143b9afbe97411d000423 seconds=1.0
   retrieved 0.856 academic-rules-handbook-jun-2026.pdf p24
   retrieved 0.835 academic-rules-handbook-jun-2026.pdf p25
   retrieved 0.825 academic-rules-handbook-jun-2026.pdf p24
7         <none>
9         <none>
10        <none>


## Verification from the traces (python scripts/trace.py show <id>)

| Step | Trace | Pod (ReplicaSet) | Collection | Generation | Top chunk id |
|---|---|---|---|---|---|
| before | d479f210aa9a4989a5cce3877689e427 | api-784977b87b | rahbar | d82b1647063143b9afbe97411d000423 | ce82ff8a7ad4 |
| bad release (cand-chunk300) | 3c40bcf20d99498ba8be4c9a0439a701 | api-7d87f6759b | rahbar-c300 | 4c5dc8ff964b4c1ba47035a0293613fa | 5060c5a438d3 |
| after rollout undo | c9aba44866ca488987aeffc32e1434df | api-784977b87b | rahbar | d82b1647063143b9afbe97411d000423 | ce82ff8a7ad4 |

`rollout undo` brought back the previous ReplicaSet (same pod-template hash 784977b87b), so the
collection, embedding model (nomic-embed-text 0a109f422b47) and generation are exactly those
before the release. The short section 5.4 gives identical text, and so identical scores, in both
chunkings; the chunk ids show it came from a different collection. After the undo,
`k8s/overlays/ragops/api-release.yaml` was restored to the baseline values, so a later
`kubectl apply -k` keeps the rolled-back release.

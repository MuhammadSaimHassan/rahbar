# F5: measured resources vs manifest requests and limits

Source: `top-samples.txt` (`scripts/sample_resources.ps1`, `kubectl top pod` every ~30 s) covering the full
baseline, baseline-run2 and candidate evaluation runs on 2026-11-28 and 2026-11-29. Summary:
`f5-resources.json` (`python scripts/summarize_resources.py eval/results/resources/top-samples.txt --out eval/results/resources/f5-resources.json`).

| Component | CPU p50 / p95 / max (m) | Memory p50 / p95 / max (Mi) | Request | Limit | Assessment |
|---|---|---|---|---|---|
| api (each of 3–4 replicas) | 15 / 26 / 255 | 64 / 66 / 73 | 100m / 128Mi | 1 / 384Mi | Memory request about 2× p95, limit about 5× max: kept. The CPU request is above p95, so the HPA (70% of request) only scales out on real bursts. It did go to 4 replicas at 88% during the eval runs. |
| chroma | 4 / 7 / 57 | 118 / 126 / 128 | 100m / 256Mi | 1 / 768Mi | Memory request about 2× p95, leaving headroom for Batch B and candidate collections (1048+950 extra chunks): kept. |
| redis | 31 / 60 / 91 | 8 / 9 / 16 | 50m / 64Mi | 500m / 192Mi | CPU p95 is just above the request (cache plus writer-lock polling); memory is far below it. |
| eval Jobs | 1 / 1 / 56 | 32 / 32 / 32 | 50m / 64Mi | 500m / 256Mi | The client only waits on HTTP: the request fits. |
| ui, lake-browser | ≤ 2 / ≤ 10 | ≤ 6 | 25m / 32Mi, 5m / 8Mi | 200m / 64Mi, 50m / 32Mi | Fit. |
| ingest Job | not sampled (runs < 5 min between samples) | | 250m / 256Mi | 2 / 1Gi | Sized for PDF parsing plus OCR. |

**Key finding:** in-cluster usage is tiny. 3–4 API replicas use under 0.3 cores in total, because the LLM
(llama3.2:3b) and the embedder run in host Ollama, outside the cluster's accounting. The real bottleneck is
host CPU: each answer takes about 60 s of `generate` time. With 4 threads shared between minikube and Ollama,
the first baseline attempt failed with DNS timeouts in a CPU-starved node (`../invalid-run-20261128-dns/`).
That is why Ollama is capped at `LLM_NUM_THREAD=3` and the eval Jobs run one at a time. Scaling the API
beyond about 2 replicas cannot raise throughput until the model runs on its own node or GPU.

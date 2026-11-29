# RAHBAR

[![CI](https://github.com/MuhammadSaimHassan/rahbar/actions/workflows/ci.yml/badge.svg)](https://github.com/MuhammadSaimHassan/rahbar/actions/workflows/ci.yml)

RAHBAR answers questions over nine public FAST-NUCES documents using retrieved
passages and validated citations. It declines questions below the relevance floor
and returns a safe fallback when generation cannot satisfy the answer contract.
A separate indexer owns all Chroma writes; API replicas read immutable generations.

The local coding and fixture validation are complete. The badge reports GitHub's
actual state when workflows are published; it is not evidence of a completed hosted
run. Docker Hub setup, protected-branch evidence and hosted CD remain pending.
See [submission status](docs/SUBMISSION.md) for the remaining acceptance work.

## Assignment 3: RAGOps layer

Cluster setup from a fresh checkout: [k8s/README.md](k8s/README.md) (overlay `k8s/overlays/ragops`).
Commands run from the repository root; `python` is the project venv (`.venv`).

### Part A: data management (verify and update)

| Step | Command |
| --- | --- |
| Build Batch B (12 documents, planted problems) | `python corpus/make_batch_b.py` |
| Calibrate quality and near-duplicate thresholds | `python eval/calibrate_verification.py` |
| Ingest batch A with verification (Job) | `python scripts/ingest_job.py --inbox /corpus` |
| Re-run on the unchanged corpus: 0 chunks embedded | `python scripts/ingest_job.py --inbox /corpus` |
| Ingest batch B | `python scripts/ingest_job.py --inbox /corpus-batches/batch-b` |
| Changed document replaces only its chunks | `kubectl cp` `corpus/demo/changed-parking/*` into the `lake-browser` Pod's `/data/lake/inbox/`, then `python scripts/ingest_job.py --inbox /data/lake/inbox` |
| Delete a document; count by doc id proves no orphans | `python scripts/ingest_job.py --delete sports-complex-rules` |
| Roll back to an archived version, and forward again | `python scripts/ingest_job.py --restore grading-page@snapshot-2026-11-04` |
| Chunk counts per document only | `python scripts/ingest_job.py --audit` |
| Copy run reports into `eval/results/lake/` | `python scripts/pull_lake_reports.py` |

The verification stage (`indexer/pipeline/verify.py`) runs after extraction and before
chunking: quality, completeness, recency and uniqueness, each pass/fail with a reason.
Failures are copied to `quarantine/` on the lake PVC and never indexed; a superseded
version is indexed but archived (`superseded=true`, excluded from retrieval) and can be
restored without re-embedding (`indexer/pipeline/incremental.py`). Every run writes
`reports/<run>/ingest-report.{json,md}`; committed copies are in
[eval/results/lake/](eval/results/lake/).

### Part B: offline testing at three levels

| Step | Command |
| --- | --- |
| Build `eval/golden.jsonl` and check its composition | `python eval/build_golden.py --strict` |
| Review sheet for the synthetic questions | `kubectl ... port-forward svc/chroma 8002:8000`, then `python eval/make_review_sheet.py` (record results in `eval/golden_reviews.yaml`) |
| **Run the whole suite** (module, component, end-to-end; timestamped result in `eval/results/`) | `kubectl --context=rahbar -n rahbar port-forward svc/api 8001:8000`, then `python eval/suite.py --label baseline` |
| Retrieval and embedding levels only (about 1 minute) | `python eval/suite.py --label quick --skip-e2e` |
| Stochasticity: run twice with fixed seeds, then compare | `python eval/compare_runs.py eval/results/<run1>.json eval/results/<run2>.json --out eval/results/stochasticity.md` |
| Judge vs hand labels (labels in `eval/judge_labels.yaml`) | `python eval/judge_agreement.py eval/results/<run>-judge-sheet.jsonl` |

Golden set sources: `eval/golden.yaml` (A2, labelled synthetic: written with Codex),
`eval/golden_additions.yaml` (synthetic), `eval/golden_human.yaml` (written by hand by the
group). Embedding pairs: `eval/embedding_pairs.jsonl`. Generation uses `LLM_SEED`
(ConfigMap, default 42); the suite sends `X-Cache-Bypass: 1` so repeated runs measure
generation rather than the answer cache.

### Part C and F2/F3: change experiment, release gate, controlled release

The change (C1) is **chunk size 400/50 -> 300/50** in its own collection `rahbar-c300`; the
deliberately bad candidate is the **all-minilm** embedding model (`rahbar-minilm`). The gate
(C2) thresholds are the ConfigMap `release-gate` (`k8s/overlays/ragops/gate-configmap.yaml`,
same rules as `eval/gate.yaml`); `eval/gate.py` exits 0 (PASS) or 1 (FAIL).

| Step | Command |
| --- | --- |
| Eval image (suite + gate) | `docker build -t rahbar-eval:dev eval` then `minikube -p rahbar image load rahbar-eval:dev` |
| Build a candidate's collection (ingestion Job, only writer) | `python scripts/ingest_job.py --env CHROMA_COLLECTION=rahbar-c300 --env CHUNK_SIZE=300 --inbox /corpus` |
| Record the baseline (suite on live api, result promoted on the PVC) | `kubectl --context=rahbar apply -f k8s/eval-baseline-job.yaml` |
| Deploy a candidate (second Deployment + Service, own collection) | `kubectl --context=rahbar apply -f k8s/candidates/chunk300.yaml` (or `minilm.yaml`) |
| Run the suite + gate against the candidate (Job fails if the gate fails) | `kubectl --context=rahbar -n rahbar delete job eval-candidate --ignore-not-found; kubectl --context=rahbar apply -f k8s/eval-candidate-job.yaml` |
| Suite + gate against the live api | `kubectl --context=rahbar apply -f k8s/eval-job.yaml` |
| Change a threshold, re-apply only the gate (no rebuild) | `kubectl --context=rahbar -n rahbar edit configmap release-gate`, then `kubectl --context=rahbar apply -f k8s/gate-job.yaml` |
| Gate locally on two result files | `python eval/gate.py <candidate>.json --baseline <baseline>.json` |
| Release a passed candidate (rolling update, maxUnavailable 0) | set its values in `k8s/overlays/ragops/api-release.yaml`, `kubectl --context=rahbar apply -k k8s/overlays/ragops`, `kubectl --context=rahbar -n rahbar rollout status deployment/api` |
| Reverse a bad release | `kubectl --context=rahbar -n rahbar rollout undo deployment/api`, then ask a question and `python scripts/trace.py show <id>` (previous collection and embedding version) |
| Copy results from the PVC | `python scripts/pull_eval_results.py` |
| Recorded outcome | gate justification `docs/RELEASE-GATE.md`; results `eval/results/cluster/`; release + undo log `eval/results/release-rollback/rollback-log.md` |
| F5 sample resources during runs, then summarise | `powershell -File scripts/sample_resources.ps1 -Out eval/results/resources/top-samples.txt -Minutes 420`, then `python scripts/summarize_resources.py eval/results/resources/top-samples.txt --out eval/results/resources/f5-resources.json` |

### Part E: drift and coverage

| Step | Command |
| --- | --- |
| E1 live query log (42 queries: 28 in-domain, 14 uncovered topics) | `eval/live_queries.jsonl` |
| E2 coverage vs the golden set (exit 1 below 85% at threshold 0.70) | `python eval/coverage.py --label before` |
| E3 data drift: ingest Batch B, re-run the suite, compare | `python scripts/ingest_job.py --inbox /corpus-batches/batch-b`, `python scripts/run_eval_job.py k8s/eval-job.yaml --label after-batch-b` (or `python eval/suite.py --label after-batch-b`), `python eval/compare_runs.py <baseline>.json <after-batch-b>.json --out eval/results/drift-batch-b.md` |
| E4 add questions for the uncovered topics, re-check | `python eval/build_golden.py --with-e4`, then `python eval/coverage.py --label after-e4` (measured 52.4% -> 71.4%). Rebuild with `python eval/build_golden.py` to get back the 38-question set that all recorded runs used; the 48-question set is for the next baseline |

Threshold 0.70: every paraphrase pair in `eval/embedding_pairs.jsonl` scores >= 0.725 and
every same-domain pair with a different meaning <= 0.579, so 0.70 separates "a reworded
tested question" from "a different question".

### Part D: observability and traceability

Every `/api/ask` writes one trace record (`api/app/services/trace.py`): trace id, time,
query, rewritten query, embedding model and digest, collection and index generation,
retrieved chunks with doc id, version, status and score, filters, post-guardrail order,
guardrail actions, the exact prompt (messages + sha256), model and parameters, response
and citations, cache outcome, per-stage latency. It goes to stdout (`kubectl logs`,
logger `rahbar.trace`) and to `traces-<pod>.jsonl` on the `traces` PVC. The response
header `X-Trace-Id` returns the id.

| Step | Command |
| --- | --- |
| Ask one question (prints the trace id) | `kubectl --context=rahbar -n rahbar port-forward svc/api 8001:8000`, then `python scripts/ask.py "question"` |
| Copy traces from the volume into `traces/` | `python scripts/trace.py pull` (or `pull --from-logs`) |
| D2: exact context and prompt for a trace id | `python scripts/trace.py show <trace_id>` |
| D3: metrics over a time window | `python scripts/trace.py summary --since 2h --out eval/results/trace-summary.json` |
| One line per trace | `python scripts/trace.py list --since 1d` |
| Prometheus metrics | `kubectl --context=rahbar -n rahbar port-forward deployment/api 8001:8000`, then open `/metrics` (`rahbar_top1_similarity`, `rahbar_stage_seconds`, `rahbar_answers_total`, `rahbar_injection_flagged_total`, `rahbar_cache_total`) |
| D4: rail over every live chunk (false positives) | `kubectl ... port-forward svc/chroma 8002:8000`, then `python eval/scan_guardrails.py` |

D4 rails (`api/app/services/guardrails.py`): a retrieved chunk carrying instructions
aimed at the model is dropped before generation (`drop_passage`); an override attempt
in the question is flagged. Both are written to the trace and counted.

```mermaid
flowchart LR
    Browser --> Ingress
    Ingress -->|/| UI[nginx UI]
    Ingress -->|/api| API[API: 3 replicas, HPA 3–8]
    API -->|read| Chroma[(Chroma StatefulSet + PVC)]
    API --> Redis[(Redis catalog and answer cache + PVC)]
    API --> Ollama[Host Ollama: query vectors and generation]
    Job[Indexer Job / weekly CronJob] -->|only writer| Chroma
    Job -->|publish generation and invalidate cache| Redis
    Job -->|document embeddings| Ollama
```

## Local preview from VS Code

Use an Ubuntu 24.04 WSL terminal. These commands run the static UI and API with sample
answers; they do not perform corpus retrieval and need no Docker Hub account.
From the existing checkout:

```bash
cd "/mnt/e/course/SEM-5-Course/SCD/Assignment 2/rahbar-starter"
sudo apt update
sudo apt install -y python3-venv python3-pip make
make install VENV="$HOME/.venvs/rahbar"
source "$HOME/.venvs/rahbar/bin/activate"
cd api
SERVE_UI_DIR=../ui RETRIEVER=stub LLM_PROVIDER=stub python -m uvicorn app.main:app --reload --port 8001
```

Open http://localhost:8001 for chat or http://localhost:8001/docs for the API explorer.
The preview environment lives inside Ubuntu for faster package installation; project
files can stay on the Windows E drive. Makefile executable paths are quoted to support
folders containing spaces. For other make targets using this environment, pass
`VENV="$HOME/.venvs/rahbar"` as well.

Keep the terminal running; Ctrl+C stops it. `/readyz` still checks Chroma and Redis,
so a dependency-free preview can serve sample answers while readiness returns 503.

## Full real-corpus deployment from a fresh checkout

The commands below are Bash commands run from the repository root in Ubuntu/WSL.
Prerequisites: Git, Python 3.12 with venv, make, Docker with WSL integration,
minikube, kubectl, and a working host Ollama installation. Allocate at least 6 GiB
and four CPUs for minikube, with additional host memory for Ollama and the OS.
A machine allocating about 3.75 GiB to Docker must increase that allocation first.
The local models and public source downloads require internet access during setup.

Once the completed work has been published to GitHub, obtain a fresh checkout:

```bash
git clone https://github.com/MuhammadSaimHassan/rahbar.git
cd rahbar
make install
make golden-check
make fetch
.venv/bin/python corpus/fetch.py --verify
```

`make fetch` downloads the pinned sources into ignored `corpus/raw/`, verifies their
SHA-256 hashes against [MANIFEST.md](corpus/MANIFEST.md), and writes discovery metadata.
The PDFs and downloaded HTML are not committed. If a public source changes, inspect
it and explicitly review a new manifest rather than bypassing hash verification.

In a separate host Ubuntu terminal, start Ollama listening on the interface reachable
from minikube. If Ollama is already running, configure that service's listen address
instead of starting a competing server:

```bash
OLLAMA_HOST=0.0.0.0:11434 ollama serve
```

In the project terminal, pull both models and build the dedicated cluster and images:

```bash
ollama pull nomic-embed-text
ollama pull llama3.2:3b
make cluster
make images
make corpus-image
kubectl --context=rahbar apply -k k8s/overlays/real-query
kubectl --context=rahbar -n rahbar rollout status statefulset/chroma --timeout=300s
kubectl --context=rahbar -n rahbar rollout status deployment/redis --timeout=300s
```

This is the exact `kubectl apply` order for a fresh real deployment. Kustomize creates
namespace `rahbar`, accounts, configuration, storage, policies and workloads. The real
indexer starts suspended so its host egress can be configured before expensive work.
API readiness is expected to fail until publication. Host Ollama generates both the
768-dimensional `nomic-embed-text` embeddings and `llama3.2:3b` answers. It is outside
Kubernetes; API CPU limits do not constrain its inference memory.

Discover the host address and permit only that address on TCP 11434:

```bash
OLLAMA_HOST_IP="$(minikube -p rahbar ssh 'getent hosts host.minikube.internal' | awk 'NR==1 {print $1}' | tr -d '\r')"
test -n "$OLLAMA_HOST_IP" || { echo "Host address discovery failed"; exit 1; }
for policy in indexer-to-ollama api-to-ollama; do
  kubectl --context=rahbar -n rahbar patch networkpolicy "$policy" --type=json \
    -p="[{\"op\":\"replace\",\"path\":\"/spec/egress/0/to/0/ipBlock/cidr\",\"value\":\"${OLLAMA_HOST_IP}/32\"}]"
done
minikube -p rahbar ssh 'curl --fail --max-time 10 http://host.minikube.internal:11434/api/tags'
kubectl --context=rahbar -n rahbar patch job indexer --type=merge -p '{"spec":{"suspend":false}}'
kubectl --context=rahbar -n rahbar wait --for=condition=complete job/indexer --timeout=7200s
kubectl --context=rahbar -n rahbar logs job/indexer
kubectl --context=rahbar -n rahbar rollout status deployment/api --timeout=300s
kubectl --context=rahbar -n rahbar rollout status deployment/ui --timeout=300s
```

The host curl checks the model endpoint from the node. Firewall rules must also allow
Pod traffic; it does not prove a Pod's NetworkPolicy path. If publication fails, inspect
Job logs, host binding/firewall and the two explicit `/32` policies. Do not widen all
egress to work around a wrong address. Model tags can change upstream; historical
model IDs and the measured inference settings are recorded in PIPELINE.md.

Ollama mode needs no API key. For the optional hosted generator, create its Secret
from an environment variable after namespace creation; never put the value in a file:

```bash
kubectl --context=rahbar -n rahbar create secret generic rahbar-secret \
  --from-literal=LLM_API_KEY="$LLM_API_KEY"
```

Hosted mode additionally needs `LLM_PROVIDER=hosted`, an HTTPS `HOSTED_BASE_URL`, a
compatible strict-schema `LLM_MODEL`, and provider egress configuration. Embeddings
still use Ollama. See [ADR 0004](docs/adr/0004-provider-and-data-governance.md).

On Windows/WSL, keep this running in a separate terminal:

```bash
minikube -p rahbar tunnel
```

Map `127.0.0.1 rahbar.local` in the Windows hosts file and open http://rahbar.local.
Ingress sends `/` to UI and `/api` to API. Test it from the project terminal:

```bash
make ask INGRESS_IP=127.0.0.1 Q="What minimum CGPA avoids academic warning under the June 2026 rules?"
make ask INGRESS_IP=127.0.0.1 Q="What are the current Islamabad shuttle departure times?"
```

The first question has source evidence; the second is the deliberately absent topic.
A local model can still fail answer validation and return a fallback. The historical
CPU run answered only 7 of 18 answerable questions, including one incorrect answer;
valid citations alone do not prove semantic correctness. The current revised prompt
requires a fresh real-model evaluation. No clean-clone deployment of this revised
working tree is claimed yet.

## Re-indexing and operational checks

For a fresh real deployment, do not first apply the dummy overlay. For an existing
stub installation, follow the immutable Job transition in [KUBERNETES.md](docs/KUBERNETES.md).
Reapplying `make apply` selects the stub dev overlay and is inappropriate for real RAG.

The weekly real CronJob is suspended during development. Manually publish a new
same-model generation without redeploying the API:

```bash
kubectl --context=rahbar -n rahbar create job --from=cronjob/reindex "manual-reindex-$(date +%s)"
```

The writer validates its staged collection before switching the Redis catalog and
invalidating the old generation's cache namespace. In-flight readers retain their
snapshot. Old collections need deliberate later cleanup; never use Redis FLUSHDB.
Read [operational demonstrations](docs/OPERATIONS.md) before testing rollout,
rollback or Pod deletion on a dedicated lab cluster.

## API

| Method | Path | Behavior |
| --- | --- | --- |
| POST | `/api/ask` | Question of 3–500 trimmed characters; optional previous question; answer, validated citations, confidence and retrieved evidence |
| GET | `/healthz` | Process liveness without dependency/model calls |
| GET | `/readyz` | Chroma, nonempty matching index, catalog and Redis; 503 with named checks on failure |
| GET | `/metrics` | Prometheus requests, latency, retrieval/generation latency, cache outcomes, abstentions, fallbacks and tokens |

```bash
curl --fail http://localhost:8001/api/ask -H 'Content-Type: application/json' \
  -d '{"question":"What CGPA avoids academic warning?"}'
```

Answers include inline source/section markers; each structured citation must match
retrieved source/section/page. Internal reasoning is removed before the response.
Follow-ups bypass shared answer caching. Retrieved text is untrusted evidence.

## Verification and measured results

```bash
make test
make lint
make golden-check
kubectl kustomize k8s/overlays/prod | kubeconform -strict -summary
python3 scripts/smoke_images.py
python3 scripts/smoke_stack.py
python3 scripts/smoke_indexer.py
python3 scripts/check_submission.py
```

Smoke scripts require built images and Docker. The last checker is a heuristic lint;
review its output alongside source and [submission status](docs/SUBMISSION.md).
Current CI runs lint/types, API coverage of at least 60%, tests, strict manifest
validation, image builds, fixable HIGH/CRITICAL scans and the fixture evaluation gate.
Fixture results verify deterministic mechanics and do not establish real-model quality.

Fresh hosted real acceptance passed on nine verified sources and 950 chunks, with
cited/absent-topic responses through Ingress and 27 successful cached requests during
API Pod replacement. The production indexer's cgroup peak was 188.43 MiB under 1 GiB.
See [real acceptance](docs/REAL-CORPUS-ACCEPTANCE.md).

The revised genuine-model 20-question run reports recall@3 77.8%, recall@5 88.9%,
8/8 valid emitted citations and both required abstentions correct. It answered only
6/18 answerable questions: five complete, one incorrect lab/theory conditional answer,
and twelve fallbacks. No overall answer-quality improvement is claimed. Current raw
results, unchanged baseline and old outputs are committed; see the
[per-question review](docs/REAL-MODEL-EVALUATION.md).

Real run 42502474968 passed Calico denial with positive controls, PVC recovery, live pin mismatch, and real reindexing (119 successful traffic samples). Rollout, rollback and Pod replacement passed 342 traffic samples. The restored HPA reported 53% CPU against a 70% target. See [real operations](docs/REAL-RUNTIME-OPERATIONS.md) for the test scope.

## Documentation

- [Architecture](docs/ARCHITECTURE.md), [container design](docs/CONTAINERS.md), [Kubernetes runbook](docs/KUBERNETES.md)
- [Corpus selection](docs/CORPUS.md), [pipeline and measurements](docs/PIPELINE.md), [four failure analyses](docs/FAILURE-ANALYSIS.md)
- [Seven engineering answers](docs/ENGINEERING-NOTES.md), [AI attribution](docs/AI-USAGE.md)
- ADRs: [indexer Job](docs/adr/0001-indexer-as-job.md), [publication](docs/adr/0002-versioned-index-publication.md), [Redis cache](docs/adr/0003-semantic-cache-and-follow-ups.md), [provider and governance](docs/adr/0004-provider-and-data-governance.md)
- [CI/CD setup](docs/CI-CD.md), [evidence index](docs/evidence/README.md), [submission checklist](docs/SUBMISSION.md)

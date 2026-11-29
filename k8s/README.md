# Kubernetes: from a fresh cluster to the RAGOps pipeline

All manifests are under `k8s/`. Assignment 3 uses the `ragops` overlay, which builds on
the Assignment 2 `real-query` overlay. Commands are PowerShell on Windows; the same
commands work in Bash.

## 1. Cluster and images

```powershell
minikube -p rahbar start --driver=docker --cni=calico --memory=5000 --cpus=4
minikube -p rahbar addons enable metrics-server
minikube -p rahbar addons enable ingress
python corpus/fetch.py; python corpus/fetch.py --verify     # batch A into corpus/raw
python corpus/make_batch_b.py                                # batch B into corpus/batches
docker build -t rahbar-api:dev api
docker build -t rahbar-ui:dev ui
docker build --target with-batches --build-context corpus_files=./corpus -f indexer/Dockerfile -t rahbar-indexer:corpus-ragops indexer
minikube -p rahbar image load rahbar-api:dev
minikube -p rahbar image load rahbar-ui:dev
minikube -p rahbar image load rahbar-indexer:corpus-ragops
```

Host Ollama must serve `nomic-embed-text` and `llama3.2:3b`. Pods reach it through
`host.minikube.internal`; `k8s/overlays/ragops/ollama-host.yaml` allows exactly that
address on TCP 11434. With Docker Desktop it is `192.168.65.254`; on Linux, replace it
with the output of `minikube -p rahbar ssh 'getent hosts host.minikube.internal'`.

## 2. Apply

```powershell
kubectl --context=rahbar apply -k k8s/overlays/ragops
kubectl --context=rahbar -n rahbar rollout status statefulset/chroma --timeout=300s
kubectl --context=rahbar -n rahbar rollout status deployment/redis --timeout=300s
```

If the cluster previously ran the Assignment 2 overlay, remove its full-rebuild writers
once (kubectl apply does not prune), so the ingestion Job is the only writer:

```powershell
kubectl --context=rahbar -n rahbar delete job indexer --ignore-not-found
kubectl --context=rahbar -n rahbar delete cronjob reindex --ignore-not-found
```

## 3. First ingestion (publishes the index; the API becomes ready afterwards)

```powershell
python scripts/ingest_job.py --inbox /corpus
kubectl --context=rahbar -n rahbar rollout status deployment/api --timeout=300s
```

## Objects and their RAGOps responsibility

| Object | Responsibility |
| --- | --- |
| `cronjob/ingest` (+ Jobs created from it by `scripts/ingest_job.py`) | ingest, verify, update data lake, update retrieval sources; the only vector-store writer (Redis writer lock + NetworkPolicies) |
| `pvc/lake` | data lake: `docs/`, `archive/`, `quarantine/`, `reports/`, `state/manifest.json`, OCR cache |
| `statefulset/chroma` + `pvc/data-chroma-0` | retrieval source (one incremental collection per pipeline configuration) |
| `deployment/redis` + `pvc/redis-data` | active-index catalog, writer lock, answer cache |
| `deployment/api` + `service/api` | query pipeline (reads only) |
| `deployment/lake-browser` | `kubectl cp` an unseen batch into `/data/lake/inbox`; read reports |
| `configmap/rahbar-config` | pipeline settings, including `NEAR_DUPLICATE_THRESHOLD` |

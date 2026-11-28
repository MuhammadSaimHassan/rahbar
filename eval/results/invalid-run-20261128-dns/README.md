# Invalid baseline run 20261128T154150Z (kept as evidence, not used for results)

The first full official baseline run (38 questions, eval-baseline Job) ran while the
single-node cluster was CPU-starved: host Ollama inference used every CPU thread next
to the 4-vCPU minikube node, metrics-server restarted 12 times and the API server dropped
one kubectl connection ("Unable to connect to the server: EOF").

Its traces alone show the cause (Part D): 18 of 38 queries failed before retrieval with
`ConnectError: [Errno -3] Temporary failure in name resolution` (16) or `Name or service
not known` (2) - the API pods could not resolve chroma/redis/host.minikube.internal.
Those questions became fallbacks, so abstention correctness fell to 0.125 and the fallback
rate rose to 0.74; they measure the overloaded node, not the pipeline.

Response: the run was discarded and repeated on a freshly started cluster, and the API now
retries a retrieval ConnectError once after one second (api/app/services/answer.py),
recording the retry in the trace.

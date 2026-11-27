#!/usr/bin/env bash
# A2 demo on the cluster: changed document, delete (no orphans), rollback.
set -euo pipefail
K="kubectl --context=rahbar -n rahbar"
N=0

op() {  # run the ingestion image as a Job with these arguments and print its log
  N=$((N+1)); local name="a2-$(date +%H%M%S)-$N"
  $K create job "$name" --from=cronjob/reindex --dry-run=client -o json \
    | ARGS="$*" python3 -c '
import json, os, sys
j = json.load(sys.stdin)
j["spec"]["template"]["spec"]["containers"][0]["args"] = ["--data", "/data"] + os.environ["ARGS"].split()
print(json.dumps(j))' \
    | $K apply -f - > /dev/null
  $K wait --for=condition=complete "job/$name" --timeout=900s > /dev/null
  $K logs "job/$name"
}

show() {  # chunks per document id, filtered to the documents this demo touches
  op --counts | grep -E "total chunks|hostel|scholarship|grading|ORPHAN|orphan"
}

echo "##### 0. BEFORE"
show

echo; echo "##### 1. CHANGED DOCUMENT: hostel-rules.md, new version (deposit Rs. 15,000 -> Rs. 20,000)"
sed 's/Rs. 15,000/Rs. 20,000/' batch_b/hostel-rules.md > /tmp/hostel-rules.md
grep -q "20,000" /tmp/hostel-rules.md
printf '{"source": "internal://batch-b/hostel-rules.md", "title": "Hostel Rules", "doc_version": "2026-10"}\n' > /tmp/hostel-rules.md.meta.json
$K cp /tmp/hostel-rules.md datashell:/data/inbox/hostel-rules.md
$K cp /tmp/hostel-rules.md.meta.json datashell:/data/inbox/hostel-rules.md.meta.json
op | grep -E "verification done|chunks_total|chunks_embedded|chunks_reused"
show

echo; echo "##### 2. DELETE: scholarship-policy.md"
op --delete scholarship-policy.md | grep -E "deleted document|chunks_total|chunks_embedded|chunks_reused"
show

echo; echo "##### 3. ROLLBACK: restore the archived grading page"
op --restore grading-page__66a995b4.html | grep -E "restored|chunks_total|chunks_embedded|chunks_reused"
show

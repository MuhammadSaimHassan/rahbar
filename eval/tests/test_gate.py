"""Part C2: release-gate rules, and that the cluster ConfigMap matches eval/gate.yaml."""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eval"))

from gate import evaluate  # noqa: E402


def result(recall5=0.85, ndcg=0.8, faith=0.6, abstain=1.0, cites=1.0, p95=170.0, answered=0.5):
    return {"component": {"summary": {"recall@5": recall5, "ndcg@5": ndcg}},
            "end_to_end": {"summary": {"faithfulness": faith, "abstention_correctness": abstain,
                                       "citation_validity": cites, "latency_s": {"p95": p95},
                                       "answered_rate": answered}}}


RULES = yaml.safe_load((ROOT / "eval" / "gate.yaml").read_text(encoding="utf-8"))["rules"]


def verdicts(candidate, baseline):
    return {r["metric"].split(".")[-1]: r["verdict"] for r in evaluate(candidate, baseline, RULES)}


def test_identical_candidate_passes():
    assert set(verdicts(result(), result()).values()) == {"PASS"}


def test_recall_drop_of_exactly_two_points_passes_and_more_fails():
    assert verdicts(result(recall5=0.83), result())["recall@5"] == "PASS"
    assert verdicts(result(recall5=0.82), result())["recall@5"] == "FAIL"


def test_absolute_and_relative_rules():
    v = verdicts(result(faith=0.4, abstain=0.8, cites=0.9, p95=300), result())
    assert v["faithfulness"] == v["abstention_correctness"] == "FAIL"
    assert v["citation_validity"] == v["p95"] == "FAIL"


def test_candidate_that_stops_answering_fails_even_with_good_retrieval():
    v = verdicts(result(recall5=0.92, ndcg=0.94, faith=1.0, answered=0.17), result(answered=0.5))
    assert v["answered_rate"] == "FAIL" and v["recall@5"] == "PASS"


def test_missing_metric_is_not_a_pass():
    candidate = result()
    del candidate["end_to_end"]
    assert verdicts(candidate, result())["faithfulness"] == "MISSING"


def test_cluster_configmap_has_the_same_thresholds():
    configmap = yaml.safe_load((ROOT / "k8s" / "overlays" / "ragops" / "gate-configmap.yaml")
                               .read_text(encoding="utf-8"))
    assert yaml.safe_load(configmap["data"]["gate.yaml"])["rules"] == RULES

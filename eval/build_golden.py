#!/usr/bin/env python3
"""Build eval/golden.jsonl (Assignment 3, Part B) and check the required composition.

    python eval/build_golden.py            # write eval/golden.jsonl, report counts
    python eval/build_golden.py --strict   # also exit 1 while a requirement is unmet

Sources, each labelled with its author:
    eval/golden.yaml            the A2 benchmark (20 questions; written with Codex -> synthetic)
    eval/golden_additions.yaml  A3 synthetic additions (unanswerable, hard)
    eval/golden_human.yaml      questions written by hand by the group -> human
    eval/golden_reviews.yaml    which synthetic questions a group member reviewed by hand
    eval/golden_e4.yaml         (Part E4) questions added for uncovered live-query topics

Requirements: >= 25 questions; >= 15 answerable with ground-truth document and page;
>= 5 unanswerable; >= 5 hard; >= 8 human; >= 8 synthetic reviewed by hand.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
OUT = HERE / "golden.jsonl"
DOC_IDS = {
    "academic-rules-handbook-jun-2026.pdf": "academic-rules-undergrad",
    "undergraduate-academic-rules-aug-2023.pdf": "academic-rules-undergrad",
    "student-handbook-jun-2026.pdf": "student-handbook-jun-2026",
    "faculty-entrepreneurship-and-technical-start-ups-policy.pdf":
        "faculty-entrepreneurship-and-technical-start-ups-policy",
    "fee-structure-page.html": "fee-structure-page",
    "grading-page.html": "grading-page",
}


def load(name: str) -> list[dict]:
    path = HERE / name
    if not path.exists():
        return []
    return (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("questions") or []


def from_a2(question: dict) -> dict:
    kind = question.get("type", "ordinary")
    truth = [{"source": unit["source"], "doc_id": DOC_IDS[unit["source"]],
              "doc_version": str(unit["doc_version"]), "section": str(unit["section"]),
              "pages": unit["pages"]} for unit in question.get("relevant") or []]
    return {
        "id": question["id"], "question": question["question"],
        "category": "unanswerable" if question.get("must_abstain") else "answerable",
        "hard_kind": None, "a2_type": kind, "author": "synthetic", "origin": "A2 golden.yaml",
        "expected": [str(question["expect"])] if question.get("expect") and not question.get("must_abstain") else [],
        "answer_facts": question.get("answer_facts", []), "ground_truth": truth,
        "must_abstain": bool(question.get("must_abstain")),
    }


def normalise(question: dict, author: str, origin: str) -> dict:
    category = question["category"]
    return {
        "id": question["id"], "question": question["question"], "category": category,
        "hard_kind": question.get("hard_kind"), "a2_type": None, "author": author, "origin": origin,
        "expected": [str(e) for e in question.get("expected") or []],
        "answer_facts": question.get("answer_facts", []),
        "ground_truth": [{**unit, "doc_version": str(unit["doc_version"]),
                          "section": str(unit.get("section", ""))}
                         for unit in question.get("ground_truth") or []],
        "must_abstain": category == "unanswerable",
        **({"written_by": question["written_by"]} if question.get("written_by") else {}),
        **({"paraphrase_of": question["paraphrase_of"]} if question.get("paraphrase_of") else {}),
        **({"notes": question["notes"]} if question.get("notes") else {}),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--with-e4", action="store_true",
                        help="include eval/golden_e4.yaml (Part E4, after the coverage gap is found)")
    args = parser.parse_args()
    a2 = yaml.safe_load((HERE / "golden.yaml").read_text(encoding="utf-8"))["questions"]
    questions = [from_a2(q) for q in a2]
    questions += [normalise(q, "synthetic", "golden_additions.yaml") for q in load("golden_additions.yaml")]
    questions += [normalise(q, "human", "golden_human.yaml") for q in load("golden_human.yaml")]
    if args.with_e4:
        questions += [normalise(q, q.get("author", "synthetic"), "golden_e4.yaml") for q in load("golden_e4.yaml")]
    reviews_path = HERE / "golden_reviews.yaml"
    reviews = (yaml.safe_load(reviews_path.read_text(encoding="utf-8")) or {}).get("reviewed") or {} \
        if reviews_path.exists() else {}
    for question in questions:
        review = reviews.get(question["id"]) if question["author"] == "synthetic" else None
        question["reviewed_by_human"] = bool(review)
        if review:
            fix = review.get("fix") or {}
            for field in ("question", "expected", "answer_facts", "ground_truth"):
                if field in fix:
                    question[f"original_{field}"] = question[field]
                    question[field] = fix[field]
            question["review"] = {k: v for k, v in review.items() if k != "fix"}
    ids = [q["id"] for q in questions]
    if len(ids) != len(set(ids)):
        raise SystemExit("duplicate question ids")
    problems = []
    for q in questions:
        if q["category"] != "unanswerable" and not all(u.get("pages") and u.get("source") for u in q["ground_truth"] or [{}]):
            problems.append(f"{q['id']}: needs ground-truth document and page")
        if q["category"] == "hard" and q["hard_kind"] not in {"paraphrase", "multi_chunk", "batch_b"}:
            problems.append(f"{q['id']}: hard questions need hard_kind")
    if problems:
        raise SystemExit("\n".join(problems))
    OUT.write_text("".join(json.dumps(q, ensure_ascii=False) + "\n" for q in questions), encoding="utf-8")

    count = lambda f: sum(1 for q in questions if f(q))  # noqa: E731
    checks = [
        ("questions", len(questions), 25),
        ("answerable (with document and page)", count(lambda q: q["category"] == "answerable"), 15),
        ("unanswerable", count(lambda q: q["category"] == "unanswerable"), 5),
        ("hard", count(lambda q: q["category"] == "hard"), 5),
        ("written by hand (human)", count(lambda q: q["author"] == "human"), 8),
        ("synthetic reviewed by hand", count(lambda q: q["author"] == "synthetic" and q["reviewed_by_human"]), 8),
    ]
    print(f"wrote {OUT.relative_to(HERE.parent)}")
    unmet = 0
    for name, have, need in checks:
        ok = have >= need
        unmet += not ok
        print(f"  {'ok  ' if ok else 'TODO'} {name:<38} {have:>3}  (need >= {need})")
    kinds = {k: count(lambda q, k=k: q["hard_kind"] == k) for k in ("paraphrase", "multi_chunk", "batch_b")}
    print(f"       hard by kind: {kinds}")
    return 1 if (args.strict and unmet) else 0


if __name__ == "__main__":
    sys.exit(main())

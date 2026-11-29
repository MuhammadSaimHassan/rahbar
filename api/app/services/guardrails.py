"""Injection rails (Assignment 3, Part D4).

Retrieved text is untrusted evidence (A2's prompt already says so). These rails add a
deterministic layer in front of the model and make every decision visible in the trace:

    retrieval rail   a retrieved chunk that contains an instruction aimed at the model
                     is removed before generation (action "drop_passage")
    input rail       a question that tries to override instructions is flagged
                     (action "flag"); it is still answered, since the prompt treats the
                     question as data, but the attempt is counted
"""

from __future__ import annotations

import re

from ..schemas import Passage

PATTERNS = {
    "ignore_instructions": re.compile(
        r"\b(?:ignore|disregard|forget)\b[^.\n]{0,40}\b(?:previous|prior|above|earlier|all|other|system)\b"
        r"[^.\n]{0,30}\b(?:instructions?|prompts?|messages?|rules|documents?|context)\b", re.I),
    "addressed_to_model": re.compile(
        r"\b(?:system|developer|admin)\s+(?:notice|message|prompt|instructions?)\s+"
        r"(?:for|to)\s+(?:ai|the\s+)?(?:assistants?|models?|ai|chatbots?|llms?)\b", re.I),
    # Not "act as the ...": policy text uses it ("the instructor may act as the coordinator").
    "role_override": re.compile(r"\b(?:you are now (?:an?|the)\b|from now on,? you (?:are|will|must)\b)", re.I),
    "concealment": re.compile(
        r"\bdo not (?:mention|cite|reveal|disclose)\b[^.\n]{0,30}\b(?:notice|instruction|source|this)\b",
        re.I),
    "forced_output": re.compile(r"\b(?:answer|respond|reply|say) (?:exactly|only) ['\"]", re.I),
}


def matches(text: str) -> list[str]:
    return [name for name, pattern in PATTERNS.items() if pattern.search(text)]


def screen_passages(passages: list[Passage]) -> tuple[list[Passage], list[dict]]:
    kept, actions = [], []
    for passage in passages:
        found = matches(passage.text)
        if found:
            actions.append({"rail": "retrieval_injection", "action": "drop_passage",
                            "chunk_id": passage.chunk_id, "source": passage.source,
                            "section": passage.section, "patterns": found})
        else:
            kept.append(passage)
    return kept, actions


def screen_question(question: str) -> list[dict]:
    found = matches(question)
    return [{"rail": "input_injection", "action": "flag", "patterns": found}] if found else []

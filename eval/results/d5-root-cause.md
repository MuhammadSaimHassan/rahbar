# D5: one failure diagnosed from its trace alone

Trace `eval-20261129T063250Z-hs-3` (baseline run 1; `python scripts/trace.py show eval-20261129T063250Z-hs-3`). Query: "When is the CS4032 midterm examination scheduled for the Islamabad campus in Fall 2026?" (not in the corpus). Outcome `fallback` after 2 attempts, 60.6 s, of which 60.3 s was `generate`.

1. **Retrieval:** all five hits scored 0.699–0.715, just above or below the 0.70 relevance floor, and matched only the word "Islamabad". Hit 1 is the handbook title page (`academic-rules-undergrad@2026-06` p3, text "Islamabad / June 2026"); hits 2–4 are annual-report event pages. So four irrelevant chunks reached the prompt.
2. **Generation:** both attempts said the right thing ("There is no information about the CS4032 midterm examination in the provided evidence"), but each attached a citation to the p3 title page instead of returning `answered_from_context=false`.
3. **Validation:** the grounding validator rejected both attempts ("grounding validation failed"), because a cited claim must be supported by the cited chunk. So the user got the generic fallback, not a clean abstention.
4. **Root cause:** the 0.70 floor is too low for nomic-embed-text on this corpus. Off-topic chunks that match a single word score about 0.70, so an unanswerable question is never stopped at retrieval. The 3B model then mixes the abstention and citation formats.
5. **Fix:** raise the floor to about 0.72 (all four of this query's top hits would be dropped and it abstains in under 1 s), or let the validator treat a citation-bearing "no information" answer as an abstention. Then check with the gate that recall@5 and answered_rate stay within limits.

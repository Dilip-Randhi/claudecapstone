# ADR-010: Claude explainer is read-only, evidence-only, grounded, cached, with a deterministic fallback

Source: Final plan v1.0 §14 (ADR 010), §13.3, §16.1.

- **Status:** Accepted (agreed in Final plan v1.0, 11 Dec 2026)
- **Date:** 2026-12-11
- **Owner role:** C

## Context

Purpose: cut the time finance needs to understand a quarantined case, without giving the model authority over a number. Input is only the case's evidence JSON built by our code (no free text from files, which removes the prompt-injection surface). Output is Pydantic-validated JSON. Called only by the API service; no tools, no DB access; the DB role can insert into the cache only.

## Decision

The Claude explainer is read-only, evidence-only, grounded, cached, with a deterministic fallback.

Shows bounded, safe AI use. Numbers always come from deterministic code. The system works fully without the API.

## Alternatives considered (rejected)

Not specified in plan v1.0 (§14 lists none for this ADR).

## Consequences

- Grounding guard: every number in the output must appear in the evidence, else the response is discarded and a per-reason-code template fallback is shown (also used if the API is down, slow (> 20 s), or over budget).
- Cache key = (case, evidence_hash, prompt_version, model); daily budget `EXPLAINER_DAILY_BUDGET_USD`. Models configurable (`EXPLAINER_MODEL_QUICK`, `EXPLAINER_MODEL_DEEP`). UI labels it "AI explanation · advisory".
- The explainer can still be wrong; it is advisory, not authoritative (§22.2).

## Related

FR15 (AC1–AC4); scenarios S05, S11, S14; T22; ADR-003.

## Links

Plan §13.3, §16.1, §22.3.

# Close Evidence Room

An offline reference evaluator for accounting teams who want to test period-close dependency and sign-off controls. It never posts a journal entry, closes a ledger, or certifies an audit.

Python 3.11+, no runtime packages.

```sh
python -m close_evidence_room examples/fictional-close.json
python -m unittest discover -s tests -v
```

Install with `python -m pip install .` and use `close-evidence-room examples/fictional-close.json`. The fixture has two purely fictional control tasks: a bank check and a dependent close checklist. Both have bound reviewer records and return `approved_preview`; nevertheless `close_authorized` is always false.

## Snapshot contract

The example defines the whole format. Period dates are canonical ISO dates in a half-open interval. A plan version and each opaque identifier are explicit. Actor IDs have one role, preparer or reviewer. Each control requires a declared preparer, dependency IDs and at least one required evidence ID. Graphs must be acyclic; unknown or duplicate references are rejected. Evidence is scoped to task + evidence ID. Evidence is a small nonempty UTF-8 string with a declared lowercase SHA-256. This version tests text evidence only; no filesystem or external document access. Missing evidence and mismatched hashes block the control and all dependents.

For a fully evidenced task with approved dependencies the tool computes a binding hash. It covers period, plan version, task ID, preparer, evidence IDs+hashes and dependency IDs+approval hashes. Canonical encoding is JSON sorted by key, ASCII escaped, separators comma and colon, SHA-256 over the resulting ASCII bytes. A reviewer record supplies task ID, distinct permitted reviewer ID and that exact binding hash. An approval hash additionally binds the reviewer ID. Thus even a correctly rehashed new evidence payload invalidates the previous sign-off; replacing that sign-off or its reviewer invalidates downstream approvals. See `evaluate(snapshot)` for programmatic usage, and the fixture for known-answer input.

Outputs include flags, task IDs, computed hashes, missing and tampered evidence IDs, blocked dependencies; no content is emitted. States: blocked, awaiting_review, invalid_reviewer, stale_approval, approved_preview. Exit 0 means evaluated; not that controls are complete. Invalid schema, including cyclic graph, duplicate keys, malformed hash or date, yields exit 2 and no decision JSON. Limits: 1000 rows per array, 100 KB per evidence text, 4 MB CLI input. This is a pure batch evaluator with deterministic task ordering.

## Scope limits

All inputs and examples must remain fictional. Caller must authenticate actor roles, independently verify evidence provenance, scope, completeness, plan version and period, and capture approval with a trusted system. Hashes detect changes relative to supplied digests, not falsification by a caller able to rewrite the entire snapshot. No signatures, journal posting, ledger lock, audit opinion, retention, storage, identity provider, workflow service, approval capture or concurrency. A host needs immutable records, authenticated authorization and an atomic recheck before closing a real period. This is a technical preview only; no compliance assurance.

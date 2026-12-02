# Continuity Evidence Layer

## Upstream

This Skill adapts the operating model of [Continuity](https://github.com/yourhoneypomelo-cell/Continuity), an MIT-licensed file-based continuity framework for long-running agent projects.

Continuity is not a scientific-paper extractor. Its useful contribution here is the control plane around the extraction work:

- durable requirements and task state;
- acceptance evidence rather than prose claims;
- freshness checks when source bytes change;
- resumable handoffs after interruption;
- delivery receipts bound to exact output bytes.

The upstream runtime is not bundled. This repository implements a small, domain-specific evidence layer so the submission remains within the contest limits of 50 text files, 500 KB per file and 2 MB total.

## How It Operates Here

The execution state is written to `/app/work/continuity_state.json`. It contains:

| Section | Purpose |
|---|---|
| `requirements` | The four stable requirements: read real inputs, bind evidence, invalidate stale evidence, save an honest checkpoint. |
| `tasks` | Prepare, author, validate and finalize states with machine-readable acceptance evidence. |
| `inputs` / `sources` | Case, task and source paths with their recorded SHA-256 values. |
| `checkpoint` | Draft snapshot, completed assertion IDs, accepted IDs and the next recovery action. |
| `validation_gate` | Draft, validation report and validated-claim hashes that must agree at finalization. |
| `output_receipt` | Exact `result.json` hash and the external receipt path. |
| `handoff` | Last safe stop point, next action and current risks. |

## Work Cycle

```text
prepare -> author -> checkpoint -> validate -> finalize -> verify receipt
```

The scripts update the state without requiring a separate database:

1. `prepare_case.py` registers input hashes, source hashes and evidence units.
2. `continuity_ledger.py checkpoint` snapshots an incomplete draft and records completed assertions.
3. `validate_nanopubs.py` rejects stale source bytes, duplicate assertion IDs and mismatched explicit locators. It then records a passing or blocked validation gate.
4. `finalize_result.py` checks the gate and writes `result.json`.
5. `continuity_receipt.json` binds the exact result bytes with SHA-256.
6. `continuity_ledger.py verify` detects any later result change.

## Resume After Interruption

```bash
PYTHON_BIN="$(command -v python3 || command -v python)"
"$PYTHON_BIN" "$SKILL_DIR/scripts/continuity_ledger.py" status --work /app/work
```

The status output reports completed and accepted assertions, stale inputs, the validation gate and the next action. The snapshot under `/app/work/checkpoints/` can be compared with the current draft without treating generated files as source material.

## Freshness Rule

An earlier validation is invalid when any of the following changes:

- `case.json`;
- `task.md`;
- a source file's SHA-256;
- `draft_result.json`;
- `validation.json`;
- `validated_claims.json`.

Changing a hash does not prove the scientific interpretation is correct. It only proves that the old mechanical evidence should not be silently reused.

## Boundary

Continuity controls state and provenance. It does not decide scientific truth, relation semantics or sufficiency. Those remain explicit semantic-review items in the result.

#!/usr/bin/env python3
"""Persist evidence freshness, resumable checkpoints and delivery receipts."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Iterable

from nanopub_common import (
    compact_text,
    load_json,
    sha256_file,
    sha256_text,
    stable_id,
    utc_now,
    write_json,
)


STATE_SCHEMA = "continuity-evidence-state/1.0"
RECEIPT_SCHEMA = "continuity-result-receipt/1.0"
STATE_FILE = "continuity_state.json"
RECEIPT_FILE = "continuity_receipt.json"


def _path_record(path: str | Path | None, root: Path | None = None) -> dict[str, Any]:
    if path in (None, ""):
        return {"path": None, "exists": False, "sha256": None, "size": None}
    resolved = Path(path).expanduser().resolve()
    record: dict[str, Any] = {
        "path": str(resolved),
        "relative_path": None,
        "exists": resolved.is_file(),
        "sha256": None,
        "size": None,
    }
    if root is not None:
        try:
            record["relative_path"] = resolved.relative_to(root.resolve()).as_posix()
        except ValueError:
            record["relative_path"] = str(resolved)
    if record["exists"]:
        record["sha256"] = sha256_file(resolved)
        record["size"] = resolved.stat().st_size
    return record


def _input_records(manifest: dict[str, Any]) -> dict[str, Any]:
    return {
        "case": _path_record(manifest.get("case_path")),
        "task": _path_record(manifest.get("task_path")),
    }


def _source_records(sources: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for source in sources:
        record = _path_record(source.get("path"))
        record.update(
            {
                "source_id": source.get("source_id"),
                "kind": source.get("kind"),
                "role": source.get("role"),
                "relative_path": source.get("relative_path"),
                "recorded_sha256": source.get("sha256"),
                "pages": len(source.get("pages", [])),
                "needs_ocr_pages": [
                    page.get("page")
                    for page in source.get("pages", [])
                    if page.get("needs_ocr")
                ],
            }
        )
        records.append(record)
    records.sort(key=lambda item: str(item.get("source_id") or ""))
    return records


def _tuple_fingerprint(records: Iterable[dict[str, Any]]) -> str:
    payload = [
        {
            "id": item.get("source_id") or item.get("id") or item.get("path"),
            "path": item.get("relative_path") or item.get("path"),
            "sha256": item.get("recorded_sha256") or item.get("sha256"),
        }
        for item in records
    ]
    return sha256_text(json.dumps(payload, ensure_ascii=False, sort_keys=True))


def _state_path(work: str | Path) -> Path:
    return Path(work).expanduser().resolve() / STATE_FILE


def load_state(work: str | Path) -> dict[str, Any]:
    path = _state_path(work)
    if not path.is_file():
        return {}
    state = load_json(path)
    return state if isinstance(state, dict) else {}


def _task_template() -> list[dict[str, Any]]:
    return [
        {
            "id": "T1",
            "title": "Register actual inputs and stable evidence units",
            "status": "pending",
            "acceptance": "case, task and source hashes registered; evidence units written",
            "evidence": {},
        },
        {
            "id": "T2",
            "title": "Author atomic assertions and bind evidence",
            "status": "pending",
            "acceptance": "draft contains at least one assertion with a checkpoint",
            "evidence": {},
        },
        {
            "id": "T3",
            "title": "Validate locators, semantics guards and freshness",
            "status": "pending",
            "acceptance": "validation has zero errors on the current draft and sources",
            "evidence": {},
        },
        {
            "id": "T4",
            "title": "Finalize output and bind a delivery receipt",
            "status": "pending",
            "acceptance": "result hash matches the external continuity receipt",
            "evidence": {},
        },
    ]


def initialize_state(
    work: str | Path,
    manifest: dict[str, Any],
    sources: list[dict[str, Any]],
    units: list[dict[str, Any]],
) -> dict[str, Any]:
    work = Path(work).expanduser().resolve()
    old = load_state(work)
    revision = int(old.get("revision") or 0) + 1
    inputs = _input_records(manifest)
    source_records = _source_records(sources)
    source_fingerprint = _tuple_fingerprint(source_records)
    tasks = _task_template()
    tasks[0]["status"] = "done"
    tasks[0]["evidence"] = {
        "case_sha256": inputs["case"].get("sha256"),
        "task_sha256": inputs["task"].get("sha256"),
        "source_count": len(source_records),
        "source_fingerprint": source_fingerprint,
        "evidence_unit_count": len(units),
    }
    state = {
        "schema_version": STATE_SCHEMA,
        "case_id": manifest.get("case_id"),
        "revision": revision,
        "initialized_at": utc_now(),
        "updated_at": utc_now(),
        "requirements": [
            {
                "id": "R1",
                "status": "active",
                "text": "Read the actual case, task and source files before answering.",
                "owner": "prepare_case.py",
            },
            {
                "id": "R2",
                "status": "active",
                "text": "Keep assertion, evidence, source and locator identifiers traceable.",
                "owner": "validate_nanopubs.py",
            },
            {
                "id": "R3",
                "status": "active",
                "text": "Invalidate evidence when an input, source or draft changes.",
                "owner": "continuity_ledger.py",
            },
            {
                "id": "R4",
                "status": "active",
                "text": "Write an honest partial result and a resumable checkpoint.",
                "owner": "continuity_ledger.py",
            },
        ],
        "features": [
            {"id": "F1", "status": "shipped", "text": "Atomic assertion and evidence binding."},
            {"id": "F2", "status": "shipped", "text": "Source hash and freshness gate."},
            {"id": "F3", "status": "shipped", "text": "Resumable draft checkpoint."},
            {"id": "F4", "status": "shipped", "text": "Independent result delivery receipt."},
        ],
        "tasks": tasks,
        "architecture": {
            "input_of_truth": ["case.json", "task.md", "declared source files"],
            "working_state": [STATE_FILE, "draft_result.json", "validation.json"],
            "output_of_truth": ["result.json", "evidence_ledger.jsonl", RECEIPT_FILE],
            "state_rule": "One fact has one owner; generated files never become source material.",
        },
        "design": {
            "identifier_rule": "IDs are stable and are never silently reused for different content.",
            "freshness_rule": "A source or draft hash change invalidates earlier acceptance.",
            "resume_rule": "Every validation run snapshots the draft and records completed claims.",
            "receipt_rule": "The external receipt binds the exact result.json bytes by SHA-256.",
        },
        "inputs": inputs,
        "source_fingerprint": source_fingerprint,
        "sources": source_records,
        "checkpoint": None,
        "validation_gate": {"status": "pending"},
        "output_receipt": None,
        "handoff": {
            "stop_point": "Inputs and evidence units are ready.",
            "next_action": "Read the actual materials and author draft_result.json.",
            "risks": [
                item
                for item in manifest.get("warnings", [])
                if item in {"ocr_required_for_some_pages", "no_materials_found"}
            ],
        },
    }
    write_json(_state_path(work), state)
    return state


def freshness_report(work: str | Path) -> dict[str, Any]:
    state = load_state(work)
    issues: list[dict[str, Any]] = []
    if not state:
        return {
            "status": "missing",
            "checked_at": utc_now(),
            "issues": [{"code": "continuity_state_missing", "message": "Run prepare_case.py first."}],
            "source_fingerprint": None,
        }

    for name in ("case", "task"):
        expected = (state.get("inputs") or {}).get(name) or {}
        actual = _path_record(expected.get("path"))
        if not expected.get("exists"):
            continue
        if not actual.get("exists"):
            issues.append(
                {
                    "code": f"{name}_file_missing",
                    "name": name,
                    "path": expected.get("path"),
                }
            )
        elif actual.get("sha256") != expected.get("sha256"):
            issues.append(
                {
                    "code": f"{name}_file_changed",
                    "name": name,
                    "path": expected.get("path"),
                    "expected_sha256": expected.get("sha256"),
                    "actual_sha256": actual.get("sha256"),
                }
            )

    actual_sources: list[dict[str, Any]] = []
    for expected in state.get("sources", []):
        actual = _path_record(expected.get("path"))
        actual.update(
            {
                "source_id": expected.get("source_id"),
                "relative_path": expected.get("relative_path"),
                "expected_sha256": expected.get("recorded_sha256"),
            }
        )
        actual_sources.append(actual)
        if not actual.get("exists"):
            issues.append(
                {
                    "code": "source_file_missing",
                    "source_id": expected.get("source_id"),
                    "path": expected.get("path"),
                }
            )
        elif actual.get("sha256") != expected.get("recorded_sha256"):
            issues.append(
                {
                    "code": "source_file_changed",
                    "source_id": expected.get("source_id"),
                    "path": expected.get("path"),
                    "expected_sha256": expected.get("recorded_sha256"),
                    "actual_sha256": actual.get("sha256"),
                }
            )

    current_fingerprint = _tuple_fingerprint(actual_sources)
    if current_fingerprint != state.get("source_fingerprint"):
        issues.append(
            {
                "code": "source_fingerprint_changed",
                "expected": state.get("source_fingerprint"),
                "actual": current_fingerprint,
            }
        )
    return {
        "status": "fresh" if not issues else "stale",
        "checked_at": utc_now(),
        "issues": issues,
        "source_fingerprint": state.get("source_fingerprint"),
        "current_source_fingerprint": current_fingerprint,
    }


def checkpoint_entries(
    claims: list[dict[str, Any]], verified: bool, global_errors: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for claim in claims:
        assertion = claim.get("assertion") if isinstance(claim.get("assertion"), dict) else {}
        claim_text = compact_text(assertion.get("text") or claim.get("claim") or claim.get("text"))
        subject = assertion.get("subject") if isinstance(assertion.get("subject"), dict) else {}
        obj = assertion.get("object") if isinstance(assertion.get("object"), dict) else {}
        relation = compact_text(assertion.get("relation") or claim.get("relation"))
        nanopub_id = compact_text(claim.get("nanopub_id") or claim.get("claim_id"))
        if not nanopub_id:
            nanopub_id = stable_id(
                "np",
                "|".join(
                    [
                        claim_text,
                        compact_text(subject.get("name") or subject),
                        relation,
                        compact_text(obj.get("name") or obj),
                    ]
                ),
            )
        local_errors = (
            claim.get("validation", {}).get("errors", [])
            if isinstance(claim.get("validation"), dict)
            else []
        )
        evidence = [item for item in claim.get("evidence", []) if isinstance(item, dict)]
        evidence_ids = [
            compact_text(item.get("evidence_id"))
            or stable_id(
                "ev",
                "|".join(
                    [
                        nanopub_id,
                        compact_text(item.get("source_id")),
                        str(item.get("page")),
                        str(item.get("char_start")),
                        str(item.get("char_end")),
                    ]
                ),
            )
            for item in evidence
        ]
        if local_errors:
            status = "invalid"
        elif verified and not global_errors:
            status = "verified"
        else:
            status = "drafted"
        entries.append(
            {
                "nanopub_id": nanopub_id,
                "assertion_sha256": sha256_text(claim_text),
                "relation": relation,
                "status": status,
                "evidence_ids": evidence_ids,
                "source_ids": sorted(
                    {
                        compact_text(item.get("source_id"))
                        for item in evidence
                        if compact_text(item.get("source_id"))
                    }
                ),
            }
        )
    return entries


def save_checkpoint(
    work: str | Path,
    draft_path: str | Path,
    claims: list[dict[str, Any]],
    *,
    verified: bool = False,
    global_errors: list[dict[str, Any]] | None = None,
    next_action: str | None = None,
) -> dict[str, Any]:
    work = Path(work).expanduser().resolve()
    draft_path = Path(draft_path).expanduser().resolve()
    state = load_state(work)
    if not state:
        raise FileNotFoundError("continuity state is missing; run prepare_case.py first")
    global_errors = global_errors or []
    entries = checkpoint_entries(claims, verified, global_errors)
    draft_hash = sha256_file(draft_path)
    snapshot_dir = work / "checkpoints"
    snapshot = snapshot_dir / f"r{int(state.get('revision') or 1):04d}-draft-{draft_hash[:10]}.json"
    write_json(snapshot, load_json(draft_path))
    completed = [item["nanopub_id"] for item in entries if item["status"] != "invalid"]
    accepted = [item["nanopub_id"] for item in entries if item["status"] == "verified"]
    checkpoint = {
        "created_at": utc_now(),
        "draft_path": str(draft_path),
        "draft_sha256": draft_hash,
        "snapshot_path": str(snapshot),
        "snapshot_sha256": sha256_file(snapshot),
        "entry_count": len(entries),
        "completed_nanopubs": completed,
        "accepted_nanopubs": accepted,
        "entries": entries,
        "verified": verified,
        "global_error_count": len(global_errors),
        "next_action": next_action or "Run validate_nanopubs.py on the current draft.",
    }
    state["checkpoint"] = checkpoint
    state["updated_at"] = utc_now()
    for task in state.get("tasks", []):
        if task.get("id") == "T2" and entries:
            task["status"] = "done"
            task["evidence"] = {
                "checkpoint_sha256": checkpoint["snapshot_sha256"],
                "completed_nanopubs": completed,
                "accepted_nanopubs": accepted,
            }
        if task.get("id") == "T3":
            task["status"] = "pending"
        if task.get("id") == "T4":
            task["status"] = "pending"
    state["handoff"] = {
        "stop_point": f"Checkpoint saved with {len(completed)} completed and {len(accepted)} accepted assertions.",
        "next_action": checkpoint["next_action"],
        "risks": [item.get("code") for item in global_errors if item.get("code")],
    }
    write_json(_state_path(work), state)
    return checkpoint


def record_validation(
    work: str | Path,
    draft_path: str | Path,
    validation_path: str | Path,
    validated_claims: list[dict[str, Any]],
    validation: dict[str, Any],
    global_errors: list[dict[str, Any]],
) -> dict[str, Any]:
    work = Path(work).expanduser().resolve()
    draft_path = Path(draft_path).expanduser().resolve()
    validation_path = Path(validation_path).expanduser().resolve()
    fresh = freshness_report(work)
    if fresh["status"] == "stale":
        next_action = "Restore the original inputs or rerun prepare_case.py; old evidence is stale."
    elif global_errors:
        next_action = "Fix validation errors, then rerun validate_nanopubs.py."
    else:
        next_action = "Run finalize_result.py to write and receipt the result."
    checkpoint = save_checkpoint(
        work,
        draft_path,
        validated_claims,
        verified=not global_errors,
        global_errors=global_errors,
        next_action=next_action,
    )
    state = load_state(work)
    passed = not global_errors
    gate = {
        "status": "passed" if passed else "blocked",
        "validated_at": validation.get("validated_at"),
        "draft_sha256": sha256_file(draft_path),
        "validation_sha256": sha256_file(validation_path),
        "validated_claims_sha256": sha256_file(work / "validated_claims.json"),
        "source_fingerprint": state.get("source_fingerprint"),
        "claims_count": len(validated_claims),
        "errors_count": len(global_errors),
        "warnings_count": len(validation.get("warnings", [])),
        "checkpoint_sha256": checkpoint.get("snapshot_sha256"),
    }
    state["validation_gate"] = gate
    state["updated_at"] = utc_now()
    for task in state.get("tasks", []):
        if task.get("id") == "T3":
            task["status"] = "done" if passed else "blocked"
            task["evidence"] = gate
        if task.get("id") == "T4":
            task["status"] = "pending"
    state["handoff"] = {
        "stop_point": (
            "Validation passed on the current draft and source fingerprint."
            if passed
            else "Validation is blocked; inspect continuity_state.json and validation.json."
        ),
        "next_action": next_action,
        "risks": [item.get("code") for item in global_errors if item.get("code")],
    }
    write_json(_state_path(work), state)
    return gate


def gate_issues(work: str | Path, draft_path: str | Path, validation_path: str | Path) -> list[dict[str, Any]]:
    work = Path(work).expanduser().resolve()
    state = load_state(work)
    if not state:
        return [{"code": "continuity_state_missing", "message": "Run prepare_case.py first."}]
    issues: list[dict[str, Any]] = []
    fresh = freshness_report(work)
    if fresh["status"] != "fresh":
        issues.extend(fresh.get("issues", []))
    gate = state.get("validation_gate") if isinstance(state.get("validation_gate"), dict) else {}
    if gate.get("status") != "passed":
        issues.append(
            {
                "code": "validation_gate_not_passed",
                "status": gate.get("status"),
                "message": "The current draft has no passing continuity validation gate.",
            }
        )
    current_draft = sha256_file(Path(draft_path).expanduser().resolve())
    if gate.get("draft_sha256") != current_draft:
        issues.append(
            {
                "code": "validation_gate_draft_stale",
                "expected": gate.get("draft_sha256"),
                "actual": current_draft,
            }
        )
    current_validation = sha256_file(Path(validation_path).expanduser().resolve())
    if gate.get("validation_sha256") != current_validation:
        issues.append(
            {
                "code": "validation_gate_report_stale",
                "expected": gate.get("validation_sha256"),
                "actual": current_validation,
            }
        )
    current_claims = sha256_file(work / "validated_claims.json")
    if gate.get("validated_claims_sha256") != current_claims:
        issues.append(
            {
                "code": "validation_gate_claims_stale",
                "expected": gate.get("validated_claims_sha256"),
                "actual": current_claims,
            }
        )
    checkpoint = state.get("checkpoint") if isinstance(state.get("checkpoint"), dict) else {}
    if checkpoint.get("draft_sha256") != current_draft:
        issues.append(
            {
                "code": "checkpoint_draft_stale",
                "expected": checkpoint.get("draft_sha256"),
                "actual": current_draft,
            }
        )
    return issues


def continuity_summary(work: str | Path, out_path: str | Path | None = None) -> dict[str, Any]:
    work = Path(work).expanduser().resolve()
    state = load_state(work)
    fresh = freshness_report(work)
    checkpoint = state.get("checkpoint") if isinstance(state.get("checkpoint"), dict) else {}
    gate = state.get("validation_gate") if isinstance(state.get("validation_gate"), dict) else {}
    receipt_path = (
        Path(out_path).expanduser().resolve().parent / RECEIPT_FILE
        if out_path is not None
        else (state.get("output_receipt") or {}).get("path")
    )
    return {
        "schema_version": STATE_SCHEMA,
        "state_path": str(_state_path(work)),
        "state_revision": state.get("revision"),
        "task_status": {
            item.get("id"): item.get("status")
            for item in state.get("tasks", [])
            if isinstance(item, dict)
        },
        "freshness": fresh.get("status"),
        "source_fingerprint": state.get("source_fingerprint"),
        "checkpoint": {
            "snapshot_path": checkpoint.get("snapshot_path"),
            "draft_sha256": checkpoint.get("draft_sha256"),
            "completed_nanopubs": checkpoint.get("completed_nanopubs", []),
            "accepted_nanopubs": checkpoint.get("accepted_nanopubs", []),
        },
        "validation_gate": {
            "status": gate.get("status"),
            "draft_sha256": gate.get("draft_sha256"),
            "validation_sha256": gate.get("validation_sha256"),
        },
        "receipt_path": str(receipt_path) if receipt_path else None,
        "next_action": (state.get("handoff") or {}).get("next_action"),
    }


def record_delivery(
    work: str | Path,
    result_path: str | Path,
    validation_path: str | Path,
    receipt_path: str | Path | None = None,
) -> dict[str, Any]:
    work = Path(work).expanduser().resolve()
    result_path = Path(result_path).expanduser().resolve()
    validation_path = Path(validation_path).expanduser().resolve()
    receipt_path = (
        Path(receipt_path).expanduser().resolve()
        if receipt_path is not None
        else result_path.parent / RECEIPT_FILE
    )
    state = load_state(work)
    if not state:
        raise FileNotFoundError("continuity state is missing; run prepare_case.py first")
    result_record = _path_record(result_path)
    result = load_json(result_path)
    receipt = {
        "schema_version": RECEIPT_SCHEMA,
        "created_at": utc_now(),
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "result": result_record,
        "validation": _path_record(validation_path),
        "state": _path_record(_state_path(work)),
        "state_revision": state.get("revision"),
        "source_fingerprint": state.get("source_fingerprint"),
        "task_status": {
            item.get("id"): item.get("status")
            for item in state.get("tasks", [])
            if isinstance(item, dict)
        },
        "gate": state.get("validation_gate"),
        "evidence_ledger": _path_record(result_path.parent / "evidence_ledger.jsonl"),
        "evidence_table": _path_record(result_path.parent / "evidence_table.csv"),
    }
    write_json(receipt_path, receipt)
    receipt_record = _path_record(receipt_path)
    state["output_receipt"] = {
        "path": str(receipt_path),
        "sha256": receipt_record.get("sha256"),
        "result_sha256": result_record.get("sha256"),
        "created_at": receipt["created_at"],
    }
    state["updated_at"] = utc_now()
    for task in state.get("tasks", []):
        if task.get("id") == "T4":
            task["status"] = "done"
            task["evidence"] = {
                "receipt_sha256": receipt_record.get("sha256"),
                "result_sha256": result_record.get("sha256"),
            }
    state["handoff"] = {
        "stop_point": "Result and external receipt are complete and hash-bound.",
        "next_action": "Inspect result.json, then submit only after user confirmation.",
        "risks": [],
    }
    write_json(_state_path(work), state)
    return receipt


def verify_receipt(receipt_path: str | Path, result_path: str | Path | None = None) -> dict[str, Any]:
    receipt_path = Path(receipt_path).expanduser().resolve()
    receipt = load_json(receipt_path)
    recorded = receipt.get("result") if isinstance(receipt.get("result"), dict) else {}
    candidate = Path(result_path).expanduser().resolve() if result_path else Path(recorded.get("path") or "")
    issues: list[dict[str, Any]] = []
    if not candidate.is_file():
        issues.append({"code": "result_missing", "path": str(candidate)})
    else:
        actual = sha256_file(candidate)
        if actual != recorded.get("sha256"):
            issues.append(
                {
                    "code": "result_receipt_mismatch",
                    "expected_sha256": recorded.get("sha256"),
                    "actual_sha256": actual,
                }
            )
    return {
        "status": "verified" if not issues else "mismatch",
        "receipt_path": str(receipt_path),
        "result_path": str(candidate),
        "issues": issues,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="action", required=True)

    status = subparsers.add_parser("status", help="Show checkpoint, freshness and next action")
    status.add_argument("--work", default="/app/work")

    checkpoint = subparsers.add_parser("checkpoint", help="Snapshot a draft and record completed assertions")
    checkpoint.add_argument("--work", default="/app/work")
    checkpoint.add_argument("--draft", required=True)

    verify = subparsers.add_parser("verify", help="Verify that result.json still matches its receipt")
    verify.add_argument("--receipt", required=True)
    verify.add_argument("--result", default=None)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.action == "checkpoint":
        draft_path = Path(args.draft).expanduser().resolve()
        draft = load_json(draft_path)
        raw_claims = draft.get("nanopublications") or draft.get("claims") or []
        claims = [item for item in raw_claims if isinstance(item, dict)]
        checkpoint = save_checkpoint(
            args.work,
            draft_path,
            claims,
            verified=False,
            global_errors=[],
            next_action="Run validate_nanopubs.py on the current draft.",
        )
        print(json.dumps(checkpoint, ensure_ascii=False, indent=2))
        return 0
    if args.action == "verify":
        report = verify_receipt(args.receipt, args.result)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["status"] == "verified" else 1

    state = load_state(args.work)
    if not state:
        print(
            json.dumps(
                {"status": "missing", "message": "Run prepare_case.py first."},
                ensure_ascii=False,
                indent=2,
            )
        )
        return 2
    fresh = freshness_report(args.work)
    checkpoint = state.get("checkpoint") if isinstance(state.get("checkpoint"), dict) else {}
    receipt = state.get("output_receipt") if isinstance(state.get("output_receipt"), dict) else {}
    verification = None
    if receipt.get("path") and Path(receipt["path"]).is_file():
        verification = verify_receipt(receipt["path"])
    report = {
        "case_id": state.get("case_id"),
        "revision": state.get("revision"),
        "tasks": {
            item.get("id"): item.get("status")
            for item in state.get("tasks", [])
            if isinstance(item, dict)
        },
        "freshness": fresh,
        "checkpoint": {
            "path": checkpoint.get("snapshot_path"),
            "completed_nanopubs": checkpoint.get("completed_nanopubs", []),
            "accepted_nanopubs": checkpoint.get("accepted_nanopubs", []),
        },
        "validation_gate": state.get("validation_gate"),
        "receipt": verification,
        "handoff": state.get("handoff"),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    stale = fresh.get("status") != "fresh"
    receipt_mismatch = bool(verification and verification.get("status") != "verified")
    return 1 if stale or receipt_mismatch else 0


if __name__ == "__main__":
    raise SystemExit(main())

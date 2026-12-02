#!/usr/bin/env python3
"""Exercise freshness, checkpoints, unique IDs and result/evidence receipts."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


SCRIPT_DIR = Path(__file__).resolve().parent
SOURCE_TEXT = (
    "In mice, Treatment X reduced biomarker Y relative to vehicle after 24 h.\n\n"
    "Treatment X was associated with lower biomarker Z after 24 h.\n"
)
RATIONALE = (
    "The quoted sentence contains the intervention, direction, outcome and scope needed for review."
)


def run(script: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, "-B", str(SCRIPT_DIR / script), *arguments],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def fixture(root: Path, name: str) -> tuple[Path, Path, Path, dict[str, Any]]:
    input_root = root / name / "input"
    work = root / name / "work"
    output = root / name / "output"
    input_root.mkdir(parents=True)
    work.mkdir()
    output.mkdir()
    (input_root / "paper.txt").write_text(SOURCE_TEXT, encoding="utf-8")
    case = {
        "case_id": f"continuity-{name}",
        "question": "Which evidence-bound changes were reported?",
        "materials": [{"role": "paper", "path": "paper.txt"}],
        "metadata": {
            "title": "Synthetic continuity fixture",
            "authors": ["Continuity Fixture"],
            "year": 2026,
            "version": "synthetic-v1",
        },
        "output_contract": {
            "required": ["case_id", "status", "nanopublications", "unresolved", "answers"],
            "properties": {
                "answers": {"type": "array"},
                "nanopublications": {"type": "array"},
            },
        },
    }
    case_path = input_root / "case.json"
    write_json(case_path, case)
    (input_root / "task.md").write_text(
        "Return atomic assertions with byte-traceable evidence.\n", encoding="utf-8"
    )
    prepared = run(
        "prepare_case.py",
        "--case",
        str(case_path),
        "--input-root",
        str(input_root),
        "--work",
        str(work),
    )
    if prepared.returncode != 0:
        raise AssertionError(prepared.stdout + prepared.stderr)
    return input_root, work, output, case


def claim(
    text: str = "Treatment X reduced biomarker Y in mice after 24 h.",
    quote: str = "In mice, Treatment X reduced biomarker Y relative to vehicle after 24 h.",
) -> dict[str, Any]:
    return {
        "assertion": {
            "text": text,
            "subject": {"name": "treatment X", "type": "intervention"},
            "relation": "decreases",
            "object": {"name": "biomarker Y", "type": "measurement"},
            "claim_type": "empirical",
            "polarity": "supports",
            "conditions": ["in mice", "after 24 h"],
            "quantifiers": [],
        },
        "evidence": [
            {
                "quote": quote,
                "source_id": "src01",
                "relation_to_claim": "direct_support",
                "minimality": "minimal",
                "sufficiency_rationale": RATIONALE,
            }
        ],
    }


def draft(case: dict[str, Any], claims: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "case_id": case["case_id"],
        "status": "success",
        "status_reason": "Synthetic continuity fixture completed.",
        "task_result": {"answer": "An evidence-bound change is reported."},
        "contract_fields": {
            "answers": [{"question": case["question"], "answer": "Biomarker Y decreased."}]
        },
        "nanopublications": claims,
        "unresolved": [],
        "conflicts": [],
        "change_log": [{"at": "2026-01-01T00:00:00+00:00", "action": "fixture"}],
    }


def validate(work: Path, draft_path: Path) -> subprocess.CompletedProcess[str]:
    return run(
        "validate_nanopubs.py",
        "--draft",
        str(draft_path),
        "--work",
        str(work),
        "--strict",
    )


def main() -> int:
    checks: list[str] = []
    with tempfile.TemporaryDirectory(prefix="nanopub-continuity-") as temporary:
        root = Path(temporary)

        _, work, output, case = fixture(root, "receipt")
        draft_path = work / "draft_result.json"
        write_json(draft_path, draft(case, [claim()]))
        validated = validate(work, draft_path)
        assert validated.returncode == 0, validated.stdout + validated.stderr
        finalized = run(
            "finalize_result.py",
            "--draft",
            str(draft_path),
            "--work",
            str(work),
            "--out",
            str(output / "result.json"),
        )
        assert finalized.returncode == 0, finalized.stdout + finalized.stderr
        result = read_json(output / "result.json")
        receipt_path = output / "continuity_receipt.json"
        assert receipt_path.is_file()
        assert result["continuity"]["task_status"]["T3"] == "done"
        assert result["continuity"]["task_status"]["T4"] == "done"
        assert result["continuity"]["freshness"] == "fresh"
        verified = run(
            "continuity_ledger.py",
            "verify",
            "--receipt",
            str(receipt_path),
        )
        assert verified.returncode == 0, verified.stdout + verified.stderr
        with (output / "result.json").open("a", encoding="utf-8") as handle:
            handle.write("\n")
        tampered = run(
            "continuity_ledger.py",
            "verify",
            "--receipt",
            str(receipt_path),
        )
        assert tampered.returncode == 1
        assert "result_receipt_mismatch" in tampered.stdout
        checks.append("delivery_receipt_detects_result_change")

        _, work_locator, _, case_locator = fixture(root, "locator")
        locator_claim = claim()
        locator_claim["evidence"][0]["char_start"] = 999
        locator_path = work_locator / "draft_result.json"
        write_json(locator_path, draft(case_locator, [locator_claim]))
        locator_validation = validate(work_locator, locator_path)
        assert locator_validation.returncode != 0
        locator_report = read_json(work_locator / "validation.json")
        assert any(
            item.get("code") == "explicit_char_start_locator_mismatch"
            for item in locator_report["errors"]
        )
        checks.append("explicit_locator_mismatch_rejected")

        input_drift, work_drift, _, case_drift = fixture(root, "source-drift")
        drift_path = work_drift / "draft_result.json"
        write_json(drift_path, draft(case_drift, [claim()]))
        (input_drift / "paper.txt").write_text(SOURCE_TEXT + "\nSource changed.\n", encoding="utf-8")
        drift_validation = validate(work_drift, drift_path)
        assert drift_validation.returncode != 0
        drift_report = read_json(work_drift / "validation.json")
        assert any(item.get("code") == "source_file_changed" for item in drift_report["errors"])
        checks.append("source_change_invalidates_evidence")

        _, work_resume, _, case_resume = fixture(root, "resume")
        bad = claim(quote="This quote is absent from the supplied paper.")
        resume_path = work_resume / "draft_result.json"
        write_json(resume_path, draft(case_resume, [claim(), bad]))
        resume_validation = validate(work_resume, resume_path)
        assert resume_validation.returncode != 0
        state = read_json(work_resume / "continuity_state.json")
        assert len(state["checkpoint"]["completed_nanopubs"]) == 1
        assert state["validation_gate"]["status"] == "blocked"
        status = run("continuity_ledger.py", "status", "--work", str(work_resume))
        assert status.returncode == 0, status.stdout + status.stderr
        status_report = json.loads(status.stdout)
        assert len(status_report["checkpoint"]["completed_nanopubs"]) == 1
        checks.append("checkpoint_resumes_completed_assertions")

        _, work_duplicate, _, case_duplicate = fixture(root, "duplicate-id")
        first = claim()
        second = claim(text="Treatment X lowered biomarker Y in mice after 24 h.")
        first["nanopub_id"] = "np-fixed-duplicate"
        second["nanopub_id"] = "np-fixed-duplicate"
        duplicate_path = work_duplicate / "draft_result.json"
        write_json(duplicate_path, draft(case_duplicate, [first, second]))
        duplicate_validation = validate(work_duplicate, duplicate_path)
        assert duplicate_validation.returncode != 0
        duplicate_report = read_json(work_duplicate / "validation.json")
        assert any(item.get("code") == "duplicate_nanopub_id" for item in duplicate_report["errors"])
        checks.append("duplicate_assertion_id_rejected")

        input_missing, work_missing, output_missing, case_missing = fixture(root, "missing-source")
        missing_draft = draft(case_missing, [claim()])
        missing_draft["contract_fields"] = {}
        missing_path = work_missing / "draft_result.json"
        write_json(missing_path, missing_draft)
        (input_missing / "paper.txt").unlink()
        missing_validation = validate(work_missing, missing_path)
        assert missing_validation.returncode != 0
        missing_report = read_json(work_missing / "validation.json")
        assert any(item.get("code") == "source_file_missing" for item in missing_report["errors"])
        missing_final = run(
            "finalize_result.py",
            "--draft",
            str(missing_path),
            "--work",
            str(work_missing),
            "--out",
            str(output_missing / "result.json"),
        )
        assert missing_final.returncode == 1
        missing_result = read_json(output_missing / "result.json")
        assert missing_result["status"] == "partial"
        assert missing_result["contract_validation"]["status"] == "failed"
        checks.append("missing_source_and_contract_stay_partial")

        _, work_empty, output_empty, case_empty = fixture(root, "empty")
        empty_path = work_empty / "draft_result.json"
        write_json(empty_path, draft(case_empty, []))
        empty_validation = validate(work_empty, empty_path)
        assert empty_validation.returncode != 0
        empty_report = read_json(work_empty / "validation.json")
        assert any(item.get("code") == "no_nanopublications" for item in empty_report["errors"])
        empty_final = run(
            "finalize_result.py",
            "--draft",
            str(empty_path),
            "--work",
            str(work_empty),
            "--out",
            str(output_empty / "result.json"),
        )
        assert empty_final.returncode == 1
        empty_result = read_json(output_empty / "result.json")
        assert empty_result["status"] == "partial"
        assert (output_empty / "continuity_receipt.json").is_file()
        checks.append("empty_or_incomplete_stays_partial")

    print(json.dumps({"status": "PASS", "checks": checks, "count": len(checks)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from cli.bp import main as bp_main
from engine.acceptance import (
    ACCEPTANCE_RECORD_SCHEMA,
    acceptance_record_id,
    evaluate_all_acceptance,
    issuer_from_env,
)
from engine.evidence import collect_all_evidence, verify_evidence_record
from tests.sdd.helpers import write
from tests.trust_helpers import executable_project

REPO = Path(__file__).resolve().parents[2]


def run_bp(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = bp_main(list(argv))
    return code, out.getvalue(), err.getvalue()


DOCS_SPEC = """\
---
feature: 002-docs-feature
title: Docs feature
status: accepted
phase: 1
owner: tester
created: 2026-01-01
updated: 2026-01-01
---
# Feature: Docs feature

## Why

Docs are a governance slice.

## Users

Maintainers.

## User stories

### US-001 — Read docs

As a maintainer, I want the docs to be explicit.

## Requirements

| ID | Requirement | Priority | Story |
|---|---|---|---|
| FR-001 | the docs are complete | must | US-001 |

## Success criteria

| ID | Criterion | How verified |
|---|---|---|
| SC-001 | the docs are reviewable | review |

## Non-goals

- none

## Open questions

None.
"""

DOCS_PLAN = """\
---
feature: 002-docs-feature
spec: spec.md
updated: 2026-01-01
---
# Plan: Docs feature

## Summary

Small docs feature.

## Technical context

Markdown only.

## Constitution check

| Principle | Status | Evidence |
|---|---|---|
| P1 | PASS | spec.md |
| P2 | PASS | validation.md |
"""

DOCS_TASKS = """\
---
feature: 002-docs-feature
updated: 2026-01-01
---
# Tasks: Docs feature

## Tasks

- [x] T001 write the docs (`docs/example.md`) (FR-001)
"""

DOCS_VALIDATION = """\
---
feature: 002-docs-feature
updated: 2026-01-01
---
# Validation: Docs feature

## Strategy

Review only.

## Evidence

| Requirement | Evidence |
|---|---|
| FR-001 | review of `docs/example.md` |

## Success criteria evidence

| Criterion | Evidence |
|---|---|
| SC-001 | review |

## Commands

```bash
bp spec check 002-docs-feature
```
"""


class ContinuousAcceptanceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        executable_project(self.root, status="accepted")
        self.docs = self.root / "specs/002-docs-feature"
        for name, text in (
            ("spec.md", DOCS_SPEC),
            ("plan.md", DOCS_PLAN),
            ("tasks.md", DOCS_TASKS),
            ("validation.md", DOCS_VALIDATION),
        ):
            write(self.docs / name, text)
        write(self.root / "docs/example.md", "docs\n")
        write(self.root / "specs/roadmap.md", """\
---
updated: 2026-01-01
---
# Roadmap

| Phase | Feature | Status |
|---|---|---|
| 1 | 001-demo | accepted |
| 1 | 002-docs-feature | accepted |
""")

    def tearDown(self):
        self.tmp.cleanup()

    def test_record_all_writes_each_accepted_feature_and_stays_fresh(self):
        out_dir = self.root / "evidence-out"
        first = collect_all_evidence(self.root, out_dir=out_dir)
        self.assertTrue(first["ok"], first)
        self.assertEqual(first["summary"]["features"], 2)
        self.assertEqual(first["summary"]["eligible"], 2)
        self.assertEqual(first["summary"]["failed"], 0)

        executable_file = out_dir / "001-demo.json"
        docs_file = out_dir / "002-docs-feature.json"
        self.assertTrue(executable_file.is_file())
        self.assertTrue(docs_file.is_file())

        # Writing one record must not invalidate another because the whole
        # aggregate evidence directory is excluded from candidate identity.
        second = collect_all_evidence(self.root, out_dir=out_dir)
        self.assertTrue(second["ok"], second)
        first_ids = {item["feature"]: item["evidence_id"] for item in first["records"]}
        second_ids = {item["feature"]: item["evidence_id"] for item in second["records"]}
        self.assertEqual(first_ids, second_ids)

        for feature, path in (("001-demo", executable_file), ("002-docs-feature", docs_file)):
            record = json.loads(path.read_text(encoding="utf-8"))
            verification = verify_evidence_record(
                record,
                self.root,
                feature,
                evidence_path=path,
                exclude_paths=[out_dir],
            )
            self.assertTrue(verification.ok, (feature, verification.errors))

    def test_gate_all_accepts_mixed_docs_and_executable_project(self):
        out_dir = self.root / "evidence"
        self.assertTrue(collect_all_evidence(self.root, out_dir=out_dir)["ok"])
        report = evaluate_all_acceptance(self.root, evidence_dir=out_dir)
        self.assertTrue(report["ok"], report)
        self.assertTrue(report["ordinary"])
        self.assertEqual(report["summary"], {
            "features": 2,
            "accepted": 2,
            "accepted_with_exceptions": 0,
            "rejected": 0,
        })
        self.assertEqual(
            {item["kind"] for item in report["features"]},
            {"executable", "docs-only"},
        )

        code, out, err = run_bp(
            "spec", "gate", "--all",
            "--root", str(self.root),
            "--evidence-dir", str(out_dir),
            "--json",
        )
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertTrue(data["ok"])
        self.assertEqual(data["summary"]["features"], 2)

    def test_gate_all_reports_stale_or_rejected_feature(self):
        out_dir = self.root / "evidence"
        write(self.root / "legacy/demo.py", "raise SystemExit(9)\n")
        recorded = collect_all_evidence(self.root, out_dir=out_dir)
        self.assertFalse(recorded["ok"])
        self.assertEqual(recorded["summary"]["features"], 2)
        self.assertEqual(recorded["summary"]["failed"], 1)
        report = evaluate_all_acceptance(self.root, evidence_dir=out_dir)
        self.assertFalse(report["ok"])
        self.assertEqual(report["summary"]["rejected"], 1)
        by_feature = {item["feature"]: item for item in report["features"]}
        self.assertFalse(by_feature["001-demo"]["ok"])
        self.assertTrue(by_feature["001-demo"]["errors"])
        self.assertTrue(by_feature["002-docs-feature"]["ok"])

        code, out, _ = run_bp(
            "spec", "gate", "--all",
            "--root", str(self.root),
            "--evidence-dir", str(out_dir),
            "--json",
        )
        self.assertEqual(code, 1)
        self.assertFalse(json.loads(out)["ok"])

    def test_aggregate_flags_reject_filter_and_preview_options(self):
        out_dir = self.root / "rejected-evidence"
        cases = (
            ("evidence", "record", "--all", "--trace", "TR-0001", "--out-dir", str(out_dir)),
            ("evidence", "record", "--all", "--behavior", "BEH-DEMO-001", "--out-dir", str(out_dir)),
            ("evidence", "record", "--all", "--change", "changes/CHG-1.yaml", "--out-dir", str(out_dir)),
            ("evidence", "record", "--all", "--feature", "001-demo", "--out-dir", str(out_dir)),
            ("spec", "gate", "--all", "001-demo"),
            ("spec", "gate", "--all", "--evidence", "one.json"),
        )
        for argv in cases:
            with self.subTest(argv=argv):
                code, _, err = run_bp(
                    *argv,
                    "--root", str(self.root),
                )
                self.assertEqual(code, 2)
                self.assertIn("error", err)
        self.assertFalse(out_dir.exists())

    def test_gate_all_json_is_compact_and_aggregate(self):
        out_dir = self.root / "evidence"
        self.assertTrue(collect_all_evidence(self.root, out_dir=out_dir)["ok"])
        code, out, err = run_bp(
            "spec", "gate", "--all",
            "--root", str(self.root),
            "--evidence-dir", str(out_dir),
            "--json",
        )
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["scope"], "accepted features")
        self.assertIn("evidence_dir", data)
        self.assertIn("summary", data)
        self.assertIn("authority", data)
        for feature in data["features"]:
            self.assertNotIn("observations", json.dumps(feature))
            self.assertIn("candidate", feature)
            self.assertIn("checks", feature)
            self.assertTrue(feature["kind"] in {"docs-only", "executable"})

    def test_workflow_uses_aggregate_gate(self):
        workflow = (REPO / ".github/workflows/checks.yml").read_text(encoding="utf-8")
        self.assertIn("evidence record --all", workflow)
        self.assertIn("spec gate --all", workflow)
        self.assertIn("--record ledger/acceptance/acceptance.json", workflow)
        self.assertIn("--verify-record ledger/acceptance/acceptance.json", workflow)
        self.assertIn("upload-artifact", workflow)
        self.assertNotIn("spec gate 002-specd-seam", workflow)
        self.assertNotIn("spec gate 003-acceptance-policy", workflow)

    def test_acceptance_record_roundtrip_and_verification(self):
        evidence_dir = self.root / "ledger/evidence"
        record_path = self.root / "ledger/acceptance/acceptance.json"
        self.assertTrue(collect_all_evidence(self.root, out_dir=evidence_dir)["ok"])
        code, out, err = run_bp(
            "spec", "gate", "--all",
            "--root", str(self.root),
            "--evidence-dir", str(evidence_dir),
            "--record", str(record_path),
            "--json",
        )
        self.assertEqual(code, 0, err)
        gate = json.loads(out)
        self.assertTrue(gate["ok"])
        self.assertEqual(gate["acceptance_record"]["path"], "ledger/acceptance/acceptance.json")
        self.assertTrue(record_path.is_file())

        record = json.loads(record_path.read_text(encoding="utf-8"))
        self.assertEqual(record["schema"], ACCEPTANCE_RECORD_SCHEMA)
        self.assertEqual(record["record_id"], acceptance_record_id(record))
        self.assertEqual(record["issuer"]["kind"], "local")
        self.assertTrue(record["decision"]["ok"])
        self.assertTrue(record["decision"]["ordinary"])
        self.assertEqual(record["decision"]["summary"]["features"], 2)
        self.assertEqual(len(record["features"]), 2)
        self.assertIn("host approval", record["authority"])

        code, out, err = run_bp(
            "spec", "gate", "--all",
            "--root", str(self.root),
            "--verify-record", str(record_path),
            "--json",
        )
        self.assertEqual(code, 0, err)
        verified = json.loads(out)
        self.assertTrue(verified["ok"])
        self.assertTrue(verified["ordinary"])
        self.assertEqual(verified["record_id"], record["record_id"])

    def test_acceptance_record_detects_tampering_and_staleness(self):
        evidence_dir = self.root / "ledger/evidence"
        record_path = self.root / "ledger/acceptance/acceptance.json"
        self.assertTrue(collect_all_evidence(self.root, out_dir=evidence_dir)["ok"])
        code, _, err = run_bp(
            "spec", "gate", "--all",
            "--root", str(self.root),
            "--evidence-dir", str(evidence_dir),
            "--record", str(record_path),
            "--json",
        )
        self.assertEqual(code, 0, err)
        record = json.loads(record_path.read_text(encoding="utf-8"))
        record["decision"]["summary"]["accepted"] = 99
        tampered = self.root / "ledger/acceptance/tampered.json"
        write(tampered, json.dumps(record, indent=2, sort_keys=True) + "\n")
        code, out, _ = run_bp(
            "spec", "gate", "--all",
            "--root", str(self.root),
            "--verify-record", str(tampered),
            "--json",
        )
        self.assertEqual(code, 1)
        self.assertTrue(
            any("record_id" in error for error in json.loads(out)["errors"]),
            out,
        )

        # A valid record becomes stale when the candidate changes.
        code, _, err = run_bp(
            "spec", "gate", "--all",
            "--root", str(self.root),
            "--evidence-dir", str(evidence_dir),
            "--record", str(record_path),
            "--json",
        )
        self.assertEqual(code, 0, err)
        write(self.root / "legacy/demo.py", "raise SystemExit(9)\n")
        code, out, _ = run_bp(
            "spec", "gate", "--all",
            "--root", str(self.root),
            "--verify-record", str(record_path),
            "--json",
        )
        self.assertEqual(code, 1)
        data = json.loads(out)
        self.assertFalse(data["ok"])
        self.assertTrue(
            any("candidate" in reason or "fresh" in reason for reason in data["errors"]),
            data,
        )

    def test_failed_gate_record_is_explicitly_rejected(self):
        evidence_dir = self.root / "ledger/evidence"
        record_path = self.root / "ledger/acceptance/rejected.json"
        write(self.root / "legacy/demo.py", "raise SystemExit(9)\n")
        collect_all_evidence(self.root, out_dir=evidence_dir)
        code, out, _ = run_bp(
            "spec", "gate", "--all",
            "--root", str(self.root),
            "--evidence-dir", str(evidence_dir),
            "--record", str(record_path),
            "--json",
        )
        self.assertEqual(code, 1)
        gate = json.loads(out)
        self.assertFalse(gate["ok"])
        record = json.loads(record_path.read_text(encoding="utf-8"))
        self.assertFalse(record["decision"]["ok"])
        self.assertGreaterEqual(record["decision"]["summary"]["rejected"], 1)
        code, out, _ = run_bp(
            "spec", "gate", "--all",
            "--root", str(self.root),
            "--verify-record", str(record_path),
            "--json",
        )
        self.assertEqual(code, 1)
        self.assertFalse(json.loads(out)["ok"])

    def test_ci_issuer_metadata_is_recorded_without_claiming_trust(self):
        local = issuer_from_env({})
        self.assertEqual(local["kind"], "local")
        ci = issuer_from_env({
            "GITHUB_ACTIONS": "true",
            "GITHUB_REPOSITORY": "wy900416/behavior-pack",
            "GITHUB_WORKFLOW": "checks",
            "GITHUB_RUN_ID": "12345",
            "GITHUB_RUN_ATTEMPT": "1",
            "GITHUB_ACTOR": "wy900416",
            "GITHUB_EVENT_NAME": "push",
            "GITHUB_REF": "refs/heads/master",
            "GITHUB_SHA": "a" * 40,
        })
        self.assertEqual(ci["kind"], "ci")
        self.assertEqual(ci["run_id"], "12345")
        self.assertEqual(ci["repository"], "wy900416/behavior-pack")


if __name__ == "__main__":
    unittest.main()

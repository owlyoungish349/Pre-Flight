"""Opt-in paid regression for the real GPT-5.6 Terra endpoint."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from dotenv import load_dotenv

from preflight.engine import AnalysisEngine
from preflight.gpt import OpenAIReviewer
from preflight.loaders import load_inputs

ROOT = Path(__file__).parents[1]
SAMPLE = ROOT / "sample"
load_dotenv(ROOT / ".env")


@pytest.mark.live
@pytest.mark.skipif(
    os.getenv("PREFLIGHT_RUN_LIVE_TESTS") != "1" or not os.getenv("OPENAI_API_KEY"),
    reason="set PREFLIGHT_RUN_LIVE_TESTS=1 and OPENAI_API_KEY to run paid live tests",
)
def test_live_terra_finds_the_hero_scenario() -> None:
    engine = AnalysisEngine(OpenAIReviewer(cache_dir=None))
    inputs = load_inputs(SAMPLE / "plan.json", SAMPLE, SAMPLE / "environment.json")
    report = engine.check(inputs)

    assert report.verdict == "blocked"
    assert len(report.findings) == 3
    assert {(finding.severity, finding.category) for finding in report.findings} == {
        ("blocker", "apply_failure"),
        ("blocker", "quota"),
        ("high", "iam_policy"),
    }
    assert not any("domain" in finding.title.lower() for finding in report.findings)

    original_file = (SAMPLE / "main.tf").read_text(encoding="utf-8")
    run = engine.remediate(inputs, report, "PF-003")
    remediation = run.reanalysis_report.remediation
    assert remediation is not None
    assert remediation.applied_fix_ids == ["PF-003"]
    assert remediation.resolved_finding_ids == ["PF-003"]
    assert set(remediation.still_open_finding_ids) == {"PF-001", "PF-002"}
    assert (SAMPLE / "main.tf").read_text(encoding="utf-8") == original_file

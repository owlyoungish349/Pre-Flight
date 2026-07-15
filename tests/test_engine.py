from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from preflight import cli
from preflight.engine import AnalysisEngine
from preflight.gpt import OpenAIReviewer
from preflight.loaders import AnalysisInputs, load_inputs
from preflight.models import AnalysisReport

ROOT = Path(__file__).parents[1]
SAMPLE = ROOT / "sample"


def report_data(*, verified: bool) -> dict:
    return {
        "analysis_id": "hero-scenario",
        "generated_at": "2026-07-15T12:00:00Z",
        "verdict": "blocked",
        "summary": {
            "headline": "Two apply failures and one high-risk IAM violation block merge.",
            "counts": {"blocker": 2, "high": 1, "medium": 0, "low": 0, "info": 0},
        },
        "findings": [
            {
                "id": "PF-001",
                "title": "Grant the deployer network-create permissions",
                "severity": "blocker",
                "category": "apply_failure",
                "resource_address": "google_compute_network.core, google_compute_subnetwork.app",
                "explanation": (
                    "The deployer roles do not include compute.networks.create or "
                    "compute.subnetworks.create, so both network creates will fail."
                ),
                "predicted_apply_error": (
                    "403 Permission denied on compute.networks.create and "
                    "compute.subnetworks.create"
                ),
                "evidence": {
                    "plan_ref": "google_compute_network.core; google_compute_subnetwork.app",
                    "config_ref": "main.tf networking resources",
                    "context_ref": (
                        "deploying_service_account.granted_roles; "
                        "permission_requirements; role_permission_index"
                    ),
                },
                "suggested_fix": {
                    "description": "Grant roles/compute.networkAdmin to the deployer.",
                    "diff": (
                        "--- a/main.tf\n+++ b/main.tf\n@@\n+# Grant the deployment "
                        "identity roles/compute.networkAdmin outside this stack."
                    ),
                },
                "confidence": 0.99,
                "verified": verified,
            },
            {
                "id": "PF-002",
                "title": "Increase or avoid the exhausted networks quota",
                "severity": "blocker",
                "category": "quota",
                "resource_address": "google_compute_network.core",
                "explanation": "The global networks quota is already 5/5; one create exceeds it.",
                "predicted_apply_error": "Quota 'NETWORKS' exceeded. Limit: 5 globally.",
                "evidence": {
                    "plan_ref": "google_compute_network.core create",
                    "config_ref": "main.tf google_compute_network.core",
                    "context_ref": "quotas.compute.googleapis.com/networks",
                },
                "suggested_fix": {
                    "description": "Request a quota increase or reuse an existing VPC."
                },
                "confidence": 1.0,
                "verified": verified,
            },
            {
                "id": "PF-003",
                "title": "Replace the permanent project-level owner grant",
                "severity": "high",
                "category": "iam_policy",
                "resource_address": "google_project_iam_member.platform_admins",
                "explanation": (
                    "A permanent project-level roles/owner binding violates the policy that "
                    "disallows project owner and requires privileged access to be time-bound."
                ),
                "predicted_apply_error": None,
                "evidence": {
                    "plan_ref": "google_project_iam_member.platform_admins create",
                    "config_ref": "main.tf google_project_iam_member.platform_admins",
                    "context_ref": (
                        "org_policies.disallow_project_level_owner; "
                        "org_policies.privileged_roles_require_time_bound"
                    ),
                },
                "suggested_fix": {
                    "description": "Use least-privilege roles or a PIM-eligible binding.",
                    "diff": (
                        "--- a/main.tf\n+++ b/main.tf\n@@\n-  role    = \"roles/owner\"\n"
                        "+  role    = \"roles/viewer\""
                    ),
                },
                "confidence": 0.99,
                "verified": verified,
            },
        ],
    }


class FakeReviewer:
    def __init__(self) -> None:
        self.calls: list[tuple[str, AnalysisReport | None]] = []

    def review(self, mode, inputs, prior_report=None):
        assert isinstance(inputs, AnalysisInputs)
        self.calls.append((mode, prior_report))
        return AnalysisReport.model_validate(report_data(verified=mode == "CRITIQUE"))


def test_hero_scenario_yields_the_three_expected_findings() -> None:
    reviewer = FakeReviewer()
    inputs = load_inputs(SAMPLE / "plan.json", SAMPLE, SAMPLE / "environment.json")
    assert "resourcemanager.projects.setIamPolicy" in inputs.environment[
        "deploying_service_account"
    ]["effective_permissions"]
    assert "roles/compute.networkAdmin" not in inputs.environment[
        "deploying_service_account"
    ]["granted_roles"]
    report = AnalysisEngine(reviewer).check_paths(
        SAMPLE / "plan.json", SAMPLE, SAMPLE / "environment.json"
    )

    assert [mode for mode, _ in reviewer.calls] == ["ANALYSE", "CRITIQUE"]
    assert reviewer.calls[0][1] is None
    assert reviewer.calls[1][1] is not None
    assert report.verdict == "blocked"
    assert [(f.id, f.severity, f.category) for f in report.findings] == [
        ("PF-001", "blocker", "apply_failure"),
        ("PF-002", "blocker", "quota"),
        ("PF-003", "high", "iam_policy"),
    ]
    assert "google_compute_network.core" in report.findings[0].resource_address
    assert "google_compute_subnetwork.app" in report.findings[0].resource_address
    assert report.findings[2].resource_address == "google_project_iam_member.platform_admins"
    assert all(f.verified for f in report.findings)
    assert not any("member domain" in f.title.lower() for f in report.findings)


def test_models_reject_ungrounded_or_inconsistent_reports() -> None:
    bad_evidence = report_data(verified=True)
    bad_evidence["findings"][0]["evidence"] = {
        "plan_ref": None,
        "config_ref": None,
        "context_ref": None,
    }
    with pytest.raises(ValidationError, match="evidence reference"):
        AnalysisReport.model_validate(bad_evidence)

    bad_counts = report_data(verified=True)
    bad_counts["summary"]["counts"]["blocker"] = 3
    with pytest.raises(ValidationError, match="summary counts"):
        AnalysisReport.model_validate(bad_counts)


def test_openai_reviewer_uses_terra_structured_outputs_and_cache_breakpoints() -> None:
    parsed = AnalysisReport.model_validate(report_data(verified=False))

    class Responses:
        def __init__(self) -> None:
            self.request = None

        def parse(self, **kwargs):
            self.request = kwargs
            return SimpleNamespace(output_parsed=parsed)

    responses = Responses()
    reviewer = OpenAIReviewer(
        client=SimpleNamespace(responses=responses), cache_dir=None, max_attempts=1
    )
    reviewer.review(
        "ANALYSE",
        load_inputs(SAMPLE / "plan.json", SAMPLE, SAMPLE / "environment.json"),
    )

    request = responses.request
    assert request["model"] == "gpt-5.6-terra"
    assert request["text_format"] is AnalysisReport
    assert request["reasoning"] == {"effort": "medium"}
    assert request["prompt_cache_key"].startswith("preflight:")
    assert request["prompt_cache_options"] == {
        "mode": "explicit",
        "ttl": "30m",
    }
    assert request["input"][1]["content"][0]["prompt_cache_breakpoint"] == {
        "mode": "explicit"
    }


def test_cli_prints_the_verified_report(monkeypatch) -> None:
    arguments = []

    def fake_builder(*args):
        arguments.append(args)
        return FakeReviewer()

    monkeypatch.setattr(cli, "_build_reviewer", fake_builder)
    result = CliRunner().invoke(
        cli.app,
        [
            "check",
            str(SAMPLE / "plan.json"),
            str(SAMPLE),
            str(SAMPLE / "environment.json"),
        ],
    )

    assert result.exit_code == 0, result.output
    assert arguments == [("gpt-5.6-terra", "medium", True)]
    assert "Verdict: BLOCKED" in result.output
    assert "PF-001 | BLOCKER | apply_failure" in result.output
    assert "PF-002 | BLOCKER | quota" in result.output
    assert "PF-003 | HIGH | iam_policy" in result.output

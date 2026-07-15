"""Orchestrate the ANALYSE -> CRITIQUE -> optional REMEDIATE pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from preflight.gpt import Reviewer
from preflight.loaders import AnalysisInputs, load_inputs
from preflight.models import AnalysisReport, Finding, FindingCounts, Verdict
from preflight.remediation import PatchError, apply_unified_diff


class ReviewPhaseError(RuntimeError):
    """Raised when a model report violates the selected phase contract."""


class RemediationError(RuntimeError):
    """Raised when a requested fix cannot be applied or verified safely."""


@dataclass(frozen=True)
class RemediationRun:
    initial_report: AnalysisReport
    reanalysis_report: AnalysisReport
    patched_config: dict[str, str]


_CATEGORY_ORDER = {
    "apply_failure": 0,
    "quota": 1,
    "iam_policy": 2,
    "security": 3,
    "best_practice": 4,
}


def _policy_severity(finding: Finding) -> str:
    """Apply PreFlight's product severity policy to model classifications."""

    if finding.category in {"apply_failure", "quota"}:
        return "blocker"
    if finding.category == "iam_policy":
        return "high"
    return finding.severity


def _count_headline(findings: list[Finding], counts: FindingCounts) -> str:
    labels = [
        f"{value} {name}"
        for name, value in counts.model_dump().items()
        if value
    ]
    detail = ", ".join(labels[:-1])
    if len(labels) > 1:
        detail += f" and {labels[-1]}"
    elif labels:
        detail = labels[0]
    else:
        return "No actionable findings were found."
    verified = " verified" if all(finding.verified for finding in findings) else ""
    return f"{len(findings)}{verified} findings: {detail}."


def _normalise_report(
    report: AnalysisReport,
    *,
    assign_ids: bool = False,
) -> AnalysisReport:
    """Own stable IDs and severity policy outside the probabilistic model."""

    findings = list(report.findings)
    if assign_ids:
        findings.sort(
            key=lambda finding: (
                _CATEGORY_ORDER[finding.category],
                finding.resource_address,
                finding.title,
            )
        )
    else:
        findings.sort(key=lambda finding: finding.id)

    normalised: list[Finding] = []
    for index, finding in enumerate(findings, start=1):
        updates = {"severity": _policy_severity(finding)}
        if assign_ids:
            updates["id"] = f"PF-{index:03d}"
        normalised.append(finding.model_copy(update=updates))

    counts = FindingCounts.from_findings(normalised)
    if counts.blocker:
        verdict: Verdict = "blocked"
    elif counts.high or counts.medium:
        verdict = "warn"
    else:
        verdict = "pass"

    data = report.model_dump(mode="python")
    data["findings"] = [finding.model_dump(mode="python") for finding in normalised]
    data["verdict"] = verdict
    data["summary"]["counts"] = counts.model_dump()
    verification_changed = all(finding.verified for finding in normalised) != (
        "verified" in report.summary.headline.lower()
    )
    if report.summary.counts != counts or verification_changed:
        data["summary"]["headline"] = _count_headline(normalised, counts)
    if report.remediation is not None:
        data["remediation"]["reanalysis_verdict"] = verdict
    return AnalysisReport.model_validate(data)


class AnalysisEngine:
    def __init__(self, reviewer: Reviewer) -> None:
        self.reviewer = reviewer

    def check(self, inputs: AnalysisInputs) -> AnalysisReport:
        analysed = _normalise_report(
            self.reviewer.review("ANALYSE", inputs), assign_ids=True
        )
        if any(finding.verified for finding in analysed.findings):
            raise ReviewPhaseError("ANALYSE returned a prematurely verified finding")

        critiqued = _normalise_report(
            self.reviewer.review("CRITIQUE", inputs, analysed)
        )
        if any(not finding.verified for finding in critiqued.findings):
            raise ReviewPhaseError("CRITIQUE returned an unverified surviving finding")
        return critiqued

    def check_paths(
        self,
        plan_path: str | Path,
        config_dir: str | Path,
        environment_path: str | Path,
    ) -> AnalysisReport:
        return self.check(load_inputs(plan_path, config_dir, environment_path))

    def remediate(
        self,
        inputs: AnalysisInputs,
        verified_report: AnalysisReport,
        finding_id: str,
    ) -> RemediationRun:
        finding = next(
            (candidate for candidate in verified_report.findings if candidate.id == finding_id),
            None,
        )
        if finding is None:
            raise RemediationError(f"unknown finding id: {finding_id}")
        if not finding.verified:
            raise RemediationError(f"finding {finding_id} has not passed CRITIQUE")
        if finding.suggested_fix is None or not finding.suggested_fix.diff:
            raise RemediationError(f"finding {finding_id} has no applicable config diff")

        try:
            patched_config = apply_unified_diff(
                inputs.config, finding.suggested_fix.diff
            )
        except PatchError as exc:
            raise RemediationError(f"could not apply {finding_id}: {exc}") from exc

        reanalysis = _normalise_report(
            self.reviewer.review(
                "REMEDIATE",
                inputs,
                verified_report,
                patched_config=patched_config,
                applied_fix_ids=(finding_id,),
            )
        )
        remediation = reanalysis.remediation
        if remediation is None:
            raise ReviewPhaseError("REMEDIATE returned no remediation result")

        prior_ids = {candidate.id for candidate in verified_report.findings}
        partition = set(remediation.resolved_finding_ids) | set(
            remediation.still_open_finding_ids
        )
        if partition != prior_ids:
            raise ReviewPhaseError(
                "REMEDIATE did not partition every prior finding exactly once"
            )
        if remediation.applied_fix_ids != [finding_id]:
            raise ReviewPhaseError("REMEDIATE returned incorrect applied fix ids")
        if any(not candidate.verified for candidate in reanalysis.findings):
            raise ReviewPhaseError("REMEDIATE returned an unverified open finding")

        return RemediationRun(verified_report, reanalysis, patched_config)

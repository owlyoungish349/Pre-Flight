"""Pydantic representation of ``schema/findings_schema.json``.

The JSON Schema remains the public contract. These models make that contract
executable at the OpenAI boundary and add the semantic invariants described by
the schema (grounded evidence, accurate counts, and a consistent verdict).
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Severity = Literal["blocker", "high", "medium", "low", "info"]
Category = Literal[
    "apply_failure", "iam_policy", "quota", "security", "best_practice"
]
Verdict = Literal["pass", "warn", "blocked"]
FindingId = Annotated[str, Field(pattern=r"^PF-[0-9]{3}$")]


class ContractModel(BaseModel):
    """Base type matching JSON Schema's ``additionalProperties: false``."""

    model_config = ConfigDict(extra="forbid")


class Evidence(ContractModel):
    plan_ref: str | None = None
    config_ref: str | None = None
    context_ref: str | None = None

    @model_validator(mode="after")
    def require_grounding(self) -> Self:
        if not any((self.plan_ref, self.config_ref, self.context_ref)):
            raise ValueError("at least one evidence reference must be non-null")
        return self


class SuggestedFix(ContractModel):
    description: str
    diff: str | None = None


class Finding(ContractModel):
    id: FindingId
    title: str
    severity: Severity
    category: Category
    resource_address: str
    explanation: str
    predicted_apply_error: str | None = None
    evidence: Evidence
    suggested_fix: SuggestedFix | None = None
    confidence: float = Field(ge=0, le=1)
    verified: bool


class FindingCounts(ContractModel):
    blocker: int = Field(ge=0)
    high: int = Field(ge=0)
    medium: int = Field(ge=0)
    low: int = Field(ge=0)
    info: int = Field(ge=0)

    @classmethod
    def from_findings(cls, findings: list[Finding]) -> Self:
        counts = {name: 0 for name in ("blocker", "high", "medium", "low", "info")}
        for finding in findings:
            counts[finding.severity] += 1
        return cls(**counts)


class ReportSummary(ContractModel):
    headline: str
    counts: FindingCounts


class Remediation(ContractModel):
    applied_fix_ids: list[FindingId] = Field(default_factory=list)
    reanalysis_verdict: Verdict | None = None
    resolved_finding_ids: list[FindingId] = Field(default_factory=list)
    still_open_finding_ids: list[FindingId] = Field(default_factory=list)


class AnalysisReport(ContractModel):
    analysis_id: str
    generated_at: datetime
    verdict: Verdict
    summary: ReportSummary
    findings: list[Finding]
    remediation: Remediation | None = None

    @model_validator(mode="after")
    def enforce_report_consistency(self) -> Self:
        expected_counts = FindingCounts.from_findings(self.findings)
        if self.summary.counts != expected_counts:
            raise ValueError("summary counts do not match findings")

        if expected_counts.blocker:
            expected_verdict: Verdict = "blocked"
        elif expected_counts.high or expected_counts.medium:
            expected_verdict = "warn"
        else:
            expected_verdict = "pass"
        if self.verdict != expected_verdict:
            raise ValueError(
                f"verdict must be {expected_verdict!r} for the supplied findings"
            )

        if self.remediation is not None:
            remediation = self.remediation
            if not remediation.applied_fix_ids:
                raise ValueError("remediation must contain at least one applied fix id")
            if remediation.reanalysis_verdict is None:
                raise ValueError("remediation must contain a reanalysis verdict")
            if remediation.reanalysis_verdict != self.verdict:
                raise ValueError("remediation verdict must match the report verdict")

            resolved = set(remediation.resolved_finding_ids)
            still_open = set(remediation.still_open_finding_ids)
            if resolved & still_open:
                raise ValueError("resolved and still-open finding ids must not overlap")
            if still_open != {finding.id for finding in self.findings}:
                raise ValueError("still-open ids must match the report findings")
        return self

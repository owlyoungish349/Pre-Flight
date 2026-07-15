"""Orchestrate input loading and the ANALYSE -> CRITIQUE pipeline."""

from __future__ import annotations

from pathlib import Path

from preflight.gpt import Reviewer
from preflight.loaders import AnalysisInputs, load_inputs
from preflight.models import AnalysisReport


class ReviewPhaseError(RuntimeError):
    """Raised when a model report violates the selected phase contract."""


class AnalysisEngine:
    def __init__(self, reviewer: Reviewer) -> None:
        self.reviewer = reviewer

    def check(self, inputs: AnalysisInputs) -> AnalysisReport:
        analysed = self.reviewer.review("ANALYSE", inputs)
        if any(finding.verified for finding in analysed.findings):
            raise ReviewPhaseError("ANALYSE returned a prematurely verified finding")

        critiqued = self.reviewer.review("CRITIQUE", inputs, analysed)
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


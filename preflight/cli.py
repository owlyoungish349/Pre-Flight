"""Typer command line interface for PreFlight."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated

import typer
from dotenv import load_dotenv

from preflight.engine import AnalysisEngine
from preflight.gpt import OpenAIReviewer
from preflight.loaders import InputError
from preflight.models import AnalysisReport, Finding

app = typer.Typer(
    name="preflight",
    help="Catch Terraform apply-time failures before merge.",
    no_args_is_help=True,
)


@app.callback()
def main() -> None:
    """Catch Terraform apply-time failures before merge."""


def _build_reviewer(model: str, effort: str, use_cache: bool) -> OpenAIReviewer:
    cache_dir = Path(".preflight-cache/responses") if use_cache else None
    return OpenAIReviewer(
        model=model,
        reasoning_effort=effort,
        cache_dir=cache_dir,
    )


def _evidence_line(finding: Finding) -> str:
    refs = [
        value
        for value in (
            finding.evidence.plan_ref,
            finding.evidence.config_ref,
            finding.evidence.context_ref,
        )
        if value
    ]
    return "; ".join(refs)


def render_report(report: AnalysisReport) -> str:
    counts = report.summary.counts
    lines = [
        "PreFlight analysis report",
        f"Verdict: {report.verdict.upper()}",
        report.summary.headline,
        (
            "Findings: "
            f"{counts.blocker} blocker, {counts.high} high, "
            f"{counts.medium} medium, {counts.low} low, {counts.info} info"
        ),
    ]

    for finding in report.findings:
        lines.extend(
            [
                "",
                f"{finding.id} | {finding.severity.upper()} | {finding.category}",
                finding.title,
                f"Resource: {finding.resource_address}",
                f"Explanation: {finding.explanation}",
                f"Evidence: {_evidence_line(finding)}",
                f"Confidence: {finding.confidence:.0%} | Verified: yes",
            ]
        )
        if finding.predicted_apply_error:
            lines.append(f"Predicted apply error: {finding.predicted_apply_error}")
        if finding.suggested_fix:
            lines.append(f"Suggested fix: {finding.suggested_fix.description}")
            if finding.suggested_fix.diff:
                lines.extend(("Patch:", finding.suggested_fix.diff))

    return "\n".join(lines)


@app.command()
def check(
    plan: Annotated[Path, typer.Argument(help="Terraform plan JSON")],
    config_dir: Annotated[Path, typer.Argument(help="Directory containing .tf files")],
    environment: Annotated[Path, typer.Argument(help="Environment context JSON")],
    model: Annotated[
        str | None,
        typer.Option(help="OpenAI model ID"),
    ] = None,
    effort: Annotated[
        str | None,
        typer.Option(help="Model reasoning effort"),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Print the validated report as JSON"),
    ] = False,
    no_cache: Annotated[
        bool,
        typer.Option("--no-cache", help="Disable the local response cache"),
    ] = False,
    fail_on_blocker: Annotated[
        bool,
        typer.Option("--fail-on-blocker", help="Exit 1 when the verdict is blocked"),
    ] = False,
) -> None:
    """Analyse and self-critique one Terraform plan."""

    load_dotenv()
    selected_model = model or os.getenv("PREFLIGHT_MODEL", "gpt-5.6-terra")
    selected_effort = effort or os.getenv("PREFLIGHT_REASONING_EFFORT", "medium")
    try:
        reviewer = _build_reviewer(selected_model, selected_effort, not no_cache)
        report = AnalysisEngine(reviewer).check_paths(plan, config_dir, environment)
    except (InputError, RuntimeError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(2) from exc

    typer.echo(
        report.model_dump_json(indent=2) if json_output else render_report(report)
    )
    if fail_on_blocker and report.verdict == "blocked":
        raise typer.Exit(1)


if __name__ == "__main__":
    app()

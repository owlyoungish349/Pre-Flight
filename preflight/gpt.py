"""OpenAI Responses API adapter with structured output and two cache layers."""

from __future__ import annotations

import hashlib
import json
import os
import time
from importlib.resources import files
from pathlib import Path
from typing import Any, Literal, Protocol

from pydantic import ValidationError

from preflight.loaders import AnalysisInputs
from preflight.models import AnalysisReport

ReviewMode = Literal["ANALYSE", "CRITIQUE", "REMEDIATE"]


class Reviewer(Protocol):
    def review(
        self,
        mode: ReviewMode,
        inputs: AnalysisInputs,
        prior_report: AnalysisReport | None = None,
        *,
        patched_config: dict[str, str] | None = None,
        applied_fix_ids: tuple[str, ...] = (),
    ) -> AnalysisReport: ...


class ResponseCache:
    def __init__(self, root: Path | None) -> None:
        self.root = root

    def get(self, key: str) -> AnalysisReport | None:
        if self.root is None:
            return None
        path = self.root / f"{key}.json"
        if not path.is_file():
            return None
        try:
            return AnalysisReport.model_validate_json(path.read_text(encoding="utf-8"))
        except (OSError, ValidationError):
            path.unlink(missing_ok=True)
            return None

    def put(self, key: str, report: AnalysisReport) -> None:
        if self.root is None:
            return
        self.root.mkdir(parents=True, exist_ok=True)
        target = self.root / f"{key}.json"
        temporary = target.with_suffix(".tmp")
        temporary.write_text(report.model_dump_json(indent=2), encoding="utf-8")
        temporary.replace(target)


class OpenAIReviewer:
    """Model-agnostic engine boundary backed by GPT-5.6 Terra by default."""

    def __init__(
        self,
        *,
        model: str = "gpt-5.6-terra",
        reasoning_effort: str = "medium",
        cache_dir: Path | None = Path(".preflight-cache/responses"),
        max_attempts: int = 3,
        client: Any | None = None,
    ) -> None:
        if client is None:
            if not os.getenv("OPENAI_API_KEY"):
                raise RuntimeError(
                    "OPENAI_API_KEY is not configured; copy .env.example to .env "
                    "and add an API key with GPT-5.6 access"
                )
            from openai import OpenAI

            client = OpenAI()

        self.client = client
        self.model = model
        self.reasoning_effort = reasoning_effort
        self.max_attempts = max_attempts
        self.system_prompt = (
            files("preflight.prompts")
            .joinpath("system_prompt.md")
            .read_text(encoding="utf-8")
        )
        self.cache = ResponseCache(cache_dir)

    def review(
        self,
        mode: ReviewMode,
        inputs: AnalysisInputs,
        prior_report: AnalysisReport | None = None,
        *,
        patched_config: dict[str, str] | None = None,
        applied_fix_ids: tuple[str, ...] = (),
    ) -> AnalysisReport:
        if mode == "ANALYSE" and prior_report is not None:
            raise ValueError("ANALYSE does not accept a prior report")
        if mode in ("CRITIQUE", "REMEDIATE") and prior_report is None:
            raise ValueError(f"{mode} requires a prior report")
        if mode == "REMEDIATE" and (patched_config is None or not applied_fix_ids):
            raise ValueError("REMEDIATE requires patched config and applied fix ids")
        if mode != "REMEDIATE" and (patched_config is not None or applied_fix_ids):
            raise ValueError(f"{mode} does not accept remediation inputs")

        static_prefix = inputs.prompt_prefix()
        dynamic_request = self._mode_request(
            mode,
            prior_report,
            patched_config=patched_config,
            applied_fix_ids=applied_fix_ids,
        )
        local_key = self._hash(
            self.model,
            self.reasoning_effort,
            self.system_prompt,
            static_prefix,
            dynamic_request,
        )
        cached = self.cache.get(local_key)
        if cached is not None:
            return cached

        remote_cache_key = "preflight:" + self._hash(
            self.model, self.system_prompt, static_prefix
        )[:40]
        request = {
            "model": self.model,
            "reasoning": {"effort": self.reasoning_effort},
            "max_output_tokens": 8_000,
            "store": False,
            "text_format": AnalysisReport,
            "prompt_cache_key": remote_cache_key,
            "prompt_cache_options": {"mode": "explicit", "ttl": "30m"},
            "input": [
                {
                    "role": "system",
                    "content": [
                        {
                            "type": "input_text",
                            "text": self.system_prompt,
                            "prompt_cache_breakpoint": {"mode": "explicit"},
                        }
                    ],
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "input_text",
                            "text": static_prefix,
                            "prompt_cache_breakpoint": {"mode": "explicit"},
                        },
                        {"type": "input_text", "text": dynamic_request},
                    ],
                },
            ],
        }

        last_error: Exception | None = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                response = self.client.responses.parse(**request)
                if response.output_parsed is None:
                    raise RuntimeError("the model returned no parsed report")
                report = AnalysisReport.model_validate(response.output_parsed)
                self.cache.put(local_key, report)
                return report
            except (ValidationError, RuntimeError, ValueError, TypeError) as exc:
                last_error = exc
                if attempt < self.max_attempts:
                    time.sleep(2 ** (attempt - 1))
            except Exception as exc:  # SDK transport/rate-limit errors are retryable here.
                last_error = exc
                if attempt < self.max_attempts:
                    time.sleep(2 ** (attempt - 1))

        raise RuntimeError(
            f"GPT review failed after {self.max_attempts} attempts: {last_error}"
        ) from last_error

    @staticmethod
    def _mode_request(
        mode: ReviewMode,
        prior_report: AnalysisReport | None,
        *,
        patched_config: dict[str, str] | None = None,
        applied_fix_ids: tuple[str, ...] = (),
    ) -> str:
        if mode == "ANALYSE":
            return (
                "MODE: ANALYSE\n"
                "Return the full report. Consolidate related missing permissions that "
                "share one root cause and fix into a single finding. Order categories as "
                "apply_failure, quota, iam_policy, security, then best_practice and assign "
                "PF-001, PF-002, and so on in that order. The PF- prefix is mandatory. "
                "Set every finding's verified field to false."
            )

        assert prior_report is not None
        if mode == "CRITIQUE":
            return (
                "MODE: CRITIQUE\nPRIOR REPORT:\n"
                + prior_report.model_dump_json(indent=2)
                + "\nSkeptically re-check every finding against the original inputs, "
                "remove unsupported findings, and set verified=true only on survivors."
            )

        assert patched_config is not None
        return "\n".join(
            (
                "MODE: REMEDIATE",
                "APPLIED FIX IDS:\n" + json.dumps(applied_fix_ids),
                "VERIFIED PRIOR REPORT:\n" + prior_report.model_dump_json(indent=2),
                "PATCHED TERRAFORM CONFIG (authoritative for reanalysis):\n"
                + json.dumps(patched_config, indent=2, sort_keys=True),
                "Re-analyse the patched config. The original plan is stale for resources "
                "changed or removed by the patch. Return only still-open findings, keep "
                "them verified, and populate remediation with an exact partition of all "
                "prior finding IDs into resolved_finding_ids and still_open_finding_ids.",
            )
        )

    @staticmethod
    def _hash(*parts: str) -> str:
        digest = hashlib.sha256()
        for part in parts:
            digest.update(part.encode("utf-8"))
            digest.update(b"\0")
        return digest.hexdigest()

"""Thin FastAPI surface over the existing PreFlight engine."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from threading import Lock
from typing import Callable

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict

from preflight.engine import AnalysisEngine
from preflight.gpt import OpenAIReviewer, Reviewer
from preflight.loaders import AnalysisInputs, load_inputs
from preflight.models import AnalysisReport

LOGGER = logging.getLogger(__name__)
PROJECT_ROOT = Path(os.getenv("PREFLIGHT_PROJECT_ROOT", Path.cwd())).resolve()
WEB_ROOT = PROJECT_ROOT / "web"
SAMPLE_ROOT = PROJECT_ROOT / "sample"


class DemoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    remediate: bool = False
    finding_id: str = "PF-003"


class DemoResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: str
    phases: list[str]
    analysis: AnalysisReport
    reanalysis: AnalysisReport | None = None
    original_config: str
    patched_config: str | None = None


ReviewerFactory = Callable[[], Reviewer]


def _default_reviewer() -> OpenAIReviewer:
    load_dotenv(PROJECT_ROOT / ".env")
    model = os.getenv("PREFLIGHT_MODEL", "gpt-5.6-terra")
    effort = os.getenv("PREFLIGHT_REASONING_EFFORT", "medium")
    cache_dir = Path(
        os.getenv("PREFLIGHT_CACHE_DIR", ".preflight-cache/responses")
    )
    return OpenAIReviewer(
        model=model,
        reasoning_effort=effort,
        cache_dir=cache_dir,
    )


def _sample_inputs() -> AnalysisInputs:
    return load_inputs(
        SAMPLE_ROOT / "plan.json",
        SAMPLE_ROOT,
        SAMPLE_ROOT / "environment.json",
    )


def create_app(reviewer_factory: ReviewerFactory | None = None) -> FastAPI:
    factory = reviewer_factory or _default_reviewer
    run_lock = Lock()
    application = FastAPI(
        title="PreFlight",
        description="GPT-5.6 Terraform apply-time safety review",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
    )

    @application.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'"
        )
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @application.get("/health")
    def health() -> dict[str, str]:
        return {
            "status": "ok",
            "model": os.getenv("PREFLIGHT_MODEL", "gpt-5.6-terra"),
        }

    @application.post("/api/demo", response_model=DemoResponse)
    def run_demo(payload: DemoRequest) -> DemoResponse:
        if payload.finding_id != "PF-003":
            raise HTTPException(
                status_code=400,
                detail="The public demo only permits remediation of PF-003.",
            )

        # One worker and one lock prevent concurrent cache misses from multiplying cost.
        with run_lock:
            try:
                inputs = _sample_inputs()
                reviewer = factory()
                engine = AnalysisEngine(reviewer)
                analysis = engine.check(inputs)
                if not payload.remediate:
                    return DemoResponse(
                        model=getattr(reviewer, "model", "gpt-5.6-terra"),
                        phases=["ANALYSE", "CRITIQUE"],
                        analysis=analysis,
                        original_config=inputs.config["main.tf"],
                    )

                run = engine.remediate(inputs, analysis, payload.finding_id)
                return DemoResponse(
                    model=getattr(reviewer, "model", "gpt-5.6-terra"),
                    phases=["ANALYSE", "CRITIQUE", "REMEDIATE"],
                    analysis=analysis,
                    reanalysis=run.reanalysis_report,
                    original_config=inputs.config["main.tf"],
                    patched_config=run.patched_config["main.tf"],
                )
            except HTTPException:
                raise
            except Exception as exc:
                LOGGER.exception("PreFlight demo run failed")
                raise HTTPException(
                    status_code=503,
                    detail="PreFlight could not complete this run. Check server logs.",
                ) from exc

    @application.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(WEB_ROOT / "index.html")

    application.mount("/static", StaticFiles(directory=WEB_ROOT), name="static")
    return application


app = create_app()

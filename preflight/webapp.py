"""Thin FastAPI surface over the existing PreFlight engine."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from threading import Lock
from typing import Callable, Literal

from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request, Response, status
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


class DemoJob(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Literal["analysis", "remediation"]
    status: Literal["queued", "running", "succeeded", "failed"]
    result: DemoResponse | None = None
    error: str | None = None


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
    jobs_lock = Lock()
    jobs: dict[str, DemoJob] = {}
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

    def execute_demo(payload: DemoRequest) -> DemoResponse:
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

    def execute_job(job_id: str, payload: DemoRequest) -> None:
        with jobs_lock:
            jobs[job_id] = DemoJob(id=job_id, status="running")

        # One worker and one lock prevent concurrent cache misses from multiplying cost.
        with run_lock:
            try:
                result = execute_demo(payload)
            except Exception:
                LOGGER.exception("PreFlight demo run failed")
                with jobs_lock:
                    jobs[job_id] = DemoJob(
                        id=job_id,
                        status="failed",
                        error="PreFlight could not complete this run. Please try again.",
                    )
                return

        with jobs_lock:
            jobs[job_id] = DemoJob(id=job_id, status="succeeded", result=result)

    @application.post(
        "/api/demo",
        response_model=DemoJob,
        status_code=status.HTTP_202_ACCEPTED,
    )
    def start_demo(
        payload: DemoRequest,
        background_tasks: BackgroundTasks,
        response: Response,
    ) -> DemoJob:
        if payload.finding_id != "PF-003":
            raise HTTPException(
                status_code=400,
                detail="The public demo only permits remediation of PF-003.",
            )

        job_id = "remediation" if payload.remediate else "analysis"
        with jobs_lock:
            existing = jobs.get(job_id)
            if existing and existing.status in {"queued", "running"}:
                return existing
            if existing and existing.status == "succeeded":
                response.status_code = status.HTTP_200_OK
                return existing
            job = DemoJob(id=job_id, status="queued")
            jobs[job_id] = job

        background_tasks.add_task(execute_job, job_id, payload)
        return job

    @application.get("/api/demo/jobs/{job_id}", response_model=DemoJob)
    def get_demo_job(job_id: str, response: Response) -> DemoJob:
        with jobs_lock:
            job = jobs.get(job_id)
            if job is None:
                raise HTTPException(status_code=404, detail="Demo job not found.")
            snapshot = job.model_copy(deep=True)
        response.status_code = (
            status.HTTP_200_OK
            if snapshot.status in {"succeeded", "failed"}
            else status.HTTP_202_ACCEPTED
        )
        return snapshot

    @application.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(WEB_ROOT / "index.html")

    application.mount("/static", StaticFiles(directory=WEB_ROOT), name="static")
    return application


app = create_app()

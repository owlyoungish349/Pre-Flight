from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from preflight.webapp import create_app
from tests.test_engine import FakeReviewer

ROOT = Path(__file__).parents[1]
SAMPLE_CONFIG = ROOT / "sample" / "main.tf"


def run_job(client: TestClient, request: dict) -> dict:
    start = client.post("/api/demo", json=request)
    assert start.status_code in {200, 202}
    job = start.json()
    if job["status"] != "succeeded":
        poll = client.get(f"/api/demo/jobs/{job['id']}")
        assert poll.status_code == 200
        job = poll.json()
    assert job["status"] == "succeeded"
    return job["result"]


def test_web_shell_and_health_are_available() -> None:
    client = TestClient(create_app(FakeReviewer))

    page = client.get("/")
    health = client.get("/health")

    assert page.status_code == 200
    assert "Your plan is green" in page.text
    assert "default-src 'self'" in page.headers["content-security-policy"]
    assert health.json() == {"status": "ok", "model": "gpt-5.6-terra"}


def test_demo_returns_the_three_verified_findings() -> None:
    client = TestClient(create_app(FakeReviewer))

    payload = run_job(client, {"remediate": False})

    assert payload["phases"] == ["ANALYSE", "CRITIQUE"]
    assert [finding["id"] for finding in payload["analysis"]["findings"]] == [
        "PF-001",
        "PF-002",
        "PF-003",
    ]
    assert all(finding["verified"] for finding in payload["analysis"]["findings"])
    assert payload["reanalysis"] is None


def test_demo_remediation_is_verified_without_touching_the_sample() -> None:
    original = SAMPLE_CONFIG.read_text(encoding="utf-8")
    client = TestClient(create_app(FakeReviewer))

    payload = run_job(
        client,
        {"remediate": True, "finding_id": "PF-003"},
    )

    assert payload["phases"] == ["ANALYSE", "CRITIQUE", "REMEDIATE"]
    assert payload["reanalysis"]["remediation"] == {
        "applied_fix_ids": ["PF-003"],
        "reanalysis_verdict": "blocked",
        "resolved_finding_ids": ["PF-003"],
        "still_open_finding_ids": ["PF-001", "PF-002"],
    }
    assert payload["patched_config"] != payload["original_config"]
    assert SAMPLE_CONFIG.read_text(encoding="utf-8") == original


def test_public_demo_rejects_other_remediation_targets() -> None:
    client = TestClient(create_app(FakeReviewer))

    response = client.post(
        "/api/demo",
        json={"remediate": True, "finding_id": "PF-001"},
    )

    assert response.status_code == 400
    assert "only permits remediation of PF-003" in response.json()["detail"]


def test_unknown_demo_job_is_not_found() -> None:
    client = TestClient(create_app(FakeReviewer))

    response = client.get("/api/demo/jobs/not-a-job")

    assert response.status_code == 404

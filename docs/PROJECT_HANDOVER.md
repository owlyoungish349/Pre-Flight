# PreFlight project handover

Last updated: **19 July 2026**

## 1. Current status

PreFlight is implemented, tested, deployed, and production-smoke-tested against
GPT-5.6 Terra.

- Repository: https://github.com/owlyoungish349/Pre-Flight
- Public demo: https://preflight-demo-2-zl9p9.ondigitalocean.app/
- Deployment: DigitalOcean App Platform, Frankfurt (`fra`)
- Production model: `gpt-5.6-terra`
- Reasoning effort: `medium`
- Last verified implementation commit: `8098e90`
- Deterministic suite at handover: **15 passed, 1 skipped**
- Public health response: `{"status":"ok","model":"gpt-5.6-terra"}`

The skipped test is the deliberately opt-in paid live regression. Production was also
manually exercised after the final deployment and returned the exact expected report.

## 2. Product behavior

The CLI contract is:

```text
preflight check <plan.json> <config_dir> <environment.json>
```

The engine loads three inputs:

1. Terraform plan JSON.
2. All `.tf` files under the configuration directory, excluding `.terraform`.
3. Environment context containing deployment identity, effective permissions, granted
   roles, role-to-permission mappings, quotas, and organization policies.

It then runs:

```text
ANALYSE -> validate/canonicalize -> CRITIQUE -> validate -> report
                                                    |
                                                    +-> optional REMEDIATE
                                                        -> patch in memory
                                                        -> re-analyse
                                                        -> verify partition
```

The public demo exposes only the bundled synthetic scenario. It does not accept uploads,
arbitrary prompts, or arbitrary remediation targets. Only `PF-003` can be remediated.

## 3. Verified hero scenario

The bundled Terraform plan contains five clean creates. PreFlight must return exactly:

| ID | Severity | Category | Root cause |
|---|---|---|---|
| `PF-001` | blocker | `apply_failure` | Deployer lacks `compute.networks.create` and `compute.subnetworks.create` |
| `PF-002` | blocker | `quota` | Global Compute network quota is already 5/5 |
| `PF-003` | high | `iam_policy` | Permanent project-level `roles/owner` violates supplied policy |

Precision requirement: `lloyds.example` is in `allowed_member_domains`, so the member
domain must not be flagged.

The production remediation run was also verified:

```text
Applied: PF-003
Resolved: PF-003
Still open: PF-001, PF-002
Reanalysis verdict: BLOCKED
Original Terraform files were not modified.
```

## 4. Repository map

| Path | Responsibility |
|---|---|
| `preflight/models.py` | Pydantic structured-output contract and semantic report invariants |
| `preflight/loaders.py` | Plan, Terraform source, and environment-context loading |
| `preflight/gpt.py` | OpenAI Responses adapter, retries, prompt caching, and response caching |
| `preflight/engine.py` | ANALYSE/CRITIQUE/REMEDIATE orchestration and deterministic canonicalization |
| `preflight/remediation.py` | Conservative unified-diff parser and in-memory patch application |
| `preflight/cli.py` | Typer CLI and terminal report rendering |
| `preflight/webapp.py` | FastAPI demo API, background jobs, locking, health check, and static UI |
| `preflight/prompts/system_prompt.md` | Runtime package prompt |
| `prompts/system_prompt.md` | Canonical repository copy of the prompt |
| `schema/findings_schema.json` | Public JSON Schema contract |
| `sample/` | Synthetic plan, Terraform, and environment context |
| `docs/EXPECTED.md` | Hero-scenario regression oracle |
| `web/` | Judge-facing HTML, CSS, and JavaScript |
| `tests/` | Engine, CLI, remediation, web, and opt-in live tests |
| `.do/` | DigitalOcean App Platform specifications |

`docs/CODEX_HANDOVER.md` is the original build brief. This document describes the
implemented system and its operational state.

## 5. Important implementation decisions

### Structured output

The OpenAI Responses API is called with `AnalysisReport` as the Pydantic text format.
Unknown fields are forbidden. Finding IDs must match `^PF-[0-9]{3}$`. Evidence must
reference at least one input. Report counts and verdict must agree with findings.

### Stable IDs and product severity

The first live cloud run showed that a probabilistic model can correctly diagnose the
same issues while changing their order or choosing a different policy severity. The
engine therefore owns deterministic presentation rules:

- category order: `apply_failure`, `quota`, `iam_policy`, `security`, `best_practice`;
- initial IDs assigned in that order as `PF-001`, `PF-002`, and so on;
- apply failures and exhausted quota are blockers;
- governance-only IAM policy findings are high severity.

Terra still owns the diagnosis, evidence, explanation, predicted error, and fix. Python
owns stable identifiers and the product's severity taxonomy.

### Analyse and critique separation

ANALYSE must return findings with `verified=false`. CRITIQUE receives the original
inputs and the first report, removes unsupported findings, corrects errors, and marks
only surviving findings as verified. Phase violations raise `ReviewPhaseError`.

### Safe remediation

The model proposes a unified diff. Python applies it only to a copied dictionary of
Terraform files. The patcher rejects:

- absolute paths and path traversal;
- unknown files;
- creating, deleting, or renaming files;
- pure insertions without context;
- missing or ambiguous hunk matches;
- malformed diff lines.

REMEDIATE receives the patched source as authoritative for affected resources. Its
resolved and still-open ID lists must form an exact partition of all prior findings.

### Caching and concurrency

`gpt.py` uses:

- explicit OpenAI prompt-cache breakpoints for the stable system prompt and serialized
  input prefix;
- a local content-hash response cache;
- retry handling for parse, validation, transport, and rate-limit failures.

The web process uses one worker and a lock so concurrent public clicks do not multiply
cache-miss costs. Analysis and remediation are background jobs because model execution
can exceed a platform request timeout. The UI polls job status.

## 6. Local setup and commands

PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
Copy-Item .env.example .env
# Add OPENAI_API_KEY to .env. Never commit it.
```

Run the CLI:

```powershell
preflight check sample/plan.json sample/ sample/environment.json
preflight check sample/plan.json sample/ sample/environment.json --remediate PF-003
```

Run the local web demo:

```powershell
python -m uvicorn preflight.webapp:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000/.

Run deterministic tests:

```powershell
python -m pytest
```

Run the paid live test only when intentionally authorized:

```powershell
$env:PREFLIGHT_RUN_LIVE_TESTS = "1"
python -m pytest -m live
Remove-Item Env:PREFLIGHT_RUN_LIVE_TESTS
```

The live test makes OpenAI API calls and is intentionally skipped by default.

## 7. DigitalOcean deployment

The app is a single Python web service using DigitalOcean's Python buildpack.

- Region: Frankfurt (`fra`)
- Instance: smallest 512 MiB shared instance
- Run command:

```text
python -m uvicorn preflight.webapp:app --host 0.0.0.0 --port $PORT --workers 1
```

- Health path: `/health`
- Root route: `/`
- API start route: `POST /api/demo`
- Job route: `GET /api/demo/jobs/{analysis|remediation}`

Runtime environment variables:

| Key | Type | Value |
|---|---|---|
| `OPENAI_API_KEY` | encrypted secret | Configured in DigitalOcean; never store in Git |
| `PREFLIGHT_MODEL` | normal | `gpt-5.6-terra` |
| `PREFLIGHT_REASONING_EFFORT` | normal | `medium` |
| `PREFLIGHT_CACHE_DIR` | normal | `/tmp/preflight-cache/responses` |

Deploy the latest code:

1. Push `main` to GitHub.
2. Confirm DigitalOcean starts a deployment. If it does not, use **Actions -> Force
   Rebuild and Deploy**.
3. Confirm the deployment references the expected commit.
4. Wait for **Healthy**.
5. Check `https://preflight-demo-2-zl9p9.ondigitalocean.app/health`.
6. Run analysis and remediation once to warm the container before a live presentation.

The filesystem and in-memory jobs are ephemeral. A rebuild clears both caches and job
results, so the next public click can make fresh paid calls.

## 8. Deployment incident history

### Buildpack could not detect the app

DigitalOcean initially reported that no known buildpack matched the repository. The fix
was to ensure Python packaging/detection files were at the repository root and use the
Python environment slug. Python was then pinned for deployment compatibility.

Relevant commits:

- `0087083` — enable DigitalOcean Python buildpack detection;
- `34fae5b` — pin deployment Python version.

### Synchronous web requests timed out

Model analysis was moved to an in-process background job. The start request now returns
`202`, and the UI polls until success or failure.

Relevant commit: `4568e91`.

### London runtime DNS failures

The London container repeatedly failed to resolve both `pypi.org` and
`api.openai.com`, producing `Temporary failure in name resolution`. Moving the app to
Frankfurt restored DNS and outbound HTTPS. Both deployment manifests now use `fra`.

Useful diagnostics from the app console:

```bash
python -c "import socket; print([(h, socket.gethostbyname(h)) for h in ('pypi.org','api.openai.com')])"
python -c "import httpx; print(httpx.get('https://api.openai.com/v1/models', timeout=15).status_code)"
```

An unauthenticated `401` from the second command is expected and proves DNS, TCP, TLS,
and OpenAI reachability. It does not mean the encrypted application secret is wrong.

### Finding ID and classification drift

An early production result returned `F-001` rather than `PF-001`. The Pydantic and JSON
Schema contracts now enforce the `PF-NNN` pattern. A later run diagnosed the correct
three issues but reordered the first two and marked the IAM policy finding as a blocker.
The engine now canonicalizes IDs, order, counts, verdict, and product severity.

Relevant commits:

- `52a3f1e` — enforce stable PF finding IDs;
- `8098e90` — canonicalize the hero finding contract.

## 9. Test coverage

The deterministic suite covers:

- the exact three expected hero findings;
- canonicalization of model ordering, IDs, and policy severity;
- evidence grounding, count consistency, and verdict consistency;
- exact in-memory remediation and unchanged source files;
- safe patch acceptance and rejection cases;
- GPT-5.6 request shape, structured output, and cache breakpoints;
- CLI report and remediation output;
- web shell, security headers, background jobs, result rendering contract, and public
  remediation restrictions.

`tests/test_live_sample.py` covers the real Terra endpoint and remediation but is opt-in
to prevent accidental API charges.

## 10. Security and cost controls

- All bundled scenario data is synthetic.
- The OpenAI key is stored only as an encrypted DigitalOcean runtime secret or local
  `.env`; `.env` is not committed.
- The public demo accepts no uploaded code or arbitrary prompt content.
- Only `PF-003` remediation is exposed publicly.
- Security headers deny framing, restrict content sources, and disable MIME sniffing.
- Patch application is in memory and conservative.
- One worker, a process lock, prompt caching, and response/job caching constrain spend.
- After judging, monitor OpenAI usage and DigitalOcean credit. Disable or destroy the app
  if it is no longer needed.

The public service has no user authentication because it is intentionally a fixed,
synthetic judge demo. Do not expand it to accept user data without adding authentication,
rate limiting, persistent job storage, input-size limits, and a fuller threat model.

## 11. Known limitations

- One synthetic GCP hero scenario; not a general hosted scanner yet.
- Environment context is supplied as JSON rather than collected from cloud APIs.
- Web jobs and response cache are process-local and ephemeral.
- One worker is suitable for a demo, not horizontal production scale.
- No authentication, durable audit log, pull-request integration, or rate limiting.
- Only deletion-style `PF-003` remediation is publicly exposed.
- The conservative patcher intentionally rejects several valid-but-riskier diff shapes.
- The root and packaged prompt copies must be kept synchronized when edited.

## 12. Recommended next work

Before submission:

1. Record the video using `docs/DEMO_GUIDE.md`.
2. Upload it as unlisted and replace the README video placeholder.
3. Add the required Codex `/feedback` session ID.
4. Recheck the public URL in a private browser window.
5. Submit early rather than near the deadline.

After submission, if continuing the project:

1. Add a GitHub Action/PR check as the primary developer workflow.
2. Collect environment context from read-only GCP IAM, quota, and org-policy APIs.
3. Add authentication, rate limiting, persistent jobs, and audit records.
4. Expand deterministic evaluators and synthetic scenarios before adding resource
   breadth.
5. Support additional clouds only after the GCP workflow is operationally complete.

## 13. Commit history summary

| Commit | Outcome |
|---|---|
| `362e674` | Initial repository skeleton |
| `eb16c14` | Sample tests and live Terra interaction |
| `85d8c9c` | Verified remediation loop |
| `7b9346c` | Judge-facing web demo |
| `860ac45` | Canonical prompt retained at repository root |
| `0087083` | DigitalOcean buildpack detection fix |
| `4568e91` | Background cloud-analysis jobs |
| `34fae5b` | Deployment Python version pin |
| `52a3f1e` | Strict `PF-NNN` finding IDs |
| `8098e90` | Deterministic expected-finding contract and Frankfurt manifests |

## 14. Handover acceptance checklist

- [x] CLI runs ANALYSE then CRITIQUE against GPT-5.6 Terra.
- [x] Pydantic models and JSON Schema enforce structured output.
- [x] Exact three findings in `docs/EXPECTED.md` pass.
- [x] `PF-003` remediation is applied in memory and re-verified.
- [x] Original Terraform source remains unchanged.
- [x] Deterministic tests pass.
- [x] Public web demo is healthy in Frankfurt.
- [x] Production smoke test passed after final deployment.
- [x] README contains the public URL.
- [ ] Demo video recorded and linked.
- [ ] Codex `/feedback` session ID added.
- [ ] Submission form completed.


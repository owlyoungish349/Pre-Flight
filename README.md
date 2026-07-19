# PreFlight

> Catch Terraform problems *before* the PR merges — the apply-time failures and policy
> violations that `terraform plan` reports as green.

**Track:** Developer Tools · **Built with:** Codex + GPT-5.6

---

## The problem

`terraform plan` shows *intended* changes — not whether `apply` will actually succeed.
A plan can be fully green and still fail on apply because the deploying service account
lacks a permission, a quota is exhausted, or an org policy forbids a binding. Those
failures surface *after* merge, when they're expensive to unwind. PreFlight closes that
gap: it reviews a plan against ground-truth environment context and flags what plan
can't see, explains it in plain English, proposes a fix, and re-verifies the fix.

PreFlight is aimed at platform and DevOps teams reviewing infrastructure pull requests,
where a late apply failure can block a release or leave a partially changed environment.
It moves environment-aware checks into review, while the change is still cheap and safe
to correct.

## What it does

- **Apply-failure prediction** — cross-checks required permissions for each resource
  against the deploying SA's granted roles; flags gaps that will 403 on apply.
- **Quota checks** — flags creates that would exceed a quota.
- **IAM / org-policy review** — plain-English explanation of bindings, checked against
  org policy (including permanent grants of privileged roles that should be time-bound).
- **Remediation loop** — proposes a fix, applies it, and re-verifies it resolves the issue.

## Quick demo

For the full under-three-minute recording script, exact click path, rehearsal checklist,
and judge Q&A, see [`docs/DEMO_GUIDE.md`](docs/DEMO_GUIDE.md).

```bash
preflight check sample/plan.json sample/ sample/environment.json

# Apply PF-003 to an in-memory config and ask Terra to re-verify it
preflight check sample/plan.json sample/ sample/environment.json --remediate PF-003
```

The sample plan reads fully green in Terraform. PreFlight returns three findings —
a permission gap, a quota wall, and a time-bound IAM violation. See `docs/EXPECTED.md`.
The remediation run resolves PF-003, keeps PF-001/PF-002 open, and leaves `main.tf`
unchanged:

```text
Remediation result
Applied: PF-003
Resolved: PF-003
Still open: PF-001, PF-002
Reanalysis verdict: BLOCKED
Original Terraform files were not modified.
```

### Web demo

The judge-facing UI runs the same engine against the fixed synthetic scenario. It exposes
only that scenario and only the verified PF-003 remediation, so a public visitor cannot
upload arbitrary inputs or choose arbitrary prompts.

```bash
python -m uvicorn preflight.webapp:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>, run the analysis, expand the findings, then select
**Apply + re-verify PF-003** to show the remediation loop.

---

## Setup

```bash
# 1. Install
pip install -e .

# 2. Configure
cp .env.example .env
#    then add your OPENAI_API_KEY to .env  (billed to your own OpenAI account)

# 3. Run against the sample scenario
preflight check sample/plan.json sample/ sample/environment.json
```

PowerShell equivalent for step 2:

```powershell
Copy-Item .env.example .env
```

**Requirements:** Python 3.11+, an OpenAI API key with GPT-5.6 access.

### Testing it yourself (for judges)

- Fastest path: run the command above against the bundled `sample/` scenario — no cloud
  account needed, all inputs are synthetic.
- Install test extras with `pip install -e '.[dev]'`, then run the deterministic
  regression suite with `python -m pytest`.
- Run the paid live Terra regression with
  `PREFLIGHT_RUN_LIVE_TESTS=1 python -m pytest -m live` after configuring the API key.
- Live demo: https://preflight-demo-2-zl9p9.ondigitalocean.app/
- Video: recording in progress; see [`docs/DEMO_GUIDE.md`](docs/DEMO_GUIDE.md).

---

## Deploy the public demo on DigitalOcean

The repository includes `.do/app.yaml` for a one-container App Platform deployment. The
smallest shared plan is enough for the synthetic demo; no database or persistent disk is
required.

[![Deploy to DO](https://www.deploytodo.com/do-btn-blue.svg)](https://cloud.digitalocean.com/apps/new?repo=https://github.com/owlyoungish349/Pre-Flight/tree/main)

1. Push the latest commit to the public GitHub repository.
2. Select **Deploy to DO** above. The one-click flow reads `.do/deploy.template.yaml`.
3. Enter `OPENAI_API_KEY` when prompted and keep it marked as a secret. Never copy
   `.env` into the service or commit the key.
4. Confirm the `fra` region, one `web` service, and the smallest 512 MiB shared instance.
5. Create the app, wait for `/health` to pass, and open the generated
   `ondigitalocean.app` URL.
6. Run the demo once before sharing it, then add the URL and the under-three-minute video
   link to this README and the submission form.

The service uses one worker plus a process lock to serialize model runs. Identical runs
use the local content-hash response cache, but App Platform's filesystem is ephemeral, so
the first run after a rebuild can make fresh model calls. Keep an eye on OpenAI usage and
remove or disable the app after judging.

---

## How GPT-5.6 is used

GPT-5.6 is the reasoning engine, not a chatbot bolted on:

- **Structured analysis** against a strict JSON schema (`schema/findings_schema.json`) —
  the model reasons over the plan JSON, the `.tf` config, and the environment context to
  produce grounded findings with evidence, predicted errors, and fix diffs.
- **Self-critique pass** — a second call reviews the model's own findings and drops any
  not grounded in the inputs, cutting false positives.
- **Remediation loop** — after a fix is applied, the model re-analyses the patched config
  and confirms resolution. Python applies model diffs only to an in-memory config using
  exact hunk matching; unsafe, ambiguous, or unknown-file patches are rejected.
- **Model tiers:** the CLI, tests, and public demo all run **`gpt-5.6-terra`** at
  `medium` reasoning effort — Terra proved sufficient for the full analyse → critique →
  remediate pipeline at roughly half Sol's cost, which is itself part of the design.
  The tier and effort are configurable via `PREFLIGHT_MODEL` and
  `PREFLIGHT_REASONING_EFFORT`, so the same engine can run on Sol (`high`/`max`) for
  maximum-depth review. GPT-5.6 explicit prompt-cache breakpoints cover the stable
  prompt and plan/config/context prefix; a local content-hash response cache makes
  identical reruns free.

The model diagnoses and critiques findings. Python handles input parsing, strict schema
validation, phase invariants, cache/retry mechanics, and report rendering; it does not
hard-code production findings.

## How Codex was used

- Scaffolded the CLI, loaders, Pydantic contract, GPT adapter, and three-pass engine from
  the build brief and JSON Schema.
- Built the hero-scenario regression and caught the CLI's exact three-argument contract
  before wiring the paid live test.
- Verified the model slug, Structured Outputs call shape, and GPT-5.6 cache controls
  against current OpenAI developer documentation.
- **`/feedback` Session ID:** ⚠️ **TODO — run `/feedback` in the main Codex build
  thread and paste the ID here before submitting.** (Required by the submission form.)

---

## Architecture

```
plan JSON ─┐
.tf files ─┼─► engine ─► GPT-5.6 (analyse) ─► self-critique ─► remediation loop
env context┘                                                        │
                                   CLI ◄──────────┴──────────► web UI (demo)
```

See `docs/CODEX_HANDOVER.md` for the original build brief and
[`docs/PROJECT_HANDOVER.md`](docs/PROJECT_HANDOVER.md) for the implemented architecture,
deployment runbook, incident history, and current operational status.

## Project layout

```
schema/     findings JSON schema (model output contract)
prompts/    GPT-5.6 system prompt (analyse / critique / remediate modes)
sample/     synthetic hero scenario + EXPECTED.md test oracle
preflight/  the engine, CLI, OpenAI client, models, loaders, and safe patcher
web/        thin demo UI
.do/        DigitalOcean App Platform deployment spec
docs/       build brief and expected-findings notes
```

## Roadmap

- Add a GitHub Action that posts the verified report as a required pull-request check.
- Populate environment context from read-only GCP IAM, quota, and org-policy APIs.
- Add authentication, rate limiting, durable jobs, and audit-log export for team use.
- Expand Terraform resource coverage, then carry the same evidence contract to other
  cloud providers.

## License

MIT — see [LICENSE](LICENSE).

## A note on data

All inputs in `sample/` are synthetic. No proprietary or confidential data is used.
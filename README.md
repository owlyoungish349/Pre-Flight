# PreFlight

> Catch Terraform problems *before* the PR merges — the apply-time failures and policy
> violations that `terraform plan` reports as green.

<!-- Optional: add a demo GIF or screenshot here once the web UI exists. -->
<!-- Optional: add live demo URL + YouTube link once recorded. -->

**Track:** Developer Tools · **Built with:** Codex + GPT-5.6

---

## The problem

`terraform plan` shows *intended* changes — not whether `apply` will actually succeed.
A plan can be fully green and still fail on apply because the deploying service account
lacks a permission, a quota is exhausted, or an org policy forbids a binding. Those
failures surface *after* merge, when they're expensive to unwind. PreFlight closes that
gap: it reviews a plan against ground-truth environment context and flags what plan
can't see, explains it in plain English, proposes a fix, and re-verifies the fix.

<!-- TODO: 2–3 sentences on the real audience (platform/DevOps teams) and why it matters. -->

## What it does

- **Apply-failure prediction** — cross-checks required permissions for each resource
  against the deploying SA's granted roles; flags gaps that will 403 on apply.
- **Quota checks** — flags creates that would exceed a quota.
- **IAM / org-policy review** — plain-English explanation of bindings, checked against
  org policy (including permanent grants of privileged roles that should be time-bound).
- **Remediation loop** — proposes a fix, applies it, and re-verifies it resolves the issue.

## Demo (60 seconds)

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
- Live demo: <!-- TODO: URL --> · Video: <!-- TODO: YouTube link -->
- <!-- If private repo: note that testing@devpost.com and build-week-event@openai.com have access. -->

---

## How GPT-5.6 is used

<!-- Judges look for load-bearing, non-trivial model use. Fill this in specifically. -->

GPT-5.6 is the reasoning engine, not a chatbot bolted on:

- **Structured analysis** against a strict JSON schema (`schema/findings_schema.json`) —
  the model reasons over the plan JSON, the `.tf` config, and the environment context to
  produce grounded findings with evidence, predicted errors, and fix diffs.
- **Self-critique pass** — a second call reviews the model's own findings and drops any
  not grounded in the inputs, cutting false positives.
- **Remediation loop** — after a fix is applied, the model re-analyses the patched config
  and confirms resolution. Python applies model diffs only to an in-memory config using
  exact hunk matching; unsafe, ambiguous, or unknown-file patches are rejected.
- **Model tiers:** Terra/Luna during development, Sol (`high`/`max` effort) for final runs.
  The current CLI defaults to `gpt-5.6-terra` with medium reasoning. GPT-5.6 explicit
  prompt-cache breakpoints cover the stable prompt and plan/config/context prefix; a
  local content-hash response cache makes identical reruns free.

The model diagnoses and critiques findings. Python handles input parsing, strict schema
validation, phase invariants, cache/retry mechanics, and report rendering; it does not
hard-code production findings.

## How Codex was used

<!-- Judges explicitly reward this. Be concrete — workflow, key decisions, where it accelerated you. -->

- Scaffolded the CLI, loaders, Pydantic contract, GPT adapter, and three-pass engine from
  the build brief and JSON Schema.
- Built the hero-scenario regression and caught the CLI's exact three-argument contract
  before wiring the paid live test.
- Verified the model slug, Structured Outputs call shape, and GPT-5.6 cache controls
  against current OpenAI developer documentation.
- **`/feedback` Session ID:** <!-- TODO: paste from your main Codex build thread. -->

---

## Architecture

```
plan JSON ─┐
.tf files ─┼─► engine ─► GPT-5.6 (analyse) ─► self-critique ─► remediation loop
env context┘                                                        │
                                   CLI ◄──────────┴──────────► web UI (demo)
```

See `docs/CODEX_HANDOVER.md` for the full build brief and design rationale.

## Project layout

```
schema/     findings JSON schema (model output contract)
prompts/    GPT-5.6 system prompt (analyse / critique / remediate modes)
sample/     synthetic hero scenario + EXPECTED.md test oracle
preflight/  the engine, CLI, OpenAI client, models, loaders, and safe patcher
web/        thin demo UI
docs/       build brief and expected-findings notes
```

## Roadmap

<!-- The platform vision goes HERE (not in the build). Gives judges the ambition story. -->

- <!-- TODO: GitHub Action / PR-comment bot -->
- <!-- TODO: more resource types, multi-cloud, audit-log export -->

## License

MIT — see [LICENSE](LICENSE).

## A note on data

All inputs in `sample/` are synthetic. No proprietary or confidential data is used.

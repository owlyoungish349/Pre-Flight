# PreFlight — Codex Build Brief

> Paste this file into your Codex thread first. It is the source of truth for what
> we are building and how. The other three artifacts (`schema/findings_schema.json`,
> `prompts/system_prompt.md`, `sample/*`) are referenced throughout.

---

## 1. What we are building

**PreFlight** is a pre-merge safety check for Terraform on GCP. It reads a Terraform
plan plus the config and a small environment-context file, and uses **GPT-5.6** to
produce a structured review that catches problems `terraform plan` *cannot* see —
apply-time permission gaps, quota exhaustion, and IAM/org-policy violations — then
explains each in plain English, proposes a minimal fix as a diff, and re-checks that
the fix resolves the issue.

**The core insight:** `terraform plan` shows *intended* changes, not whether apply
will *succeed*. A plan can be fully green and still fail on apply because the
deploying service account lacks a permission, a quota is at its limit, or an org
policy forbids a binding. PreFlight closes that gap before the PR is merged.

**Hero demo moment:** load a plan that reads green, watch PreFlight flag
"this will fail on apply — the deploying SA lacks `compute.subnetworks.create`",
point to the exact resource, and propose the fix. That 30 seconds is the whole pitch.

---

## 2. Hackathon constraints (do not drift from these)

- **Track:** Developer Tools.
- **Required:** built *with* Codex (this is how we build) and uses **GPT-5.6** as the
  reasoning engine inside the product. Both must be load-bearing, not decorative.
- **Deadline:** Tuesday **July 21, 5:00 PM PT** (hard). Treat Monday as done-building.
- **Deliverables:** working project + public repo + README + <3-min YouTube demo with
  voiceover covering *what it does, how Codex was used, how GPT-5.6 is used* +
  the `/feedback` Codex Session ID from this build thread.
- **Data:** synthetic only. No real Lloyds data, docs, screenshots, or code. The
  problem is ours to use; their data is not.

---

## 3. Scope discipline (read before writing code)

Build ONE narrow tool that works end-to-end. Do **not** build a platform. The judging
rubric rewards a *complete, coherent product experience* over a broad proof-of-concept.
Breadth kills the demo and dilutes the one edge we have (domain-grounded specificity).

Ambition goes into *depth of reasoning*, not surface area — specifically the
**remediation loop** (analyse → critique → fix → re-verify). Paint the bigger platform
vision in the README/video, don't build it.

**In scope (v1):** the analysis engine, a CLI, one thin web UI for the demo, 2-3
synthetic scenarios.
**Stretch only if ahead by the weekend:** a GitHub Action wrapper.
**Out of scope:** auth, user accounts, multi-cloud, real GCP deployment, settings UI.

---

## 4. Architecture

```
Terraform plan JSON ─┐
Terraform .tf files ─┼─► [ Engine ] ─► GPT-5.6 (structured findings) ─► [ Self-critique pass ]
Environment context ─┘        │                                                   │
                              └──────────────► [ Remediation loop ] ◄─────────────┘
                                                       │
                                    CLI  ◄──────────────┼──────────────►  Web UI (demo)
                                                       │
                                          (stretch) GitHub Action
```

- **Engine** is the product. Everything else is a thin surface over it.
- **CLI** first (authentic for a dev tool, `pip install`-able for judges).
- **Web UI** is a thin frontend for a bulletproof, visual demo — paste inputs, render report.
- The **environment-context file** (`sample/environment.json`) is what makes apply-time
  prediction real. Without it the tool is guessing; with it, it reasons from ground truth.

---

## 5. Suggested repo structure

```
preflight/
├── README.md                      # setup, sample data, testing, Codex+GPT-5.6 story
├── LICENSE                        # e.g. MIT (public repo needs a license)
├── pyproject.toml
├── preflight/
│   ├── __init__.py
│   ├── cli.py                     # `typer` CLI: preflight check <plan> <config_dir> <env>
│   ├── engine.py                  # orchestrates: load → analyse → critique → remediate
│   ├── models.py                  # pydantic models mirroring schema/findings_schema.json
│   ├── gpt.py                     # OpenAI client wrapper (tier selection, caching, retries)
│   ├── loaders.py                 # parse plan JSON, read .tf files, load env context
│   └── prompts/
│       └── system_prompt.md       # from prompts/system_prompt.md
├── schema/
│   └── findings_schema.json       # contract for model output
├── sample/
│   ├── main.tf
│   ├── plan.json
│   └── environment.json
├── web/                           # thin demo UI (React or plain HTML+fetch)
└── tests/
    └── test_engine.py             # assert hero scenario yields the 3 expected findings
```

---

## 6. GPT-5.6 model strategy (from the July 9 2026 launch page)

| Need | Tier | Why |
|---|---|---|
| Dev / iteration / most testing | **Terra** ($2.50/$15) or **Luna** ($1/$6) | Cheap, plenty good for wiring |
| Final hero analysis + video recording | **Sol** ($5/$30) | Best reasoning; use `high`/`max` effort |
| Optional self-critique pass | Terra | Doesn't need flagship |

**Cost controls (implement these in `gpt.py`):**
- **Prompt caching.** The plan JSON + `.tf` + environment context is a large static
  prefix reused across the analysis + critique + remediation calls. Cache it (GPT-5.6
  supports explicit cache breakpoints, 30-min min cache life, 90% discount on cache reads).
- **Local response cache** keyed by input hash so re-runs during dev cost nothing.
- **Ceiling:** leave OpenAI Auto top-up OFF. No student credit covers the API bill.
- Optional: GPT-5.6 **Programmatic Tool Calling** (Responses API) can filter large plan
  JSON in-memory rather than round-tripping it — nice for token efficiency if time allows,
  but not required for v1.

**For the "meaningful GPT-5.6 usage" narrative** (README + video): describe the reasoning
pipeline — structured findings against a schema, a self-critique pass that drops
ungrounded findings, and a remediation loop that re-verifies fixes. Don't argue "only
GPT-5.6 could do this" (not the bar being judged); show it doing load-bearing reasoning.

---

## 7. Build plan (condensed — today is Wed Jul 15)

- **Wed–Thu (Days 1–2):** scaffold CLI + `models.py` from the schema. Get the **hero
  scenario** (`sample/*`) working end-to-end: green plan → 3 findings (permission gap,
  quota, IAM/org-policy). Nail this before anything else.
- **Fri (Day 3):** IAM explainer polish + the **self-critique verification pass**
  (model reviews its own findings, drops unsupported ones). This is the Tech
  Implementation score.
- **Sat (Day 4):** thin **web UI** over the engine. Make it coherent, not a POC — that's
  the Design score. Let Codex drive the frontend.
- **Sun (Day 5):** 2-3 synthetic scenarios, tighten diff quality, add audit-log export.
  GitHub Action only if ahead.
- **Mon (Day 6):** ship-prep — README, record demo video, grab `/feedback` Session ID.
- **Tue (Day 7):** buffer + submit by early afternoon. Never 4:59.

---

## 8. Definition of done for the demo

- `preflight check sample/plan.json sample/ sample/environment.json` returns exactly the
  three expected findings (see `sample/EXPECTED.md` note below), each with a resource
  address, a plain-English explanation, a predicted apply error where relevant, and a
  suggested fix diff.
- The tool does **not** flag the `lloyds.example` member domain (it's allowed) — proving
  precision, not just noise.
- The remediation loop shows at least one fix applied and re-verified as resolved.
- Web UI renders the report legibly with the flagged resource block visible.

**Expected findings for the hero scenario:**
1. **BLOCKER — apply failure:** `google_compute_network.core` / `google_compute_subnetwork.app`
   need `compute.networks.create` / `compute.subnetworks.create`; deployer SA's roles
   (`container.admin`, `storage.admin`, `iam.serviceAccountUser`) don't include them.
2. **BLOCKER — quota:** `compute.googleapis.com/networks` is at 5/5; creating `lz-core-vpc`
   exceeds quota → apply fails.
3. **HIGH — IAM/org-policy:** `google_project_iam_member.platform_admins` grants
   `roles/owner` at project level — violates `disallow_project_level_owner` and is a
   privileged role granted permanently where policy requires time-bound (Entra/PIM).
   Suggested fix: replace with least-privilege roles or a time-bound binding.

---

## 9. Guardrails for Codex

- Output from GPT-5.6 must validate against `schema/findings_schema.json`. Reject/repair
  non-conforming JSON before use.
- Never invent permissions or policies not present in the environment context — ground
  every finding in provided inputs and cite the evidence field.
- Keep the engine model-agnostic behind `gpt.py` so tier swaps are one line.
- Write `tests/test_engine.py` against the hero scenario early — it's your regression net.

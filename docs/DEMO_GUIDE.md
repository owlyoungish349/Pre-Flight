# PreFlight demo guide

This guide is for the public judge demo at:

https://preflight-demo-2-zl9p9.ondigitalocean.app/

Target length: **2 minutes 40 seconds**. The hard ceiling is three minutes.

## The one-sentence pitch

PreFlight catches Terraform changes that look green in `terraform plan` but will fail
at apply time because of missing permissions, exhausted quota, or organization policy.

## What the demo must prove

By the end, a judge should understand four things:

1. A green Terraform plan is not proof that apply will succeed.
2. PreFlight reasons over the plan, source configuration, and ground-truth environment
   context using GPT-5.6 Terra.
3. A separate critique pass verifies evidence and removes unsupported findings.
4. A proposed fix is applied only to an in-memory copy and re-analysed before PreFlight
   declares the finding resolved.

## Recording setup

Do this before recording:

- Use a 1080p recording at 30 fps, with browser zoom around 90-100%.
- Close email, chat, cloud dashboards, terminals containing secrets, and personal tabs.
- Disable notifications and hide the bookmarks bar if it contains personal information.
- Open only the public demo and, optionally, the GitHub README in a second tab.
- Load the demo once and confirm the report and remediation are available. Successful
  jobs are cached in the running container, so the recorded run should be fast.
- Return to the top of the page and collapse any open findings before recording.
- Never show the DigitalOcean environment-variable page or the OpenAI API key.
- Rehearse the script three times. Aim for 2:30-2:45, leaving a small editing margin.

## Exact click path

1. Start at the top of the PreFlight page.
2. Point at the headline and the three proof figures.
3. Scroll to **Hero scenario**.
4. Select `plan.json`, then `environment.json`, then return to `main.tf`.
5. Click **Run sample preflight**.
6. In the report, expand `PF-001` and briefly point at its predicted error and evidence.
7. Expand `PF-003` and point at the prohibited permanent Owner binding.
8. Click **Apply in memory & re-verify** inside `PF-003`.
9. Finish on the re-verification card and in-memory diff.

Do not expand every card or read every paragraph. The judge can inspect those after the
video. Use `PF-001` to prove depth and `PF-003` to demonstrate the remediation loop.

## Timed voiceover script

### 0:00-0:15 — Hook

**Show:** The hero headline and **Run sample preflight** button.

**Say:**

> Terraform says this change is safe to apply. It plans five clean creates. But the
> plan cannot see the deployer's real permissions, live quota usage, or organization
> policy. PreFlight checks those hidden failure modes before the pull request merges.

### 0:15-0:42 — Inputs and ground truth

**Show:** Scroll to **Hero scenario**. Click `plan.json`, then `environment.json`.

**Say:**

> The input is a synthetic GCP landing-zone change. The plan is green: five to add,
> zero to change, zero to destroy. PreFlight combines that plan with the Terraform
> source and a small environment-context file containing the service account's roles,
> current quotas, policy rules, and a role-to-permission index. That context makes the
> diagnosis grounded rather than guessed.

### 0:42-1:02 — Reasoning pipeline

**Show:** Click **Run sample preflight** and point at the Analyse and Critique cards.

**Say:**

> GPT-5.6 Terra first analyses all three inputs into a strict Pydantic structured-output
> contract. A second critique pass challenges every claim against its evidence and keeps
> only verified findings. Python then validates IDs, counts, severity, and verdict before
> the report reaches the UI.

If the request takes a few seconds, pause and let the phase cards animate. Do not fill
the time with implementation trivia.

If the report instead appears near-instantly (warm cache), add this one transparent
sentence so it does not read as mocked:

> This run is served from a cached, verified live analysis — a cold run takes about
> thirty seconds while Terra reasons through both passes.

### 1:02-1:42 — The three findings

**Show:** The report banner, then expand `PF-001`.

**Say:**

> The result blocks the merge with exactly three verified findings. PF-001 predicts a
> 403 because the deployer cannot create the network or subnet. PF-002 catches that the
> global VPC-network quota is already five out of five. PF-003 finds a permanent
> project-level Owner grant that violates the supplied policy. Notice that the allowed
> member domain is not flagged; the review is precise, not just noisy.

Point briefly at **Predicted apply error**, **Evidence**, and **Suggested fix** in
`PF-001`. Do not read the full text aloud.

### 1:42-2:20 — Remediation payoff

**Show:** Expand `PF-003`, then click **Apply in memory & re-verify**.

**Say:**

> PreFlight proposes removing the prohibited Owner binding. For safety, it never edits
> the repository in this demo. A conservative patcher applies the exact diff to an
> in-memory copy, rejects unknown files or ambiguous hunks, and asks Terra to re-analyse
> the patched configuration.

**Show:** The re-verification card and removed Terraform block.

**Say:**

> Re-verification confirms that PF-003 is resolved. The permission and quota blockers
> correctly remain open, and the source file is untouched. A fix is not treated as done
> merely because it looks plausible; it has to survive another analysis.

### 2:20-2:40 — Codex, GPT-5.6, and close

**Show:** Keep the re-verification result visible. Optionally end on the footer showing
**Built with Codex + GPT-5.6**.

**Say:**

> Codex helped turn the initial schema and hero scenario into the CLI, tests, safe
> remediation engine, web experience, and cloud deployment. GPT-5.6 is load-bearing at
> runtime: it diagnoses, critiques, and re-verifies the infrastructure change. PreFlight
> makes the invisible apply failure visible before merge, before apply, and before an
> incident.

Stop recording immediately after the final sentence.

## Shorter backup script

Use this if the recorded video must be reduced to about 90 seconds:

> Terraform plans five clean creates, but plan cannot see the deployer's permissions,
> live quota, or organization policy. PreFlight combines the plan, Terraform source,
> and synthetic environment context. GPT-5.6 Terra analyses those inputs, then critiques
> its own findings against a strict schema and evidence contract. It finds three hidden
> issues: missing network-create permissions, an exhausted VPC quota, and a prohibited
> permanent Owner grant. Here is the key step: PreFlight applies the Owner-removal diff
> only to an in-memory copy and re-analyses it. PF-003 is verified as resolved, PF-001
> and PF-002 remain open, and the repository is untouched. Codex was used to build the
> tested CLI, reasoning pipeline, safe patcher, UI, and deployment. This is how PreFlight
> catches the failure before the pull request merges.

## Likely judge questions

### Why is this better than `terraform plan` or static analysis?

Plan describes intended resource changes. PreFlight adds deployment identity,
role-to-permission coverage, current quota, and organization-policy context. Static
rules remain useful; PreFlight focuses on cross-input reasoning and a verified
remediation loop.

### What is GPT-5.6 doing that normal Python is not?

Terra connects resource intent to permissions, roles, quota, policies, source context,
and likely apply errors; consolidates related root causes; explains them; proposes a
minimal diff; critiques the evidence; and re-analyses the patched configuration. Python
owns deterministic validation, orchestration, caching, and patch safety.

### How do you control hallucinations?

The prompt treats the environment file as authoritative, every finding requires an
evidence reference, output is schema constrained, and CRITIQUE independently re-checks
the ANALYSE result. Pydantic validates counts and verdict, while deterministic engine
rules own stable finding IDs and product severity policy.

### Does the model edit real infrastructure code?

No. The demo accepts only the bundled synthetic scenario. The patcher works on a copied
in-memory mapping and rejects path traversal, unknown files, new or deleted files,
renames, fuzzy matches, and ambiguous hunks. The source file is never modified.

### Why is the environment context a file?

It makes the prototype deterministic and safe to demonstrate. A production integration
would populate the same contract from cloud IAM, quota, and organization-policy APIs in
CI rather than asking a developer to maintain it manually.

### How is cost controlled?

The stable prompt and input prefix use OpenAI prompt-cache controls. Identical responses
also use a local content-hash cache. The public app serializes model work and retains one
successful analysis and remediation job per container.

### What would you build next?

The next step is a GitHub Action that generates the environment context from read-only
cloud APIs and posts the verified report as a pull-request check. After that: more
Terraform resource types, audit output, authentication, and multi-tenant persistence.

## Failure recovery during recording

- **The report appears instantly:** This is expected because the verified job is cached.
  Continue the narration normally, and include the one-sentence cache-transparency line
  from the "Reasoning pipeline" section so a skeptical judge does not read the speed as
  a mocked result.
- **The app takes 20-40 seconds:** Keep the phase rail on screen and use the time to
  explain ANALYSE versus CRITIQUE. Cut dead time in editing.
- **A request fails:** Stop the take. Confirm `/health`, inspect DigitalOcean runtime
  logs, and retry only after the app is healthy.
- **The app was rebuilt:** Run analysis and remediation once before recording to warm
  the model and job caches.
- **The model result differs from the expected scenario:** Do not record it. The deployed
  engine should canonicalize the hero contract; verify the app is on commit `8098e90` or
  later, then force a rebuild.

## Submission checklist

- [ ] Video is under three minutes.
- [ ] Voiceover covers what the product does.
- [ ] Voiceover explains how Codex was used.
- [ ] Voiceover explains the load-bearing GPT-5.6 pipeline.
- [ ] No API key, cloud secret, private tab, or personal notification is visible.
- [ ] Public URL works in a private browser window.
- [ ] YouTube visibility is **Public**. The Official Rules require the video to be
      "uploaded to and made publicly visible on YouTube" — Unlisted or Private does
      not satisfy this and risks disqualification.
- [ ] YouTube link replaces the placeholder in `README.md`.
- [ ] Public demo and video links are added to the submission form.
- [ ] The required Codex `/feedback` session ID is added to the README/submission.
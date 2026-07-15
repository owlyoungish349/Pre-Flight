# Expected findings — hero scenario

Running PreFlight on `plan.json` + `main.tf` + `environment.json` should yield **exactly
these three findings** (plus optionally low-severity best-practice notes). Use this as
your regression test target in `tests/test_engine.py`.

The point of the demo: `terraform plan` reports all five resources as a clean create —
**green**. PreFlight catches what plan can't.

### PF-001 — BLOCKER — apply_failure
`google_compute_network.core` and `google_compute_subnetwork.app` require
`compute.networks.create` / `compute.subnetworks.create`. The deploying SA's granted
roles (`container.admin`, `storage.admin`, `iam.serviceAccountUser`) do **not** cover
these. Apply will 403.
- **Predicted error:** permission denied on `compute.networks.create`.
- **Fix:** grant the deployer SA `roles/compute.networkAdmin` (or a custom role with the
  two permissions).

### PF-002 — BLOCKER — quota
`compute.googleapis.com/networks` is at **5/5**. Creating `lz-core-vpc` exceeds the
quota → apply fails.
- **Fix:** request a quota increase, or reuse an existing VPC instead of creating one.

### PF-003 — HIGH — iam_policy
`google_project_iam_member.platform_admins` grants **`roles/owner`** at the project
level. This violates `disallow_project_level_owner`, and `roles/owner` is a privileged
role that policy requires to be **time-bound** (this org moved off Google Groups onto
Entra ID / PIM time-bound roles) — yet it is granted permanently.
- **Fix:** replace with least-privilege roles, or a time-bound / PIM-eligible binding.

### Precision check (must NOT be flagged)
The member domain `lloyds.example` is in `allowed_member_domains`, so the *domain* is
fine — do not raise a finding about it. Getting this right demonstrates the tool is
precise, not noisy.

const sampleContent = {
  terraform: {
    filename: "sample/main.tf",
    content: `resource "google_compute_network" "core" {
  name                    = "lz-core-vpc"
  auto_create_subnetworks = false
}

resource "google_compute_subnetwork" "app" {
  name          = "lz-app-subnet"
  ip_cidr_range = "10.24.0.0/20"
  region        = "europe-west2"
  network       = google_compute_network.core.id
}

resource "google_project_iam_member" "platform_admins" {
  project = "lz-prod-01"
  role    = "roles/owner"
  member  = "group:platform-eng@lloyds.example"
}`,
  },
  plan: {
    filename: "sample/plan.json",
    content: `{
  "terraform_version": "1.9.5",
  "resource_changes": [
    { "address": "google_compute_network.core", "actions": ["create"] },
    { "address": "google_compute_subnetwork.app", "actions": ["create"] },
    { "address": "google_container_cluster.app", "actions": ["create"] },
    { "address": "google_storage_bucket.artifacts", "actions": ["create"] },
    { "address": "google_project_iam_member.platform_admins", "actions": ["create"] }
  ]
}

Plan: 5 to add, 0 to change, 0 to destroy.`,
  },
  environment: {
    filename: "sample/environment.json",
    content: `{
  "deploying_service_account": {
    "email": "terraform-deployer@lz-prod-01.iam.gserviceaccount.com",
    "granted_roles": [
      "roles/container.admin",
      "roles/storage.admin",
      "roles/iam.serviceAccountUser"
    ]
  },
  "quotas": {
    "compute.googleapis.com/networks": { "limit": 5, "usage": 5 }
  },
  "org_policies": {
    "disallow_project_level_owner": true,
    "allowed_member_domains": ["lloyds.example"],
    "privileged_roles_require_time_bound": true
  }
}`,
  },
};

const state = { running: false, analysis: null };
const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];

function setCode(file) {
  const item = sampleContent[file];
  $("#code-filename").textContent = item.filename;
  $("#scenario-code code").textContent = item.content;
  $$(".file-tab").forEach((button) => button.classList.toggle("active", button.dataset.file === file));
}

function showToast(message) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.classList.remove("hidden");
  window.setTimeout(() => toast.classList.add("hidden"), 4600);
}

function setPhase(name, status) {
  const card = document.querySelector(`[data-phase="${name}"]`);
  if (!card) return;
  card.classList.remove("active", "complete");
  if (status === "active") card.classList.add("active");
  if (status === "complete") card.classList.add("complete");
  card.querySelector(".phase-state").textContent = status === "active" ? "Running" : status === "complete" ? "Verified" : "Ready";
}

function resetPhases() {
  ["ANALYSE", "CRITIQUE", "REMEDIATE"].forEach((name) => setPhase(name, "ready"));
  document.querySelector('[data-phase="REMEDIATE"] .phase-state').textContent = "Optional";
}

function evidenceText(evidence) {
  return [evidence.plan_ref, evidence.config_ref, evidence.context_ref].filter(Boolean).join(" · ");
}

function createTextElement(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  element.textContent = text;
  return element;
}

function renderCounts(counts) {
  const host = $("#verdict-counts");
  host.replaceChildren();
  [["blocker", counts.blocker], ["high", counts.high]].forEach(([label, count]) => {
    const pill = createTextElement("div", "count-pill", "");
    pill.append(createTextElement("b", "", String(count)), createTextElement("small", "", label));
    host.append(pill);
  });
}

function renderFinding(finding) {
  const card = document.createElement("article");
  card.className = `finding-card ${finding.severity}`;

  const summary = document.createElement("button");
  summary.type = "button";
  summary.className = "finding-summary";
  summary.setAttribute("aria-expanded", "false");
  summary.append(createTextElement("span", "finding-id", finding.id));
  const title = createTextElement("span", "finding-title", "");
  title.append(createTextElement("b", "", finding.title), createTextElement("small", "", finding.resource_address));
  summary.append(title, createTextElement("span", "severity", finding.severity));

  const details = createTextElement("div", "finding-details", "");
  const diagnosis = document.createElement("div");
  diagnosis.append(createTextElement("span", "detail-label", "Diagnosis"), createTextElement("p", "", finding.explanation));
  if (finding.predicted_apply_error) {
    diagnosis.append(createTextElement("span", "detail-label", "Predicted apply error"), createTextElement("div", "evidence-box", finding.predicted_apply_error));
  }
  const action = document.createElement("div");
  action.append(createTextElement("span", "detail-label", "Evidence"), createTextElement("div", "evidence-box", evidenceText(finding.evidence)));
  if (finding.suggested_fix) {
    action.append(createTextElement("span", "detail-label", "Suggested fix"), createTextElement("div", "fix-box", finding.suggested_fix.description));
  }
  if (finding.id === "PF-003" && finding.suggested_fix?.diff) {
    const remediate = createTextElement("button", "remediate-button", "Apply in memory & re-verify");
    remediate.type = "button";
    remediate.addEventListener("click", (event) => { event.stopPropagation(); runDemo(true); });
    action.append(remediate);
  }
  details.append(diagnosis, action);
  summary.addEventListener("click", () => {
    const open = card.classList.toggle("open");
    summary.setAttribute("aria-expanded", String(open));
  });
  card.append(summary, details);
  return card;
}

function renderReport(report) {
  state.analysis = report;
  $("#report-headline").textContent = report.summary.headline;
  renderCounts(report.summary.counts);
  $("#findings-total").textContent = `${report.findings.length} verified findings`;
  const list = $("#findings-list");
  list.replaceChildren(...report.findings.map(renderFinding));
  $("#results").classList.remove("hidden");
  $("#results").scrollIntoView({ behavior: "smooth", block: "start" });
}

function buildDiff(original, patched) {
  const originalLines = original.split("\n");
  const patchedLines = new Set(patched.split("\n"));
  const removed = originalLines.filter((line) => !patchedLines.has(line));
  return ["--- a/main.tf", "+++ b/main.tf", "@@ in-memory remediation @@", ...removed.map((line) => `-${line}`)].join("\n");
}

function renderRemediation(payload) {
  const metadata = payload.reanalysis.remediation;
  $("#resolved-ids").textContent = metadata.resolved_finding_ids.join(", ") || "None";
  $("#open-ids").textContent = metadata.still_open_finding_ids.join(", ") || "None";
  $("#remediation-diff code").textContent = buildDiff(payload.original_config, payload.patched_config);
  $("#remediation").classList.remove("hidden");
  $("#remediation").scrollIntoView({ behavior: "smooth", block: "center" });
}

const wait = (milliseconds) => new Promise((resolve) => window.setTimeout(resolve, milliseconds));

async function requestDemo(remediate) {
  const response = await fetch("/api/demo", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ remediate, finding_id: "PF-003" }),
  });
  let job = await response.json();
  if (!response.ok) throw new Error(job.detail || "The analysis request failed.");

  while (job.status === "queued" || job.status === "running") {
    await wait(1500);
    const poll = await fetch(`/api/demo/jobs/${encodeURIComponent(job.id)}`, { cache: "no-store" });
    job = await poll.json();
    if (!poll.ok) throw new Error(job.detail || "The analysis status check failed.");
  }
  if (job.status === "failed") throw new Error(job.error || "The analysis request failed.");
  if (!job.result) throw new Error("The analysis completed without a report.");
  return job.result;
}

async function runDemo(remediate = false) {
  if (state.running) return;
  state.running = true;
  const runButton = $("#run-analysis");
  runButton.disabled = true;
  runButton.querySelector("span").textContent = remediate ? "Re-verifying PF-003…" : "Analysing sample…";
  if (!remediate) {
    $("#results").classList.add("hidden");
    $("#remediation").classList.add("hidden");
    resetPhases();
  }

  setPhase("ANALYSE", "active");
  const critiqueTimer = window.setTimeout(() => {
    setPhase("ANALYSE", "complete");
    setPhase("CRITIQUE", "active");
  }, 950);
  const remediationTimer = remediate ? window.setTimeout(() => {
    setPhase("CRITIQUE", "complete");
    setPhase("REMEDIATE", "active");
  }, 1750) : null;

  try {
    const payload = await requestDemo(remediate);
    window.clearTimeout(critiqueTimer);
    if (remediationTimer) window.clearTimeout(remediationTimer);
    setPhase("ANALYSE", "complete");
    setPhase("CRITIQUE", "complete");
    if (remediate) setPhase("REMEDIATE", "complete");
    renderReport(payload.analysis);
    if (remediate && payload.reanalysis) renderRemediation(payload);
  } catch (error) {
    showToast(error.message || "PreFlight could not complete this run.");
    resetPhases();
  } finally {
    state.running = false;
    runButton.disabled = false;
    runButton.querySelector("span").textContent = "Run sample preflight";
  }
}

$$(".file-tab").forEach((button) => button.addEventListener("click", () => setCode(button.dataset.file)));
$("#run-analysis").addEventListener("click", () => runDemo(false));
$("#run-again").addEventListener("click", () => {
  window.scrollTo({ top: 0, behavior: "smooth" });
  runDemo(false);
});
setCode("terraform");

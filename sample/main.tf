# Greenfield GCP landing zone — SYNTHETIC sample data (no real Lloyds data).
# Deployed by service account: terraform-deployer@lz-prod-01.iam.gserviceaccount.com
#
# This config produces a fully GREEN `terraform plan`. PreFlight should nonetheless
# surface three problems that plan cannot see (see sample/EXPECTED.md).

terraform {
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.0"
    }
  }
}

provider "google" {
  project = "lz-prod-01"
  region  = "europe-west2"
}

# --- Networking -------------------------------------------------------------
resource "google_compute_network" "core" {
  name                    = "lz-core-vpc"
  auto_create_subnetworks = false
}

resource "google_compute_subnetwork" "app" {
  name          = "lz-app-subnet"
  ip_cidr_range = "10.24.0.0/20"
  region        = "europe-west2"
  network       = google_compute_network.core.id
}

# --- GKE --------------------------------------------------------------------
resource "google_container_cluster" "app" {
  name               = "lz-app-gke"
  location           = "europe-west2"
  network            = google_compute_network.core.id
  subnetwork         = google_compute_subnetwork.app.id
  initial_node_count = 3
  # node_config elided for brevity
}

# --- Storage ----------------------------------------------------------------
resource "google_storage_bucket" "artifacts" {
  name                        = "lz-prod-01-artifacts"
  location                    = "EUROPE-WEST2"
  uniform_bucket_level_access = true
}

# --- IAM --------------------------------------------------------------------
# Grants the platform engineering group broad project access.
resource "google_project_iam_member" "platform_admins" {
  project = "lz-prod-01"
  role    = "roles/owner"
  member  = "group:platform-eng@lloyds.example"
}

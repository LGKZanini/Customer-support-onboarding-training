# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

# Main Terraform Entrypoint for Customer Support Agent Infrastructure

terraform {
  required_version = ">= 1.5.0"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = ">= 5.0.0"
    }
  }
}

# Local variables for resource naming
locals {
  service_account_email = google_service_account.agent_sa.email
}

# Application Service Account creation
resource "google_service_account" "agent_sa" {
  project      = var.project_id
  account_id   = "${var.project_name}-sa"
  display_name = "Service Account for Customer Support Agent"

  depends_on = [google_project_service.gcp_services]
}

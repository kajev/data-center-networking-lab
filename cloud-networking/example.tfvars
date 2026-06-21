# example.tfvars
# ---------------------------------------------------------------------------
# Copy this to terraform.tfvars (or pass with -var-file) and edit. The ONLY
# value you MUST set is project_id; everything else has a sensible default in
# variables.tf that matches ARCHITECTURE.md section 4.
#
#   terraform plan  -var-file=example.tfvars
#   terraform apply -var-file=example.tfvars
# ---------------------------------------------------------------------------

# REQUIRED: the GCP project to deploy into.
project_id = "your-gcp-project"

# --- Commonly overridden (defaults shown; uncomment to change) ---------------

# Regions / zones — change if the defaults are unavailable to your account.
# region_east = "us-east1"
# region_west = "us-west1"
# zone_east   = "us-east1-b"
# zone_west   = "us-west1-b"

# Machine type — e2-micro is free-tier-friendly; bump for more throughput.
# machine_type = "e2-micro"

# Boot image (string, NOT a data source). Latest Debian 12 by family path.
# image = "debian-cloud/debian-12"

# SSH source range. Default is the GCP IAP range (35.235.240.0/20), so SSH is
# reachable ONLY via `gcloud compute ssh --tunnel-through-iap`. Override only if
# you front the VMs with a specific bastion/jump host CIDR.
# ssh_source_range = "35.235.240.0/20"

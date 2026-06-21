# versions.tf
# ---------------------------------------------------------------------------
# Pins the Terraform CLI and provider versions for this component.
#
# WHAT: declares the minimum Terraform version and the exact provider source
#       + version constraint used to build the GCP resources.
# WHY:  pinning makes `terraform validate` deterministic in CI and prevents a
#       future provider major version (with breaking schema changes) from
#       silently altering the plan. We target the google provider 5.x line,
#       which is current and stable for VPC / compute / firewall resources.
# ---------------------------------------------------------------------------

terraform {
  # ARCHITECTURE.md section 5 mandates Terraform >= 1.5.
  required_version = ">= 1.5"

  required_providers {
    google = {
      source = "hashicorp/google"
      # ~> 5.0 allows 5.x but not 6.x, so a provider major bump cannot break us
      # without an explicit, reviewed version change.
      version = "~> 5.0"
    }
  }
}

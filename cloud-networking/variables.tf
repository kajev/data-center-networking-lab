# variables.tf
# ---------------------------------------------------------------------------
# Input variables for the cloud-networking component.
#
# WHAT: every tunable knob for the two-VPC / VXLAN-overlay lab.
# WHY:  defaults are chosen so that `terraform validate` succeeds with ONLY
#       `project_id` left unset. We deliberately avoid any value that would
#       require an API call at plan/validate time (e.g. data sources), so the
#       configuration validates without real GCP credentials.
#
# The fixed addressing below is the single source of truth's plan
# (ARCHITECTURE.md section 4) expressed as variables so the rest of the config
# stays DRY and self-documenting.
# ---------------------------------------------------------------------------

variable "project_id" {
  description = "GCP project ID to deploy into. No default on purpose: this is the one value an operator MUST supply (via -var or a .tfvars file)."
  type        = string
  # No default => Terraform will not invent a project. validate still passes
  # because validate does not require variable values to be set.
}

# --- Regions -----------------------------------------------------------------

variable "region_east" {
  description = "Region for vpc-east / subnet-east / vm-east."
  type        = string
  default     = "us-east1"
}

variable "region_west" {
  description = "Region for vpc-west / subnet-west / vm-west."
  type        = string
  default     = "us-west1"
}

# --- Zones -------------------------------------------------------------------
# Instances are zonal resources, so each VM needs a concrete zone inside its
# region. We default to zone "-b" in each region (a commonly-available zone).

variable "zone_east" {
  description = "Zone for vm-east (must be inside region_east)."
  type        = string
  default     = "us-east1-b"
}

variable "zone_west" {
  description = "Zone for vm-west (must be inside region_west)."
  type        = string
  default     = "us-west1-b"
}

# --- Compute -----------------------------------------------------------------

variable "machine_type" {
  description = "Machine type for both VMs. e2-micro keeps the lab inside / near the GCP free tier."
  type        = string
  default     = "e2-micro"
}

variable "image" {
  description = <<-EOT
    Boot image reference for both VMs, given as a STRING (not a data source).
    Using the well-known family path 'debian-cloud/debian-12' lets GCP resolve
    the latest Debian 12 (Bookworm) image at apply time WITHOUT a data source,
    so `terraform validate` needs no API access / credentials.
  EOT
  type        = string
  default     = "debian-cloud/debian-12"
}

# --- Addressing (matches ARCHITECTURE.md section 4) --------------------------

variable "subnet_east_cidr" {
  description = "Underlay CIDR for subnet-east."
  type        = string
  default     = "10.30.0.0/24"
}

variable "subnet_west_cidr" {
  description = "Underlay CIDR for subnet-west."
  type        = string
  default     = "10.31.0.0/24"
}

variable "vm_east_ip" {
  description = "Fixed private (underlay) IP of vm-east inside subnet-east."
  type        = string
  default     = "10.30.0.10"
}

variable "vm_west_ip" {
  description = "Fixed private (underlay) IP of vm-west inside subnet-west."
  type        = string
  default     = "10.31.0.10"
}

variable "overlay_east_ip" {
  description = "vm-east IP on the VXLAN overlay segment (10.200.0.0/24)."
  type        = string
  default     = "10.200.0.1"
}

variable "overlay_west_ip" {
  description = "vm-west IP on the VXLAN overlay segment (10.200.0.0/24)."
  type        = string
  default     = "10.200.0.2"
}

variable "overlay_cidr" {
  description = "Prefix length of the VXLAN overlay segment, applied to the vxlan0 addresses."
  type        = string
  default     = "10.200.0.0/24"
}

variable "vxlan_vni" {
  description = "VXLAN Network Identifier (VNI) for the overlay segment."
  type        = number
  default     = 100
}

variable "vxlan_port" {
  description = "UDP destination port for VXLAN encapsulation (IANA-assigned default is 4789)."
  type        = number
  default     = 4789
}

# --- Access ------------------------------------------------------------------

variable "ssh_source_range" {
  description = <<-EOT
    Source CIDR allowed to reach SSH (tcp/22) on the VMs. Defaults to the GCP
    Identity-Aware Proxy (IAP) TCP-forwarding range 35.235.240.0/20, so SSH is
    only reachable via `gcloud compute ssh --tunnel-through-iap` and never from
    the open internet. Override only if you have a specific bastion/jump CIDR.
  EOT
  type        = string
  default     = "35.235.240.0/20"
}

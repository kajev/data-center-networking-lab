# main.tf
# ---------------------------------------------------------------------------
# Core topology: two VPCs, their subnets, bidirectional VPC peering, and one
# VM in each VPC. The VMs build a VXLAN (UDP 4789) L2 overlay on top of the
# peered L3 underlay via their startup scripts.
#
# Layered mental model (see README for the diagram):
#   L3 underlay  : vpc-east(10.30.0.0/24) <--VPC peering--> vpc-west(10.31.0.0/24)
#   L2 overlay   : vxlan0 on each VM, VNI 100, segment 10.200.0.0/24
# ---------------------------------------------------------------------------

# Provider: project + a default region come from variables. We intentionally do
# NOT set `credentials` here. At validate time no credentials are needed; at
# apply time the provider uses Application Default Credentials (gcloud auth
# application-default login) so secrets never live in the repo.
provider "google" {
  project = var.project_id
  region  = var.region_east
}

# ===========================================================================
# 1. VPC NETWORKS
# ===========================================================================
# auto_create_subnetworks = false => no implicit per-region subnets. We declare
# exactly the two subnets we want, keeping the address plan explicit and the
# blast radius small. routing_mode REGIONAL is the default and is sufficient
# because each VPC has a single subnet/region.

# vpc-east: home of subnet-east (us-east1) and vm-east.
resource "google_compute_network" "east" {
  name                    = "vpc-east"
  auto_create_subnetworks = false
  description             = "East VPC underlay; peered with vpc-west for native L3 reachability."
}

# vpc-west: home of subnet-west (us-west1) and vm-west.
resource "google_compute_network" "west" {
  name                    = "vpc-west"
  auto_create_subnetworks = false
  description             = "West VPC underlay; peered with vpc-east for native L3 reachability."
}

# ===========================================================================
# 2. SUBNETS
# ===========================================================================
# One subnet per VPC, in the planned region/CIDR. private_ip_google_access lets
# the VMs reach Google APIs (and, with IAP, be SSH'd into) without external IPs.

resource "google_compute_subnetwork" "east" {
  name                     = "subnet-east"
  ip_cidr_range            = var.subnet_east_cidr # 10.30.0.0/24
  region                   = var.region_east      # us-east1
  network                  = google_compute_network.east.id
  private_ip_google_access = true
  description              = "Underlay subnet for vm-east."
}

resource "google_compute_subnetwork" "west" {
  name                     = "subnet-west"
  ip_cidr_range            = var.subnet_west_cidr # 10.31.0.0/24
  region                   = var.region_west      # us-west1
  network                  = google_compute_network.west.id
  private_ip_google_access = true
  description              = "Underlay subnet for vm-west."
}

# ===========================================================================
# 3. VPC PEERING (bidirectional)
# ===========================================================================
# VPC peering is NOT symmetric in the API: a peering must be created on BOTH
# sides for traffic to flow. Each side exports/imports the other's subnet
# routes so 10.30.0.0/24 and 10.31.0.0/24 reach each other privately, without
# a VPN, external IPs, or transit. This is the L3 *underlay* that the VXLAN
# overlay rides on top of.

# east -> west half of the peering.
resource "google_compute_network_peering" "east_to_west" {
  name         = "peer-east-to-west"
  network      = google_compute_network.east.self_link
  peer_network = google_compute_network.west.self_link
  # Defaults export/import subnet routes, which is exactly what we want so the
  # two underlay /24s see each other.
}

# west -> east half of the peering. Both halves must exist and AGREE for the
# peering to become ACTIVE.
resource "google_compute_network_peering" "west_to_east" {
  name         = "peer-west-to-east"
  network      = google_compute_network.west.self_link
  peer_network = google_compute_network.east.self_link
}

# ===========================================================================
# 4. INSTANCES
# ===========================================================================
# Each VM:
#   - sits on its own subnet with a FIXED private (underlay) IP from the plan,
#   - has NO external IP (access is via IAP SSH only),
#   - carries a network tag used by the firewall rules to target it,
#   - runs a startup script (rendered from a template) that builds the vxlan0
#     interface pointed at the *peer's underlay IP*.
#
# templatefile() injects the peer underlay IP, this VM's overlay IP, the VNI,
# and the VXLAN UDP port into the startup script. The remote endpoint of each
# tunnel is the OTHER VM's underlay address, which is reachable thanks to the
# VPC peering above.

resource "google_compute_instance" "east" {
  name         = "vm-east"
  machine_type = var.machine_type
  zone         = var.zone_east
  tags         = ["vxlan-overlay", "iap-ssh"]
  description  = "East overlay endpoint; vxlan0 = ${var.overlay_east_ip}."

  boot_disk {
    initialize_params {
      image = var.image # debian-cloud/debian-12 (string, resolved at apply)
    }
  }

  network_interface {
    subnetwork = google_compute_subnetwork.east.id
    network_ip = var.vm_east_ip # fixed 10.30.0.10
    # No access_config block => no ephemeral external IP (private-only VM).
  }

  # Build the VXLAN interface on first boot. The remote endpoint is vm-west's
  # UNDERLAY IP (10.31.0.10); local overlay IP is 10.200.0.1.
  metadata_startup_script = templatefile("${path.module}/startup/vm-east.sh.tftpl", {
    peer_underlay_ip = var.vm_west_ip
    local_overlay_ip = var.overlay_east_ip
    overlay_prefix   = split("/", var.overlay_cidr)[1]
    vxlan_vni        = var.vxlan_vni
    vxlan_port       = var.vxlan_port
  })
}

resource "google_compute_instance" "west" {
  name         = "vm-west"
  machine_type = var.machine_type
  zone         = var.zone_west
  tags         = ["vxlan-overlay", "iap-ssh"]
  description  = "West overlay endpoint; vxlan0 = ${var.overlay_west_ip}."

  boot_disk {
    initialize_params {
      image = var.image
    }
  }

  network_interface {
    subnetwork = google_compute_subnetwork.west.id
    network_ip = var.vm_west_ip # fixed 10.31.0.10
  }

  # Remote endpoint is vm-east's UNDERLAY IP (10.30.0.10); local overlay IP is
  # 10.200.0.2.
  metadata_startup_script = templatefile("${path.module}/startup/vm-west.sh.tftpl", {
    peer_underlay_ip = var.vm_east_ip
    local_overlay_ip = var.overlay_west_ip
    overlay_prefix   = split("/", var.overlay_cidr)[1]
    vxlan_vni        = var.vxlan_vni
    vxlan_port       = var.vxlan_port
  })
}

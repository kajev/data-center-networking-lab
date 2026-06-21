# firewall.tf
# ---------------------------------------------------------------------------
# Firewall policy for the lab. GCP firewall rules are stateful and scoped to a
# single VPC, so each rule that must apply in BOTH VPCs is declared twice (once
# per network). The policy is least-privilege: only the flows the overlay needs
# are opened, and an explicit low-priority default-deny backstops everything
# else.
#
# Priority recap (lower number = evaluated first):
#   1000  VXLAN encapsulation (UDP 4789) between the two subnets  [load-bearing]
#   1000  underlay ICMP reachability between the two subnets       [ping sanity]
#   1000  SSH, but ONLY from the IAP range
#  65534  default-deny ingress (catch-all backstop)
# ---------------------------------------------------------------------------

# ===========================================================================
# RULE 1 (x2): VXLAN encapsulation traffic — UDP 4789 between the subnets.
# ===========================================================================
# WHAT: allow UDP/4789 ingress on each VM from the OTHER VPC's underlay subnet.
# WHY:  VXLAN encapsulates the overlay's L2 frames inside UDP/4789 packets that
#       travel across the peered underlay. Without this rule the encapsulated
#       packets are dropped and the overlay never comes up. We scope source to
#       the peer subnet CIDR (not 0.0.0.0/0) so only the intended VM can speak
#       VXLAN to us.

resource "google_compute_firewall" "vxlan_east" {
  name        = "vpc-east-allow-vxlan"
  network     = google_compute_network.east.id
  description = "Allow VXLAN (UDP 4789) into vm-east from subnet-west."
  direction   = "INGRESS"
  priority    = 1000

  allow {
    protocol = "udp"
    ports    = [tostring(var.vxlan_port)]
  }

  source_ranges = [var.subnet_west_cidr] # 10.31.0.0/24
  target_tags   = ["vxlan-overlay"]
}

resource "google_compute_firewall" "vxlan_west" {
  name        = "vpc-west-allow-vxlan"
  network     = google_compute_network.west.id
  description = "Allow VXLAN (UDP 4789) into vm-west from subnet-east."
  direction   = "INGRESS"
  priority    = 1000

  allow {
    protocol = "udp"
    ports    = [tostring(var.vxlan_port)]
  }

  source_ranges = [var.subnet_east_cidr] # 10.30.0.0/24
  target_tags   = ["vxlan-overlay"]
}

# ===========================================================================
# RULE 2 (x2): underlay ICMP reachability — subnet to subnet.
# ===========================================================================
# WHAT: allow ICMP only, from the peer underlay subnet, to the overlay VMs.
# WHY:  lets us prove underlay reachability across the VPC peering (e.g. `ping
#       10.31.0.10` from vm-east) as a sanity check BEFORE bringing up the
#       overlay. The overlay's OWN traffic (10.200.0.0/24) is carried inside the
#       VXLAN UDP/4789 packets permitted by RULE 1, so it is matched there, not
#       here — which is why this rule can stay ICMP-only (least privilege) rather
#       than opening all ports. Source is the peer /24 only.

resource "google_compute_firewall" "internal_east" {
  name        = "vpc-east-allow-icmp"
  network     = google_compute_network.east.id
  description = "Allow ICMP into vm-east from the peer underlay (subnet-west)."
  direction   = "INGRESS"
  priority    = 1000

  # ICMP only — just enough to ping-test underlay reachability across the peering
  # (e.g. `ping 10.31.0.10` from vm-east). The overlay's own traffic is carried
  # inside the VXLAN UDP/4789 packets permitted by RULE 1, so it does not need a
  # general all-ports allow here.
  allow {
    protocol = "icmp"
  }

  source_ranges = [var.subnet_west_cidr] # 10.31.0.0/24
  target_tags   = ["vxlan-overlay"]
}

resource "google_compute_firewall" "internal_west" {
  name        = "vpc-west-allow-icmp"
  network     = google_compute_network.west.id
  description = "Allow ICMP into vm-west from the peer underlay (subnet-east)."
  direction   = "INGRESS"
  priority    = 1000

  allow {
    protocol = "icmp"
  }

  source_ranges = [var.subnet_east_cidr] # 10.30.0.0/24
  target_tags   = ["vxlan-overlay"]
}

# ===========================================================================
# RULE 3 (x2): SSH (tcp/22) ONLY from the GCP IAP TCP-forwarding range.
# ===========================================================================
# WHAT: allow tcp/22 ingress, but only from 35.235.240.0/20 (the IAP range).
# WHY:  the VMs have no external IPs, so administrative access is via IAP
#       (`gcloud compute ssh --tunnel-through-iap`). IAP-forwarded connections
#       originate from this well-known Google range. Restricting source to it
#       means SSH is never exposed to the open internet. Targeted by the
#       "iap-ssh" tag so the intent is explicit on the instances.

resource "google_compute_firewall" "iap_ssh_east" {
  name        = "vpc-east-allow-iap-ssh"
  network     = google_compute_network.east.id
  description = "Allow SSH (tcp/22) into vm-east only from the GCP IAP range."
  direction   = "INGRESS"
  priority    = 1000

  allow {
    protocol = "tcp"
    ports    = ["22"]
  }

  source_ranges = [var.ssh_source_range] # 35.235.240.0/20
  target_tags   = ["iap-ssh"]
}

resource "google_compute_firewall" "iap_ssh_west" {
  name        = "vpc-west-allow-iap-ssh"
  network     = google_compute_network.west.id
  description = "Allow SSH (tcp/22) into vm-west only from the GCP IAP range."
  direction   = "INGRESS"
  priority    = 1000

  allow {
    protocol = "tcp"
    ports    = ["22"]
  }

  source_ranges = [var.ssh_source_range]
  target_tags   = ["iap-ssh"]
}

# ===========================================================================
# RULE 4 (x2): default-deny ingress backstop.
# ===========================================================================
# WHAT: deny ALL ingress at the lowest priority (highest number).
# WHY:  GCP already has an implied deny-all ingress, but declaring it
#       EXPLICITLY at priority 65534 (a) documents the default-deny posture in
#       code, and (b) gives a single rule to attach logging to if desired. The
#       allow rules above (priority 1000) are evaluated first, so legitimate
#       overlay/SSH traffic is permitted and everything else falls through to
#       this deny.

resource "google_compute_firewall" "deny_all_east" {
  name        = "vpc-east-deny-all-ingress"
  network     = google_compute_network.east.id
  description = "Explicit default-deny: drop any ingress not matched by an allow rule above."
  direction   = "INGRESS"
  priority    = 65534

  deny {
    protocol = "all"
  }

  source_ranges = ["0.0.0.0/0"]
}

resource "google_compute_firewall" "deny_all_west" {
  name        = "vpc-west-deny-all-ingress"
  network     = google_compute_network.west.id
  description = "Explicit default-deny: drop any ingress not matched by an allow rule above."
  direction   = "INGRESS"
  priority    = 65534

  deny {
    protocol = "all"
  }

  source_ranges = ["0.0.0.0/0"]
}

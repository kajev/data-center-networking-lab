# outputs.tf
# ---------------------------------------------------------------------------
# Convenience outputs so an operator can see the key facts after `apply`
# without digging through the console: the underlay (private) IPs, the overlay
# IPs, and the network self_links (useful for wiring further peerings or for
# referencing the networks from other Terraform configs).
# ---------------------------------------------------------------------------

# --- Underlay (private) IPs --------------------------------------------------

output "vm_east_underlay_ip" {
  description = "Private underlay IP of vm-east (inside subnet-east)."
  value       = google_compute_instance.east.network_interface[0].network_ip
}

output "vm_west_underlay_ip" {
  description = "Private underlay IP of vm-west (inside subnet-west)."
  value       = google_compute_instance.west.network_interface[0].network_ip
}

# --- Overlay IPs (the vxlan0 addresses) --------------------------------------
# These come from variables, not from a resource attribute, because the overlay
# is configured inside the guest by the startup script (GCP has no model of it).

output "vm_east_overlay_ip" {
  description = "vm-east address on the VXLAN overlay (vxlan0)."
  value       = var.overlay_east_ip
}

output "vm_west_overlay_ip" {
  description = "vm-west address on the VXLAN overlay (vxlan0)."
  value       = var.overlay_west_ip
}

# --- Network self_links ------------------------------------------------------

output "vpc_east_self_link" {
  description = "Self-link of vpc-east."
  value       = google_compute_network.east.self_link
}

output "vpc_west_self_link" {
  description = "Self-link of vpc-west."
  value       = google_compute_network.west.self_link
}

# --- Handy verification hint -------------------------------------------------

output "verify_overlay_command" {
  description = "Command to run on vm-east to prove the overlay works (ping vm-west across vxlan0)."
  value       = "gcloud compute ssh vm-east --zone ${var.zone_east} --tunnel-through-iap --command 'ping -c4 ${var.overlay_west_ip}'"
}

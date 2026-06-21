# cloud-networking — Two peered GCP VPCs with a VXLAN overlay (CSCA 5083)

Terraform that builds **two GCP VPCs connected by VPC peering** and a **VXLAN
(UDP 4789) Layer-2 overlay** between one VM in each VPC, locked down by
least-privilege firewall rules. This is the cloud/overlay chapter of the
[Data-Center Networking Lab](../ARCHITECTURE.md): it shows how a packet gets
from one private subnet to another and how an L2 overlay is stitched on top of
an L3 underlay.

> **Honest framing.** This is graduate-coursework lab work, not production or
> research infrastructure. **`terraform apply` is NOT run in this repo** — it
> needs a real GCP project, billing, and credentials. Only `terraform fmt
> -check` and `terraform init -backend=false && terraform validate` run in CI
> (and were run locally — see [What was actually run](#what-was-actually-run)).
> The apply/destroy flow and expected output below are documented as
> **expected**, so the work is reproducible and defensible without claiming it
> was deployed.

---

## What it builds

```
                        ONE GCP PROJECT
  ┌───────────────────────────────┐        ┌───────────────────────────────┐
  │            vpc-east            │        │            vpc-west            │
  │      (auto subnets = off)      │        │      (auto subnets = off)      │
  │                                │        │                                │
  │   subnet-east  us-east1        │        │   subnet-west  us-west1        │
  │   10.30.0.0/24                 │        │   10.31.0.0/24                 │
  │                                │        │                                │
  │   ┌─────────────────────┐      │        │      ┌─────────────────────┐   │
  │   │ vm-east             │      │        │      │ vm-west             │   │
  │   │ eth0  10.30.0.10    │      │        │      │ eth0  10.31.0.10    │   │
  │   └─────────────────────┘      │        │      └─────────────────────┘   │
  └───────────────┬────────────────┘        └────────────────┬───────────────┘
                  │                                           │
                  │        VPC PEERING  (bidirectional)       │      ← L3 UNDERLAY
                  └─────────── 10.30.0.0/24 <─> 10.31.0.0/24 ─┘        native private routing
                                       │
                                       │   VXLAN tunnel, VNI 100, UDP 4789
                                       │   (encapsulates L2 frames in UDP,
                                       │    remote = peer's underlay IP)
                                       ▼
   ┌──────────────────────────────────────────────────────────────────────┐
   │             VXLAN OVERLAY SEGMENT   10.200.0.0/24   (L2)               │  ← L2 OVERLAY
   │   vm-east  vxlan0 = 10.200.0.1  <───────────────>  10.200.0.2 = vxlan0 │     vm-west
   └──────────────────────────────────────────────────────────────────────┘
```

**Three concepts, three jobs — keep them separate:**

| Concept          | Layer | What it does here                                                                                           |
|------------------|:-----:|-------------------------------------------------------------------------------------------------------------|
| **VPC peering**  |  L3   | Makes the two underlay subnets (`10.30.0.0/24`, `10.31.0.0/24`) reach each other **privately** — no VPN, no external IPs, no transit gateway. This is the road the overlay drives on. |
| **VXLAN overlay**|  L2   | Each VM brings up a `vxlan0` interface (VNI 100) that **tunnels Ethernet frames inside UDP/4789** to the peer's *underlay* IP, creating one flat L2 segment `10.200.0.0/24` that spans both regions. |
| **Firewall**     |  L3/4 | **Least-privilege**: explicitly allow only VXLAN (UDP 4789), underlay ICMP, and IAP-only SSH between the right ranges; an explicit **default-deny** backstops everything else. |

The key relationship: **the overlay rides on the underlay.** A ping between
`10.200.0.1` and `10.200.0.2` (overlay) is encapsulated by `vxlan0` into a
UDP/4789 packet sent from `10.30.0.10` to `10.31.0.10` (underlay), which is
deliverable *only because* the VPC peering exists and the firewall permits
UDP/4789.

---

## Files

| File                          | Purpose                                                                       |
|-------------------------------|-------------------------------------------------------------------------------|
| `versions.tf`                 | Terraform `>= 1.5`, google provider `~> 5.0`.                                 |
| `variables.tf`                | All inputs. Only `project_id` has no default — everything else matches the address plan. |
| `main.tf`                     | Provider, 2 networks, 2 subnets, 2 peerings (both directions), 2 instances.   |
| `firewall.tf`                 | 8 firewall rules (VXLAN, internal/ICMP, IAP SSH, default-deny — each x2 VPCs).|
| `outputs.tf`                  | Underlay IPs, overlay IPs, network self-links, a verify command.              |
| `startup/vm-east.sh.tftpl`    | Renders vm-east's startup script (builds `vxlan0`, remote = vm-west underlay).|
| `startup/vm-west.sh.tftpl`    | Renders vm-west's startup script (builds `vxlan0`, remote = vm-east underlay).|
| `example.tfvars`              | Copy to `terraform.tfvars`; set `project_id`.                                 |

> The dependency lock (`.terraform.lock.hcl`) is **gitignored**, not committed:
> it's generated on Windows during dev but CI runs on Linux, so CI regenerates it
> fresh via `terraform init` (see `.gitignore` for how to commit a multi-platform
> lock instead).

Addressing is the single source of truth in
[`../ARCHITECTURE.md` section 4](../ARCHITECTURE.md). The defaults in
`variables.tf` reproduce that table exactly.

---

## Prerequisites

To **validate** (what this repo does):

- Terraform `>= 1.5` (tested with 1.14.x).
- No GCP credentials needed.

To **apply** (NOT done here — requires real cloud resources that cost money):

- A GCP **project** with **billing enabled**.
- The **Compute Engine API** enabled:
  `gcloud services enable compute.googleapis.com`.
- Authenticated Application Default Credentials:
  `gcloud auth application-default login`.
- For SSH: the **IAP-secured Tunnel User** role on your account and the
  IAP API enabled (`gcloud services enable iap.googleapis.com`), since the VMs
  have no external IPs.

---

## Validate (no credentials, the only thing run here)

```bash
cd cloud-networking
terraform fmt -check                              # formatting gate
terraform init -backend=false                     # download provider, no remote state
terraform validate                                # schema + reference check
```

Expected:

```
$ terraform fmt -check
$            # (no output, exit 0 => already formatted)

$ terraform init -backend=false
Initializing the backend...
Initializing provider plugins...
- Finding hashicorp/google versions matching "~> 5.0"...
- Installing hashicorp/google v5.45.2...
- Installed hashicorp/google v5.45.2 (signed by HashiCorp)
Terraform has been successfully initialized!

$ terraform validate
Success! The configuration is valid.
```

`-backend=false` skips any remote-state backend init, and the config uses **no
data sources**, so `validate` performs **zero GCP API calls** and needs no
credentials.

---

## Apply / destroy flow (EXPECTED — not run here)

```bash
cp example.tfvars terraform.tfvars
# edit terraform.tfvars: set project_id = "your-gcp-project"

terraform plan  -var-file=terraform.tfvars       # review the change
terraform apply -var-file=terraform.tfvars        # create everything (~2-3 min)
# ... verify (below) ...
terraform destroy -var-file=terraform.tfvars      # tear it all down
```

### Expected `terraform plan` shape

`plan` requires credentials (it reads project state), so it is **not run here**.
Based on the configuration it will report:

```
Plan: 16 to add, 0 to change, 0 to destroy.
```

The **16** resources:

| Count | Resource type                     | Which                                                  |
|:-----:|-----------------------------------|--------------------------------------------------------|
|   2   | `google_compute_network`          | `vpc-east`, `vpc-west`                                 |
|   2   | `google_compute_subnetwork`       | `subnet-east`, `subnet-west`                           |
|   2   | `google_compute_network_peering`  | `peer-east-to-west`, `peer-west-to-east`               |
|   2   | `google_compute_instance`         | `vm-east`, `vm-west`                                   |
|   8   | `google_compute_firewall`         | VXLAN ×2, internal/ICMP ×2, IAP SSH ×2, default-deny ×2 |

---

## Verify the overlay (EXPECTED transcript — not run here)

After apply, SSH into vm-east via IAP and ping vm-west **over the overlay**:

```bash
gcloud compute ssh vm-east --zone us-east1-b --tunnel-through-iap \
  --command 'ping -c 4 10.200.0.2'
```

Expected:

```
PING 10.200.0.2 (10.200.0.2) 56(84) bytes of data.
64 bytes from 10.200.0.2: icmp_seq=1 ttl=64 time=63.4 ms
64 bytes from 10.200.0.2: icmp_seq=2 ttl=64 time=62.9 ms
64 bytes from 10.200.0.2: icmp_seq=3 ttl=64 time=63.0 ms
64 bytes from 10.200.0.2: icmp_seq=4 ttl=64 time=62.8 ms

--- 10.200.0.2 ping statistics ---
4 packets transmitted, 4 received, 0% packet loss, time 3004ms
rtt min/avg/max/mdev = 62.8/63.0/63.4/0.21 ms
```

`ttl=64` (not 63) is the tell-tale sign of an **L2 overlay**: from the overlay's
point of view vm-west is one hop away on the same segment, even though the
encapsulated packets actually crossed regions over the L3 underlay.

Confirm the interface and the underlay path it really uses:

```bash
$ ip -d link show vxlan0
3: vxlan0: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1410 ...
    vxlan id 100 remote 10.31.0.10 dev eth0 dstport 4789 ...

$ ip addr show vxlan0
3: vxlan0: ... inet 10.200.0.1/24 scope global vxlan0
```

> MTU is **1410**, set explicitly in the startup script: GCP VPC interfaces
> default to a 1460-byte MTU (not 1500), and VXLAN adds 50 bytes of
> encap overhead → 1460 − 50 = 1410. Setting it avoids overlay fragmentation.

Sanity-check the **underlay** first if the overlay ping fails — VPC peering must
be `ACTIVE` and the underlay reachable:

```bash
$ ping -c 2 10.31.0.10      # vm-west's underlay IP, from vm-east
64 bytes from 10.31.0.10: icmp_seq=1 ttl=64 time=62.9 ms
```

---

## How the pieces fit (interview-ready summary)

1. **Underlay (VPC peering).** Two VPCs, each with one subnet. A peering is
   created on **both** sides (`peer-east-to-west` and `peer-west-to-east`) —
   GCP peering is not symmetric, so both halves must exist and agree before it
   goes `ACTIVE`. Result: `10.30.0.10` and `10.31.0.10` route to each other
   privately.

2. **Overlay (VXLAN).** Each VM's startup script runs
   `ip link add vxlan0 type vxlan id 100 dev eth0 dstport 4789 remote <peer-underlay-ip>`,
   then addresses `vxlan0` on `10.200.0.0/24`. VXLAN encapsulates L2 frames in
   UDP/4789; the tunnel endpoints are the **underlay** IPs. This is a
   point-to-point (`remote`) tunnel — no multicast group is needed for two
   endpoints.

3. **Firewall (least-privilege).** Per VPC: allow UDP/4789 from the peer subnet
   (so the encapsulated packets arrive), allow ICMP from the peer subnet (underlay
   sanity checks), allow tcp/22 only from the IAP range `35.235.240.0/20`, and an
   explicit **default-deny** at priority 65534. Each allow is scoped to the peer
   `/24` and the `vxlan-overlay` tag — nothing is open to `0.0.0.0/0`.

**Why VXLAN at all if peering already connects the VMs?** Peering gives L3
reachability between *subnets*; VXLAN gives a shared **L2 segment** that can
span regions/VPCs as if the two VMs were on the same switch — the building
block real data-center fabrics use to decouple tenant networks from the
physical topology. This lab demonstrates the mechanics at small scale.

---

## What was actually run

On the author's machine (Windows, Terraform v1.14.8):

- `terraform fmt -check` → exit 0 (no diff).
- `terraform init -backend=false` → installed `hashicorp/google v5.45.2`.
- `terraform validate` → `Success! The configuration is valid.`

**Not run:** `terraform plan`, `apply`, or `destroy` (need a real GCP project +
billing + credentials). The plan shape and verification transcripts above are
**expected**, derived from the configuration, and clearly labelled as such.
```

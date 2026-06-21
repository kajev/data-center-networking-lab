# Data-Center Networking Lab — convenience targets.
# (On Windows without `make`, run the underlying commands directly — see README.)

PY ?= python

.PHONY: help install test lint sim bgp-demo tf-validate tf-fmt clean \
        lab-up lab-down lab-fail bridge-up

help:  ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
	  awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

install:  ## Install Python deps (numpy, matplotlib, pytest, ruff)
	$(PY) -m pip install -r requirements.txt

test:  ## Run all Python unit tests (sim + BGP router)
	$(PY) -m pytest

lint:  ## Lint all Python with ruff
	$(PY) -m ruff check .

sim:  ## Run the congestion-control scenario suite (writes figures + metrics.json)
	cd congestion-control-sim && $(PY) congestion_sim.py --suite

bgp-demo:  ## Run the Python BGP router demo
	cd python-bgp-router && $(PY) -m bgp_router

tf-fmt:  ## Format the Terraform
	cd cloud-networking && terraform fmt

tf-validate:  ## Validate the Terraform (no credentials needed)
	cd cloud-networking && terraform fmt -check && terraform init -backend=false && terraform validate

lab-up:  ## Deploy the BGP diamond lab (requires Linux + Docker + containerlab)
	cd bgp-diamond-lab && bash scripts/deploy.sh

lab-fail:  ## Inject the B-D link failure in the diamond lab
	cd bgp-diamond-lab && bash scripts/fail-link.sh

lab-down:  ## Tear down the BGP diamond lab
	cd bgp-diamond-lab && containerlab destroy -t topology.clab.yml

bridge-up:  ## Deploy the Linux bridge lab (requires Linux + Docker + containerlab)
	cd linux-bridge-lab && bash scripts/setup-bridge.sh

clean:  ## Remove generated Python/sim artifacts
	$(PY) -c "import shutil,glob,os; [shutil.rmtree(p, ignore_errors=True) for p in glob.glob('**/__pycache__', recursive=True)]"

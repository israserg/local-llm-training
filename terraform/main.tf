terraform {
  required_version = ">= 1.9"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 8.12"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
  zone    = var.zone
}

resource "google_compute_network" "llm" {
  name                    = "llm-net"
  auto_create_subnetworks = false
}

resource "google_compute_subnetwork" "llm" {
  name          = "llm-subnet"
  network       = google_compute_network.llm.id
  ip_cidr_range = "10.20.0.0/24"
}

# The only inbound rule: SSH from Google's IAP range. The web app is reached through an SSH tunnel.
resource "google_compute_firewall" "iap_ssh" {
  name          = "llm-allow-iap-ssh"
  network       = google_compute_network.llm.id
  source_ranges = ["35.235.240.0/20"]

  allow {
    protocol = "tcp"
    ports    = ["22"]
  }
}

locals {
  machine_type = var.gpu ? "g2-standard-8" : "n2-standard-8" # g2 includes 1x NVIDIA L4 (24 GB)
  image        = var.gpu ? "deeplearning-platform-release/common-cu129-ubuntu-2404-nvidia-580" : "ubuntu-os-cloud/ubuntu-2404-lts-amd64"
}

# Switching var.gpu must rebuild the VM, because the OS image differs.
resource "terraform_data" "flavor" {
  input = var.gpu
}

resource "google_compute_instance" "llm" {
  name         = var.vm_name
  machine_type = local.machine_type

  boot_disk {
    initialize_params {
      image = local.image
      size  = var.disk_gb
      type  = "pd-balanced"
    }
  }

  network_interface {
    subnetwork = google_compute_subnetwork.llm.id
    access_config {} # temporary public IP for downloads; the firewall allows nothing inbound from it
  }

  scheduling {
    provisioning_model          = "SPOT"
    preemptible                 = true
    automatic_restart           = false
    on_host_maintenance         = "TERMINATE"
    instance_termination_action = "STOP" # keep the disk on preemption or timeout

    max_run_duration {
      seconds = var.max_run_hours * 3600
    }
  }

  metadata = merge(
    { enable-oslogin = "TRUE" },
    var.gpu ? { install-nvidia-driver = "True" } : {},
  )

  metadata_startup_script = file("${path.module}/../scripts/vm-setup.sh")

  # No service_account block: the VM gets no Google Cloud credentials.

  lifecycle {
    replace_triggered_by = [terraform_data.flavor]

    # A newer image in the family must not replace the VM (and wipe the downloaded models).
    ignore_changes = [boot_disk[0].initialize_params[0].image]
  }
}

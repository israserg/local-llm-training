variable "project_id" {
  type = string
}

variable "region" {
  type    = string
  default = "europe-west1"
}

variable "zone" {
  type    = string
  default = "europe-west1-b"
}

variable "vm_name" {
  type    = string
  default = "llm-gpu"
}

variable "gpu" {
  description = "true = g2-standard-8 with L4 (needs GPU quota); false = CPU-only n2-standard-8"
  type        = bool
  default     = false
}

variable "disk_gb" {
  type    = number
  default = 100
}

variable "max_run_hours" {
  description = "GCP stops the VM this many hours after each start"
  type        = number
  default     = 6
}

variable "location" {
  description = "The Azure region for everything."
  type        = string
  default     = "westus2"
}

variable "name" {
  description = "What every resource is named after, and the first label of the public host name."
  type        = string
  default     = "bash365-bookstore-dev"
}

variable "vm_size" {
  description = "2 vCPU and 4 GiB runs Postgres, Redis, the app, the worker and the image build."
  type        = string
  default     = "Standard_B2s"
}

variable "admin_username" {
  description = "The login name on the machine. There is no password login."
  type        = string
  default     = "fleet"
}

variable "ssh_public_key" {
  description = "The key allowed to log in. deploy.sh reads it from the operator's machine."
  type        = string
}

variable "ssh_source" {
  description = "The IPv4 range allowed to reach SSH. deploy.sh gives the operator's own address."
  type        = string

  validation {
    condition     = can(cidrhost(var.ssh_source, 0)) && try(tonumber(split("/", var.ssh_source)[1]) >= 24, false)
    error_message = "ssh_source must be an IPv4 range of /24 or smaller, never the whole internet."
  }
}

variable "budget_usd" {
  description = "The monthly amount at which the subscription's owners are warned by email. It stops nothing."
  type        = number
  default     = 50
}

# OpenTofu, as the fleet's infrastructure standard asks (hub constitution § 32). Floors only, no lock file
# (the fleet's dependency rule): deploy.sh runs `init -upgrade`.
terraform {
  required_version = ">= 1.8.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = ">= 4.0.0"
    }
  }

  # The path comes at init from deploy.sh: outside every checkout, so worktrees share one state.
  backend "local" {}
}

# The subscription is never written here: deploy.sh passes the one the operator is signed in to.
provider "azurerm" {
  features {}
  resource_provider_registrations = "none" # everything used here is registered already
}

# The review copy of the shop: one small machine that runs compose.prod.yml behind Caddy. Everything is in
# one resource group, so removing the group ends every cost. docs/azure-review.md is the runbook.

locals {
  labels = {
    project    = "1984-bookstore"
    env        = "dev"
    managed-by = "opentofu"
    source     = "bash-365/1984-bookstore infra/azure"
  }
}

resource "azurerm_resource_group" "review" {
  name     = "rg-${var.name}"
  location = var.location
  tags     = local.labels
}

resource "azurerm_virtual_network" "review" {
  name                = "vnet-${var.name}"
  location            = azurerm_resource_group.review.location
  resource_group_name = azurerm_resource_group.review.name
  address_space       = ["10.84.0.0/24"]
  tags                = local.labels
}

resource "azurerm_subnet" "host" {
  name                 = "host"
  resource_group_name  = azurerm_resource_group.review.name
  virtual_network_name = azurerm_virtual_network.review.name
  address_prefixes     = ["10.84.0.0/24"]
}

# Azure's own default rules refuse every other connection from outside.
resource "azurerm_network_security_group" "review" {
  name                = "nsg-${var.name}"
  location            = azurerm_resource_group.review.location
  resource_group_name = azurerm_resource_group.review.name
  tags                = local.labels

  security_rule {
    name                       = "web-from-internet"
    description                = "The site (443), and 80 for the certificate and the redirect. Caddy asks for the review password."
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_address_prefix      = "Internet"
    source_port_range          = "*"
    destination_address_prefix = "*"
    destination_port_ranges    = ["80", "443"]
  }

  security_rule {
    name                       = "ssh-from-operator"
    priority                   = 110
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_address_prefix      = var.ssh_source
    source_port_range          = "*"
    destination_address_prefix = "*"
    destination_port_range     = "22"
  }
}

resource "azurerm_subnet_network_security_group_association" "host" {
  subnet_id                 = azurerm_subnet.host.id
  network_security_group_id = azurerm_network_security_group.review.id
}

resource "azurerm_public_ip" "review" {
  name                = "ip-${var.name}"
  location            = azurerm_resource_group.review.location
  resource_group_name = azurerm_resource_group.review.name
  allocation_method   = "Static"
  sku                 = "Standard"
  domain_name_label   = var.name # <name>.<region>.cloudapp.azure.com, so no DNS record is needed
  tags                = local.labels
}

resource "azurerm_network_interface" "review" {
  name                = "nic-${var.name}"
  location            = azurerm_resource_group.review.location
  resource_group_name = azurerm_resource_group.review.name
  tags                = local.labels

  ip_configuration {
    name                          = "primary"
    subnet_id                     = azurerm_subnet.host.id
    private_ip_address_allocation = "Dynamic"
    public_ip_address_id          = azurerm_public_ip.review.id
  }
}

resource "azurerm_linux_virtual_machine" "review" {
  name                            = "vm-${var.name}"
  location                        = azurerm_resource_group.review.location
  resource_group_name             = azurerm_resource_group.review.name
  size                            = var.vm_size
  admin_username                  = var.admin_username
  disable_password_authentication = true
  network_interface_ids           = [azurerm_network_interface.review.id]
  secure_boot_enabled             = true
  vtpm_enabled                    = true
  custom_data                     = filebase64("${path.module}/cloud-init.yml") # a change here makes a new machine
  tags                            = local.labels

  admin_ssh_key {
    username   = var.admin_username
    public_key = var.ssh_public_key
  }

  os_disk {
    name                 = "disk-${var.name}"
    caching              = "ReadWrite"
    storage_account_type = "StandardSSD_LRS"
    disk_size_gb         = 32
  }

  source_image_reference {
    publisher = "Canonical"
    offer     = "ubuntu-26_04-lts"
    sku       = "server"
    version   = "latest"
  }

  boot_diagnostics {} # the serial log, kept by Azure at no charge: how a failed first boot is read

  # SSH must be open before deploy.sh can use the machine.
  depends_on = [azurerm_subnet_network_security_group_association.host]
}

resource "azurerm_consumption_budget_resource_group" "review" {
  name              = "budget-${var.name}"
  resource_group_id = azurerm_resource_group.review.id
  amount            = var.budget_usd
  time_grain        = "Monthly"

  time_period {
    start_date = formatdate("YYYY-MM-01'T'00:00:00Z", plantimestamp())
  }

  notification {
    operator       = "GreaterThanOrEqualTo"
    threshold      = 90 # a normal month is about $40 of $50
    threshold_type = "Actual"
    contact_roles  = ["Owner"]
  }

  notification {
    operator       = "GreaterThanOrEqualTo"
    threshold      = 100
    threshold_type = "Forecasted"
    contact_roles  = ["Owner"]
  }

  lifecycle {
    ignore_changes = [time_period] # Azure does not let the start move once the budget exists
  }
}

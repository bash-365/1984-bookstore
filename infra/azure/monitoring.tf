# What watches the review copy when nobody is looking: a check from outside and three on the machine. Each one
# emails the subscription's owners, as the budget in main.tf does, so no address is written here. About $3.30 a
# month at list prices, nearly all of it the outside check. infra/azure/monitor.py is the report on demand.

resource "azurerm_monitor_action_group" "owners" {
  name                = "owners-${var.name}"
  resource_group_name = azurerm_resource_group.review.name
  short_name          = "bookstore"
  tags                = local.labels

  arm_role_receiver {
    name                    = "owners"
    role_id                 = "8e3af657-a8ff-443c-a75c-2fe8c4bcb635" # Azure's built-in Owner role
    use_common_alert_schema = true
  }
}

# The outside check needs Application Insights, and that needs a workspace. The shop sends neither of them
# anything: they hold the check's own results only.
resource "azurerm_log_analytics_workspace" "review" {
  name                = "log-${var.name}"
  location            = azurerm_resource_group.review.location
  resource_group_name = azurerm_resource_group.review.name
  sku                 = "PerGB2018"
  retention_in_days   = 30
  daily_quota_gb      = 0.1
  tags                = local.labels
}

resource "azurerm_application_insights" "review" {
  name                = "appi-${var.name}"
  location            = azurerm_resource_group.review.location
  resource_group_name = azurerm_resource_group.review.name
  workspace_id        = azurerm_log_analytics_workspace.review.id
  application_type    = "web"
  tags                = local.labels
}

# /readyz answers 200 only when the database, its migrations and the cache are right. It is outside the password.
resource "azurerm_application_insights_standard_web_test" "ready" {
  name                    = "ready-${var.name}"
  location                = azurerm_resource_group.review.location
  resource_group_name     = azurerm_resource_group.review.name
  application_insights_id = azurerm_application_insights.review.id
  description             = "The shop answers over HTTPS and is ready"
  enabled                 = true
  frequency               = 900
  timeout                 = 30
  retry_enabled           = true
  geo_locations           = ["us-ca-sjc-azr", "us-va-ash-azr"] # each one is billed: two, so that one's trouble is not an alarm
  tags                    = local.labels

  request {
    url = "https://${azurerm_public_ip.review.fqdn}/readyz"
  }

  validation_rules {
    expected_status_code        = 200
    ssl_check_enabled           = true
    ssl_cert_remaining_lifetime = 14 # Caddy renews with 30 days left
  }
}

resource "azurerm_monitor_metric_alert" "site" {
  name                = "site-down-${var.name}"
  resource_group_name = azurerm_resource_group.review.name
  scopes              = [azurerm_application_insights_standard_web_test.ready.id, azurerm_application_insights.review.id]
  description         = "The review copy does not answer from outside, or its certificate is about to run out."
  severity            = 1
  frequency           = "PT5M"
  window_size         = "PT30M"
  tags                = local.labels

  application_insights_web_test_location_availability_criteria {
    web_test_id           = azurerm_application_insights_standard_web_test.ready.id
    component_id          = azurerm_application_insights.review.id
    failed_location_count = 2
  }

  action {
    action_group_id = azurerm_monitor_action_group.owners.id
  }
}

locals {
  machine_alerts = {
    machine-down = {
      metric      = "VmAvailabilityMetric", aggregation = "Average", operator = "LessThan", threshold = 1
      frequency   = "PT5M", window = "PT5M", severity = 1
      description = "Azure reports the review machine as not available."
    }
    low-memory = {
      metric      = "Available Memory Percentage", aggregation = "Average", operator = "LessThan", threshold = 10
      frequency   = "PT15M", window = "PT15M", severity = 2
      description = "Under 10% of the review machine's memory has been free for 15 minutes."
    }
    # A B-series machine out of credits runs at a fraction of its speed: the shop is slow but still answers.
    low-cpu-credits = {
      metric      = "CPU Credits Remaining", aggregation = "Average", operator = "LessThan", threshold = 20
      frequency   = "PT15M", window = "PT30M", severity = 2
      description = "The review machine has almost used up its CPU credits and is about to slow down."
    }
  }
}

resource "azurerm_monitor_metric_alert" "machine" {
  for_each            = local.machine_alerts
  name                = "${each.key}-${var.name}"
  resource_group_name = azurerm_resource_group.review.name
  scopes              = [azurerm_linux_virtual_machine.review.id]
  description         = each.value.description
  severity            = each.value.severity
  frequency           = each.value.frequency
  window_size         = each.value.window
  tags                = local.labels

  criteria {
    metric_namespace = "Microsoft.Compute/virtualMachines"
    metric_name      = each.value.metric
    aggregation      = each.value.aggregation
    operator         = each.value.operator
    threshold        = each.value.threshold
  }

  action {
    action_group_id = azurerm_monitor_action_group.owners.id
  }
}

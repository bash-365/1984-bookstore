output "address" {
  description = "The machine's public address."
  value       = azurerm_public_ip.review.ip_address
}

output "host" {
  description = "The review site's host name."
  value       = azurerm_public_ip.review.fqdn
}

output "login" {
  description = "The login name for SSH."
  value       = var.admin_username
}

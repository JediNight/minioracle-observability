variable "grafana_url" {
  type    = string
  default = "http://localhost:8091"
}

variable "grafana_auth" {
  type      = string
  default   = "admin:minioracle-admin"
  sensitive = true
}

# Folder to group MiniOracle dashboards.
resource "grafana_folder" "minioracle" {
  title = "MiniOracle"
}

# Dashboards declared as code. Each JSON references the fixed datasource UIDs
# provisioned by the Grafana Helm app (victoriametrics / victorialogs / tempo).
resource "grafana_dashboard" "platform_network_health" {
  folder      = grafana_folder.minioracle.uid
  config_json = file("${path.module}/dashboards/platform-network-health.json")
}

output "dashboard_url" {
  # provider's .url already includes the Grafana host
  value = grafana_dashboard.platform_network_health.url
}

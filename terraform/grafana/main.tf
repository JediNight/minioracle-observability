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

resource "grafana_dashboard" "kafka_broker" {
  folder      = grafana_folder.minioracle.uid
  config_json = file("${path.module}/dashboards/kafka.json")
}

resource "grafana_dashboard" "kafka_connect" {
  folder      = grafana_folder.minioracle.uid
  config_json = file("${path.module}/dashboards/kafka-connect.json")
}

resource "grafana_dashboard" "postgres_cdc" {
  folder      = grafana_folder.minioracle.uid
  config_json = file("${path.module}/dashboards/postgres-cdc.json")
}

resource "grafana_dashboard" "gateway_ingress" {
  folder      = grafana_folder.minioracle.uid
  config_json = file("${path.module}/dashboards/gateway-ingress.json")
}

# eBPF network plane: L7 HTTP RED (incl. the 403 policy demo / 503 fault injection),
# policy drops, and flow verdicts — the network-truth view OTel can't provide.
resource "grafana_dashboard" "hubble_l7" {
  folder      = grafana_folder.minioracle.uid
  config_json = file("${path.module}/dashboards/hubble-l7.json")
}

# Oracle SLIs & alert signals: one panel per domain/availability alert (FeedStale,
# TooFewNodes, PriceDeviationSpike, AdapterErrorRateHigh, AppDown) with its threshold
# line, plus a firing-alerts table — the investigate-here view when an alert pages.
resource "grafana_dashboard" "oracle_slis" {
  folder      = grafana_folder.minioracle.uid
  config_json = file("${path.module}/dashboards/minioracle-oracle.json")
}

output "dashboard_url" {
  # provider's .url already includes the Grafana host
  value = grafana_dashboard.platform_network_health.url
}

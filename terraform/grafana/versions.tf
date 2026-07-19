terraform {
  required_version = ">= 1.9.0"
  required_providers {
    grafana = {
      source  = "grafana/grafana"
      version = "~> 3.0"
    }
  }
}

# Dashboards-as-code stage. Runs AFTER Grafana is deployed by ArgoCD and
# reachable on the host (NodePort 30081 -> localhost:8091). This is a SEPARATE
# Terraform state from the bootstrap (terraform/) on purpose: the grafana
# provider manages resources inside a running Grafana, which does not exist
# until ArgoCD has synced the grafana app.
provider "grafana" {
  url  = var.grafana_url
  auth = var.grafana_auth
}

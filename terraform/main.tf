# MiniOracle bootstrap: Cilium seed (breaks the CNI paradox) -> storage -> ArgoCD.
# The KIND cluster itself is created by `kind create cluster` (Taskfile), because
# the CNI must be disabled at cluster birth — a raw kind step, not Terraform.

locals {
  kube_context = "kind-minioracle"
}

# 0) Gateway API CRDs — must exist before Cilium's gatewayAPI feature reconciles
#    (Cilium's gatewayClass.create="auto" keys off their presence).
resource "null_resource" "gateway_api_crds" {
  provisioner "local-exec" {
    command = "kubectl --context ${local.kube_context} apply -f https://github.com/kubernetes-sigs/gateway-api/releases/download/v1.2.1/standard-install.yaml"
  }
}

# 1) Cilium seed — imperative CNI install so ArgoCD (and everything) can schedule.
resource "helm_release" "cilium" {
  depends_on = [null_resource.gateway_api_crds]
  name       = "cilium"
  repository = "https://helm.cilium.io"
  chart      = "cilium"
  version    = "1.19.6"
  namespace  = "kube-system"
  values     = [file("${path.module}/cilium-values.yaml")]
  wait       = true
  timeout    = 600

  # Seed once. ArgoCD (wave -10, ServerSideApply) owns config from M2 onward,
  # so repeated `terraform apply` must not fight it.
  lifecycle {
    ignore_changes = all
  }
}

# 2) local-path-provisioner as the default StorageClass (backs all PVs later).
resource "null_resource" "local_path_provisioner" {
  depends_on = [helm_release.cilium]

  provisioner "local-exec" {
    command = <<-EOT
      kubectl --context ${local.kube_context} apply -f https://raw.githubusercontent.com/rancher/local-path-provisioner/v0.0.26/deploy/local-path-storage.yaml
      kubectl --context ${local.kube_context} patch storageclass local-path \
        -p '{"metadata":{"annotations":{"storageclass.kubernetes.io/is-default-class":"true"}}}'
    EOT
  }
}

# 2.5) KSOPS secret zero: the age private key the repo-server uses to decrypt
#      sops-encrypted secrets. Provisioned out-of-band (NEVER committed) into the
#      argocd namespace BEFORE ArgoCD, so the repo-server can mount it at startup.
#      `task secrets` generates the key at ~/.config/sops/age/keys.txt if missing.
resource "null_resource" "sops_age_secret" {
  depends_on = [helm_release.cilium]
  triggers   = { key = filemd5(pathexpand("~/.config/sops/age/keys.txt")) }
  provisioner "local-exec" {
    command = <<-EOT
      kubectl --context ${local.kube_context} create namespace argocd --dry-run=client -o yaml \
        | kubectl --context ${local.kube_context} apply -f -
      kubectl --context ${local.kube_context} -n argocd create secret generic sops-age \
        --from-file=keys.txt=${pathexpand("~/.config/sops/age/keys.txt")} \
        --dry-run=client -o yaml | kubectl --context ${local.kube_context} apply -f -
    EOT
  }
}

# 3) ArgoCD — now schedulable because Cilium is up. This is the M1 proof:
#    a GitOps controller running on top of the CNI we just seeded. The sops-age
#    secret must exist first (repo-server mounts it), hence the depends_on.
resource "helm_release" "argocd" {
  depends_on       = [helm_release.cilium, null_resource.sops_age_secret]
  name             = "argocd"
  repository       = "https://argoproj.github.io/argo-helm"
  chart            = "argo-cd"
  version          = "10.1.4"
  namespace        = "argocd"
  create_namespace = false
  values           = [file("${path.module}/argocd-values.yaml")]
  wait             = true
  timeout          = 600
}

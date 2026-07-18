# MiniOracle Observability Platform — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Build a fully-local, Cilium-native KIND observability platform (metrics, logs, traces) that observes a MiniOracle toy oracle network fused with a MinIO-backed Debezium/Kafka/Iceberg CDC pipeline.

**Architecture:** Terraform + a raw `kind` step bootstrap a Cilium-native KIND cluster and ArgoCD; ArgoCD then GitOps-manages everything via an App-of-ApplicationSets with dependency-ordered sync-waves. Telemetry flows through a single OTel Collector gateway (OTLP push) + a slim log DaemonSet + vmagent (pull), into VictoriaMetrics / VictoriaLogs / Tempo, visualized in Grafana and alerted via vmalert + Alertmanager.

**Tech Stack:** KIND, Cilium (CNI + Gateway API + Hubble), Terraform (helm/kubernetes providers), ArgoCD, Kustomize, Helm, OpenTelemetry Collector, VictoriaMetrics / vmagent / vmalert, VictoriaLogs, Grafana Tempo, Grafana, Alertmanager, MinIO, Iceberg REST catalog, Strimzi Kafka, Debezium, Python 3.12 / FastAPI / OpenTelemetry SDK, Task (Taskfile), mise.

**Reference design:** `docs/plans/2026-07-18-minioracle-observability-design.md`

**Conventions:**
- Every `gitops/**` component uses **base + overlays/localdev** Kustomize layout.
- ArgoCD reads `file:///mnt/minioracle-observability` at git `HEAD` — **commit before expecting a sync**.
- Pin every chart/image version. Where a version is written as `<pin-stable>`, resolve it with `helm search repo` (or context7) and pin the exact value — never leave a floating tag.
- Prefix commits by area: `chore:`, `feat:`, `fix:`, `docs:`.

---

## Milestone map

| M | Title | Verifiable outcome |
|---|---|---|
| 0 | Repo scaffolding & tooling | `task --list` works; tools checked |
| 1 | Cilium-native KIND + ArgoCD bootstrap | `cilium status` OK; ArgoCD healthy |
| 2 | GitOps root & platform adoption | root-appset syncs; Cilium adopted; Gateway API + cert-manager ready |
| 3 | Observability storage backends | VM / VictoriaLogs / Tempo running, PVs bound |
| 4 | Collection tier | OTLP + scrape ingesting; data visible in backends |
| 5 | Grafana + datasources + dashboards | 3 dashboards render live data |
| 6 | Alerting | a rule fires end-to-end to the webhook |
| 7 | MiniOracle apps | rounds run; distributed trace in Tempo; SLIs in VM |
| 8 | CDC pipeline on MinIO | oracle answer lands as an Iceberg row on MinIO |
| 9 | End-to-end verification & docs | `task verify` green; persistence + alert proofs |

Stop/checkpoint at any milestone boundary — each leaves the system in a working state.

---

# Milestone 0 — Repo scaffolding & tooling

### Task 0.1: Tool manifest (mise)

**Files:**
- Create: `mise.toml`

**Step 1: Write the manifest**

```toml
[tools]
kind = "<pin-stable>"        # e.g. "0.24.0"
kubectl = "<pin-stable>"
helm = "<pin-stable>"
kustomize = "<pin-stable>"
cilium-cli = "<pin-stable>"
hubble = "<pin-stable>"
terraform = "<pin-stable>"
task = "<pin-stable>"
python = "3.12"
uv = "<pin-stable>"

[env]
KUBECONFIG = "{{config_root}}/.kube/config"
```

**Step 2: Verify**

Run: `mise install && mise ls`
Expected: all tools listed as installed.

**Step 3: Commit**

```bash
git add mise.toml
git commit -m "chore: pin toolchain via mise"
```

### Task 0.2: Taskfile skeleton

**Files:**
- Create: `Taskfile.yml`

**Step 1: Write skeleton with a `check` task**

```yaml
version: '3'
vars:
  CLUSTER_NAME: minioracle
  REPO_MOUNT: /mnt/minioracle-observability
tasks:
  check:
    desc: Verify required tools are on PATH
    cmds:
      - for: [kind, kubectl, helm, kustomize, cilium, hubble, terraform, docker, uv]
        cmd: 'command -v {{.ITEM}} >/dev/null || { echo "MISSING: {{.ITEM}}"; exit 1; }'
      - echo "all tools present"
  default:
    cmds: [task --list]
```

**Step 2: Verify**

Run: `task check`
Expected: `all tools present` (install any missing first).

**Step 3: Commit**

```bash
git add Taskfile.yml
git commit -m "chore: Taskfile with tool preflight check"
```

### Task 0.3: Directory skeleton + README

**Files:**
- Create: `gitops/`, `services/`, `dashboards/`, `terraform/` (with `.gitkeep`)
- Create: `README.md` (quickstart: `task up`, architecture link)

**Step 1:** Create the tree from design §12; add a README pointing at the design doc and the one-command quickstart.

**Step 2: Verify** `git status` shows the structure.

**Step 3: Commit**

```bash
git add -A
git commit -m "chore: repo skeleton and README"
```

---

# Milestone 1 — Cilium-native KIND + ArgoCD bootstrap

> This milestone handles the **CNI bootstrap paradox** (design §10): create the
> cluster with no CNI, seed Cilium imperatively, then install ArgoCD.

### Task 1.1: KIND config (CNI-less)

**Files:**
- Create: `kind-config.yaml`

**Step 1: Write the config**

```yaml
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
name: minioracle
networking:
  disableDefaultCNI: true      # Cilium will provide the CNI
  kubeProxyMode: none          # Cilium kube-proxy replacement
  podSubnet: "10.244.0.0/16"
  serviceSubnet: "10.96.0.0/12"
nodes:
  - role: control-plane
    kubeadmConfigPatches:
      - |
        kind: InitConfiguration
        nodeRegistration:
          kubeletExtraArgs:
            node-labels: "ingress-ready=true"
    extraPortMappings:
      - { containerPort: 30080, hostPort: 8080, protocol: TCP }   # ArgoCD UI
      - { containerPort: 30081, hostPort: 8081, protocol: TCP }   # Cilium Gateway (HTTP)
    extraMounts:
      - { hostPath: /Users/toksfawibe/Documents/minioracle-observability, containerPath: /mnt/minioracle-observability, readOnly: true }  # absolute path required
  - role: worker
    labels: { workload: applications }
    extraMounts:
      - { hostPath: /Users/toksfawibe/Documents/minioracle-observability, containerPath: /mnt/minioracle-observability, readOnly: true }  # absolute path required
```

**Step 2: Verify (create the cluster)**

Run:
```bash
kind create cluster --config kind-config.yaml
kubectl get nodes
```
Expected: nodes exist but are **`NotReady`** (no CNI yet) — this is correct.

**Step 3: Commit**

```bash
git add kind-config.yaml
git commit -m "feat: CNI-less KIND config for Cilium"
```

### Task 1.2: Cilium seed values

**Files:**
- Create: `terraform/cilium-values.yaml`

**Step 1: Write Helm values (kube-proxy replacement + Hubble + Gateway API)**

```yaml
kubeProxyReplacement: true
k8sServiceHost: minioracle-control-plane   # kind control-plane node name
k8sServicePort: 6443
gatewayAPI:
  enabled: true
hubble:
  enabled: true
  relay: { enabled: true }
  ui: { enabled: true }
  metrics:
    enabled: [dns, drop, tcp, flow, port-distribution, icmp, "http:exemplars=true"]
    enableOpenMetrics: true          # exposes /metrics for vmagent
ipam: { mode: kubernetes }
operator: { replicas: 1 }
```

**Step 2: Verify** (values lint only): `helm template cilium cilium/cilium -f terraform/cilium-values.yaml --version <pin-stable> >/dev/null && echo OK`

**Step 3: Commit**

```bash
git add terraform/cilium-values.yaml
git commit -m "feat: Cilium seed values (kube-proxy replacement, Hubble, Gateway API)"
```

### Task 1.3: Terraform bootstrap (Cilium seed → ArgoCD → provisioner)

**Files:**
- Create: `terraform/main.tf`, `terraform/versions.tf`, `terraform/argocd-values.yaml`

**Step 1: Write `versions.tf`** — providers `hashicorp/helm` and
`hashicorp/kubernetes`, both configured against kubeconfig context
`kind-minioracle`. **Verify the current major of `hashicorp/helm`** before
pinning — it moved to **v3.x** (the `helm_release` schema changed from v2);
`terraform init` will tell you. Pin the exact resolved version.

**Step 2: Write `main.tf`** with ordered resources:

> **Reflexion fix C4 (ordering) + C2 (ownership handoff):** Gateway API CRDs
> must be applied **before** the Cilium release (Cilium reads them at install
> when `gatewayAPI.enabled: true`). And because `task up` re-runs
> `terraform apply` every time while ArgoCD *also* manages Cilium, the seed
> release carries `lifecycle { ignore_changes = all }` — Terraform installs it
> once and never fights ArgoCD thereafter. Pin the Gateway API version to the
> one the pinned Cilium version supports (check the Cilium release notes).

```hcl
# 0) Gateway API CRDs FIRST — Cilium's gatewayAPI feature needs them at install.
resource "null_resource" "gateway_api_crds" {
  provisioner "local-exec" {
    # Pin to the version matching the chosen Cilium release (see Cilium docs).
    command = "kubectl apply -f https://github.com/kubernetes-sigs/gateway-api/releases/download/<pin-matching-cilium>/standard-install.yaml"
  }
}

# 1) Cilium seed (imperative install of the CNI — breaks the bootstrap paradox)
resource "helm_release" "cilium" {
  depends_on = [null_resource.gateway_api_crds]
  name       = "cilium"
  repository = "https://helm.cilium.io"
  chart      = "cilium"
  version    = "<pin-stable>"
  namespace  = "kube-system"
  values     = [file("${path.module}/cilium-values.yaml")]
  wait       = true
  timeout    = 300
  # Seed once; ArgoCD (wave -10, ServerSideApply) owns config from here on.
  lifecycle { ignore_changes = all }
}

# 2) local-path-provisioner as default StorageClass
resource "null_resource" "local_path_provisioner" {
  depends_on = [helm_release.cilium]
  provisioner "local-exec" {
    command = <<EOT
      kubectl apply -f https://raw.githubusercontent.com/rancher/local-path-provisioner/v0.0.30/deploy/local-path-storage.yaml
      kubectl patch storageclass local-path -p '{"metadata":{"annotations":{"storageclass.kubernetes.io/is-default-class":"true"}}}'
    EOT
  }
}

# 3) ArgoCD (now schedulable, since Cilium is up)
resource "helm_release" "argocd" {
  depends_on = [helm_release.cilium]
  name       = "argocd"
  repository = "https://argoproj.github.io/argo-helm"
  chart      = "argo-cd"
  version    = "<pin-stable>"     # e.g. 7.x
  namespace  = "argocd"
  create_namespace = true
  values     = [file("${path.module}/argocd-values.yaml")]
  wait       = true
  timeout    = 600
}
```

**Step 3: Write `argocd-values.yaml`** — key overrides (mirror the source project):
- `server.service.type: NodePort`, `nodePortHttp: 30080`, `server.extraArgs: ["--insecure"]`
- `configs.cm.timeout.reconciliation: 5s`
- `configs.cm.kustomize.buildOptions: "--enable-helm"`
- `repoServer.volumes` + `volumeMounts`: hostPath `/mnt/minioracle-observability` mounted read-only
- `configs.cm."resource.customizations"`: ignore Cilium CRD status noise (optional)
- admin password bcrypt for `minioracle-admin` via `configs.secret.argocdServerAdminPassword`

**Step 4: Verify**

Run:
```bash
cd terraform && terraform init && terraform apply -auto-approve && cd ..
cilium status --wait
kubectl -n argocd rollout status deploy/argocd-server
```
Expected: `cilium status` all green; nodes now `Ready`; argocd-server available.

**Step 5: Commit**

```bash
git add terraform/
git commit -m "feat: Terraform bootstrap — Cilium seed, Gateway API CRDs, provisioner, ArgoCD"
```

### Task 1.4: `task up` / `task down` orchestration

**Files:**
- Modify: `Taskfile.yml`

**Step 1: Add tasks** wiring the full sequence (design §10):

```yaml
  up:
    desc: Zero-to-running local platform
    deps: [check]
    cmds:
      - kind create cluster --config kind-config.yaml
      - cd terraform && terraform init -upgrade && terraform apply -auto-approve
      - cilium status --wait
      - task: build-images
      - kubectl apply -f gitops/root-appset.yaml
      - kubectl -n argocd wait --for=condition=Available --timeout=900s applications --all || true
      - task: status
  down:
    cmds:
      - cd terraform && terraform destroy -auto-approve || true
      - kind delete cluster --name {{.CLUSTER_NAME}}
  reset: { cmds: [{ task: down }, { task: up }] }
  status:
    cmds:
      - kubectl get applications -n argocd
      - 'echo "ArgoCD UI: http://localhost:8080 (admin/minioracle-admin)"'
  build-images: { cmds: ['echo "images built in M7"'] }   # filled in later
```

**Step 2: Verify** `task up` on a clean machine reaches ArgoCD healthy (root-appset applied but no child apps yet — that's fine until M2).

**Step 3: Commit**

```bash
git add Taskfile.yml
git commit -m "feat: task up/down/reset/status orchestration"
```

---

# Milestone 2 — GitOps root & platform adoption

### Task 2.1: Root App-of-ApplicationSets

**Files:**
- Create: `gitops/root-appset.yaml`

**Step 1: Write the root Application** (auto-discovers every `gitops/**/applicationset.yaml`):

```yaml
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: root
  namespace: argocd
spec:
  project: default
  source:
    repoURL: file:///mnt/minioracle-observability
    targetRevision: HEAD
    path: gitops
    directory: { recurse: true, include: '{**/applicationset.yaml}' }
  destination: { server: https://kubernetes.default.svc, namespace: argocd }
  syncPolicy:
    automated: { prune: true, selfHeal: true }
    syncOptions: [CreateNamespace=true]
```

**Step 2: Verify** `kubectl apply -f gitops/root-appset.yaml` → `kubectl get app root -n argocd` shows Synced (empty set for now).

**Step 3: Commit** `git add gitops/root-appset.yaml && git commit -m "feat: root app-of-applicationsets"`

### Task 2.2: Cilium adoption ApplicationSet (wave -10)

**Files:**
- Create: `gitops/platform/cilium/applicationset.yaml`

**Step 1:** ApplicationSet (list generator, element `cluster: localdev`) → Application with:
- `sync-wave: "-10"` annotation
- Helm source: same `cilium/cilium` chart + **the same values file** (reference `gitops/platform/cilium/values.yaml`, a copy of `terraform/cilium-values.yaml` — keep the two byte-identical, or the two managers will thrash the diff)
- `syncPolicy.automated` + **`syncOptions: [ServerSideApply=true]`** (required — SSA lets ArgoCD take over field management from the Helm-installed objects cleanly)

**Design note (the real handoff, per Reflexion C2):** Terraform installed the
seed with `ignore_changes = all` (Task 1.3) so it never re-reconciles Cilium.
ArgoCD then owns the objects via Server-Side Apply — it becomes the field
manager for the manifests. There is **one** deliberate seam: the Helm *release
secret* still belongs to Terraform's install; ArgoCD manages the rendered
objects, not the Helm release. That's fine as long as (a) values stay identical
and (b) Terraform never re-applies Cilium. Do **not** also add a `helm_release`
re-apply for Cilium anywhere else.

**Step 2: Verify** after commit + `git` HEAD update, `kubectl get app -n argocd`
shows `cilium` Synced/Healthy, and over two `task up` cycles there is **no
Cilium pod churn** and no ArgoCD `OutOfSync`/`SharedResourceWarning`. If you see
field-manager conflicts, the values files have drifted — re-sync them.

**Step 3: Commit** `git add gitops/platform/cilium && git commit -m "feat: adopt Cilium into GitOps (wave -10)"`

### Task 2.3: cert-manager (wave -5)

**Files:**
- Create: `gitops/platform/cert-manager/applicationset.yaml`

**Step 1:** ApplicationSet → Helm `jetstack/cert-manager` `<pin-stable>`, `installCRDs: true`, namespace `cert-manager`, `sync-wave: "-5"`. (Needed for Cilium mTLS / Gateway TLS later.)

**Step 2: Verify** `kubectl -n cert-manager get pods` all Running.

**Step 3: Commit** `git commit -m "feat: cert-manager (wave -5)"`

### Task 2.4: Hubble UI HTTPRoute via Gateway API (wave -5)

**Files:**
- Create: `gitops/platform/gateway/base/gateway.yaml`, `gitops/platform/gateway/base/hubble-route.yaml`, `applicationset.yaml`, overlay

> **Reflexion fix C3:** a Cilium `Gateway` provisions a `type: LoadBalancer`
> Service, which on bare KIND stays **`Pending`** (no LB). So the Gateway is a
> real *in-cluster L7* demo, but host access is **not** automatic. Two honest
> options — pick one:
> - **Simple (default):** access all UIs via `kubectl port-forward`, wrapped in
>   a `task ui` helper. Ship this.
> - **Bonus (real LB):** enable **Cilium L2 announcements**
>   (`CiliumL2AnnouncementPolicy` + an `ipam` LB pool on the kind docker
>   subnet), then the Gateway's LoadBalancer gets an address reachable from the
>   host. Add only if time allows.

**Step 1:** Define a `Gateway` (gatewayClassName `cilium`, HTTP listener on 80)
+ `HTTPRoute`s for Hubble UI / Grafana / ArgoCD. `sync-wave: "-5"`. Add the
`task ui` helper to the Taskfile:

```yaml
  ui:
    desc: Port-forward the UIs
    cmds:
      - echo "Grafana :3000  Hubble :12000  ArgoCD :8080"
      - kubectl -n observability port-forward svc/grafana 3000:80 &
      - cilium hubble ui &
      - 'echo "ArgoCD already on http://localhost:8080"'
```

**Step 2: Verify** `cilium status` shows Gateway API enabled;
`kubectl get gateway,httproute -A` (Gateway may show no address on bare KIND —
expected); UIs reachable via `task ui`. If you did the L2 bonus, the Gateway
Service shows an external IP.

**Step 3: Commit** `git commit -m "feat: Cilium Gateway + Hubble UI route (wave -5)"`

**Milestone 2 verification:** `hubble observe --last 20` streams flows (network plane live).

---

# Milestone 3 — Observability storage backends

> All three go under namespace `observability`, each an ApplicationSet, **sync-wave `"1"`**, each with a PVC on `local-path`.

### Task 3.1: VictoriaMetrics (single-node)

**Files:**
- Create: `gitops/observability/victoria-metrics/{applicationset.yaml,values.yaml}`

**Step 1:** ApplicationSet → Helm `vm/victoria-metrics-single` `<pin-stable>`. Values:
```yaml
server:
  persistentVolume: { enabled: true, storageClass: local-path, size: 5Gi }
  retentionPeriod: 7d
  scrape: { enabled: false }   # vmagent owns scraping (M4)
```

**Step 2: Verify** `kubectl -n observability get pvc,pod | grep victoria-metrics` → Bound + Running; `kubectl -n observability port-forward svc/... 8428` then `curl -s localhost:8428/health` → `OK`.

**Step 3: Commit** `git commit -m "feat: VictoriaMetrics single-node (PV-backed)"`

### Task 3.2: VictoriaLogs

**Files:**
- Create: `gitops/observability/victoria-logs/{applicationset.yaml,values.yaml}`

**Step 1:** Helm `vm/victoria-logs-single` `<pin-stable>`; persistence on `local-path` 5Gi; OTLP ingestion enabled (`/insert/opentelemetry/v1/logs`).

**Step 2: Verify** pod Running, PVC Bound; `curl .../health` OK.

**Step 3: Commit** `git commit -m "feat: VictoriaLogs (PV-backed)"`

### Task 3.3: Tempo (local filesystem backend)

**Files:**
- Create: `gitops/observability/tempo/{applicationset.yaml,values.yaml}`

**Step 1:** Helm `grafana/tempo` (single-binary) `<pin-stable>`. Values:
```yaml
tempo:
  storage:
    trace: { backend: local, local: { path: /var/tempo/traces } }
  receivers:
    otlp: { protocols: { grpc: { endpoint: "0.0.0.0:4317" }, http: { endpoint: "0.0.0.0:4318" } } }
persistence: { enabled: true, storageClassName: local-path, size: 5Gi }
```

**Step 2: Verify** pod Running, PVC Bound; `curl .../ready` OK.

**Step 3: Commit** `git commit -m "feat: Tempo with local filesystem trace backend"`

**Milestone 3 verification:** three backends healthy, three PVCs Bound (`kubectl -n observability get pvc`).

---

# Milestone 4 — Collection tier

### Task 4.1: OTel Collector gateway

**Files:**
- Create: `gitops/observability/otel-collector/{applicationset.yaml,config.yaml,deployment.yaml,service.yaml,kustomization.yaml}` (base + overlay)

**Step 1: Write the collector config** (the OTLP front door for all 3 signals):

```yaml
receivers:
  otlp:
    protocols:
      grpc: { endpoint: 0.0.0.0:4317 }
      http: { endpoint: 0.0.0.0:4318 }
processors:
  batch: {}
  resourcedetection: { detectors: [env, system] }
exporters:
  prometheusremotewrite:
    endpoint: http://victoria-metrics-single-server.observability.svc:8428/api/v1/write
  otlphttp/logs:
    logs_endpoint: http://victoria-logs-single-server.observability.svc:9428/insert/opentelemetry/v1/logs
  otlp/tempo:
    endpoint: tempo.observability.svc:4317
    tls: { insecure: true }
extensions:
  health_check: { endpoint: 0.0.0.0:13133 }
service:
  extensions: [health_check]
  pipelines:
    metrics: { receivers: [otlp], processors: [resourcedetection, batch], exporters: [prometheusremotewrite] }
    logs:    { receivers: [otlp], processors: [resourcedetection, batch], exporters: [otlphttp/logs] }
    traces:  { receivers: [otlp], processors: [resourcedetection, batch], exporters: [otlp/tempo] }
```

**Step 2: Deploy** via Helm `open-telemetry/opentelemetry-collector` (mode `deployment`) OR raw Deployment+ConfigMap. `sync-wave: "1"`. Service exposes 4317/4318.

**Step 3: Verify** collector pod Running; `kubectl -n observability logs deploy/otel-collector` shows all three pipelines started, no exporter errors; `curl :13133` healthy.

**Step 4: Commit** `git commit -m "feat: OTel Collector gateway (OTLP push, 3 pipelines)"`

### Task 4.2: OTel log agent DaemonSet (platform stdout)

**Files:**
- Create: `gitops/observability/otel-log-agent/{applicationset.yaml,config.yaml,daemonset.yaml,rbac.yaml,kustomization.yaml}`

**Step 1: Config** — `filelog` receiver over `/var/log/pods/*/*/*.log`, container parser, k8s attributes processor, export via `otlp` to the gateway:

```yaml
receivers:
  filelog:
    include: [ /var/log/pods/*/*/*.log ]
    include_file_path: true
    operators:
      - type: container            # parses CRI/containerd format, adds k8s.* attrs
processors:
  batch: {}
exporters:
  otlp: { endpoint: otel-collector.observability.svc:4317, tls: { insecure: true } }
service:
  pipelines:
    logs: { receivers: [filelog], processors: [batch], exporters: [otlp] }
```

**Step 2:** DaemonSet mounts `/var/log/pods` (hostPath, read-only) + RBAC for pod metadata. `sync-wave: "1"`.

**Step 3: Verify** a DaemonSet pod per node Running; query VictoriaLogs for a known platform log line (e.g. from `argocd`): `curl .../select/logsql/query -d 'query=argocd'` returns rows.

**Step 4: Commit** `git commit -m "feat: OTel log DaemonSet — platform stdout to VictoriaLogs"`

### Task 4.3: vmagent (Prometheus pull)

**Files:**
- Create: `gitops/observability/vmagent/{applicationset.yaml,values.yaml,scrape.yaml}`

**Step 1: Scrape config** — Kubernetes SD for pods annotated `prometheus.io/scrape: "true"`, plus a static/SD job for Cilium+Hubble metrics and VM/collector self-metrics. `remoteWrite` to VictoriaMetrics `/api/v1/write`.

**Step 2:** Deploy Helm `vm/victoria-metrics-agent` `<pin-stable>` (or VMAgent CR if using the operator — simplest here is the standalone chart). `sync-wave: "1"`.

**Step 3: Verify** `curl vmagent:8429/targets` shows healthy targets; VictoriaMetrics has Cilium/Hubble series: `curl '.../api/v1/query?query=hubble_flows_processed_total'` returns data.

**Step 4: Commit** `git commit -m "feat: vmagent — Prometheus pull into VictoriaMetrics"`

**Milestone 4 verification:** send a test OTLP payload (telemetrygen or a curl to :4318) → confirm it appears in VM, VictoriaLogs, and Tempo respectively.

---

# Milestone 5 — Grafana + datasources + dashboards

### Task 5.1: Grafana with provisioned datasources

**Files:**
- Create: `gitops/observability/grafana/{applicationset.yaml,values.yaml}`

**Step 1:** Helm `grafana/grafana` `<pin-stable>`. Provision datasources:
- VictoriaMetrics as **Prometheus** type → `http://victoria-metrics-single-server:8428`
- VictoriaLogs (victorialogs-datasource plugin) → `:9428`
- Tempo → `:3200`, with `tracesToLogsV2` linking to VictoriaLogs on `trace_id`
Persistence `local-path` 2Gi; `HTTPRoute` for Grafana via Cilium Gateway. `sync-wave: "1"`.

**Step 2: Verify** Grafana pod Running; login works; all three datasources test green in `/datasources`.

**Step 3: Commit** `git commit -m "feat: Grafana with VM/VL/Tempo datasources + trace-to-logs"`

### Task 5.2: Provisioned dashboards

**Files:**
- Create: `dashboards/minioracle.json`, `dashboards/platform-health.json`, `dashboards/hubble-network.json`
- Modify: grafana values (dashboard provider + configmap sidecar)

**Step 1:** Author three dashboards (design §9). MiniOracle panels use the `oracle_*` metrics (added in M7 — panels will show "No data" until then, expected). Platform-health uses collector/vmagent/VM self-metrics. Hubble uses `hubble_*`.

**Step 2: Verify** dashboards appear in Grafana; Platform-health + Hubble show live data now.

**Step 3: Commit** `git commit -m "feat: provisioned Grafana dashboards (oracle, platform, hubble)"`

---

# Milestone 6 — Alerting

### Task 6.1: Alertmanager + webhook receiver

**Files:**
- Create: `gitops/observability/alertmanager/{applicationset.yaml,config.yaml,values.yaml}`
- Create: `gitops/observability/webhook-receiver/{deployment.yaml,service.yaml,applicationset.yaml}` (tiny app that logs POSTed alerts)

**Step 1:** Deploy Alertmanager (Helm `prometheus-community/alertmanager` or VM operator) with a route → webhook receiver `http://webhook-receiver.observability.svc:5001/`. PV for silences. Webhook receiver = a 20-line FastAPI logging endpoint.

**Step 2: Verify** `amtool` or a manual POST shows the alert reaching the webhook (visible in its logs / VictoriaLogs).

**Step 3: Commit** `git commit -m "feat: Alertmanager + webhook receiver"`

### Task 6.2: vmalert rules

**Files:**
- Create: `gitops/observability/vmalert/{applicationset.yaml,rules.yaml,values.yaml}`

**Step 1: Rules** (MetricsQL) — design §9:

```yaml
groups:
  - name: minioracle
    rules:
      - alert: FeedStale
        expr: max(oracle_feed_staleness_seconds) > 60
        for: 30s
        labels: { severity: critical }
        annotations: { summary: "Oracle feed stale > 60s" }
      - alert: TooFewNodes
        expr: min(oracle_nodes_responded) < 2
        for: 1m
        labels: { severity: warning }
      - alert: PriceDeviationSpike
        expr: max(oracle_round_deviation_pct) > 5
        for: 1m
        labels: { severity: warning }
      - alert: AdapterErrorRateHigh
        expr: sum(rate(adapter_fetch_errors_total[2m])) / sum(rate(adapter_fetch_latency_seconds_count[2m])) > 0.2
        for: 1m
        labels: { severity: warning }
```

**Step 2:** vmalert deployment: `-datasource.url` VM, `-notifier.url` Alertmanager, `-remoteWrite.url` VM (so `ALERTS` series exist). `sync-wave: "1"`.

**Step 3: Verify** `curl vmalert:8880/api/v1/rules` lists the 4 rules (they'll be inactive until M7 metrics exist).

**Step 4: Commit** `git commit -m "feat: vmalert domain rules"`

---

# Milestone 7 — MiniOracle apps (TDD)

> Real unit tests here. Each service: `services/<name>/{app/,tests/,pyproject.toml,Dockerfile}`. Use `uv`. OTel via `opentelemetry-instrument` auto-instrumentation + explicit metrics.

> **Reflexion fix C1 — node addressing (CRITICAL):** the aggregator must reach
> **every** oracle-node to collect N independent observations. A `Deployment`
> behind a ClusterIP would load-balance each call to *one random pod*, yielding
> a single observation, not N — which silently breaks `oracle_nodes_responded`,
> deviation, and the whole "network of nodes" premise. Therefore **oracle-node
> is a `StatefulSet` + a headless `Service`** (`clusterIP: None`), giving each
> pod stable DNS (`oracle-node-0.oracle-node.minioracle.svc`, `-1`, `-2`, …).
> The aggregator iterates `NODE_COUNT` ordinals and calls each pod directly.

### Task 7.1: data-feed-adapter — price + fault injection (TDD)

**Files:**
- Create: `services/data-feed-adapter/app/main.py`, `services/data-feed-adapter/tests/test_pricing.py`, `pyproject.toml`, `Dockerfile`

**Step 1: Write the failing test**

```python
# tests/test_pricing.py
import random
from app.pricing import next_price, should_fault

def test_price_walks_within_bounds():
    rng = random.Random(1)
    p = next_price(prev=100.0, rng=rng)
    assert 90.0 <= p <= 110.0          # ±10% random walk

def test_fault_boundary_logic():
    # Deterministic threshold test — no reliance on hash uniformity.
    assert should_fault(rate=1.0, draw=0.99) is True    # always faults
    assert should_fault(rate=0.0, draw=0.01) is False   # never faults
    assert should_fault(rate=0.3, draw=0.29) is True    # draw < rate → fault
    assert should_fault(rate=0.3, draw=0.31) is False   # draw ≥ rate → ok

def test_fault_rate_statistical():
    # Proper sampling with one seeded RNG (Reflexion M2: not per-seed determinism).
    rng = random.Random(42)
    faults = sum(should_fault(rate=0.3, draw=rng.random()) for _ in range(2000))
    assert 540 <= faults <= 660        # ~30% ± tolerance on a real sample
```

`should_fault(rate, draw)` is pure threshold logic (`draw < rate`); the
randomness lives in the caller's RNG, so the unit test is deterministic and the
statistical test samples honestly.

**Step 2: Run → FAIL** `cd services/data-feed-adapter && uv run pytest -v` → ImportError.

**Step 3: Implement `app/pricing.py`** — `next_price(prev, rng)` (bounded ±10% random walk using the passed RNG) + `should_fault(rate, draw)` (pure threshold: `draw < rate`). Keep randomness in the caller so both are unit-testable.

**Step 4: Run → PASS.**

**Step 5:** Add `app/main.py` FastAPI: `GET /price` (calls pricing, injects latency + 5xx per fault), `GET /healthz`, `GET /readyz`, `/metrics` (prometheus client: `adapter_fetch_latency_seconds` histogram, `adapter_fetch_errors_total` counter). Structured JSON logging with `trace_id`.

**Step 6: Commit** `git add services/data-feed-adapter && git commit -m "feat: data-feed-adapter with fault injection + metrics"`

### Task 7.2: oracle-node — observe (TDD)

**Files:** `services/oracle-node/{app,tests}`

**Step 1: Failing test** for `observe()` — given an adapter client returning a price, returns an `Observation(node_id, price, ts)`; on adapter error, retries once then records a miss.

**Step 2–4:** Red → implement → green.

**Step 5:** FastAPI `GET /observe` (calls adapter with propagated trace context via `requests`/`httpx` auto-instrumentation), health endpoints, `/metrics`.

**Step 6: Commit** `git commit -m "feat: oracle-node observe endpoint"`

### Task 7.3: aggregator — round + median + SLIs (TDD)

**Files:** `services/aggregator/{app,tests}`

**Step 1: Failing tests** for `aggregate()`:
- median of observations
- `deviation_pct` = spread across node prices
- `nodes_responded` count; raises/flags `InsufficientResponses` under quorum

**Step 2–4:** Red → implement → green.

**Step 5:** FastAPI + background ticker: each round fans out to **each
oracle-node pod by ordinal DNS** (`oracle-node-{i}.oracle-node.minioracle.svc`
for `i in range(NODE_COUNT)`; concurrent `httpx` calls, per-node child spans off
the root span), computes median, updates gauges (`oracle_price`, `oracle_round_deviation_pct`, `oracle_round_duration_seconds`, `oracle_nodes_responded`, `oracle_feed_staleness_seconds`), logs round result with `trace_id`, and **writes the answer to Postgres** (M8 wires the DB; guard behind `DB_ENABLED` env so this task is testable without a DB). Health + `/metrics`.

**Step 6: Commit** `git commit -m "feat: aggregator round loop + oracle SLIs"`

### Task 7.4: Dockerfiles + image build wiring

**Files:** each `Dockerfile`; Modify `Taskfile.yml` `build-images`

**Step 1:** Multi-stage Dockerfiles (python:3.12-slim, `uv sync`, `opentelemetry-instrument` entrypoint with `OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector.observability.svc:4318`, `OTEL_SERVICE_NAME` per app).

**Step 2:** `build-images` task: `docker build` + `kind load docker-image <img>:local --name minioracle` for all three.

**Step 3: Verify** `task build-images` loads three images (`docker exec minioracle-worker crictl images | grep local`).

**Step 4: Commit** `git commit -m "feat: Dockerfiles + kind image load"`

### Task 7.5: Kustomize + ArgoCD app (wave 4)

**Files:** `gitops/apps/{aggregator,oracle-node,data-feed-adapter}/{base,overlays/localdev}`, one `applicationset.yaml` per app (or a single multi-source one)

**Step 1:** Namespace `minioracle`, `sync-wave: "4"`, prometheus scrape
annotations + health probes + `images: newTag: local` throughout.
- **aggregator, data-feed-adapter:** `Deployment` + ClusterIP Service :8000
  (`NODE_COUNT` env on the aggregator).
- **oracle-node (per Reflexion C1):** `StatefulSet` with `replicas: 3`, a
  **headless Service** (`clusterIP: None`, `serviceName: oracle-node`) so each
  pod is addressable at `oracle-node-{0,1,2}.oracle-node.minioracle.svc:8000`.

**Step 2: Verify** after commit: `kubectl -n minioracle get pods` all Running; `hubble observe --namespace minioracle` shows aggregator→node→adapter flows; Tempo shows a 3-hop trace; Grafana MiniOracle dashboard populates; vmalert rules can now fire.

**Step 3: Commit** `git commit -m "feat: MiniOracle ArgoCD apps (wave 4)"`

### Task 7.6: Demonstrate the service mesh (Reflexion M1)

> The design claims sidecar-free mTLS + L7 policy — this task makes it real
> instead of a slogan.

**Files:** `gitops/apps/policy/{l7-policy.yaml,applicationset.yaml}`

**Step 1:** Apply a `CiliumNetworkPolicy` that (a) restricts `data-feed-adapter`
to accept traffic **only** from `oracle-node` (identity-based), and (b) adds an
**L7 HTTP rule** allowing only `GET /price` and `GET /healthz`. Enable
**mutual authentication** (`authentication.mode: required`) on the oracle-node →
adapter path to exercise Cilium's mTLS. `sync-wave: "4"`.

**Step 2: Verify:**
- allowed: oracle-node → adapter `GET /price` succeeds
- denied (L7): `POST /price` or a random path is dropped (visible in
  `hubble observe --verdict DROPPED`)
- denied (identity): a `kubectl run` test pod in `minioracle` calling the
  adapter directly is dropped
- mTLS: `cilium status` / Hubble shows the path as authenticated

**Step 3: Commit** `git commit -m "feat: Cilium L7 policy + mTLS between oracle services"`

**Milestone 7 verification:** open Tempo → find one trace spanning aggregator→oracle-node→data-feed-adapter; MiniOracle dashboard shows live price + deviation; the L7 policy drops a disallowed request in Hubble.

---

# Milestone 8 — CDC pipeline on MinIO

> Ports the source project's Debezium/Kafka/Iceberg pipeline to fully-local
> (design §13): S3→MinIO, Glue catalog→Iceberg REST catalog, Avro→JSON.

### Task 8.1: MinIO (wave 0)

**Files:** `gitops/storage/minio/{applicationset.yaml,values.yaml}`

**Step 1:** Helm `minio` (standalone) `<pin-stable>`, PV `local-path` 10Gi, default bucket `iceberg-warehouse`, root creds via a Kustomize `secretGenerator`. `sync-wave: "0"`.

**Step 2: Verify** MinIO pod Running, PVC Bound; console reachable via port-forward; bucket exists.

**Step 3: Commit** `git commit -m "feat: MinIO object store (wave 0)"`

### Task 8.2: Iceberg REST catalog (wave 0)

**Files:** `gitops/storage/iceberg-rest-catalog/{applicationset.yaml,deployment.yaml,service.yaml}`

**Step 1:** Deploy `tabulario/iceberg-rest` (or `apache/iceberg-rest-fixture`) configured with `CATALOG_WAREHOUSE=s3://iceberg-warehouse/`, `CATALOG_S3_ENDPOINT=http://minio.minio.svc:9000`, `CATALOG_S3_PATH__STYLE__ACCESS=true`, catalog metadata on a PV. `sync-wave: "0"`.

**Step 2: Verify** `curl catalog:8181/v1/config` returns catalog config.

**Step 3: Commit** `git commit -m "feat: Iceberg REST catalog on MinIO (wave 0)"`

### Task 8.3: Strimzi operator + Kafka + postgres (waves 2–3)

**Files:** `gitops/pipeline/strimzi-operator/`, `gitops/pipeline/strimzi/`, `gitops/pipeline/sample-postgres/`

**Step 1:** Port from `data-lake-platform/dev/gitops/` (design references those exact files):
- `strimzi-operator` (Helm, wave 2)
- `strimzi` overlay: single-broker Kafka (ephemeral, RF=1), KafkaConnect using a connect image with Debezium + Iceberg-sink JARs. Wave 3.
- `sample-postgres`: StatefulSet `postgres:16-alpine`, `wal_level=logical`, PVC, init schema with an `oracle_answers` table. Wave 3.

**Step 2: Verify** `kubectl -n strimzi get kafka,kafkaconnect` Ready; postgres accepts writes.

**Step 3: Commit** `git commit -m "feat: Strimzi Kafka + sample-postgres (ported, waves 2-3)"`

### Task 8.4: Debezium source + Iceberg sink (JSON, MinIO)

**Files:** `gitops/pipeline/strimzi/overlays/localdev/{debezium-source-patch.yaml,iceberg-sink-patch.yaml}`

**Step 1:** KafkaConnector configs, adapting the source project's memory-documented gotchas:
- Debezium: `topic.naming.strategy = DefaultTopicNamingStrategy`, `value.converter.schemas.enable=false`, `ExtractNewRecordState`, publication for `oracle_answers`.
- Iceberg sink: `iceberg.catalog.type=rest`, `iceberg.catalog.uri=http://iceberg-rest-catalog...:8181`, `iceberg.catalog.s3.endpoint=http://minio...:9000`, `s3.path-style-access=true`, JSON converters, `iceberg.tables.route-field` + regex per the memory notes, `iceberg.control.commit.interval-ms=120000`.

**Step 2: Verify** insert a row into `oracle_answers` → appears as a Kafka message → committed to an Iceberg table on MinIO (list objects under `iceberg-warehouse/`).

**Step 3: Commit** `git commit -m "feat: Debezium + Iceberg sink to MinIO (JSON)"`

### Task 8.5: Wire aggregator → Postgres

**Files:** Modify `services/aggregator/app/main.py`; aggregator overlay (set `DB_ENABLED=true`, DSN to `sample-postgres.data.svc`)

**Step 1:** Enable the DB write path (guarded flag from 7.3) — INSERT each published answer.

**Step 2: Verify (the fused-path finale):** watch one oracle round produce a Tempo trace, `oracle_price` in VM, a round log in VictoriaLogs, **and** a new Iceberg row on MinIO.

**Step 3: Commit** `git commit -m "feat: aggregator writes answers into CDC pipeline"`

---

# Milestone 9 — End-to-end verification & docs

### Task 9.1: `task verify` script

**Files:** Create `scripts/verify-e2e.sh`; Modify `Taskfile.yml` (`verify` task)

**Step 1:** Script asserts (design §14): trace in Tempo, `oracle_price` in VM, round log in VictoriaLogs correlated by `trace_id`, Iceberg row on MinIO, Hubble flows present.

**Step 2: Verify** `task verify` exits 0.

**Step 3: Commit** `git commit -m "test: end-to-end verification script"`

### Task 9.2: Persistence & alerting proofs

**Step 1:** Document + script two proofs:
- delete VM pod → re-query historical `oracle_price` → history intact (PV proof)
- flip adapter fault rate high → `AdapterErrorRateHigh`/`FeedStale` fire → reach webhook

**Step 2: Verify** both proofs pass.

**Step 3: Commit** `git commit -m "test: persistence + alerting proofs"`

### Task 9.3: Final docs & diagrams export

**Files:** Modify `README.md`; ensure `docs/diagrams/` has rendered PNGs/committed Mermaid

**Step 1:** README: quickstart, architecture summary, screenshots, the design-doc link, teardown. Add a short "operability tour" section for the demo.

**Step 2: Verify** a fresh `task reset` reaches `task verify` green from zero.

**Step 3: Commit** `git commit -m "docs: final README + demo runbook"`

---

## Risk register / watch-outs (from design + source-project memory + Reflexion pass)

- **Resources (Reflexion M3):** heaviest risk. This full stack (Cilium+Hubble +
  3 VM components + Tempo + Grafana + 2 collectors + Kafka + Strimzi + Postgres +
  MinIO + catalog + ~6 app pods) realistically needs **12–16 GB** allocated to
  Docker, not 8. If pods stay `Pending`, trim: ephemeral Kafka (already),
  `oracle-node` replicas 3→2, VM/Tempo retention/size down, or drop the CDC
  layer for a lighter demo variant.
- **Duplicate metrics (Reflexion M4):** app runtime metrics can arrive via
  *both* OTLP push and vmagent scrape → double-counted series. Split cleanly:
  emit **business** metrics (`oracle_*`) via **OTLP push only**; let vmagent
  **scrape** runtime/`/metrics` (process, HTTP-server) only. Don't register the
  same metric on both paths.
- **Metric denominator (Reflexion M5):** `AdapterErrorRateHigh` divides
  `adapter_fetch_errors_total` by the latency histogram `_count`. Ensure errors
  are counted consistently with what the histogram observes (either record
  latency for failed fetches too, or use a separate `adapter_fetch_total`
  counter as the denominator) — otherwise the ratio is skewed.
- **Version pins (Reflexion — verify, don't trust):** every `<pin-stable>` must
  be resolved with `helm search repo` / registry before use. Specific ones I may
  have guessed wrong: `hashicorp/helm` provider major (**v3.x** now),
  `local-path-provisioner` tag, **Gateway API CRD version must match the pinned
  Cilium**, VictoriaLogs Grafana plugin id (`victoriametrics-logs-datasource`)
  and port (`9428`). Treat none as fact until checked.
- **kind extraMounts:** use an **absolute** `hostPath` (not `.`).
- **Commit-to-sync:** ArgoCD reads git `HEAD` from the mount — uncommitted manifests won't deploy.
- **CNI paradox:** never move Cilium's *seed* into ArgoCD; only the *adoption* is GitOps.
- **Debezium topic naming / converter agreement / Iceberg routing:** apply the exact fixes documented in the source project's memory (topic.naming.strategy, schemas.enable=false on both sides, route-field + regex).
- **Iceberg catalog swap:** the REST catalog must reach MinIO with path-style access, or writes fail silently to 0 tables.
- **Hubble metrics for vmagent:** requires `enableOpenMetrics: true` in Cilium values (Task 1.2).
```

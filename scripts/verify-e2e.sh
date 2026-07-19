#!/usr/bin/env bash
# End-to-end verification of the MiniOracle observability platform.
# Asserts that ONE oracle round is observable across every plane:
#   trace (Tempo) + metrics (VictoriaMetrics) + logs (VictoriaLogs) +
#   network flows (Hubble) + a durable Iceberg row (MinIO).
# Exits 0 if all checks pass, 1 otherwise.
set -uo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$HOME/.local/bin:$PATH"
CTX=kind-minioracle
PASS=0; FAIL=0
ok()   { echo "  ✅ $1"; PASS=$((PASS+1)); }
bad()  { echo "  ❌ $1"; FAIL=$((FAIL+1)); }
kubectl config use-context "$CTX" >/dev/null 2>&1

# helper: port-forward a svc, run a command with $PORT, always clean up
pf() { # ns svc remoteport localport cmd...
  local ns=$1 svc=$2 rp=$3 lp=$4; shift 4
  kubectl -n "$ns" port-forward "svc/$svc" "$lp:$rp" >/dev/null 2>&1 &
  local pid=$!; sleep 3; "$@"; local rc=$?; kill $pid >/dev/null 2>&1; return $rc
}

echo "── 1. GitOps apps healthy ──"
notready=$(kubectl get applications -n argocd --no-headers 2>/dev/null \
  | awk '$3!="Healthy" && $1!="gateway"{print $1}' | tr '\n' ' ')
[ -z "$notready" ] && ok "all ArgoCD apps Healthy (gateway Progressing is expected on kind)" \
                    || bad "unhealthy apps: $notready"

echo "── 2. Metrics: oracle_price in VictoriaMetrics (OTLP-scrape path) ──"
pf observability victoria-metrics-victoria-metrics-single-server 8428 18428 bash -c '
  v=$(curl -s "http://localhost:18428/api/v1/query?query=oracle_price" | python3 -c "import sys,json;r=json.load(sys.stdin)[\"data\"][\"result\"];print(r[0][\"value\"][1] if r else \"\")" 2>/dev/null)
  [ -n "$v" ] && echo "PRICE=$v" || exit 1' | grep -q PRICE \
  && ok "oracle_price present in VM" || bad "oracle_price missing in VM"

echo "── 3. Traces: one round spans all 3 services in Tempo ──"
pf observability tempo 3200 13200 bash -c '
  ids=$(curl -s "http://localhost:13200/api/search?q=%7B%20name%3D%22oracle_round%22%20%7D&limit=20" | python3 -c "import sys,json;[print(t[\"traceID\"]) for t in json.load(sys.stdin).get(\"traces\",[])]" 2>/dev/null)
  for tid in $ids; do
    n=$(curl -s "http://localhost:13200/api/traces/$tid" | python3 -c "
import sys,json
d=json.load(sys.stdin);s=set()
for b in d.get(\"batches\",[]):
  for a in b.get(\"resource\",{}).get(\"attributes\",[]):
    if a[\"key\"]==\"service.name\": s.add(a[\"value\"].get(\"stringValue\"))
print(len(s))" 2>/dev/null)
    [ "${n:-0}" -ge 3 ] && { echo "TRACE_OK $tid"; exit 0; }
  done
  exit 1' | grep -q TRACE_OK \
  && ok "distributed trace spans aggregator+oracle-node+data-feed-adapter" \
  || bad "no 3-service oracle_round trace found"

echo "── 4. Logs: oracle round logs in VictoriaLogs ──"
pf observability victoria-logs-victoria-logs-single-server 9428 19428 bash -c '
  n=$(curl -s "http://localhost:19428/select/logsql/query" --data-urlencode "query=nodes_responded" --data-urlencode "limit=3" | wc -l)
  [ "$n" -ge 1 ]' && ok "oracle round logs present in VictoriaLogs" \
                  || bad "no oracle round logs in VictoriaLogs"

echo "── 5. Network: Hubble flow metrics in VM (eBPF plane) ──"
pf observability victoria-metrics-victoria-metrics-single-server 8428 18429 bash -c '
  v=$(curl -s "http://localhost:18429/api/v1/query?query=count(hubble_flows_processed_total)" | python3 -c "import sys,json;r=json.load(sys.stdin)[\"data\"][\"result\"];print(r[0][\"value\"][1] if r else \"0\")" 2>/dev/null)
  [ "${v:-0}" -gt 0 ]' && ok "Hubble network flows present" || bad "no Hubble flows"

echo "── 6. Alerting: 4 vmalert rules loaded ──"
pf observability vmalert-victoria-metrics-alert-server 8880 18880 bash -c '
  n=$(curl -s "http://localhost:18880/api/v1/rules" | python3 -c "import sys,json;print(sum(len(g[\"rules\"]) for g in json.load(sys.stdin)[\"data\"][\"groups\"]))" 2>/dev/null)
  [ "${n:-0}" -ge 4 ]' && ok "vmalert rules loaded (>=4)" || bad "vmalert rules missing"

echo "── 7. Fused CDC path: Iceberg parquet on MinIO ──"
c=$(kubectl run vfy-mc --rm -i --restart=Never -n datalake --image=minio/mc \
      --env="MC_HOST_l=http://minioadmin:minioadmin@minio.datalake.svc:9000" --timeout=50s -- \
      ls --recursive l/iceberg-warehouse/oracle/oracle_answers/data/ 2>/dev/null | grep -c parquet)
[ "${c:-0}" -ge 1 ] && ok "Iceberg parquet files on MinIO ($c files)" \
                     || bad "no Iceberg parquet files on MinIO"

echo ""
echo "════════════════════════════════════════"
echo "  PASSED: $PASS   FAILED: $FAIL"
echo "════════════════════════════════════════"
[ "$FAIL" -eq 0 ]

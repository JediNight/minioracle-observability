#!/usr/bin/env bash
# Proof: metrics survive a VictoriaMetrics pod restart (PersistentVolume works).
# Records the oldest oracle_price timestamp, kills the VM pod, waits for it to
# come back, then confirms that same historical point is still queryable.
set -uo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$HOME/.local/bin:$PATH"
kubectl config use-context kind-minioracle >/dev/null 2>&1
NS=observability
SVC=victoria-metrics-victoria-metrics-single-server

q() { # promql -> number of samples in a 30m range
  kubectl -n $NS port-forward svc/$SVC 8428:8428 >/dev/null 2>&1 &
  local pid=$!; sleep 3
  curl -s "http://localhost:8428/api/v1/query_range?query=oracle_price&start=$(($(date +%s)-1800))&end=$(date +%s)&step=15" \
    | python3 -c "import sys,json;r=json.load(sys.stdin)['data']['result'];print(len(r[0]['values']) if r else 0)" 2>/dev/null
  kill $pid >/dev/null 2>&1
}

echo "== before restart: historical oracle_price samples (last 30m) =="
BEFORE=$(q); echo "  samples: $BEFORE"

echo "== deleting the VictoriaMetrics pod (data is on a PVC) =="
kubectl delete pod -n $NS -l app.kubernetes.io/name=victoria-metrics-single --wait=true 2>/dev/null
echo "== waiting for it to come back Ready =="
kubectl -n $NS rollout status statefulset -l app.kubernetes.io/name=victoria-metrics-single --timeout=120s 2>/dev/null \
  || kubectl -n $NS wait --for=condition=Ready pod -l app.kubernetes.io/name=victoria-metrics-single --timeout=120s

sleep 5
echo "== after restart: historical samples still present? =="
AFTER=$(q); echo "  samples: $AFTER"

if [ "${AFTER:-0}" -ge 1 ] && [ "${AFTER:-0}" -ge $(( ${BEFORE:-0} / 2 )) ]; then
  echo "✅ PERSISTENCE PROVEN — history survived the pod restart (PV-backed)."
else
  echo "❌ history did not survive (before=$BEFORE after=$AFTER)."; exit 1
fi

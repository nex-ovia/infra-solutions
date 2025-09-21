#!/usr/bin/env bash
set -euo pipefail

NAMESPACE=${1:-monitoring}
RELEASE=${2:-db-dev-release}
SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
CHART_DIR=$(cd "$SCRIPT_DIR/.." && pwd)
VALUES_FILE="$CHART_DIR/values.yaml"
TOKEN_FILE=${3:-/tmp/influx-local-token.txt}
TIMEOUT_SECONDS=60

echo "dev_install_local.sh starting"
echo "namespace=$NAMESPACE release=$RELEASE chart=$CHART_DIR values=$VALUES_FILE token_file=$TOKEN_FILE"

echo "ensuring namespace '$NAMESPACE' exists..."
kubectl create namespace "$NAMESPACE" 2>/dev/null || true

echo "installing helm release '$RELEASE' (Helm will create secret if auth.createSecret=true)"
helm upgrade --install "$RELEASE" "$CHART_DIR" -n "$NAMESPACE" -f "$VALUES_FILE" \
  --set auth.createSecret=true 

echo "waiting a few seconds for resources to appear..."
sleep 3


echo "listing pods for release (label selector app.kubernetes.io/instance=$RELEASE)"
kubectl -n "$NAMESPACE" get pods -l app.kubernetes.io/instance="$RELEASE" -o wide || true

# Simple poll: wait for pods to become Running or until timeout
deadline=$((SECONDS + TIMEOUT_SECONDS))
all_running=false
while [ $SECONDS -lt $deadline ]; do
  not_running_count=$(kubectl -n "$NAMESPACE" get pods -l app.kubernetes.io/instance="$RELEASE" --no-headers 2>/dev/null | awk '{print $3}' | grep -v '^Running$' || true | wc -l)
  total=$(kubectl -n "$NAMESPACE" get pods -l app.kubernetes.io/instance="$RELEASE" --no-headers 2>/dev/null | wc -l)
  if [ "$total" -eq 0 ]; then
    echo "no pods found yet..."
  elif [ "$not_running_count" -eq 0 ]; then
    all_running=true
    break
  else
    echo "pods found: $total, not running: $not_running_count (waiting)"
  fi
  sleep 3
done

if [ "$all_running" = true ]; then
  echo "All pods for release '$RELEASE' are Running."
  kubectl -n "$NAMESPACE" get pods -l app.kubernetes.io/instance="$RELEASE" -o wide
else
  echo "Timeout waiting for pods to become Running. Showing pod status and recent events for debugging."
  kubectl -n "$NAMESPACE" get pods -l app.kubernetes.io/instance="$RELEASE" -o wide || true
  for pod in $(kubectl -n "$NAMESPACE" get pods -l app.kubernetes.io/instance="$RELEASE" -o jsonpath='{.items[*].metadata.name}'); do
    echo "--- describe pod: $pod ---"
    kubectl -n "$NAMESPACE" describe pod "$pod" || true
    echo "--- logs for pod: $pod (first container) ---"
    kubectl -n "$NAMESPACE" logs "$pod" --tail=200 || true
  done
fi

echo "dev_install_local.sh finished"

# Pick the pod name
POD_NAME=$(kubectl get pod -n "$NAMESPACE" -l app.kubernetes.io/instance="$RELEASE" -o jsonpath='{.items[0].metadata.name}')
echo "Pod found: $POD_NAME"

# # Check /health endpoint readiness (no auth needed)
kubectl port-forward -n "$NAMESPACE" "$POD_NAME" 8181:8181 >/dev/null 2>&1 &
PF_PID=$!
trap "kill $PF_PID" EXIT

# Generate admin token inside the pod
echo "Generating admin token inside pod..."
ADMIN_TOKEN=$(kubectl exec -n "$NAMESPACE" "$POD_NAME" -- influxdb3 create token --admin)
echo "Generated ADMIN TOKEN: $ADMIN_TOKEN"


# Cleanup port-forward
kill $PF_PID
trap - EXIT

# Final health check with token
echo "Final health API test with token:"
curl -H "Authorization: Bearer $ADMIN_TOKEN" -s http://localhost:8181/health 

echo "InfluxDB setup and token creation complete."
echo "Use this ADMIN TOKEN for your API calls."

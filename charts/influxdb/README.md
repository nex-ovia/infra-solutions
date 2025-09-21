# 📊 InfluxDB Helm Chart (Local Development)

This chart deploys InfluxDB v3 into a Kubernetes cluster for local development and testing.
It is optimized for MacOS + Homebrew + Minikube environments and includes scripts to simplify installation, token generation, and validation.

`This is in-progress readme`

## 🗂️ Project Structure

```bash
charts/influxdb/
├── Chart.yaml              # Helm chart metadata
├── values.yaml             # Default configuration (local dev)
├── values-staging.yaml     # Example config for staging
├── values-prod.yaml        # Example config for production
├── templates/              # Kubernetes manifests (rendered by Helm)
│   ├── deployment.yaml     # InfluxDB Deployment
│   ├── service.yaml        # Service exposing InfluxDB
│   ├── secret.yaml         # Secrets (auth tokens, etc.)
│   ├── data-pvc.yaml       # Persistent storage for DB data
│   ├── plugin-pvc.yaml     # Persistent storage for plugins
│   ├── _helpers.tpl        # Helper templates (naming, labels, etc.)
│   └── _validation.tpl     # Schema/validation helpers
├── scripts/
│   ├── dev_install_local.sh # Legacy Bash installer
│   └── setuppod.py          # Python install + validation script (recommended)
└── README.md               # This file

```

## 🧰 Prerequisites

Ensure you have the following installed on MacOS:

### Homebrew (package manager)

- kubectl
- Helm
- Minikube
- UV (for Python environment + script execution) 

```bash
brew install kubectl
brew install helm
brew install minikube
brew install uv
```

## 🚀 Deployment Flow

### Start Minikube (if not already running)

```bash
minikube start
```

### Create Namespace

```bash
kubectl create namespace monitoring
```

(or use the manifest provided:)

```bash
kubectl apply -f namespace.yaml
```

### Install via Helm

```bash
helm upgrade --install db-dev-release ./charts/influxdb \
  -n monitoring \
  -f charts/influxdb/values.yaml \
  --create-namespace
```

This will:

- Create a Deployment for InfluxDB.
- Create a Service exposing port 8181.
- Create PersistentVolumeClaims (PVCs) for storage.

### Automated Install + Validation (Recommended)

Instead of running Helm manually, use the Python script:

```bash
uv run ./charts/influxdb/scripts/setuppod.py \
  --namespace monitoring \
  --release db-dev-release \
  --timeout 60 \
  -f ./charts/influxdb/values.yaml
```

This script will:

- Ensure namespace exists.
- Run helm upgrade --install.
- Wait for pods to reach Running.
- Generate an admin token inside the pod.
- Validate the /health endpoint with the token.
- Print ✅ success message when everything is ready.

If something fails, the script will print pod events, logs, and debugging hints.

----

## 🔑 Admin Token

Once installed, an admin token is generated automatically:

kubectl exec -n monitoring <pod-name> -- influxdb3 create token --admin

This token is required for authenticated API calls:

curl -H "Authorization: Bearer <ADMIN_TOKEN>" \
  http://localhost:8181/health

----

## 🧪 Troubleshooting

If the automated script fails, check manually:

### Check pods

```bash
kubectl get pods -n monitoring -o wide
```

### Describe pod

```bash
kubectl describe pod <pod-name> -n monitoring
```

### Check logs

```bash
kubectl logs <pod-name> -n monitoring --tail=200
```

### Port-forward for local testing

Open a seperate terminal to run the port forwarding

```bash
kubectl port-forward -n monitoring <pod-name> 8181:8181
```

### Test the running server health locally 

```bash
curl http://localhost:8181/health
```

Only in case the token is lost - Recreate token manually

```bash
kubectl exec -n monitoring <pod-name> -- influxdb3 create token --admin
```
---

## 🏗️ Helm Chart Deep Dive

Helm renders Kubernetes manifests from templates in templates/ using values from values.yaml.

Key components:

- Deployment (deployment.yaml) → Defines the InfluxDB pod(s).
- Service (service.yaml) → Exposes InfluxDB inside the cluster.
- PersistentVolumeClaims (data-pvc.yaml, plugin-pvc.yaml) → Ensures data persists across pod restarts.
- Secret (secret.yaml) → Stores authentication tokens if enabled.
- Probes (readinessProbe, livenessProbe) → Kubernetes health checks to auto-restart pods if unhealthy.

The flow:

1. helm upgrade --install → Renders and applies manifests.
2. Kubernetes schedules the pod → Creates PVCs and mounts volumes.
3. Readiness probe → Ensures service only routes traffic when InfluxDB is ready.
4. Liveness probe → Restarts pod automatically if the process becomes unhealthy.

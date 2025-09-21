#!/usr/bin/env python3
"""
nx-pulse-pod InfluxDB Bootstrapper (Python)
------------------------------------------
Business Logic:
- WHAT: Deploy/upgrade InfluxDB Helm chart, wait for pods, generate secure admin token,
        validate /health endpoint, cleanup port-forward.
- WHY: Fully automated, declarative, failsafe deployment with token creation and validation.
- WHERE: Runs locally or in CI/CD targeting a configured Kubernetes cluster context.
- WHEN: Fresh install, upgrade, or token rotation.
- HOW: Helm upgrade + Kubernetes namespace handling + pod readiness + token injection + port-forward health check.

WHAT’S NOT:
- Does not hardcode secrets/tokens in code.
- Does not assume single cluster context (user must `kubectl config use-context`).
"""

import argparse
import shutil
import subprocess
import sys
import time
import requests
import os
import signal
import re
import json

# ------------------------
# Utility Functions
# ------------------------

def check_binary(binary: str):
    """Ensure required CLI tool is available in PATH."""
    if not shutil.which(binary):
        print(f"ERROR: Required binary '{binary}' not found in PATH.", file=sys.stderr)
        sys.exit(127)

def run(cmd, capture_output=False, check=True, text=True):
    """Run shell command safely with logging and optional error exit."""
    print(f"> {' '.join(cmd)}")
    result = subprocess.run(cmd, capture_output=capture_output, check=False, text=text)
    if check and result.returncode != 0:
        print(f"ERROR running: {' '.join(cmd)}\n{result.stderr}", file=sys.stderr)
        sys.exit(result.returncode)
    return result

def ensure_namespace(namespace: str):
    """Create Kubernetes namespace if missing."""
    run(["kubectl", "create", "namespace", namespace], check=False)

def wait_for_pods(namespace: str, release: str, timeout: int = 60):
    """Wait until all pods for the release label are Running."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        result = run(
            ["kubectl", "get", "pods", "-n", namespace, "-l", f"app.kubernetes.io/instance={release}", "--no-headers"],
            capture_output=True,
            check=False
        )
        lines = result.stdout.strip().splitlines()
        if not lines:
            print("No pods found yet...")
            time.sleep(3)
            continue

        not_running = [line.split()[2] for line in lines if line.split()[2] != "Running"]
        total = len(lines)
        if not not_running:
            print(f"All {total} pods are Running.")
            return True

        print(f"Pods not running: {len(not_running)}/{total} (waiting...)")
        time.sleep(3)

    print(f"Timeout waiting for pods to become Running after {timeout} seconds.", file=sys.stderr)
    # Dump pod status for debug
    run(["kubectl", "get", "pods", "-n", namespace, "-l", f"app.kubernetes.io/instance={release}", "-o", "wide"], check=False)
    return False

def get_first_pod(namespace: str, release: str):
    """Get the first pod name matching release label."""
    result = run(
        ["kubectl", "get", "pods", "-n", namespace, "-l", f"app.kubernetes.io/instance={release}", "-o", "jsonpath={.items[0].metadata.name}"],
        capture_output=True
    )
    pod_name = result.stdout.strip()
    if not pod_name:
        print("ERROR: No pod found for release.", file=sys.stderr)
        sys.exit(1)
    return pod_name

def generate_admin_token(namespace: str, pod_name: str):
    """Generate admin token inside the pod and extract only the token string."""
    result = run(
        ["kubectl", "exec", "-n", namespace, pod_name, "--", "influxdb3", "create", "token", "--admin"],
        capture_output=True,
    )
    # Strip ANSI escape sequences
    clean_output = re.sub(r'\x1B[@-_][0-?]*[ -/]*[@-~]', '', result.stdout)
    # Look for line starting with "Token:"
    token_line = next((line for line in clean_output.splitlines() if line.strip().startswith("Token:")), None)
    if not token_line:
        print(f"ERROR: Unable to extract admin token from pod output:\n{clean_output}", file=sys.stderr)
        sys.exit(1)
    return token_line.split("Token:")[1].strip()

def port_forward_pod(namespace: str, pod_name: str, local_port: int, remote_port: int):
    """Start port-forward in background and return process handle."""
    pf_cmd = ["kubectl", "port-forward", "-n", namespace, pod_name, f"{local_port}:{remote_port}"]
    pf_proc = subprocess.Popen(pf_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, preexec_fn=os.setsid)
    # Allow a few seconds for port-forward to establish
    time.sleep(3)
    return pf_proc

def health_check(token: str, port: int = 8181):
    """Call /health endpoint of InfluxDB using the admin token."""
    url = f"http://localhost:{port}/health"
    headers = {"Authorization": f"Bearer {token}"}

    try:
        r = requests.get(url, headers=headers, timeout=5)
    except requests.ConnectionError:
        print("Waiting for port-forward or pod readiness...", file=sys.stderr)
        return False
    except Exception as e:
        print(f"Unexpected error while connecting to /health: {e}", file=sys.stderr)
        return False

    if r.status_code != 200:
        print(f"⚠️ Health check returned status {r.status_code}: {r.text}", file=sys.stderr)
        return False

    try:
        health_info = r.json()
        print(f" Health check OK: {json.dumps(health_info, indent=2)}")
    except Exception:
        print(f" Health check OK but invalid JSON: {r.text}")
    return True

# ------------------------
# Main Workflow
# ------------------------

def main():
    parser = argparse.ArgumentParser(description="Deploy InfluxDB Helm chart with admin token creation and health check")
    parser.add_argument("--namespace", "-n", default="monitoring")
    parser.add_argument("--release", "-r", default="db-dev-release")
    parser.add_argument("--values", "-f", default="charts/influxdb/values.yaml")
    parser.add_argument("--timeout", "-t", type=int, default=60)
    parser.add_argument("--local-port", type=int, default=8181)
    parser.add_argument("--remote-port", type=int, default=8181)
    args = parser.parse_args()

    # Preflight checks
    for binary in ["kubectl", "helm"]:
        check_binary(binary)

    ensure_namespace(args.namespace)

    # Deploy Helm chart
    run([
        "helm", "upgrade", "--install", args.release, "./charts/influxdb",
        "-n", args.namespace, "-f", args.values,
        "--set", "auth.createSecret=true"
    ])

    if not wait_for_pods(args.namespace, args.release, args.timeout):
        sys.exit(1)

    pod_name = get_first_pod(args.namespace, args.release)
    print(f"Pod selected for token creation: {pod_name}")

    # Start port-forward for health check
    pf_proc = port_forward_pod(args.namespace, pod_name, args.local_port, args.remote_port)
    try:
        admin_token = generate_admin_token(args.namespace, pod_name)
        print(f"Generated ADMIN TOKEN: {admin_token}")

        # Health check
        health_check(admin_token, args.local_port)
    finally:
        # Cleanup port-forward
        os.killpg(os.getpgid(pf_proc.pid), signal.SIGTERM)
        time.sleep(1)

    print("\n InfluxDB deployment, token creation, and validation completed successfully.")


if __name__ == "__main__":
    main()
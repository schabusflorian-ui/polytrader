#!/usr/bin/env python3
"""
Fetch collection service runtime logs via Railway GraphQL API.

Requires an Account token (created at railway.com/account/tokens with "No workspace" selected).
See: https://docs.railway.com/guides/public-api

Usage:
    RAILWAY_TOKEN=your-account-token PROJECT_ID=31ea39d8-9878-471a-9f56-327a6a199fc6 \\
    python scripts/railway/fetch_collection_logs.py

    # Last 200 log lines (default 100)
    RAILWAY_TOKEN=... PROJECT_ID=... python scripts/railway/fetch_collection_logs.py --limit 200
"""

import argparse
import json
import os
import sys
from typing import Optional
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

RAILWAY_GRAPHQL = "https://backboard.railway.com/graphql/v2"


def gql(token: str, query: str, variables: Optional[dict] = None) -> dict:
    payload = {"query": query, "variables": variables or {}}
    req = Request(
        RAILWAY_GRAPHQL,
        data=json.dumps(payload).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except HTTPError as e:
        if e.code == 403:
            raise HTTPError(
                e.url, 403,
                "Railway API returned 403 Forbidden. Create a new Account token at "
                "https://railway.com/account/tokens (select 'No workspace' for full access).",
                e.headers,
                e.fp,
            ) from e
        raise


def main():
    parser = argparse.ArgumentParser(description="Fetch Railway collection service logs")
    parser.add_argument("--limit", type=int, default=100, help="Max log lines")
    parser.add_argument("--project-id", default=os.environ.get("PROJECT_ID"), help="Railway project ID")
    args = parser.parse_args()

    token = os.environ.get("RAILWAY_TOKEN")
    project_id = args.project_id or os.environ.get("PROJECT_ID")

    if not token:
        print("Set RAILWAY_TOKEN (Account token from railway.com/account/tokens)", file=sys.stderr)
        sys.exit(1)
    if not project_id:
        print("Set PROJECT_ID (e.g. 31ea39d8-9878-471a-9f56-327a6a199fc6) or pass --project-id", file=sys.stderr)
        sys.exit(1)

    # 1. Get project with services and environments
    q_project = """
    query project($id: String!) {
      project(id: $id) {
        id
        name
        services { edges { node { id name } } }
        environments { edges { node { id name } } }
      }
    }
    """
    out = gql(token, q_project, {"id": project_id})
    if "errors" in out and out["errors"]:
        print("API error:", out["errors"], file=sys.stderr)
        sys.exit(1)
    proj = out.get("data", {}).get("project")
    if not proj:
        print("Project not found or not authorized", file=sys.stderr)
        sys.exit(1)

    services = [e["node"] for e in proj["services"]["edges"]]
    envs = [e["node"] for e in proj["environments"]["edges"]]
    if not envs:
        print("No environments found", file=sys.stderr)
        sys.exit(1)
    environment_id = envs[0]["id"]

    # Find collection service (name contains "collection" or "data-collection")
    collection_svc = None
    for s in services:
        name = (s.get("name") or "").lower()
        if "collection" in name:
            collection_svc = s
            break
    if not collection_svc:
        print("No service with 'collection' in name. Services:", [s["name"] for s in services], file=sys.stderr)
        sys.exit(1)

    service_id = collection_svc["id"]
    print(f"Project: {proj['name']} | Service: {collection_svc['name']} ({service_id})")
    print()

    # 2. Get latest successful deployment
    q_deployments = """
    query deployments($input: DeploymentListInput!, $first: Int) {
      deployments(input: $input, first: $first) {
        edges { node { id status createdAt } }
      }
    }
    """
    deploy_input = {
        "projectId": project_id,
        "serviceId": service_id,
        "environmentId": environment_id,
        "status": {"successfulOnly": True},  # only SUCCESS deployments
    }
    out = gql(token, q_deployments, {"input": deploy_input, "first": 1})
    if "errors" in out and out["errors"]:
        print("Deployments API error:", out["errors"], file=sys.stderr)
        sys.exit(1)
    edges = (out.get("data") or {}).get("deployments", {}).get("edges", [])
    if not edges:
        print("No successful deployment found for collection service", file=sys.stderr)
        sys.exit(1)
    deployment_id = edges[0]["node"]["id"]
    print(f"Deployment: {deployment_id} | Fetching last {args.limit} runtime log lines...")
    print("-" * 60)

    # 3. Get runtime logs
    q_logs = """
    query deploymentLogs($deploymentId: String!, $limit: Int) {
      deploymentLogs(deploymentId: $deploymentId, limit: $limit) {
        timestamp
        message
        severity
      }
    }
    """
    out = gql(token, q_logs, {"deploymentId": deployment_id, "limit": args.limit})
    if "errors" in out and out["errors"]:
        print("Logs API error:", out["errors"], file=sys.stderr)
        sys.exit(1)
    logs = (out.get("data") or {}).get("deploymentLogs") or []
    for entry in logs:
        ts = entry.get("timestamp", "")
        msg = entry.get("message", "")
        sev = entry.get("severity", "")
        print(f"{ts} [{sev}] {msg}")

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (HTTPError, URLError) as e:
        print(f"Request failed: {e}", file=sys.stderr)
        sys.exit(1)
    except KeyError as e:
        print(f"Unexpected response: {e}", file=sys.stderr)
        sys.exit(1)

#!/usr/bin/env python3
"""Deploy one image to one ECS service and roll back if the rollout fails.

Steps: read the service's current task definition, register a new revision with the new image,
update the service, poll the PRIMARY deployment until it completes or fails, and on failure or
timeout point the service back at the previous task definition and exit non-zero.

Usage:
  deploy_service.py --cluster C --service S --container NAME --image REPO:TAG [--desired-count N]
Credentials come from the environment (the Landing Zone GitHub OIDC deploy role in CI).
"""
import argparse
import sys
import time

READ_ONLY_FIELDS = (
    "taskDefinitionArn", "revision", "status", "requiresAttributes", "compatibilities",
    "registeredAt", "registeredBy", "deregisteredAt",
)


def render_task_definition(task_def, container, image):
    """Return a registrable copy of task_def with container's image replaced."""
    new = {k: v for k, v in task_def.items() if k not in READ_ONLY_FIELDS}
    found = False
    containers = []
    for c in new.get("containerDefinitions", []):
        c = dict(c)
        if c.get("name") == container:
            c["image"] = image
            found = True
        containers.append(c)
    if not found:
        raise ValueError(f"container '{container}' not found in task definition")
    new["containerDefinitions"] = containers
    return new


def primary_deployment(service):
    for d in service.get("deployments", []):
        if d.get("status") == "PRIMARY":
            return d
    return None


def wait_for_rollout(client, cluster, service_name, timeout_s, interval_s=10, sleep=time.sleep, clock=time.monotonic):
    """Return 'COMPLETED', 'FAILED' or 'TIMEOUT' for the PRIMARY deployment."""
    deadline = clock() + timeout_s
    while True:
        svc = client.describe_services(cluster=cluster, services=[service_name])["services"][0]
        dep = primary_deployment(svc)
        state = (dep or {}).get("rolloutState")
        if state in ("COMPLETED", "FAILED"):
            return state
        if clock() >= deadline:
            return "TIMEOUT"
        sleep(interval_s)


def deploy(client, cluster, service_name, container, image, desired_count=None, timeout_s=600,
           interval_s=10, sleep=time.sleep, clock=time.monotonic, log=print):
    svc = client.describe_services(cluster=cluster, services=[service_name])["services"][0]
    previous_arn = svc["taskDefinition"]
    current = client.describe_task_definition(taskDefinition=previous_arn)["taskDefinition"]
    if current_image(current, container) == image and svc.get("desiredCount", 0) > 0:
        log(f"{service_name}: already running {image}")
        return 0

    new_def = render_task_definition(current, container, image)
    new_arn = client.register_task_definition(**new_def)["taskDefinition"]["taskDefinitionArn"]
    log(f"{service_name}: registered {new_arn}")

    update = {"cluster": cluster, "service": service_name, "taskDefinition": new_arn}
    if svc.get("desiredCount", 0) == 0 and desired_count:
        update["desiredCount"] = desired_count
    client.update_service(**update)

    state = wait_for_rollout(client, cluster, service_name, timeout_s, interval_s, sleep, clock)
    if state == "COMPLETED":
        log(f"{service_name}: rollout completed")
        return 0

    log(f"{service_name}: rollout {state}; restoring {previous_arn}")
    client.update_service(cluster=cluster, service=service_name, taskDefinition=previous_arn)
    return 1


def current_image(task_def, container):
    for c in task_def.get("containerDefinitions", []):
        if c.get("name") == container:
            return c.get("image")
    return None


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--cluster", required=True)
    p.add_argument("--service", required=True)
    p.add_argument("--container", required=True)
    p.add_argument("--image", required=True)
    p.add_argument("--desired-count", type=int, default=None, help="used only when the service is at zero (first deploy)")
    p.add_argument("--timeout", type=int, default=600)
    p.add_argument("--region", default=None)
    args = p.parse_args(argv)

    import boto3  # imported here so the unit tests need no AWS SDK

    client = boto3.client("ecs", region_name=args.region)
    return deploy(client, args.cluster, args.service, args.container, args.image, args.desired_count, args.timeout)


if __name__ == "__main__":
    sys.exit(main())
